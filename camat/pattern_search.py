from __future__ import annotations

import math
from decimal import Decimal
from functools import lru_cache
from itertools import product
from numbers import Integral, Real
from typing import Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd


__all__ = [
    "resize_kernel",
    "transform_kernel",
    "pad_for_same",
    "kernel_placement_starts",
    "count_kernel_placements",
    "score_kernel_at",
    "convolution_map",
    "summarize_best",
    "top_matches",
    "apply_threshold",
    "finite_bounds",
    "plot_matplotlib_single",
    "plot_bokeh_single",
    "plot_kernel",
    "build_scale_variants",
    "compute_metrics_for_variant",
    "run_pattern_search",
]


_METRIC_LABELS = {
    "normalized_overlap": "Normalised overlap",
    "precision": "Precision",
    "iou": "Intersection over union",
    "jaccard": "Jaccard",
    "f1": "F1",
    "dice": "Dice",
    "tversky": "Tversky",
    "cross_covariance": "Cross-covariance",
    "normalized_cross_correlation": "Normalised cross-correlation",
}
_SET_METRICS = {"precision", "iou", "jaccard", "f1", "dice", "tversky"}
_CROSS_METRICS = {"cross_covariance", "normalized_cross_correlation"}


def _validate_metrics(metrics):
    names = {}
    for name in metrics:
        if not isinstance(name, str) or name not in _METRIC_LABELS:
            raise ValueError(f"Unknown metric {name!r}. Choose from {', '.join(_METRIC_LABELS)}.")
        names[name] = None
    return list(names)


def _metric_color_bounds(metric):
    if metric in _SET_METRICS or metric == "normalized_overlap":
        return 0, 1
    if metric == "normalized_cross_correlation":
        return -1, 1
    return None


def _validate_tversky(alpha, beta):
    try:
        alpha, beta = float(alpha), float(beta)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("tversky_alpha and tversky_beta must be finite and nonnegative.") from exc
    if not all(math.isfinite(weight) and weight >= 0 for weight in (alpha, beta)):
        raise ValueError("tversky_alpha and tversky_beta must be finite and nonnegative.")
    return alpha, beta


def _as_finite_grid(value, name):
    arr = np.asarray(value, dtype=float)
    if arr.ndim != 2 or not arr.size:
        raise ValueError(f"{name} must be a nonempty 2D array.")
    if not np.isfinite(arr).all():
        raise ValueError(f"{name} values must be finite.")
    return arr


def _validate_set_grids(matrix, kernel):
    if any(np.any((grid < 0) | (grid > 1)) for grid in (matrix, kernel)):
        raise ValueError("Set-overlap metrics require matrix and kernel values in [0, 1].")


def _validate_row_order(row_order):
    if row_order not in (None, "low_to_high", "high_to_low"):
        raise ValueError("row_order must be None, 'low_to_high', or 'high_to_low'.")


_TRANSFORMATION_CODES = {
    "p": "P", "prime": "P", "original": "P", "identity": "P",
    "r": "R", "retrograde": "R",
    "i": "I", "inversion": "I",
    "ri": "RI", "retrograde_inversion": "RI", "retrograde-inversion": "RI",
}


def _transformation_code(transformation: str) -> str:
    if isinstance(transformation, str):
        code = _TRANSFORMATION_CODES.get(transformation.strip().lower())
        if code is not None:
            return code
    raise ValueError(f"Unknown transformation {transformation!r}. Choose P, R, I, or RI.")


def _normalize_transformations(transformations: Sequence[str]) -> tuple[str, ...]:
    if isinstance(transformations, str):
        transformations = (transformations,)
    try:
        values = iter(transformations)
    except TypeError as exc:
        raise ValueError("Provide a transformation name or a nonempty sequence of names.") from exc
    codes = tuple(dict.fromkeys(_transformation_code(name) for name in values))
    if not codes:
        raise ValueError("Provide at least one transformation.")
    return codes


def _twice_pivot(pivot, description: str) -> int:
    if isinstance(pivot, Integral) and not isinstance(pivot, (bool, np.bool_)):
        return 2 * int(pivot)
    if isinstance(pivot, (Real, Decimal)) and not isinstance(pivot, (bool, np.bool_)):
        try:
            numerator, denominator = pivot.as_integer_ratio()
        except (OverflowError, ValueError):
            pass
        else:
            doubled, remainder = divmod(2 * numerator, denominator)
            if remainder == 0:
                return doubled
    raise ValueError(f"{description} pivot must be a pitch name or a finite integer or half-integer.")


def _chroma_pivot(pivot) -> int:
    """Return twice the pitch-class pivot, wrapping the pivot modulo 12."""
    if isinstance(pivot, str):
        from .analysis_utils import name_to_midi

        note = pivot.strip()
        midi = name_to_midi(f"{note}4") if (
            1 <= len(note) <= 2 and note[0].upper() in "ABCDEFG"
            and (len(note) == 1 or note[1] in "#b♯♭")
        ) else None
        if midi is None:
            raise ValueError("Chroma pivot must be a pitch-class name such as 'C' or 'Db'.")
        return (2 * midi) % 24
    return _twice_pivot(pivot, "Chroma") % 24


def _reverse_ternary_events(grid: np.ndarray) -> np.ndarray:
    width = grid.shape[1]
    result = grid[:, ::-1].copy()
    for values, reversed_values in zip(grid, result):
        # A note's end is the next cell that is not a continuation.
        boundaries = np.r_[np.flatnonzero(values != 1), width]
        onsets = values[boundaries[:-1]] == 2
        reversed_values[width - 1 - boundaries[:-1][onsets]] = 1
        reversed_values[width - boundaries[1:][onsets]] = 2
    return result


