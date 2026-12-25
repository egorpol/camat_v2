"""Search independently defined MIDI/chroma queries on compatible binary grids.

MIDI placement preserves each requested pitch (plus an explicit transposition).
Chroma preserves all 12 pitch classes and transposes by circular row rotation.
The query's origin and resolution come from its metadata, not from a host crop.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd
from matplotlib import pyplot as plt
from matplotlib.colors import to_rgba
from matplotlib.patches import Rectangle

from .analysis_utils import name_to_midi
from .music_utils import BinaryMatrixBundle
from .pattern_search import (
    _chroma_pivot, _metric_color_bounds, _normalize_transformations, _score_placements,
    _twice_pivot, _validate_metrics, _validate_tversky, resize_kernel, transform_kernel,
)

__all__ = ["search_binary_query", "rank_query_matches", "plot_query_heatmaps",
           "plot_binary_query_match", "plot_query_loss_examples"]

_MATCH_COLUMNS = ["score", "time_scale", "transpose_semitones", "row", "col",
                  "grid_onset_QL", "grid_end_QL", "source_onset_QL", "source_end_QL",
                  "required_cells", "shared_cells", "missing_cells", "overlap", "loss_fraction",
                  "extra_cells", "precision", "iou", "f1"]


def _query_variant_columns(transformed: bool) -> list[str]:
    coordinates = ["time_scale", "transpose_semitones"]
    return ["transformation", *coordinates] if transformed else coordinates


def _validate_time_overlap(max_time_iou, max_time_overlap_coef):
    for name, value in (("max_time_iou", max_time_iou), ("max_time_overlap_coef", max_time_overlap_coef)):
        if value is not None and not 0 <= value <= 1:
            raise ValueError(f"{name} must be within [0, 1] or None.")


def rank_query_matches(placements: pd.DataFrame, *, top_n=None, min_score=None, max_time_iou=0.5,
                       max_time_overlap_coef: float | None = None):
    """Filter and rank saved query placements without recomputing the search.

    Use ``result['placements']`` for the full pool, including scores below the
    search's original threshold. Thresholds are inclusive on unrounded scores.
    ``top_n=None`` removes the display cap. Greedy filtering suppresses time
    overlaps across pitch shifts and time scales. ``max_time_iou`` divides the
    intersection by the union, and ``max_time_overlap_coef`` uses the shorter
    window as denominator. Ties keep the input order.
    """
    if top_n is not None and (not np.isfinite(top_n) or int(top_n) != top_n or top_n < 1):
        raise ValueError("top_n must be a positive integer or None.")
    if top_n is not None:
        top_n = int(top_n)
    if min_score is not None and not np.isfinite(min_score):
        raise ValueError("min_score must be finite or None.")
    _validate_time_overlap(max_time_iou, max_time_overlap_coef)
    required = {"score", "grid_onset_QL", "grid_end_QL"}
    if not required.issubset(placements.columns):
        raise ValueError(f"Placements require columns {sorted(required)}.")
    keep = np.isfinite(placements["score"].to_numpy(dtype=float))
    if min_score is not None:
        keep &= placements["score"].to_numpy(dtype=float) >= min_score
    ranked = placements.loc[keep].sort_values("score", ascending=False, kind="stable")
    if max_time_iou is None and max_time_overlap_coef is None:
        return ranked.iloc[:top_n].reset_index(drop=True)
    starts = ranked["grid_onset_QL"].to_numpy(dtype=float)
    ends = ranked["grid_end_QL"].to_numpy(dtype=float)
    if not (np.isfinite(starts).all() and np.isfinite(ends).all() and (ends > starts).all()):
        raise ValueError("Placement time windows must have finite, increasing bounds.")
    chosen = []
    lengths = ends - starts
    for i, (start, end) in enumerate(zip(starts, ends)):
        if chosen:
            overlap = np.maximum(0, np.minimum(end, ends[chosen]) - np.maximum(start, starts[chosen]))
            lengths_chosen = lengths[chosen]
            if max_time_iou is not None and (overlap / (lengths[i] + lengths_chosen - overlap) > max_time_iou).any():
                continue
            if max_time_overlap_coef is not None and (overlap / np.minimum(lengths[i], lengths_chosen) > max_time_overlap_coef).any():
                continue
        chosen.append(i)
        if top_n is not None and len(chosen) == top_n:
            break
    return ranked.iloc[chosen].reset_index(drop=True)


def search_binary_query(
    host: BinaryMatrixBundle, query: BinaryMatrixBundle, *,
    time_scales=(1.0,), transpositions=(0,), metric="normalized_overlap",
    stride_x=1, top_n=5, min_score=None, max_time_iou=0.5,
    max_time_overlap_coef: float | None = None, tversky_alpha: float = 1.0, tversky_beta: float = 0.5,
    transformations: Sequence[str] = ("P",), inversion_pivot: float | str | None = None,
) -> dict:
    """Search an independent query over time, tempo scales and pitch placements.

    Both bundles must have the same resolution and either MIDI axes (minmax/full)
    or complete chroma axes. Opposite row orders are aligned automatically.
    MIDI queries trim silent pitch margins, retaining their absolute pitch
    labels. ``transpositions="all"`` searches every valid MIDI row in the host
    (uniform semitone shifts of the entire voicing), or all 12 circular chroma
    shifts, in ascending semitone order. The default ``(0,)`` fixes the query's
    original pitches/classes.
    Chroma queries retain all 12 rows and rotate them modulo 12; octave
    equivalents of a transposition are evaluated once. No linear pitch sliding
    or pitch-axis stretching is performed on chroma.

    Time scaling uses binary event boundaries with nearest/halves-to-even
    rounding. Silent time margins remain part of the query. The grid remains a
    quantized occupancy query, not a chord-label or harmonic-function detector.

    Returns labeled ``maps`` (variant rows, raw host column labels), ``variants``
    (actual kernels and host rows), ``matches`` (ranked MIDI/chroma-independent
    time coordinates), and ``skipped`` (empty, oversized or out-of-register
    variants). ``placements`` retains every finite scored placement BEFORE
    thresholding, overlap suppression and top-N selection; use
    ``rank_query_matches`` to explore other cutoffs without rescoring. Both
    placement tables include shared, required, missing, and extra cell counts
    and recall, loss fraction, precision, IoU, and F1. Tversky uses
    ``tversky_alpha`` for missing cells and ``tversky_beta`` for extra cells.
    Maps retain every score. ``max_time_iou`` and ``max_time_overlap_coef``
    independently limit the overlap with a prior hit across scales and shifts.
    Only valid, completely contained placements are scored. A short/empty host
    or strict threshold can produce no matches. Higher scores rank first.

    Parameters
    ----------
    transformations : sequence of str or str, default ("P",)
        Prime ("P"), retrograde ("R"), inversion ("I"), and retrograde
        inversion ("RI"). Unique variants run in input order before time
        scaling and transposition. A non-default selection adds a transformation
        level to variant keys and score-map rows, and a transformation column
        to placements, matches and skipped variants.
    inversion_pivot : float, str or None, default None
        Axis for pitch inversion. MIDI defaults to the midpoint of the
        active query register; an explicit axis may be an integer or
        half-integer MIDI pitch or a note name with octave, such as "A4".
        Chroma inversion requires a pitch-class name or integer/half-integer
        axis. The result includes the normalized transformation codes and
        the numeric pivot when supplied.
    """
    for bundle, label in ((host, "host"), (query, "query")):
        matrix = np.asarray(bundle.matrix)
        if matrix.ndim != 2 or not matrix.size or not np.isin(matrix, [0, 1]).all():
            raise ValueError(f"The {label} must contain a nonempty binary 2D grid.")
        if bundle.meta.get("row_order") not in {"low_to_high", "high_to_low"}:
            raise ValueError("Use a bundle with explicit MIDI/chroma row-order metadata.")
    if not query.matrix.any():
        raise ValueError("The query must contain active cells.")
    chroma = host.meta["y_mode"] == "chroma"
    if chroma != (query.meta["y_mode"] == "chroma"):
        raise ValueError("Host and query must both use MIDI or both use chroma.")
    resolution = float(host.meta["resolution"])
    if not np.isclose(resolution, query.meta["resolution"], rtol=0, atol=1e-12):
        raise ValueError("Host and query need the same time resolution; regrid the query first.")
    metrics = _validate_metrics([metric, "precision", "iou", "f1"])
    alpha, beta = _validate_tversky(tversky_alpha, tversky_beta)
    if top_n is not None and (not np.isfinite(top_n) or int(top_n) != top_n or top_n < 1):
        raise ValueError("top_n must be a positive integer or None.")
    if int(stride_x) != stride_x or stride_x < 1:
        raise ValueError("stride_x must be a positive integer.")
    if min_score is not None and not np.isfinite(min_score):
        raise ValueError("min_score must be finite or None.")
    _validate_time_overlap(max_time_iou, max_time_overlap_coef)
    scales = list(dict.fromkeys(float(s) for s in time_scales))
    all_shifts = isinstance(transpositions, str) and transpositions == "all"
    if isinstance(transpositions, str) and not all_shifts:
        raise ValueError("Transpositions must be integer semitones or 'all'.")
    shifts = []
    for value in (() if all_shifts else transpositions):
        if not np.isfinite(value) or int(value) != value:
            raise ValueError("Transpositions must be integer semitones.")
        value = int(value) % 12 if chroma else int(value)
        if value not in shifts:
            shifts.append(value)
    if not scales or (not shifts and not all_shifts) or any(not np.isfinite(s) or s <= 0 for s in scales):
        raise ValueError("Provide positive finite time scales and at least one transposition.")
    transforms = _normalize_transformations(transformations)
    show_transform = transforms != ("P",)
    representation = "chroma" if chroma else "midi"
    axis_twice = None
    if inversion_pivot is not None:
        if chroma:
            axis_twice = _chroma_pivot(inversion_pivot)
        elif isinstance(inversion_pivot, str):
            midi = name_to_midi(inversion_pivot)
            if midi is None:
                raise ValueError("MIDI inversion pivot must be a pitch name with octave such as 'A4'.")
            axis_twice = 2 * midi
        else:
            axis_twice = _twice_pivot(inversion_pivot, "MIDI inversion")
    resolved_pivot = None
    if axis_twice is not None:
        resolved_pivot = axis_twice / 2 if axis_twice % 2 else axis_twice // 2

    base = np.asarray(query.matrix).copy()
    descending = host.meta["row_order"] == "high_to_low"
    if query.meta["row_order"] != host.meta["row_order"]:
        base = base[::-1]
    if chroma:
        if host.matrix.shape[0] != 12 or base.shape[0] != 12:
            raise ValueError("Chroma search requires all 12 rows, including silent classes.")
    else:
        query_axis = np.asarray(query.meta["row_axis_values"], dtype=int)
        if query.meta["row_order"] != host.meta["row_order"]:
            query_axis = query_axis[::-1]
        active_rows = np.flatnonzero(base.any(axis=1))
        first, last = int(active_rows[0]), int(active_rows[-1]) + 1
        base, query_axis = base[first:last], query_axis[first:last]
        host_axis = np.asarray(host.meta["row_axis_values"], dtype=int)
    series, variants, skipped, candidates = {}, {}, [], []
    sx = int(stride_x)
    origin = host.meta.get("source_time_origin", 0.0)
    for code in transforms:
        transform_field = {"transformation": code} if show_transform else {}
        transformed = transform_kernel(
            base, code, representation=representation, row_order=host.meta["row_order"],
            pivot=resolved_pivot if chroma else None, encoding="binary",
        )
        variant_shifts = shifts
        if chroma:
            if all_shifts:
                variant_shifts = range(12)
        else:
            transformed_axis = query_axis
            if "I" in code and axis_twice is not None:
                transformed_axis = axis_twice - query_axis[::-1].astype(object)
            if all_shifts:
                # The shift is relative to each transformed query's register.
                variant_shifts = sorted(
                    int(host_axis[row]) - int(transformed_axis[0])
                    for row in range(max(0, len(host_axis) - len(transformed_axis) + 1))
                )
        for scale in scales:
            timed = resize_kernel(transformed, 1, scale, pitch_mode="fixed", time_mode="events")
            if not variant_shifts:
                skipped.append({**transform_field, "time_scale": scale, "transpose_semitones": None,
                                "reason": "taller than host MIDI register"})
            for shift in variant_shifts:
                variant_fields = {**transform_field, "time_scale": scale, "transpose_semitones": shift}
                key = tuple(variant_fields.values())
                if chroma:
                    kernel = np.roll(timed, -shift if descending else shift, axis=0)
                    row = 0
                else:
                    kernel = timed
                    desired = transformed_axis + shift
                    positions = np.flatnonzero(host_axis == desired[0])
                    row = int(positions[0]) if positions.size else -1
                    if row < 0 or not np.array_equal(host_axis[row:row+len(desired)], desired):
                        skipped.append({**variant_fields, "reason": "outside host MIDI register"})
                        continue
                if not kernel.any() or kernel.shape[1] > host.matrix.shape[1]:
                    skipped.append({**variant_fields,
                                    "reason": "empty after quantization" if not kernel.any() else "longer than host"})
                    continue
                work = host.matrix[row:row + kernel.shape[0]]
                # Use the same summation order for every musical placement.
                if descending:
                    work, score_kernel = work[::-1], kernel[::-1]
                else:
                    score_kernel = kernel
                arrays, raw, active = _score_placements(work, score_kernel, metrics, 1, sx, alpha, beta)
                cols = range(0, work.shape[1] - kernel.shape[1] + 1, sx)
                scores = arrays[metric][0]
                series[key] = pd.Series(scores, index=cols)
                variants[key] = {"kernel": kernel.copy(), "row": row}
                required_cells = int(kernel.sum())
                for i, (col, score) in enumerate(zip(cols, scores)):
                    if not np.isfinite(score):
                        continue
                    shared_cells = int(raw[0, i])
                    missing_cells = required_cells - shared_cells
                    start, end = col * resolution, (col + kernel.shape[1]) * resolution
                    candidates.append({"score": float(score), **variant_fields,
                                       "row": row, "col": col, "grid_onset_QL": start, "grid_end_QL": end,
                                       "source_onset_QL": start + origin, "source_end_QL": end + origin,
                                       "required_cells": required_cells, "shared_cells": shared_cells,
                                       "missing_cells": missing_cells, "overlap": shared_cells / required_cells,
                                       "loss_fraction": missing_cells / required_cells,
                                       "extra_cells": int(active[0, i]) - shared_cells,
                                       "precision": arrays["precision"][0, i], "iou": arrays["iou"][0, i],
                                       "f1": arrays["f1"][0, i]})
    maps = pd.DataFrame(series).T.sort_index(axis=1)
    variant_columns = _query_variant_columns(show_transform)
    match_columns = ["score", *variant_columns, *_MATCH_COLUMNS[3:]]
    maps.index = pd.MultiIndex.from_tuples(list(series), names=variant_columns)
    placements = pd.DataFrame(candidates, columns=match_columns)
    matches = rank_query_matches(placements, top_n=top_n, min_score=min_score, max_time_iou=max_time_iou,
                                 max_time_overlap_coef=max_time_overlap_coef)
    return {"maps": maps, "variants": variants, "matches": matches, "placements": placements,
            "skipped": pd.DataFrame(skipped, columns=[*variant_columns, "reason"]),
            "metric": metric, "representation": "chroma" if chroma else "MIDI",
            "transformations": transforms, "inversion_pivot": resolved_pivot}


def plot_query_heatmaps(results: Mapping[str, dict], resolution: float, *, rank=0,
                        aggregate_transpositions=False, colors=None):
    """Compare score maps, marking one rank or every shortlisted hit (rank=None).

    ``aggregate_transpositions=True`` shows the maximum across searched shifts
    at each time and scale within each transformation, keeping large MIDI
    scans legible. ``colors`` assigns colors in shortlist order.
    """
    if not results:
        raise ValueError("Provide at least one search result to plot.")
    if colors is not None:
        colors = list(colors)
        if not colors:
            raise ValueError("colors must contain at least one color.")
    maps_to_plot = []
    for result in results.values():
        maps = result["maps"]
        if aggregate_transpositions and not maps.empty:
            maps = maps.groupby(level=maps.index.names[:-1], sort=False).max()
        maps_to_plot.append(maps)
    heights = [max(2.6, 1 + 0.25 * len(maps)) for maps in maps_to_plot]
    fig, axes = plt.subplots(len(results), 1, figsize=(12, sum(heights)),
                             gridspec_kw={"height_ratios": heights}, squeeze=False, layout="constrained")
    for ax, (name, result), maps in zip(axes.flat, results.items(), maps_to_plot):
        if maps.empty:
            ax.text(0.5, 0.5, f"{name}: no valid variants", transform=ax.transAxes, ha="center")
            ax.set_axis_off()
            continue
        times = np.asarray(maps.columns, dtype=float) * resolution
        step = times[1]-times[0] if len(times) > 1 else resolution
        metric = result["metric"]
        bounds = _metric_color_bounds(metric) or (None, None)
        left, right = times[0] - step / 2, times[-1] + step / 2
        heat = ax.imshow(maps.to_numpy(), aspect="auto", interpolation="nearest", cmap="viridis",
                         vmin=bounds[0], vmax=bounds[1], origin="upper",
                         extent=(left, right, len(maps)-0.5, -0.5))
        variant_names = result["maps"].index.names
        transformed = "transformation" in variant_names
        labels = []
        for key in maps.index:
            parts = key if isinstance(key, tuple) else (key,)
            prefix = f"{parts[0]}, " if transformed else ""
            scale, *shift = parts[1:] if transformed else parts
            suffix = f"; {shift[0]:+g} st" if shift else ""
            labels.append(f"{prefix}time ×{scale:g}{suffix}")
        ax.set_yticks(range(len(maps)), labels)
        ax.set(title=name + (" — max over searched pitch shifts" if aggregate_transpositions else ""),
               xlabel="Window start on grid (QL)", ylabel="Query variant")
        ranks = range(len(result["matches"])) if rank is None else [rank]
        for selected_rank in ranks:
            if not 0 <= selected_rank < len(result["matches"]):
                continue
            hit = result["matches"].iloc[selected_rank]
            key = tuple(hit[variant_names])
            if key not in result["maps"].index or not min(left, right) <= hit["grid_onset_QL"] <= max(left, right):
                continue
            map_key = key[:-1] if transformed else key[0]
            row = maps.index.get_loc(map_key if aggregate_transpositions else key)
            if colors is not None and selected_rank >= len(colors):
                plt.close(fig)
                raise ValueError(f"colors must contain at least {selected_rank + 1} entries to annotate rank {selected_rank}.")
            color = colors[selected_rank] if colors is not None else plt.get_cmap("tab10")(selected_rank % 10)
            ax.annotate(str(selected_rank + 1), (hit["grid_onset_QL"], row), ha="center", va="center",
                        color="white", fontsize=9, weight="bold",
                        bbox=dict(boxstyle="circle,pad=0.2", facecolor=color, edgecolor="white", linewidth=1))
        fig.colorbar(heat, ax=ax, label=metric.replace("_", " "))
    return fig


def plot_query_loss_examples(host: BinaryMatrixBundle, result: dict, placements: pd.DataFrame):
    """Compare missing requirements in actual windows of one fixed query variant.

    Select rows from ``result['placements']`` at one transformation, time scale
    and transposition.
    The first panel is the query; subsequent panels count shared/missing cells
    directly from the source matrix. Gray extra host cells do not increase
    occupancy loss. All panels use time relative to each window's start, with
    the absolute grid start in each title. Pitch axes remain musically ordered.
    """
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch

    variant_names = _query_variant_columns("transformation" in placements)
    if placements.empty or len(placements[variant_names].drop_duplicates()) != 1:
        raise ValueError("Select nonempty placements of one time scale and transposition within one transformation.")
    first = placements.iloc[0]
    variant = result["variants"][tuple(first[variant_names])]
    kernel, row = variant["kernel"], variant["row"]
    h, w = kernel.shape
    if (placements["row"] != row).any():
        raise ValueError("Placement rows must match the chosen variant.")
    descending = host.meta["row_order"] == "high_to_low"
    chroma = host.meta["y_mode"] == "chroma"
    pitches = ((np.arange(11, -1, -1) if descending else np.arange(12)) if chroma else
               np.asarray(host.meta["row_axis_values"]))[row:row+h]
    palette = ["#ffffff", "#258350", "#c82b35", "#bac2cb"]
    panels = [(kernel, "Query requirements", "Greys", 1)]
    for hit in placements.itertuples():
        col = int(hit.col)
        if col != hit.col or col < 0 or col + w > host.matrix.shape[1]:
            raise ValueError("Use valid, completely contained query placements.")
        actual = host.matrix[row:row+h, col:col+w]
        shared, missing = (kernel > 0) & (actual > 0), (kernel > 0) & (actual == 0)
        categories = np.zeros(kernel.shape, dtype=int)
        categories[shared], categories[missing] = 1, 2
        categories[(kernel == 0) & (actual > 0)] = 3
        score, loss = shared.sum() / kernel.sum(), missing.sum() / kernel.sum()
        title = (f"Start {col * host.meta['resolution']:g} QL; overlap {score:.3f}\n"
                 f"Missing {missing.sum()}/{kernel.sum():.0f} ({loss:.1%})")
        panels.append((categories, title, ListedColormap(palette), 3))
    fig, axes = plt.subplots(1, len(panels), figsize=(3 * len(panels), 4.3), sharey=True, layout="constrained")
    for ax, (values, title, cmap, maximum) in zip(axes, panels):
        ax.imshow(values[::-1] if descending else values, cmap=cmap, vmin=0, vmax=maximum,
                  interpolation="nearest", aspect="auto", origin="lower",
                  extent=(0, w * host.meta["resolution"], min(pitches)-0.5, max(pitches)+0.5))
        ax.set(title=title, xlabel="Time within window (QL)")
    if chroma:
        axes[0].set_yticks(range(12), ["C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"])
    axes[0].set_ylabel("Pitch class" if chroma else "MIDI pitch")
    fig.legend(handles=[Patch(facecolor=color, label=name) for color, name in zip(
        palette[1:], ["Shared requirement", "Missing requirement", "Extra source activity (no penalty)"])],
        loc="outside lower center", ncols=3, frameon=False)
    return fig


def plot_binary_query_match(host: BinaryMatrixBundle, result: dict, *, rank=0):
    """Plot the placed query and host cells, using MIDI or all twelve pitch classes.

    Magenta marks shared active cells, red crosses mark missing requirements.
    For chroma, source provenance is needed to recover MIDI notes and octaves.
    """
    if not 0 <= rank < len(result["matches"]):
        raise ValueError("Choose a rank in the returned matches.")
    hit = result["matches"].iloc[rank]
    variant_names = _query_variant_columns("transformation" in hit.index)
    variant = result["variants"][tuple(hit[variant_names])]
    kernel = variant["kernel"]
    row, col = int(hit["row"]), int(hit["col"])
    h, w = kernel.shape
    resolution = host.meta["resolution"]
    chroma = host.meta["y_mode"] == "chroma"
    descending = host.meta["row_order"] == "high_to_low"
    r0, r1 = max(0, row-2), min(host.matrix.shape[0], row+h+2)
    c0, c1 = max(0, col-4), min(host.matrix.shape[1], col+w+4)
    if chroma:
        numeric_axis = np.arange(11, -1, -1) if descending else np.arange(12)
    else:
        numeric_axis = np.asarray(host.meta["row_axis_values"], dtype=int)
    query_axis = numeric_axis[row:row+h]
    patch_axis = numeric_axis[r0:r1]
    patch = host.matrix[r0:r1, c0:c1]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4), layout="constrained")
    for ax, values, axis, start, end, title in [
        (axes[0], kernel, query_axis, col*resolution, (col+w)*resolution, "Placed query requirements"),
        (axes[1], patch, patch_axis, c0*resolution, c1*resolution, f"Host: score {hit['score']:.3f}"),
    ]:
        ax.imshow(values[::-1] if descending else values, origin="lower", interpolation="nearest",
                  cmap="Greys", vmin=0, vmax=1, aspect="auto",
                  extent=(start, end, min(axis)-0.5, max(axis)+0.5))
        if chroma:
            ax.set_yticks(range(12), ["C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"])
        else:
            ax.set_yticks(np.unique(np.linspace(min(axis), max(axis), min(8, len(axis)), dtype=int)))
        ax.set(title=title, xlabel="Grid time (QL)", ylabel="Pitch class (any octave)" if chroma else "MIDI pitch")
    axes[1].add_patch(Rectangle((col*resolution, min(query_axis)-0.5), w*resolution, h,
                                facecolor=to_rgba("#cf268c", 0.16), edgecolor="#cf268c", linewidth=2, linestyle="--"))
    for dr, dc in zip(*np.nonzero(kernel)):
        pitch, time = numeric_axis[row+dr], (col+dc)*resolution
        if host.matrix[row+dr, col+dc]:
            axes[1].add_patch(Rectangle((time, pitch-0.5), resolution, 1, fill=False,
                                       edgecolor="#ff38ac", linewidth=1.5))
        else:
            axes[1].plot(time+resolution/2, pitch, "x", color="#c82b35")
    return fig