def transform_kernel(
    arr: np.ndarray,
    transformation: str = "P",
    *,
    representation: str = "midi",
    row_order: str = "low_to_high",
    pivot: Optional[Union[float, str]] = None,
    encoding: str = "auto",
) -> np.ndarray:
    """Transform a pitch × time kernel while preserving its shape and dtype.

    Parameters
    ----------
    arr : numpy.ndarray
        Two-dimensional numeric grid with pitch rows and time columns.
    transformation : {"P", "R", "I", "RI"}, default "P"
        Prime (identity), retrograde, inversion, or retrograde inversion.
        Names and codes are case-insensitive.
    representation : {"midi", "chroma"}, default "midi"
        MIDI reflects linear rows across their midpoint. Chroma uses twelve
        rows and reflects pitch classes modulo 12.
    row_order : {"low_to_high", "high_to_low"}, default "low_to_high"
        Order of pitch classes. The first ascending chroma row is C.
    pivot : float, str or None, default None
        Chroma inversion requires an explicit pitch-class name (such as
        "C" or "D♭") or an integer or half-integer axis. A supplied chroma
        pivot is validated for every transformation. Raw MIDI grids have
        no absolute pitch labels and use the midpoint of their rows.
    encoding : {"auto", "binary", "raw", "ternary"}, default "auto"
        Ternary grids use 0 for silence, 1 for sustain and 2 for onset.
        Retrograde preserves each event's onset, including consecutive
        notes on the same row. Cropped leading sustains (1 without an
        opening 2) stay sustains rather than fabricating an onset, so a
        leading sustain immediately preceding an onset merges onto that
        reversed note. "auto" detects ternary grids that contain a 2.
        "binary" and "raw" reverse time columns directly.

    Returns
    -------
    numpy.ndarray
        Independent transformed array with the same shape and dtype.
    """
    code = _transformation_code(transformation)
    if representation not in ("midi", "chroma"):
        raise ValueError("representation must be 'midi' or 'chroma'.")
    if row_order not in ("low_to_high", "high_to_low"):
        raise ValueError("row_order must be 'low_to_high' or 'high_to_low'.")
    if encoding not in ("auto", "binary", "raw", "ternary"):
        raise ValueError("encoding must be 'auto', 'binary', 'raw', or 'ternary'.")
    grid = np.asarray(arr)
    if grid.ndim != 2 or grid.dtype.kind not in "biuf":
        raise ValueError("arr must be a 2D numeric grid.")

    if representation == "midi":
        if pivot is not None:
            raise ValueError("Raw MIDI arrays have no pitch-axis labels. Use pivot with chroma or a MIDI query bundle.")
        if "I" in code:
            grid = grid[::-1]
    else:
        if grid.shape[0] != 12:
            raise ValueError("Chroma transformation requires 12 pitch-class rows.")
        axis = _chroma_pivot(pivot) if pivot is not None else None
        if "I" in code:
            if axis is None:
                raise ValueError("Chroma inversion requires an explicit pitch-class pivot, such as 'C', 0 or 0.5.")
            pcs = np.arange(12)
            if row_order == "high_to_low":
                pcs = 11 - pcs
            source_pcs = (axis - pcs) % 12
            source_rows = 11 - source_pcs if row_order == "high_to_low" else source_pcs
            grid = grid[source_rows]

    ternary = encoding == "ternary" or (encoding == "auto" and (grid == 2).any())
    if ternary and not np.isin(grid, (0, 1, 2)).all():
        if encoding == "ternary":
            raise ValueError("Ternary grids must contain only 0, 1, or 2.")
        ternary = False
    if "R" in code:
        if ternary:
            return _reverse_ternary_events(grid)
        grid = grid[:, ::-1]
    return grid.copy()


def _augmentation_options(method, pitch_mode, time_mode, rounding):
    options = []
    for value, name, choices in (
        (method, "method", ("nearest", "bilinear", "area")),
        (pitch_mode, "pitch_mode", ("stretch", "intervals", "fixed")),
        (time_mode, "time_mode", ("resample", "events")),
        (rounding, "rounding", ("nearest", "floor", "ceil")),
    ):
        value = str(value).strip().lower()
        if value not in choices:
            raise ValueError(f"{name} must be one of {choices}; received {value!r}.")
        options.append(value)
    return tuple(options)


def _quantize_coordinates(values, rounding):
    # 'nearest' follows Python/NumPy's half-to-even rule, including output size.
    nearest = np.rint(values)
    values = np.where(np.isclose(values, nearest, rtol=0, atol=1e-9), nearest, values)
    operation = {"nearest": np.rint, "floor": np.floor, "ceil": np.ceil}[rounding]
    return operation(values).astype(int)


def _resample_axis(arr, size, axis, method):
    """Resample cell values on one axis; pitch and time policies stay separate."""
    source_size = arr.shape[axis]
    if size == source_size:
        return arr.copy()
    if method == "nearest":
        indices = ((2 * np.arange(size) + 1) * source_size) // (2 * size)
        return np.take(arr, indices, axis=axis)
    values = np.moveaxis(arr, axis, -1)
    if method == "bilinear":
        # The separable version of the original corner-aligned 2D interpolation.
        positions = np.linspace(0, source_size - 1, size)
        lo = np.floor(positions).astype(int)
        hi = np.minimum(lo + 1, source_size - 1)
        weight = positions - lo
        result = (1 - weight) * values[..., lo] + weight * values[..., hi]
    else:  # area: average the source coverage of each output cell.
        result = np.empty((*values.shape[:-1], size), dtype=float)
        # Measure overlap in integer units (one source cell spans `size`).
        # This keeps exact half-coverage at 0.5, independent of float edge drift.
        for j in range(size):
            left, right = j * source_size, (j + 1) * source_size
            lo, hi = left // size, (right + size - 1) // size
            cells = np.arange(lo, hi)
            weights = np.minimum((cells + 1) * size, right) - np.maximum(cells * size, left)
            result[..., j] = (values[..., lo:hi] * weights).sum(axis=-1) / source_size
    return np.moveaxis(result, -1, axis)


def _scale_time_events(arr, scale_x, rounding):
    """Scale boundaries of binary runs, dropping runs that quantize to no time."""
    if not np.all((arr == 0) | (arr == 1)):
        raise ValueError("time_mode='events' requires a binary (0/1) kernel.")
    edges = _quantize_coordinates(np.arange(arr.shape[1] + 1) * scale_x, rounding)
    result = np.zeros((arr.shape[0], max(1, int(edges[-1]))), dtype=float)
    for row, values in enumerate(arr):
        changes = np.diff(np.pad(values, (1, 1)))
        starts, = np.nonzero(changes == 1)
        ends, = np.nonzero(changes == -1)
        for start, end in zip(starts, ends):
            # Shared boundaries always map identically: no artificial overlap
            # between consecutive notes, and no forced one-cell extensions.
            result[row, edges[start]:edges[end]] = 1
    return result


def resize_kernel(
    arr: np.ndarray,
    scale_y: float,
    scale_x: float,
    *,
    method: str = "nearest",
    pitch_mode: str = "stretch",
    time_mode: str = "resample",
    rounding: str = "nearest",
    row_order: Optional[str] = None,
) -> np.ndarray:
    """Augment a pitch × time kernel with explicit pitch and time policies.

    Parameters
    ----------
    arr : numpy.ndarray
        Nonempty 2D grid. Binary values or nonnegative finite weights.
    scale_y, scale_x : float
        Finite positive pitch and time factors. Time is anchored at boundary 0.
        The result has local coordinates, independent of MIDI labels.
    method : {"nearest", "bilinear", "area"}
        Sampling for stretched pitch rows and resampled time columns.
        ``nearest`` uses cell centres and repeats cells exactly at integer
        enlargement. ``bilinear`` retains legacy corner-aligned interpolation.
        ``area`` averages source-cell coverage; fractional results are weights.
        The method never interpolates pitch rows in ``intervals`` or ``fixed``.
    pitch_mode : {"stretch", "intervals", "fixed"}
        ``stretch`` (backward-compatible default) resizes row thickness and the
        box to ``max(1, round(H * scale_y))`` rows. ``intervals`` maps each source
        row once to ``quantize(row * scale_y)``: notes stay one row thick, chords
        remain chords, and collisions merge by maximum. Height is the mapped
        last row plus one: six rows at ×2 become eleven, spanning ten intervals.
        ``fixed`` retains original pitch rows and ignores ``scale_y``.
    time_mode : {"resample", "events"}
        ``resample`` uses ``method`` and ``max(1, round(W * scale_x))`` columns.
        ``events`` requires binary input and scales each active run's start/end
        boundaries before rasterizing. The same rounding is applied to all
        boundaries, including the output width. Zero-duration results are dropped.
        This preserves monophony when combined with ``intervals`` or ``fixed``;
        resampling with bilinear/area can blend successive notes across time.
    rounding : {"nearest", "floor", "ceil"}
        Quantization for interval coordinates and event boundaries. ``nearest``
        rounds halves to even. This does not change geometric box rounding or
        the sampling positions used by ``method``.
    row_order : {None, "low_to_high", "high_to_low"}
        With an explicit pitch order, anchor the pitch transform at the lowest
        row and return that order. With None, anchor at storage row 0.

    Notes
    -----
    Time is transformed first, then pitch. Returned weights are not thresholded;
    :func:`run_pattern_search` can apply ``binarize_scaled_kernel`` afterwards.
    For strictly one-pitch-per-note behavior, use ``pitch_mode="intervals"``
    (or ``"fixed"``) with ``time_mode="events"``. It preserves existing polyphony,
    not voice identities: a binary grid cannot distinguish consecutive repeated
    notes at the same pitch. Fractional compression can merge pitches or drop
    short notes; finer source grids reduce time quantization loss.

    The defaults preserve exact block repetition:
    ``resize_kernel(K, 2, 2) == K.repeat(2, 0).repeat(2, 1)`` elementwise.
    The result is always an independent float array.
    """
    arr = np.asarray(arr, dtype=float)
    if arr.ndim != 2 or arr.size == 0:
        raise ValueError("kernel must be a nonempty 2D array.")
    if not np.isfinite(arr).all() or np.any(arr < 0):
        raise ValueError("kernel values must be finite and nonnegative.")
    scale_y, scale_x = float(scale_y), float(scale_x)
    if not all(math.isfinite(s) and s > 0 for s in (scale_y, scale_x)):
        raise ValueError("Scale factors must be finite and positive.")
    _validate_row_order(row_order)
    method, pitch_mode, time_mode, rounding = _augmentation_options(
        method, pitch_mode, time_mode, rounding
    )
    if time_mode == "events":
        timed = _scale_time_events(arr, scale_x, rounding)
    else:
        width = max(1, int(round(arr.shape[1] * scale_x)))
        timed = _resample_axis(arr, width, 1, method)
    if pitch_mode == "fixed":
        return timed
    descending = row_order == "high_to_low"
    if descending:
        timed = timed[::-1]
    if pitch_mode == "intervals":
        rows = _quantize_coordinates(np.arange(arr.shape[0]) * scale_y, rounding)
        result = np.zeros((int(rows[-1]) + 1, timed.shape[1]), dtype=float)
        np.maximum.at(result, rows, timed)
    else:
        height = max(1, int(round(arr.shape[0] * scale_y)))
        result = _resample_axis(timed, height, 0, method)
    return result[::-1] if descending else result

def summarize_best(name: str, data: np.ndarray, labels_y: List, labels_x: List) -> Optional[Tuple[float, int, int]]:
    """Print the best score with its axis labels.

    Returns
    -------
    tuple or None
        Score, row position, and column position, or None for a map without
        finite scores.
    """
    finite_mask = np.isfinite(data)
    if not finite_mask.any():
        print(f"{name}: no finite values to summarise.")
        return None
    flat_index = np.nanargmax(data)
    r, c = divmod(int(flat_index), data.shape[1])
    print(f"{name} best: {data[r, c]:.3f} at top-left (row={labels_y[r]}, col={labels_x[c]})")
    return float(data[r, c]), int(r), int(c)


def top_matches(name: str, data: np.ndarray, labels_y: List, labels_x: List, top_n: Optional[int], threshold: Optional[float] = None) -> List[Tuple[float, int, int]]:
    """Print up to ``top_n`` finite scores above or equal to ``threshold``.

    Returns
    -------
    list of tuple
        Score, row position, and column position for each reported placement.
    """
    if top_n is None or top_n <= 0:
        return []
    flat = data.reshape(-1)
    mask = np.isfinite(flat)
    if threshold is not None:
        mask &= flat >= threshold
    indices = np.nonzero(mask)[0]
    if indices.size == 0:
        print(f"{name}: no entries meet the threshold.")
        return []
    ranked = indices[np.argsort(flat[indices])[::-1]]
    limit = min(int(top_n), ranked.size)
    results: List[Tuple[float, int, int]] = []
    print(f"{name} top {limit} positions:")
    for idx in ranked[:limit]:
        val = float(flat[idx])
        r, c = divmod(int(idx), data.shape[1])
        print(f"  score={val:.3f} at row={labels_y[r]}, col={labels_x[c]}")
        results.append((val, r, c))
    return results


def apply_threshold(data: np.ndarray, threshold: Optional[float]):
    """Mask scores below an inclusive threshold.

    Returns
    -------
    numpy.ndarray
        Scores with values below the threshold replaced by NaN. With None,
        return the input array.
    """
    if threshold is None:
        return data
    return np.where(data >= threshold, data, np.nan)


def finite_bounds(data: np.ndarray) -> Tuple[float, float]:
    """Find color bounds from the finite scores.

    Returns
    -------
    tuple of float
        Minimum and maximum, widening a constant range. Defaults to (0, 1)
        when there are no finite scores.
    """
    finite = data[np.isfinite(data)]
    if finite.size == 0:
        return 0.0, 1.0
    low = float(np.min(finite))
    high = float(np.max(finite))
    if low == high:
        high = low + 1e-9
    return low, high


def plot_matplotlib_single(title: str, data: np.ndarray, *, threshold: Optional[float] = None, color_bounds: Optional[Tuple[float, float]] = None, cmap: str = "viridis") -> None:
    """Display a score heatmap with Matplotlib.

    Parameters
    ----------
    threshold : float, optional
        Mask scores below this value.
    color_bounds : tuple of float, optional
        Lower and upper limits for the color scale.
    cmap : str
        Matplotlib colormap name.
    """
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(9, 6))
    masked = apply_threshold(data, threshold)
    if color_bounds is None:
        vmin, vmax = None, None
    else:
        vmin, vmax = color_bounds
    im = ax.imshow(masked, cmap=cmap, origin='upper', aspect='auto', vmin=vmin, vmax=vmax)
    ax.set_title(title)
    ax.set_xlabel('time offset (columns)')
    ax.set_ylabel('pitch offset (rows)')
    plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    plt.show()


_BOKEH_NOTEBOOK_INITIALIZED = False


def plot_bokeh_single(title: str, data: np.ndarray, *, threshold: Optional[float] = None, color_bounds: Optional[Tuple[float, float]] = None) -> None:
    """Display an interactive score heatmap with Bokeh.

    Parameters
    ----------
    threshold : float, optional
        Mask scores below this value.
    color_bounds : tuple of float, optional
        Lower and upper limits for the color scale. Defaults to finite bounds.
    """
    global _BOKEH_NOTEBOOK_INITIALIZED
    # Initialize inline output once when running in a notebook
    if not _BOKEH_NOTEBOOK_INITIALIZED:
        try:
            from IPython import get_ipython  # type: ignore
            ip = get_ipython()
        except Exception:
            ip = None
        if ip is not None:
            try:
                from bokeh.io import output_notebook
                output_notebook(hide_banner=True)
                _BOKEH_NOTEBOOK_INITIALIZED = True
            except Exception:
                pass
    from bokeh.plotting import figure, show
    from bokeh.models import LinearColorMapper, ColorBar
    from bokeh.palettes import Viridis256

    masked = apply_threshold(data, threshold)
    if color_bounds is None:
        low, high = finite_bounds(masked)
    else:
        low, high = color_bounds
    fig = figure(
        title=title,
        x_range=(0, masked.shape[1]),
        y_range=(0, masked.shape[0]),
        width=900,
        height=600,
        tools='pan,wheel_zoom,reset,save',
    )
    mapper = LinearColorMapper(palette=Viridis256, low=low, high=high)
    fig.image(image=[np.flipud(masked)], x=0, y=0, dw=masked.shape[1], dh=masked.shape[0], color_mapper=mapper)
    fig.add_layout(ColorBar(color_mapper=mapper), 'right')
    fig.xaxis.axis_label = 'time offset (columns)'
    fig.yaxis.axis_label = 'pitch offset (rows, top=high)'
    show(fig)


def plot_kernel(title: str, kernel: np.ndarray, *, backend: str = "plt", cmap: str = "viridis") -> None:
    """Display a pitch-by-time kernel.

    Parameters
    ----------
    backend : {"plt", "bokeh", "both"}
        Plotting backend or backends.
    cmap : str
        Matplotlib colormap name.
    """
    if backend in ("plt", "both"):
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(figsize=(9, 6))
        im = ax.imshow(kernel, cmap=cmap, origin='upper', aspect='auto')
        ax.set_title(title)
        ax.set_xlabel('kernel columns')
        ax.set_ylabel('kernel rows')
        plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        plt.show()
    if backend in ("bokeh", "both"):
        from bokeh.plotting import figure, show
        from bokeh.models import LinearColorMapper, ColorBar
        from bokeh.palettes import Viridis256

        low, high = finite_bounds(kernel)
        fig = figure(
            title=title,
            x_range=(0, kernel.shape[1]),
            y_range=(0, kernel.shape[0]),
            width=900,
            height=600,
            tools='pan,wheel_zoom,reset,save',
        )
        mapper = LinearColorMapper(palette=Viridis256, low=low, high=high)
        fig.image(image=[np.flipud(kernel)], x=0, y=0, dw=kernel.shape[1], dh=kernel.shape[0], color_mapper=mapper)
        fig.add_layout(ColorBar(color_mapper=mapper), 'right')
        fig.xaxis.axis_label = 'kernel columns'
        fig.yaxis.axis_label = 'kernel rows (top=high)'
        show(fig)


def pad_for_same(matrix: np.ndarray, kernel: np.ndarray) -> Tuple[np.ndarray, int, int]:
    """Zero-pad so valid convolution on the result has the host shape at stride 1.

    Output cell ``(i, j)`` corresponds to kernel top-left at host
    ``(i - pad_y, j - pad_x)``, which may be negative (kernel hangs off the edge).
    Missing cells are silence (0).
    """
    M = np.asarray(matrix, dtype=float)
    K = np.asarray(kernel, dtype=float)
    if M.ndim != 2 or K.ndim != 2:
        raise ValueError("matrix and kernel must be 2D.")
    r, c = K.shape
    pad_y = r // 2
    pad_x = c // 2
    Mp = np.pad(M, ((pad_y, r - 1 - pad_y), (pad_x, c - 1 - pad_x)))
    return Mp, int(pad_y), int(pad_x)


def _normalize_padding(padding: str) -> str:
    mode = str(padding).strip().lower()
    if mode not in {"valid", "same"}:
        raise ValueError("padding must be 'valid' or 'same'.")
    return mode


def kernel_placement_starts(
    host_shape: Tuple[int, int],
    kernel_shape: Tuple[int, int],
    *,
    padding: str = "valid",
    stride_y: int = 1,
    stride_x: int = 1,
) -> Tuple[List[int], List[int]]:
    """Return row and column top-lefts for kernel placements.

    For ``padding="valid"`` the coordinates live on the host. For
    ``padding="same"`` they live on the zero-padded canvas, whose valid
    placement grid has the host shape at stride 1.
    """
    mode = _normalize_padding(padding)
    H, W = (int(host_shape[0]), int(host_shape[1]))
    h, w = (int(kernel_shape[0]), int(kernel_shape[1]))
    sy = max(1, int(stride_y))
    sx = max(1, int(stride_x))
    if mode == "valid":
        n_row = H - h + 1
        n_col = W - w + 1
    else:
        n_row = H
        n_col = W
    if n_row <= 0 or n_col <= 0:
        return [], []
    return list(range(0, n_row, sy)), list(range(0, n_col, sx))


def count_kernel_placements(
    host_shape: Tuple[int, int],
    kernel_shape: Tuple[int, int],
    *,
    padding: str = "valid",
    stride_y: int = 1,
    stride_x: int = 1,
) -> Tuple[int, int, int]:
    """Return ``(n_row, n_col, n_total)`` kernel top-lefts for this padding/stride."""
    rows, cols = kernel_placement_starts(
        host_shape,
        kernel_shape,
        padding=padding,
        stride_y=stride_y,
        stride_x=stride_x,
    )
    return len(rows), len(cols), len(rows) * len(cols)


def score_kernel_at(
    matrix: np.ndarray,
    kernel: np.ndarray,
    i: int,
    j: int,
    *,
    normalize: bool = True,
) -> Tuple[np.ndarray, np.ndarray, float, float]:
    """Score one kernel placement with top-left ``(i, j)`` on ``matrix``.

    Returns ``(window, product, raw, normalised)``. ``raw`` is the sum of
    ``window * kernel`` (shared ``1``s on binary grids). ``normalised`` divides
    by the kernel sum when ``normalize`` is true and that sum is nonzero.
    """
    M = np.asarray(matrix, dtype=float)
    K = np.asarray(kernel, dtype=float)
    if M.ndim != 2 or K.ndim != 2:
        raise ValueError("matrix and kernel must be 2D.")
    r, c = K.shape
    i = int(i)
    j = int(j)
    if i < 0 or j < 0 or i + r > M.shape[0] or j + c > M.shape[1]:
        raise ValueError(
            f"Placement (i={i}, j={j}) with kernel {K.shape} "
            f"does not fit matrix {M.shape}."
        )
    window = M[i : i + r, j : j + c]
    product = window * K
    raw = float(product.sum())
    denom = float(K.sum())
    norm = raw / denom if denom and normalize else raw
    return window, product, raw, norm


def _sampled_windows(matrix, kernel_shape, stride_y, stride_x):
    """View only the placements requested by the search stride."""
    windows = np.lib.stride_tricks.sliding_window_view(matrix, kernel_shape)
    return windows[::max(1, int(stride_y)), ::max(1, int(stride_x))]


def _window_overlap(windows, kernel):
    # Contract directly, without allocating an output_rows × output_cols × H × W
    # product. Keep optimize=False: a BLAS reshape can copy the strided windows.
    return np.einsum("ijuv,uv->ij", windows, kernel, optimize=False)


@lru_cache(maxsize=128)
def _fast_fft_length(size):
    """Find the smallest 5-smooth transform length at least as large as size."""
    while True:
        remainder = size
        for factor in (2, 3, 5):
            while remainder % factor == 0:
                remainder //= factor
        if remainder == 1:
            return size
        size += 1


def _is_binary(grid):
    return np.all((grid == 0) | (grid == 1))


def _valid_correlation(work, kernel, sy, sx, *, integer=False, nonnegative=False):
    h, w = kernel.shape
    nh, nw = work.shape[0] - h + 1, work.shape[1] - w + 1
    sampled = ((nh + sy - 1) // sy) * ((nw + sx - 1) // sx)
    if sampled * kernel.size <= max(100_000, 12 * work.size):
        return _window_overlap(_sampled_windows(work, kernel.shape, sy, sx), kernel)

    shape = tuple(_fast_fft_length(n) for n in work.shape)
    axes = (-2, -1)

    def correlate(left, right):
        spectrum = np.fft.rfft2(left, s=shape, axes=axes)
        spectrum *= np.fft.rfft2(right, s=shape, axes=axes).conj()
        # Only the valid region of the circular correlation has no wraparound.
        return np.fft.irfft2(spectrum, s=shape, axes=axes)[:nh:sy, :nw:sx].copy()

    scores = correlate(work, kernel)
    if integer:
        return np.rint(scores, out=scores)
    if nonnegative:
        # Detect exact zeros by support so FFT noise cannot create false hits
        # or erase genuinely small positive overlaps.
        error = 64 * np.finfo(float).eps * work.max() * kernel.sum()
        uncertain = scores <= error
        if uncertain.any():
            supported = correlate(work > 0, kernel > 0) > 0.5
            scores[uncertain & ~supported] = 0.0
            for i, j in np.argwhere(uncertain & supported):
                patch = work[i * sy:i * sy + h, j * sx:j * sx + w]
                scores[i, j] = np.sum(patch * kernel)
    return scores


def _window_sums(grid, shape, sy, sx, *, dtype=float):
    """Sum rectangular windows with a padded 2D integral image."""
    h, w = shape
    integral = np.zeros((grid.shape[0] + 1, grid.shape[1] + 1), dtype=dtype)
    interior = integral[1:, 1:]
    np.cumsum(grid, axis=1, dtype=dtype, out=interior)
    np.cumsum(interior, axis=0, out=interior)
    return (integral[h::sy, w::sx] - integral[:-h:sy, w::sx]
            - integral[h::sy, :-w:sx] + integral[:-h:sy, :-w:sx])


def _soft_window_weights(work, shape, sy, sx):
    active = _window_sums(work, shape, sy, sx)
    # A quiet patch can have much less weight than the prefixes surrounding it.
    error = 16 * np.finfo(float).eps * sum(work.shape) * work.sum()
    uncertain = active <= error
    if uncertain.any():
        occupied = _window_sums(work > 0, shape, sy, sx, dtype=np.int64) > 0
        active[~occupied] = 0.0
        h, w = shape
        for i, j in np.argwhere(uncertain & occupied):
            active[i, j] = work[i * sy:i * sy + h, j * sx:j * sx + w].sum()
    return active


def _centered(grid):
    if np.all(grid == grid.flat[0]):
        return np.zeros_like(grid)
    centered = grid - grid.mean()
    grid_sq = float(np.sum(grid * grid))
    if grid_sq > 0.0 and float(np.sum(centered * centered)) <= 1e-24 * grid_sq:
        return np.zeros_like(grid)
    return centered


def _normalized_correlation(covariance, denominator):
    scores = np.divide(covariance, denominator, out=np.zeros_like(covariance), where=denominator > 0)
    scores = np.clip(scores, -1.0, 1.0)
    # A perfect match can round a few ulps below one.
    return np.where(np.abs(scores) >= 1 - 8 * np.finfo(float).eps, np.sign(scores), scores)


def _set_overlap_scores(metrics, shared, required, active, alpha, beta):
    shared = np.clip(shared, 0, np.minimum(required, active))
    missing, extra = required - shared, active - shared
    scores = {}
    for metric in metrics:
        numerator = shared
        if metric == "precision":
            denominator = active
        elif metric in ("iou", "jaccard"):
            denominator = required + extra
        elif metric in ("f1", "dice"):
            numerator, denominator = 2 * shared, required + active
        else:
            scale = max(1.0, alpha, beta)
            numerator = shared / scale
            denominator = numerator + (alpha / scale) * missing + (beta / scale) * extra
        scores[metric] = np.clip(
            np.divide(numerator, denominator, out=np.zeros_like(shared), where=denominator > 0),
            0.0, 1.0,
        )
    return scores


def _cross_statistics(work, kernel, sy, sx, raw, active, binary_work, binary_kernel):
    """Return centered dot products, window variance sums, and kernel norm."""
    kernel_centered = _centered(kernel)
    kernel_norm = np.linalg.norm(kernel_centered)
    if not kernel_norm or np.all(work == work.flat[0]):
        return np.zeros_like(raw), np.zeros_like(raw), kernel_norm

    n = kernel.size
    if binary_work:
        variance = (active * (n - active)) / n
        if binary_kernel:
            covariance = (n * raw - active * kernel.sum()) / n
        else:
            covariance = (_valid_correlation(work, kernel_centered, sy, sx)
                          - (active / n) * kernel_centered.sum())
        covariance[variance == 0] = 0.0
        return covariance, variance, kernel_norm

    shifted = work - work.mean()
    squared = shifted * shifted
    work_sq_total = float(np.sum(work * work))
    if work_sq_total > 0.0 and float(squared.sum()) <= 1e-24 * work_sq_total:
        return np.zeros_like(raw), np.zeros_like(raw), kernel_norm
    sums = _window_sums(shifted, kernel.shape, sy, sx)
    variance = _window_sums(squared, kernel.shape, sy, sx) - sums * (sums / n)
    covariance = (_valid_correlation(shifted, kernel_centered, sy, sx)
                  - (sums / n) * kernel_centered.sum())

    # Prefix sums accumulate error even from a large outlier outside the
    # window. Recompute locally when that error could dominate its variance.
    noise = np.finfo(float).eps * (sum(work.shape) + n)
    suspicious = variance <= max(32 * noise * float(squared.sum()), 1e-24 * work_sq_total)
    if suspicious.any():
        h, w = kernel.shape
        varying = np.zeros_like(suspicious)
        if h > 1:
            varying |= _window_sums(work[1:] != work[:-1], (h - 1, w), sy, sx, dtype=np.int64) > 0
        if w > 1:
            varying |= _window_sums(work[:, 1:] != work[:, :-1], (h, w - 1), sy, sx, dtype=np.int64) > 0
        covariance[~varying] = 0.0
        variance[~varying] = 0.0
        flagged = suspicious & varying
        if flagged.any():
            for i in np.flatnonzero(flagged.any(axis=1)):
                js = np.flatnonzero(flagged[i])
                band = work[i * sy:i * sy + h]
                row_view = np.lib.stride_tricks.sliding_window_view(band, w, axis=1)
                for start in range(0, len(js), 256):
                    chunk = js[start:start + 256]
                    patches = np.moveaxis(row_view[:, chunk * sx], 1, 0)
                    centered = patches - patches.mean(axis=(1, 2), keepdims=True)
                    var = np.einsum("ijk,ijk->i", centered, centered)
                    patch_sq = np.einsum("ijk,ijk->i", patches, patches)
                    const_mask = var <= 1e-24 * patch_sq
                    cov = np.einsum("ijk,jk->i", centered, kernel_centered)
                    var[const_mask] = 0.0
                    cov[const_mask] = 0.0
                    variance[i, chunk] = var
                    covariance[i, chunk] = cov
    return covariance, variance, kernel_norm


def _score_placements(work, kernel, metrics, sy, sx, alpha, beta):
    """Score one valid working grid and retain shared statistics for callers."""
    sets = [m for m in metrics if m in _SET_METRICS]
    cross = _CROSS_METRICS.intersection(metrics)
    binary_work, binary_kernel = _is_binary(work), _is_binary(kernel)
    nonnegative = bool(sets) or (float(work.min()) >= 0.0 and float(kernel.min()) >= 0.0)
    raw = _valid_correlation(work, kernel, sy, sx, integer=binary_work and binary_kernel,
                             nonnegative=nonnegative)
    weight = float(kernel.sum())
    arrays = {}
    if "normalized_overlap" in metrics:
        arrays["normalized_overlap"] = raw / weight if weight else raw.copy()
    active = None
    if binary_work and (sets or cross):
        active = _window_sums(work, kernel.shape, sy, sx, dtype=np.int64)
    elif sets:
        active = _soft_window_weights(work, kernel.shape, sy, sx)
    if sets:
        arrays.update(_set_overlap_scores(sets, raw, weight, active, alpha, beta))
    if cross:
        covariance, variance, kernel_norm = _cross_statistics(
            work, kernel, sy, sx, raw, active, binary_work, binary_kernel
        )
        if "cross_covariance" in cross:
            arrays["cross_covariance"] = covariance
        if "normalized_cross_correlation" in cross:
            arrays["normalized_cross_correlation"] = _normalized_correlation(
                covariance, np.sqrt(np.maximum(0.0, variance)) * kernel_norm
            )
    return {name: arrays[name] for name in metrics}, raw, active


def convolution_map(
    matrix: np.ndarray,
    kernel: np.ndarray,
    *,
    stride_y: int = 1,
    stride_x: int = 1,
    normalize: bool = True,
    padding: str = "valid",
) -> Tuple[np.ndarray, List[int], List[int], Dict[str, object]]:
    """Return a sliding-window overlap map for one kernel.

    ``padding="valid"`` (default) matches :func:`run_pattern_search`.
    ``padding="same"`` zero-pads so the score map can match the host shape at
    stride 1. Placement coordinates are top-lefts on the working (possibly
    padded) grid.

    Returns ``(scores, rows, cols, meta)`` where ``meta`` has ``pad_y``,
    ``pad_x``, and ``padded_shape``.
    """
    M = np.asarray(matrix, dtype=float)
    K = np.asarray(kernel, dtype=float)
    if M.ndim != 2 or K.ndim != 2:
        raise ValueError("matrix and kernel must be 2D.")
    mode = _normalize_padding(padding)
    if mode == "same":
        work, pad_y, pad_x = pad_for_same(M, K)
    else:
        work, pad_y, pad_x = M, 0, 0
    rows, cols = kernel_placement_starts(
        work.shape,
        K.shape,
        padding="valid",
        stride_y=stride_y,
        stride_x=stride_x,
    )
    meta: Dict[str, object] = {
        "pad_y": int(pad_y),
        "pad_x": int(pad_x),
        "padded_shape": work.shape,
    }
    if not rows or not cols:
        return np.full((len(rows), len(cols)), np.nan), rows, cols, meta
    sy, sx = max(1, int(stride_y)), max(1, int(stride_x))
    if np.isfinite(work).all() and np.isfinite(K).all():
        scores = _valid_correlation(
            work,
            K,
            sy,
            sx,
            integer=_is_binary(work) and _is_binary(K),
            nonnegative=float(work.min()) >= 0.0 and float(K.min()) >= 0.0,
        )
    else:
        scores = _window_overlap(_sampled_windows(work, K.shape, sy, sx), K)
    if normalize:
        weight = float(K.sum())
        if weight:
            scores = scores / weight
    return scores, rows, cols, meta


def _numeric_axis(labels):
    if labels and all(
        not isinstance(value, (bool, np.bool_))
        and isinstance(value, (Real, Decimal))
        and math.isfinite(value)
        for value in labels
    ):
        return labels
    return []


def _host_axis_labels(full_labels: List, positions: List[int], pad: int) -> List:
    n = len(full_labels)
    indices = [int(pos) - pad for pos in positions]
    if all(0 <= i < n for i in indices):
        return [full_labels[i] for i in indices]

    numeric = _numeric_axis(full_labels)
    integral = all(isinstance(value, Integral) for value in numeric)
    values = [int(value) if integral else Decimal(str(value if isinstance(value, Decimal) else float(value)))
              for value in numeric]
    steps = [b - a for a, b in zip(values, values[1:])]
    uniform = False
    if len(values) == 1:
        left_step, uniform = 1, True
    elif steps and (all(step > 0 for step in steps) or all(step < 0 for step in steps)):
        left_step, right_step = steps[0], steps[-1]
        uniform = (all(step == left_step for step in steps) if integral else
                   np.allclose([float(step) for step in steps], float(left_step), rtol=1e-9, atol=0))
    else:
        values = []

    occupied = set(full_labels)
    padding_labels = {}
    for i in dict.fromkeys(indices):
        if 0 <= i < n:
            continue
        if values:
            label = values[0] + i * left_step if i < 0 or uniform else values[-1] + (i - n + 1) * right_step
            if not integral:
                label = float(label)
            if label not in occupied and math.isfinite(label):
                padding_labels[i] = label
                occupied.add(label)
                continue
        label = f"pad({i})"
        while label in occupied:
            label += "_"
        padding_labels[i] = label
        occupied.add(label)
    return [full_labels[i] if 0 <= i < n else padding_labels[i] for i in indices]


def build_scale_variants(kernel_scale_axes: List[str], kernel_scale_factors: List[float]) -> List[Dict[str, float]]:
    """Build ordered, deduplicated scale variants for the requested axes.

    Returns
    -------
    list of dict
        Axis, factor, pitch and time scales, and display label for each variant.
    """
    scale_variants: List[Dict[str, float]] = []
    seen_scales: set[Tuple[float, float]] = set()
    for axis in kernel_scale_axes:
        axis_norm = str(axis).lower()
        if axis_norm not in {"x", "y", "both"}:
            raise ValueError(f"Unsupported axis {axis!r} in KERNEL_SCALE_AXES; use 'x', 'y', or 'both'.")
        for factor in kernel_scale_factors:
            factor = float(factor)
            if not math.isfinite(factor) or factor <= 0:
                raise ValueError(f"Scale factor must be finite and positive; received {factor}.")
            scale_y = factor if axis_norm in {"y", "both"} else 1.0
            scale_x = factor if axis_norm in {"x", "both"} else 1.0
            key = (round(scale_y, 6), round(scale_x, 6))
            if key in seen_scales:
                continue
            seen_scales.add(key)
            label = f"axis={axis_norm}, factor={factor:g}, scale_y={scale_y:.3f}, scale_x={scale_x:.3f}"
            scale_variants.append({"axis": axis_norm, "factor": factor, "scale_y": scale_y, "scale_x": scale_x, "label": label})
    return scale_variants


def compute_metrics_for_variant(
    matrix: np.ndarray,
    scaled_kernel: np.ndarray,
    *,
    stride_y: int = 1,
    stride_x: int = 1,
    metrics: Optional[List[str]] = None,
    padding: str = "valid",
    tversky_alpha: float = 1.0,
    tversky_beta: float = 0.5,
) -> Tuple[Dict[str, np.ndarray], Dict[str, pd.DataFrame], List[int], List[int], int, int, np.ndarray]:
    """Score sampled kernel placements on a finite two-dimensional grid.

    Parameters
    ----------
    matrix, scaled_kernel : array-like
        Host and template. Set-overlap metrics require values in [0, 1].
    stride_y, stride_x : int
        Steps between sampled top-lefts along the pitch and time axes.
    metrics : sequence of str, optional
        Metric names in output order. Repeated names are evaluated once.
    padding : {"valid", "same"}
        With "same", the artificial zero-padding border is silence for all
        scores, including normalized cross-correlation.
    tversky_alpha, tversky_beta : float
        Finite nonnegative weights on missing kernel and extra host cells.

    Returns
    -------
    tuple
        Metric arrays, metric DataFrames, row and column starts on the working
        grid, top and left padding widths, and the working grid.
    """
    metrics = _validate_metrics(() if metrics is None else metrics)
    alpha, beta = _validate_tversky(tversky_alpha, tversky_beta)
    matrix = _as_finite_grid(matrix, "matrix")
    kernel = _as_finite_grid(scaled_kernel, "scaled_kernel")
    if _SET_METRICS.intersection(metrics):
        _validate_set_grids(matrix, kernel)
    arrays, rows, cols, pad_y, pad_x, work, _ = _compute_variant(
        matrix, kernel, stride_y, stride_x, metrics, padding, alpha, beta
    )
    return arrays, {name: pd.DataFrame(data) for name, data in arrays.items()}, rows, cols, pad_y, pad_x, work


def _compute_variant(matrix, kernel, stride_y, stride_x, metrics, padding, alpha, beta):
    mode = _normalize_padding(padding)
    work = matrix
    pad_y = pad_x = 0
    if mode == "same":
        work, pad_y, pad_x = pad_for_same(work, kernel)
    elif kernel.shape[0] > work.shape[0] or kernel.shape[1] > work.shape[1]:
        raise ValueError("Scaled kernel is larger than the source matrix.")

    sy, sx = max(1, int(stride_y)), max(1, int(stride_x))
    rows = list(range(0, work.shape[0] - kernel.shape[0] + 1, sy))
    cols = list(range(0, work.shape[1] - kernel.shape[1] + 1, sx))
    arrays, raw, _ = _score_placements(work, kernel, metrics, sy, sx, alpha, beta)
    return arrays, rows, cols, pad_y, pad_x, work, raw


def run_pattern_search(
    matrix_source: pd.DataFrame | np.ndarray,
    kernel_source: pd.DataFrame | np.ndarray,
    *,
    metrics_to_run: List[str],
    stride_y: int = 1,
    stride_x: int = 1,
    kernel_scale_factors: List[float] = (1.0,),
    kernel_scale_axes: List[str] = ("x",),
    kernel_resize_method: str = "nearest",
    kernel_pitch_mode: str = "stretch",
    kernel_time_mode: str = "resample",
    kernel_rounding: str = "nearest",
    kernel_row_order: Optional[str] = None,
    kernel_transformations: Sequence[str] = ("P",),
    kernel_representation: str = "midi",
    kernel_inversion_pivot: Optional[Union[float, str]] = None,
    kernel_encoding: str = "auto",
    binarize_scaled_kernel: bool = True,
    binarize_threshold: float = 0.5,
    share_y_scaling: bool = True,
    plot_thresholds: Optional[Dict[str, Optional[float]]] = None,
    backend: str = "plt",
    mpl_cmap: str = "viridis",
    plot_scaled_kernels: bool = False,
    top_n_matches: Optional[int] = 20,
    padding: str = "valid",
    tversky_alpha: float = 1.0,
    tversky_beta: float = 0.5,
) -> Tuple[Dict[str, Dict[str, pd.DataFrame]], Dict[str, np.ndarray], Optional[str], Optional[pd.DataFrame]]:
    """Slide ``kernel_source`` over ``matrix_source`` and score each placement.

    ``padding="valid"`` (default) keeps only placements where the kernel fits
    inside the host. ``padding="same"`` zero-pads the host so the score map can
    match the host size at stride 1. Artificial zero-padding borders are
    treated as silence (0) for all scores, including NCC. Result
    index/column labels are host top-left coordinates and may be negative
    under ``"same"``.

    Augmentation uses :func:`resize_kernel`. ``kernel_pitch_mode="intervals"``
    scales pitch distances while preserving one row per source pitch; ``"fixed"``
    keeps pitches unchanged, and ``"stretch"`` retains geometric row enlargement.
    ``kernel_time_mode="events"`` scales binary note boundaries; ``"resample"``
    uses ``kernel_resize_method`` (``"nearest"``, ``"bilinear"``, or ``"area"``).
    ``kernel_rounding`` controls interval/event quantization (``"nearest"``,
    ``"floor"``, ``"ceil"``). Defaults retain geometric nearest-cell resizing.
    ``kernel_row_order`` controls the pitch anchor. A strictly descending
    numeric kernel DataFrame index implies ``"high_to_low"`` when omitted.
    Nondefault augmentation choices are recorded in variant keys.
    ``normalized_overlap`` measures the fraction of active kernel weight found
    in the host. Precision, IoU (Jaccard), F1 (Dice), and Tversky also account
    for extra host weight. Tversky weights missing cells by ``tversky_alpha``
    and extra cells by ``tversky_beta``.

    Parameters
    ----------
    kernel_transformations : sequence of str or str, default ("P",)
        Ordered variants chosen from prime, retrograde, inversion and
        retrograde inversion. Transformations run before resizing.
    kernel_representation : {"midi", "chroma"}, default "midi"
        Pitch geometry used by :func:`transform_kernel`.
    kernel_inversion_pivot : float, str or None, default None
        Explicit pitch-class name or integer/half-integer pivot required
        for chroma inversion. MIDI grids reflect across their row midpoint.
        For bare NumPy chroma arrays, pass ``kernel_row_order="high_to_low"``
        when row 0 is B; omitting ``kernel_row_order`` assumes ``"low_to_high"``.
    kernel_encoding : {"auto", "binary", "raw", "ternary"}, default "auto"
        Passed to :func:`transform_kernel`. Use ``"raw"`` to reverse weighted
        kernels whose values happen to lie in ``{0, 1, 2}`` without ternary
        onset relocation when ``binarize_scaled_kernel=False``.
    """
    padding = _normalize_padding(padding)
    selected_metrics = _validate_metrics(metrics_to_run)
    if not selected_metrics:
        raise ValueError('metrics_to_run does not include any supported metrics.')
    alpha, beta = _validate_tversky(tversky_alpha, tversky_beta)
    _validate_row_order(kernel_row_order)
    kernel_resize_method, kernel_pitch_mode, kernel_time_mode, kernel_rounding = (
        _augmentation_options(
            kernel_resize_method, kernel_pitch_mode, kernel_time_mode, kernel_rounding
        )
    )
    matrix = _as_finite_grid(matrix_source, "matrix_source")
    row_name = col_name = None
    if isinstance(matrix_source, pd.DataFrame):
        row_labels_full = list(matrix_source.index)
        col_labels_full = list(matrix_source.columns)
        row_name, col_name = matrix_source.index.name, matrix_source.columns.name
    else:
        row_labels_full = list(range(matrix.shape[0]))
        col_labels_full = list(range(matrix.shape[1]))

    explicit_row_order = kernel_row_order is not None
    if not explicit_row_order and isinstance(kernel_source, pd.DataFrame):
        labels = _numeric_axis(list(kernel_source.index))
        if len(labels) >= 2 and all(a > b for a, b in zip(labels, labels[1:])):
            kernel_row_order = "high_to_low"
    kernel_array = _as_finite_grid(kernel_source, "kernel_source")
    if not kernel_array.any():
        raise ValueError("kernel_source must contain active weight; it is all zeros.")
    if _SET_METRICS.intersection(selected_metrics):
        _validate_set_grids(matrix, kernel_array)

    transforms = _normalize_transformations(kernel_transformations)
    default_transform = (transforms == ("P",) and kernel_representation == "midi"
                         and kernel_inversion_pivot is None)
    transformed = {
        code: transform_kernel(
            kernel_array, code, representation=kernel_representation,
            row_order=kernel_row_order or "low_to_high", pivot=kernel_inversion_pivot,
            encoding=kernel_encoding,
        )
        for code in transforms
    }
    scale_variants = build_scale_variants(list(kernel_scale_axes), list(kernel_scale_factors))

    all_results: Dict[str, Dict[str, pd.DataFrame]] = {}
    scaled_kernels: Dict[str, np.ndarray] = {}
    last_variant_key: Optional[str] = None
    last_conv_raw_df: Optional[pd.DataFrame] = None

    shared_bounds: Dict[str, List[float]] = {m: [np.inf, -np.inf] for m in selected_metrics}
    deferred_plots: List[Dict[str, object]] = []

    share_scale = bool(share_y_scaling) and len(scale_variants) * len(transformed) > 1
    for code, variant in product(transformed, scale_variants):
        scale_y = float(variant['scale_y'])
        scale_x = float(variant['scale_x'])
        variant_key = str(variant['label'])
        if (kernel_resize_method, kernel_pitch_mode, kernel_time_mode, kernel_rounding) != (
            "nearest", "stretch", "resample", "nearest"
        ):
            variant_key += (
                f", pitch={kernel_pitch_mode}, time={kernel_time_mode}, "
                f"method={kernel_resize_method}, rounding={kernel_rounding}"
            )
        if explicit_row_order or (
            kernel_row_order is not None and scale_y != 1.0 and kernel_pitch_mode != "fixed"
        ):
            variant_key += f", row_order={kernel_row_order}"
        if not default_transform:
            variant_key += f", transform={code}"
            if kernel_representation == "chroma" and "I" in code:
                variant_key += f", pivot={kernel_inversion_pivot}"
        scaled_kernel = resize_kernel(
            transformed[code], scale_y, scale_x, method=kernel_resize_method,
            pitch_mode=kernel_pitch_mode, time_mode=kernel_time_mode,
            rounding=kernel_rounding, row_order=kernel_row_order,
        )
        if not scaled_kernel.any():
            continue
        if binarize_scaled_kernel:
            _thr = float(binarize_threshold)
            scaled_kernel = (scaled_kernel >= _thr).astype(float)
            if not scaled_kernel.any():
                continue

        if plot_scaled_kernels:
            plot_kernel(f"Scaled kernel ({variant_key})", scaled_kernel, backend=backend, cmap=mpl_cmap)

        if padding == "valid" and (
            scaled_kernel.shape[0] > matrix.shape[0] or scaled_kernel.shape[1] > matrix.shape[1]
        ):
            # Skip variants larger than source
            continue

        metric_arrays, row_positions, col_positions, pad_y, pad_x, _, conv_raw = _compute_variant(
            matrix, scaled_kernel, stride_y, stride_x, selected_metrics, padding, alpha, beta
        )

        row_labels = _host_axis_labels(row_labels_full, row_positions, pad_y)
        col_labels = _host_axis_labels(col_labels_full, col_positions, pad_x)

        for metric_key in selected_metrics:
            metric_label = _METRIC_LABELS[metric_key]
            if not default_transform:
                metric_label += f" ({variant_key})"
            data = metric_arrays[metric_key]
            threshold = None if plot_thresholds is None else plot_thresholds.get(metric_key)

            if share_scale:
                masked = apply_threshold(data, threshold)
                if np.isfinite(masked).any():
                    low, high = finite_bounds(masked)
                    bounds = shared_bounds.get(metric_key)
                    if bounds is not None:
                        bounds[0] = min(bounds[0], low)
                        bounds[1] = max(bounds[1], high)
                deferred_plots.append({
                    'metric_key': metric_key,
                    'metric_label': metric_label,
                    'data': data,
                    'threshold': threshold,
                    'row_labels': row_labels,
                    'col_labels': col_labels,
                })
            else:
                if backend == 'plt':
                    plot_matplotlib_single(metric_label, data, threshold=threshold, color_bounds=None, cmap=mpl_cmap)
                elif backend == 'bokeh':
                    plot_bokeh_single(metric_label, data, threshold=threshold, color_bounds=None)
                elif backend == 'both':
                    plot_matplotlib_single(metric_label, data, threshold=threshold, color_bounds=None, cmap=mpl_cmap)
                    plot_bokeh_single(metric_label, data, threshold=threshold, color_bounds=None)
                elif backend == 'none':
                    pass
                else:
                    print(f"Unknown backend {backend!r}. Defaulting to Matplotlib.")
                    plot_matplotlib_single(metric_label, data, threshold=threshold, color_bounds=None, cmap=mpl_cmap)

                summarize_best(metric_label, data, row_labels, col_labels)
                top_matches(metric_label, data, row_labels, col_labels, top_n_matches, threshold)

        # Convert metric arrays to DataFrames with labels for return
        row_index = pd.Index(row_labels, name=row_name, tupleize_cols=False)
        col_index = pd.Index(col_labels, name=col_name, tupleize_cols=False)
        all_results[variant_key] = {
            name: pd.DataFrame(values, index=row_index, columns=col_index)
            for name, values in metric_arrays.items()
        }
        scaled_kernels[variant_key] = scaled_kernel
        last_variant_key = variant_key

        # Save last raw conv for convenience (same working matrix as the metrics)
        if "normalized_overlap" in metric_arrays:
            last_conv_raw_df = pd.DataFrame(conv_raw, index=row_index, columns=col_index)

    # Deferred plots with shared color scale
    if deferred_plots:
        final_bounds: Dict[str, Tuple[float, float]] = {}
        for m, (lo, hi) in shared_bounds.items():
            if np.isfinite(lo) and np.isfinite(hi) and lo < hi:
                final_bounds[m] = (float(lo), float(hi))
        for item in deferred_plots:
            metric_key = str(item['metric_key'])
            metric_label = str(item['metric_label'])
            data = np.asarray(item['data'])
            threshold = item['threshold']
            bounds = final_bounds.get(metric_key)
            if backend == 'plt':
                plot_matplotlib_single(metric_label, data, threshold=threshold, color_bounds=bounds, cmap=mpl_cmap)
            elif backend == 'bokeh':
                plot_bokeh_single(metric_label, data, threshold=threshold, color_bounds=bounds)
            elif backend == 'both':
                plot_matplotlib_single(metric_label, data, threshold=threshold, color_bounds=bounds, cmap=mpl_cmap)
                plot_bokeh_single(metric_label, data, threshold=threshold, color_bounds=bounds)
            elif backend == 'none':
                pass
            else:
                print(f"Unknown backend {backend!r}. Defaulting to Matplotlib.")
                plot_matplotlib_single(metric_label, data, threshold=threshold, color_bounds=bounds, cmap=mpl_cmap)

            summarize_best(metric_label, data, item['row_labels'], item['col_labels'])
            top_matches(metric_label, data, item['row_labels'], item['col_labels'], top_n_matches, threshold)

    return all_results, scaled_kernels, last_variant_key, last_conv_raw_df


