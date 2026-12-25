from __future__ import annotations

from itertools import groupby
from numbers import Integral
from typing import Optional, Tuple, Sequence, Mapping, Any, Union, Iterator

import random
import colorsys
import inspect
import math
import re

import numpy as np
import pandas as pd
from IPython.display import display as ipy_display  # type: ignore

from .music_utils import draw_piano_roll


# --------------------------------------------------------------------
# Color + multi-series plotting helpers
# --------------------------------------------------------------------

_DEFAULT_PITCH_PALETTE = [
    '#4682B4',  # steel blue
    '#D2691E',  # chocolate
    '#2E8B57',  # sea green
    '#8B008B',  # dark magenta
    '#FF8C00',  # dark orange
    '#20B2AA',  # light sea green
    '#A0522D',  # sienna
    '#708090',  # slate gray
]

_DEFAULT_DURATION_PALETTE = [
    '#2E8B57',  # sea green
    '#8B4513',  # saddle brown
    '#1E90FF',  # dodger blue
    '#B22222',  # firebrick
    '#FF8C00',  # dark orange
    '#6A5ACD',  # slate blue
]


def _hex_to_rgb(color: str) -> Tuple[float, float, float]:
    from matplotlib.colors import to_rgb

    color = color.strip()
    if re.fullmatch(r'[0-9a-fA-F]{6}', color):
        color = '#' + color
    try:
        return to_rgb(color)
    except ValueError:
        return (0.0, 0.0, 0.0)


def _random_contrasting_color(existing_hex: Sequence[str]) -> str:
    """Generate a bright color, avoiding colors already in use."""

    def _dist(c1: Tuple[float, float, float], c2: Tuple[float, float, float]) -> float:
        return ((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2) ** 0.5

    existing_rgb = [_hex_to_rgb(c) for c in existing_hex if isinstance(c, str)]

    for _ in range(32):
        # Use golden-ratio trick in HSV space for well-separated hues
        h = random.random()
        s = 0.6 + 0.4 * random.random()
        v = 0.7 + 0.3 * random.random()
        r, g, b = colorsys.hsv_to_rgb(h, s, v)
        candidate = '#%02X%02X%02X' % (int(r * 255), int(g * 255), int(b * 255))
        c_rgb = (r, g, b)
        if not existing_rgb:
            return candidate
        if all(_dist(c_rgb, e) > 0.25 for e in existing_rgb):
            return candidate

    # Fallback if we somehow fail to find a far-enough color
    return '#%06X' % random.randint(0, 0xFFFFFF)


def _normalize_color_input(
    bar_color: Union[str, Sequence[str], None],
    n_series: int,
    default_palette: Sequence[str],
) -> list[str]:
    """
    Turn a single color or a list of colors into a list of length n_series.

    - If bar_color is a string: use it for the first series, generate contrasting
      colors for the rest.
    - If bar_color is a sequence: use as many as available; when there are not
      enough unique colors, extend with random contrasting colors.
    - If bar_color is None/empty: start from default_palette and extend as needed.
    """
    colors: list[str] = []

    if isinstance(bar_color, str):
        colors = [bar_color]
    else:
        try:
            # Treat non-string sequence as list of color strings
            if bar_color is not None:
                colors = [str(c) for c in bar_color]  # type: ignore[arg-type]
        except TypeError:
            colors = []

    if not colors:
        colors = list(default_palette)

    # Ensure enough colors; extend with random contrasting ones if necessary.
    while len(colors) < n_series:
        colors.append(_random_contrasting_color(colors))

    return colors[:n_series]


def _guess_labels_for_dfs(
    dfs: Sequence[pd.DataFrame],
    default_prefix: str = "Source",
) -> list[str]:
    """
    Try to recover user-facing variable names for the given DataFrames by
    inspecting the caller's frame (locals + globals). When that fails, fall
    back to sequential labels like "Source 1", "Source 2", etc.
    """
    labels: list[Optional[str]] = [None] * len(dfs)

    try:
        frame = inspect.currentframe()
        while frame is not None and frame.f_globals.get('__name__') == __name__:
            frame = frame.f_back
        if frame is not None:
            id_to_index = {id(df): i for i, df in enumerate(dfs)}

            for scope in (frame.f_locals, frame.f_globals):
                for name, val in scope.items():
                    idx = id_to_index.get(id(val))
                    if idx is None:
                        continue
                    if labels[idx] is not None:
                        continue
                    # Skip internal/less informative names
                    if name.startswith('_'):
                        continue
                    if name in ('source', 'source_df'):
                        continue
                    labels[idx] = str(name)
    except Exception:
        # Best-effort only; silently fall back on failure
        pass
    finally:
        del frame

    out: list[str] = []
    for i, lbl in enumerate(labels):
        if lbl is None or not str(lbl).strip():
            out.append(f"{default_prefix} {i + 1}")
        else:
            out.append(str(lbl))
    return out


def _coerce_float_format(float_format: Optional[str]) -> Optional[str]:
    if float_format is None:
        return None
    spec = str(float_format).strip()
    if not spec:
        return None
    # Accept shorthand like "3f" and turn it into Python's ".3f".
    if len(spec) >= 2 and spec[:-1].isdigit() and spec[-1].lower() in ('f', 'e', 'g', '%'):
        spec = f".{spec}"
    return spec


def _bokeh_tick_format_from_float_format(float_format: Optional[str]) -> Optional[str]:
    spec = _coerce_float_format(float_format)
    if spec is None or len(spec) < 2 or not spec.startswith('.'):
        return None
    precision = spec[1:-1]
    kind = spec[-1].lower()
    if not precision.isdigit():
        return None
    zeros = "0" * int(precision)
    if kind in ('f', 'g', 'e'):
        return f"0.{zeros}" if zeros else "0"
    if kind == '%':
        return f"0.{zeros}%" if zeros else "0%"
    return None


def _format_number_for_display(value: Any, float_format: Optional[str]) -> str:
    spec = _coerce_float_format(float_format)
    if spec is None:
        return str(value)
    try:
        if pd.isna(value):
            return str(value)
    except Exception:
        pass
    try:
        return format(float(value), spec)
    except Exception:
        return str(value)


def _format_table_for_display(table_df: pd.DataFrame, float_format: Optional[str]) -> pd.DataFrame:
    spec = _coerce_float_format(float_format)
    if spec is None:
        return table_df

    out = table_df.copy()
    for col in out.columns:
        if pd.api.types.is_float_dtype(out[col]):
            out[col] = out[col].map(lambda v: _format_number_for_display(v, spec))
    return out


def _pitch_distribution_title(normalize: bool) -> str:
    if normalize:
        return 'Pitch Distribution (Normalized)'
    return 'Pitch Distribution'


def _duration_distribution_title(normalize: bool) -> str:
    if normalize:
        return 'Duration Distribution (Normalized)'
    return 'Duration Distribution'


def _pitch_class_distribution_title(kind: str, normalize: bool) -> str:
    title = f'Pitch Class Distribution ({kind})'
    if normalize:
        title = f'{title} (Normalized)'
    return title


def _resolve_pitch_class_order_axis(
    pitch_axis: Optional[str],
    order_axis_by: Optional[str],
) -> str:
    if order_axis_by is not None and str(order_axis_by).strip():
        return str(order_axis_by)

    axis = str(pitch_axis or '').strip().lower()
    if axis in ('midi', 'pitch real', 'pitch', 'real'):
        return 'midi'
    return 'pitch by name'


def _plot_multi_bar(
    *,
    categories: Sequence[Any],
    series_values: Sequence[Sequence[float]],
    series_labels: Sequence[str],
    title: str,
    x_label: str,
    y_label: str,
    backend: str,
    plot_width: int,
    plot_height: int,
    show_hover: bool,
    bar_color: Union[str, Sequence[str], None],
    default_palette: Sequence[str],
    float_format: Optional[str] = None,
):
    """
    Generic grouped bar plotter for both Matplotlib and Bokeh.

    `categories` defines the x-axis categories.
    `series_values[j][i]` is the value for series j at category i.
    """
    backend_opt = (backend or 'plt').strip().lower()
    if backend_opt == 'none':
        return None
    n_series = len(series_labels)
    colors = _normalize_color_input(bar_color, n_series, default_palette)
    x_labels = [str(c) for c in categories]

    if n_series == 0 or not x_labels:
        return None

    if backend_opt == 'plt':
        import matplotlib.pyplot as plt
        from matplotlib.ticker import FuncFormatter

        fig, ax = plt.subplots(figsize=(plot_width / 100.0, plot_height / 100.0))
        x_indices = list(range(len(x_labels)))
        width = 0.8 / max(n_series, 1)
        offset_start = -0.5 * (n_series - 1) * width

        for j, label in enumerate(series_labels):
            offset = offset_start + j * width
            xs = [i + offset for i in x_indices]
            ys = list(series_values[j])
            ax.bar(xs, ys, width=width, label=label, color=colors[j])

        ax.set_xticks(x_indices)
        ax.set_xticklabels(x_labels, rotation=90)
        ax.set_xlabel(x_label)
        ax.set_ylabel(y_label)
        ax.set_title(title)
        if _coerce_float_format(float_format) is not None:
            ax.yaxis.set_major_formatter(
                FuncFormatter(lambda v, _pos: _format_number_for_display(v, float_format))
            )
        ax.legend()
        plt.tight_layout()
        plt.show()
        return None

    if backend_opt == 'bokeh':
        from bokeh.plotting import figure, show
        from bokeh.io import output_notebook
        from bokeh.models import ColumnDataSource, HoverTool, NumeralTickFormatter
        from bokeh.transform import dodge

        output_notebook()

        # One categorical axis (pitch / duration), with grouped bars per category
        data = {'x': x_labels}
        for j, _label in enumerate(series_labels):
            data[f's{j}'] = [float(v) for v in series_values[j]]
            if _coerce_float_format(float_format) is not None:
                data[f's{j}_display'] = [
                    _format_number_for_display(v, float_format) for v in series_values[j]
                ]

        source = ColumnDataSource(data)

        p = figure(
            x_range=x_labels,
            height=plot_height,
            width=plot_width,
            title=title,
            toolbar_location='right',
        )

        width = 0.8 / max(n_series, 1)
        offset_start = -0.5 * (n_series - 1) * width
        hover_renderers = []

        for j, label in enumerate(series_labels):
            offset = offset_start + j * width
            field_name = f's{j}'
            r = p.vbar(
                x=dodge('x', offset, range=p.x_range),
                top=field_name,
                width=width,
                source=source,
                color=colors[j],
                legend_label=str(label),
            )
            hover_renderers.append((r, label, field_name))

        if show_hover:
            for r, label, field_name in hover_renderers:
                p.add_tools(
                    HoverTool(
                        renderers=[r],
                        tooltips=[
                            (x_label, '@x'),
                            ('Series', str(label)),
                            (
                                y_label,
                                f'@{field_name}_display'
                                if _coerce_float_format(float_format) is not None
                                else f'@{field_name}',
                            ),
                        ],
                    )
                )

        p.xaxis.axis_label = x_label
        p.yaxis.axis_label = y_label
        p.xaxis.major_label_orientation = 1.0
        bokeh_tick_format = _bokeh_tick_format_from_float_format(float_format)
        if bokeh_tick_format is not None:
            p.yaxis.formatter = NumeralTickFormatter(format=bokeh_tick_format)
        p.xgrid.grid_line_color = None
        p.y_range.start = 0
        show(p)
        return p

    raise ValueError(f"Unsupported plotting backend: {backend}. Use 'plt', 'bokeh', or 'none'.")


# Basic pitch maps
_NOTE_TO_PC = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
_PC_TO_NOTE = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
_LETTER_TO_INDEX = {'C': 0, 'D': 1, 'E': 2, 'F': 3, 'G': 4, 'A': 5, 'B': 6}

_MAX_ACCIDENTALS = 5
_SCIENTIFIC_PITCH_NAME = re.compile(r'([A-Ga-g])([#bx♯♭𝄪𝄫♮]*)(?:\s*(-1|\+?[0-9]+))?')
_MUSIC21_FLAT_NAME = re.compile(r'([A-Ga-g])([#bx♯♭𝄪𝄫♮-]*-)(?:\s*([0-9]+))?')


def midi_to_name(midi_value: Optional[int]) -> Optional[str]:
    try:
        mv = int(midi_value)
    except Exception:
        return None
    if mv < 0 or mv > 127:
        return None
    pc = mv % 12
    octave = mv // 12 - 1
    return f"{_PC_TO_NOTE[pc]}{octave}"


def _normalize_accidental_string(acc_raw: str) -> str:
    if not acc_raw:
        return ''
    # Sum semitone shifts, including Unicode accidentals and music21 flats.
    shift = 0
    for ch in acc_raw:
        if ch in ['#', '♯']:
            shift += 1
        elif ch in ['b', '♭', '-']:
            shift -= 1
        elif ch in ['x', '𝄪']:
            shift += 2
        elif ch in ['𝄫']:
            shift -= 2
        elif ch in ['♮']:
            shift = 0
        else:
            continue
    shift = max(-_MAX_ACCIDENTALS, min(_MAX_ACCIDENTALS, shift))
    if shift > 0:
        return '#' * shift
    if shift < 0:
        return 'b' * (-shift)
    return ''


def _accidental_to_semitones(acc: str) -> int:
    if not acc:
        return 0
    if set(acc) == {'#'}:
        return min(_MAX_ACCIDENTALS, len(acc))
    if set(acc) == {'b'}:
        return -min(_MAX_ACCIDENTALS, len(acc))
    return 0


def parse_pitch_name(name: Optional[str]) -> Tuple[Optional[str], str, Optional[int]]:
    """Parse a pitch spelling, reserving a lone `-1` suffix for octave −1."""
    if not isinstance(name, str):
        return (None, '', None)
    pitch = name.strip()
    match = _SCIENTIFIC_PITCH_NAME.fullmatch(pitch) or _MUSIC21_FLAT_NAME.fullmatch(pitch)
    if match is None:
        return (None, '', None)
    letter, accidental, octave = match.groups()
    return (letter.upper(), _normalize_accidental_string(accidental), int(octave) if octave is not None else None)


def name_to_midi(name: Optional[str]) -> Optional[int]:
    letter, acc, octave = parse_pitch_name(name)
    if letter is None or octave is None:
        return None
    midi_base = (octave + 1) * 12 + _NOTE_TO_PC[letter]
    m = midi_base + _accidental_to_semitones(acc)
    return m if 0 <= m <= 127 else None


def _display_series_from_axis(df: pd.DataFrame, axis_option: str) -> Tuple[pd.Series, str]:
    axis = str(axis_option).strip().lower()
    have_midi = 'MIDI' in df.columns
    have_pitch = 'Pitch' in df.columns
    have_pitch_enh = 'Pitch Enharmonic' in df.columns

    if axis == 'midi':
        if have_midi:
            return df['MIDI'], 'MIDI'
        if have_pitch:
            return df['Pitch'].map(name_to_midi), 'MIDI'
        if have_pitch_enh:
            return df['Pitch Enharmonic'].map(name_to_midi), 'MIDI'
    elif axis in ['pitch real', 'pitch', 'real']:
        if have_pitch:
            return df['Pitch'], 'Pitch'
        if have_midi:
            return df['MIDI'].map(midi_to_name), 'Pitch'
    elif axis in ['pitch enharmonic', 'enharmonic', 'pitch_enharmonic', 'pitch-enharmonic', 'pitch by name', 'pitch name', 'name']:
        if have_pitch_enh:
            return df['Pitch Enharmonic'], 'Pitch Enharmonic'
        if have_pitch:
            return df['Pitch'], 'Pitch'
        if have_midi:
            return df['MIDI'].map(midi_to_name), 'Pitch'

    # Fallbacks
    if have_midi:
        return df['MIDI'], 'MIDI'
    if have_pitch:
        return df['Pitch'], 'Pitch'
    if have_pitch_enh:
        return df['Pitch Enharmonic'], 'Pitch Enharmonic'
    raise ValueError("No pitch-related columns found. Expected 'MIDI' and/or 'Pitch' and/or 'Pitch Enharmonic'.")


def build_pitch_counts(
    df: pd.DataFrame,
    axis_option: str,
    normalize: bool = False,
) -> Tuple[pd.DataFrame, str]:
    series, display_col = _display_series_from_axis(df, axis_option)
    series = series[~series.map(lambda value: isinstance(value, str) and not value.strip()).astype(bool)]
    counts_df = (
        pd.DataFrame({display_col: series})
        .groupby(display_col, dropna=True, observed=True)
        .size()
        .rename('count')
        .reset_index()
    )
    if normalize:
        counts_df['count_raw'] = counts_df['count']
        total = float(counts_df['count_raw'].sum())
        if total > 0.0:
            counts_df['count'] = counts_df['count_raw'].astype(float) / total
        else:
            counts_df['count'] = counts_df['count_raw'].astype(float)
    return counts_df, display_col


def _to_midi_for_sort(display_col: str, val) -> Optional[int]:
    if display_col == 'MIDI':
        try:
            return int(val)
        except Exception:
            return None
    letter, acc, octave = parse_pitch_name(str(val) if val is not None else None)
    if letter is None:
        return None
    pitch_class = _NOTE_TO_PC[letter] + _accidental_to_semitones(acc)
    return pitch_class % 12 if octave is None else (octave + 1) * 12 + pitch_class


def sort_pitch_counts(counts_df: pd.DataFrame, display_col: str, order_option: str) -> pd.DataFrame:
    order_opt = str(order_option).strip().lower().replace('-', ' ').replace('_', ' ')

    def pc_of(v):
        m = _to_midi_for_sort(display_col, v)
        return None if m is None else int(m) % 12

    def oct_of(v):
        m = _to_midi_for_sort(display_col, v)
        return None if m is None else int(m) // 12 - 1

    def letter_index_of(v):
        # Parse name from MIDI if necessary
        nm = midi_to_name(v) if display_col == 'MIDI' else (str(v) if isinstance(v, str) else None)
        letter, _, _ = parse_pitch_name(nm) if nm is not None else (None, '', None)
        return _LETTER_TO_INDEX.get(letter, None)

    def acc_rank_of(v):
        nm = midi_to_name(v) if display_col == 'MIDI' else (str(v) if isinstance(v, str) else None)
        _, acc, _ = parse_pitch_name(nm) if nm is not None else (None, '', None)
        return _accidental_to_semitones(acc)

    def enh_octave_of(v):
        # Use the written octave in the name, ignoring semitone shifts from accidentals
        nm = midi_to_name(v) if display_col == 'MIDI' else (str(v) if isinstance(v, str) else None)
        _, _, octv = parse_pitch_name(nm) if nm is not None else (None, '', None)
        return octv

    values = counts_df[display_col]
    if order_opt in ['pitch by octave', 'pitch octave', 'octave pitch', 'pitch by octave real', 'octave real']:
        keys = [values.map(oct_of), values.map(pc_of)]
    elif order_opt in ['pitch by octave enharmonic', 'octave enharmonic', 'octave name']:
        keys = [values.map(enh_octave_of), values.map(letter_index_of), values.map(acc_rank_of)]
    elif order_opt in ['pitch by name', 'pitch enharmonic', 'enharmonic', 'enharmonic pitch']:
        keys = [values.map(letter_index_of), values.map(acc_rank_of), values.map(enh_octave_of)]
    else:
        keys = [values.map(lambda v: _to_midi_for_sort(display_col, v))]

    # Sort a separate key table to preserve every input column and duplicate index.
    sort_keys = pd.concat([*keys, values], axis=1, ignore_index=True).reset_index(drop=True)
    order = sort_keys.sort_values(list(sort_keys.columns), na_position='last', kind='mergesort').index
    return counts_df.iloc[order].reset_index(drop=True)


def plot_pitch_distribution(
    counts_df: pd.DataFrame,
    display_col: str,
    backend: str = 'bokeh',
    plot_width: int = 900,
    plot_height: int = 350,
    show_hover: bool = True,
    bar_color: str = '#4682B4',
    y_label: str = 'Count',
    title: str = 'Pitch Distribution',
    float_format: Optional[str] = None,
):
    backend_opt = (backend or 'plt').strip().lower()
    if backend_opt == 'none':
        return None
    x_labels = counts_df[display_col].astype(str).tolist()
    y_values = counts_df['count'].tolist()

    if backend_opt == 'plt':
        import matplotlib.pyplot as plt
        from matplotlib.ticker import FuncFormatter

        fig, ax = plt.subplots(figsize=(plot_width / 100.0, plot_height / 100.0))
        ax.bar(x_labels, y_values, color=bar_color)
        ax.set_xlabel(display_col)
        ax.set_ylabel(y_label)
        ax.set_title(title)
        if _coerce_float_format(float_format) is not None:
            ax.yaxis.set_major_formatter(
                FuncFormatter(lambda v, _pos: _format_number_for_display(v, float_format))
            )
        plt.xticks(rotation=90)
        plt.tight_layout()
        plt.show()
        return None

    if backend_opt == 'bokeh':
        from bokeh.plotting import figure, show
        from bokeh.io import output_notebook
        from bokeh.models import ColumnDataSource, HoverTool, NumeralTickFormatter

        output_notebook()
        source_data = dict(x=x_labels, count=y_values)
        if _coerce_float_format(float_format) is not None:
            source_data['count_display'] = [
                _format_number_for_display(v, float_format) for v in y_values
            ]
        source = ColumnDataSource(source_data)
        p = figure(
            x_range=x_labels,
            height=plot_height,
            width=plot_width,
            title=title,
            toolbar_location='right',
        )
        p.vbar(x='x', top='count', width=0.9, source=source, fill_color=bar_color)
        if show_hover:
            p.add_tools(
                HoverTool(
                    tooltips=[
                        (display_col, "@x"),
                        (
                            y_label,
                            '@count_display'
                            if _coerce_float_format(float_format) is not None
                            else '@count',
                        ),
                    ]
                )
            )
        p.xaxis.axis_label = display_col
        p.xaxis.major_label_orientation = 1.0
        p.yaxis.axis_label = y_label
        bokeh_tick_format = _bokeh_tick_format_from_float_format(float_format)
        if bokeh_tick_format is not None:
            p.yaxis.formatter = NumeralTickFormatter(format=bokeh_tick_format)
        p.xgrid.grid_line_color = None
        p.y_range.start = 0
        show(p)
        return p

    raise ValueError(f"Unsupported plotting backend: {backend}. Use 'plt', 'bokeh', or 'none'.")


def display_pitch_distribution(
    source_df: pd.DataFrame,
    *more_source_dfs: pd.DataFrame,
    pitch_axis: str,
    order_axis_by: str,
    backend: str = 'plt',
    plot_width: int = 900,
    plot_height: int = 350,
    show_hover: bool = True,
    show_table: bool = True,
    bar_color: Union[str, Sequence[str]] = '#4682B4',
    source_labels: Optional[Sequence[str]] = None,
    normalize: bool = False,
    float_format: Optional[str] = None,
) -> Union[pd.DataFrame, Mapping[str, pd.DataFrame]]:
    """
    Build and display a pitch distribution table and plot from a DataFrame.

    Parameters
    ----------
    source_df : pandas.DataFrame
        Input DataFrame containing at least one of: 'MIDI', 'Pitch', 'Pitch Enharmonic'.
    pitch_axis : str
        Which pitch representation to use on X axis (e.g., 'midi', 'pitch real', 'pitch enharmonic').
    order_axis_by : str
        How to order the X axis (e.g., 'midi', 'pitch by octave', 'pitch enharmonic').
    backend : {'plt', 'bokeh', 'none'}
        Plotting backend.
    plot_width : int
        Plot width in pixels.
    plot_height : int
        Plot height in pixels.
    show_hover : bool
        Enable hover tooltips (Bokeh only).
    show_table : bool
        Whether to display the counts table.
    normalize : bool
        When True, convert counts to per-source proportions that sum to 1.0.
        Raw counts are preserved in a `count_raw` column.
    float_format : str or None
        Optional Python-style float format for displayed values, e.g. '.3f'.
        Shorthand like '3f' is also accepted and treated as '.3f'.

    Returns
    -------
    pandas.DataFrame
        - Single-source call: the sorted counts DataFrame with columns
          [display_col, 'count']. When
          `normalize=True`, `count` contains proportions and `count_raw`
          stores the original counts.
        - Multi-source call: a dict mapping source label -> corresponding
          counts DataFrame.
    """
    # Allow either multiple positional DataFrames or a single tuple/list of
    # DataFrames passed as the first argument (e.g. source = (df1, df2)).
    if not more_source_dfs and not isinstance(source_df, pd.DataFrame):
        if isinstance(source_df, (list, tuple)):
            dfs = list(source_df)
        else:
            dfs = [source_df]
    else:
        dfs = [source_df] + list(more_source_dfs)

    # --------------------------
    # Single-source (backwards-compatible)
    # --------------------------
    if len(dfs) == 1:
        counts_df, display_col = build_pitch_counts(
            dfs[0],
            pitch_axis,
            normalize=bool(normalize),
        )
        counts_df = sort_pitch_counts(counts_df, display_col, order_axis_by)

        if show_table:
            table_df = counts_df[[display_col, 'count']].copy()
            if normalize and 'count_raw' in counts_df.columns:
                table_df.insert(1, 'count_raw', counts_df['count_raw'])
                table_df = table_df.rename(columns={'count': 'share'})
            table_df = _format_table_for_display(table_df, float_format)
            try:
                ipy_display(table_df.set_index(display_col))
            except Exception:
                print(table_df.set_index(display_col))

        # If bar_color is a list in single-source mode, just use the first color.
        if not isinstance(bar_color, str):
            try:
                bar_color_single = str(list(bar_color)[0])  # type: ignore[arg-type]
            except Exception:
                bar_color_single = '#4682B4'
        else:
            bar_color_single = bar_color

        plot_pitch_distribution(
            counts_df,
            display_col,
            backend=(backend.lower() if isinstance(backend, str) else 'plt'),
            plot_width=plot_width,
            plot_height=plot_height,
            show_hover=bool(show_hover),
            bar_color=bar_color_single,
            y_label=('Proportion' if normalize else 'Count'),
            title=_pitch_distribution_title(bool(normalize)),
            float_format=float_format,
        )
        return counts_df

    # --------------------------
    # Multi-source: build per-source tables and combined bar plot
    # --------------------------
    n_sources = len(dfs)
    if source_labels is not None:
        labels = list(source_labels)[:n_sources]
        if len(labels) < n_sources:
            labels.extend(_guess_labels_for_dfs(dfs[len(labels):], default_prefix="Source"))
    else:
        labels = _guess_labels_for_dfs(dfs, default_prefix="Source")

    per_source_counts: dict[str, pd.DataFrame] = {}
    display_col: Optional[str] = None

    for idx, (df, label) in enumerate(zip(dfs, labels)):
        counts_df_i, display_col_i = build_pitch_counts(
            df,
            pitch_axis,
            normalize=bool(normalize),
        )
        if display_col is None:
            display_col = display_col_i
        elif display_col_i != display_col:
            counts_df_i = counts_df_i.rename(columns={display_col_i: display_col})
        counts_df_i = sort_pitch_counts(counts_df_i, display_col, order_axis_by)
        per_source_counts[label] = counts_df_i

        if show_table:
            print(f"=== Pitch Distribution ({label}) ===")
            table_df_i = counts_df_i[[display_col, 'count']].copy()
            if normalize and 'count_raw' in counts_df_i.columns:
                table_df_i.insert(1, 'count_raw', counts_df_i['count_raw'])
                table_df_i = table_df_i.rename(columns={'count': 'share'})
            table_df_i = _format_table_for_display(table_df_i, float_format)
            try:
                ipy_display(table_df_i.set_index(display_col))
            except Exception:
                print(table_df_i.set_index(display_col))

    if display_col is None:
        return {}

    # Union of categories across all sources, ordered according to order_axis_by
    all_vals = pd.concat(
        [df_i[display_col] for df_i in per_source_counts.values()],
        ignore_index=True,
    ).drop_duplicates()
    tmp = pd.DataFrame({display_col: all_vals, 'count': [0] * len(all_vals)})
    tmp_sorted = sort_pitch_counts(tmp, display_col, order_axis_by)
    categories = tmp_sorted[display_col].tolist()

    series_values: list[list[float]] = []
    for label in labels:
        df_i = per_source_counts[label].set_index(display_col)['count']
        series_values.append([float(df_i.get(cat, 0.0)) for cat in categories])

    _plot_multi_bar(
        categories=categories,
        series_values=series_values,
        series_labels=labels,
        title=_pitch_distribution_title(bool(normalize)),
        x_label=display_col,
        y_label=('Proportion' if normalize else 'Count'),
        backend=(backend.lower() if isinstance(backend, str) else 'plt'),
        plot_width=plot_width,
        plot_height=plot_height,
        show_hover=bool(show_hover),
        bar_color=bar_color,
        default_palette=_DEFAULT_PITCH_PALETTE,
        float_format=float_format,
    )

    return per_source_counts


def _get_pitch_class_from_name(val: Any) -> Optional[str]:
    """
    Helper: collapse a pitch name like 'C#4' to a pitch class string 'C#'.
    """
    if val is None:
        return None
    letter, acc, _ = parse_pitch_name(str(val))
    return f"{letter}{acc}" if letter else None


def build_pc_counts_from_names(
    name_series: pd.Series,
    pc_label: str,
    order_axis_by: str = 'pitch by name',
    normalize: bool = False,
) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    """
    Build a pitch-class counts table (C, C#, D, ...) from a series of pitch names.

    Parameters
    ----------
    name_series : pandas.Series
        Series of pitch names (e.g., 'Pitch', 'Pitch Enharmonic', or derived from MIDI).
    pc_label : str
        Column label for the resulting pitch-class category column.

    Returns
    -------
    (counts_df, label) : (pandas.DataFrame or None, str or None)
        When successful, `counts_df` has columns [pc_label, 'count'] and is ordered
        according to `order_axis_by`. When `normalize=True`, `count` contains
        per-series proportions and `count_raw` stores the original counts.
        When the input series yields no valid pitch classes, both elements are None.
    """
    pc_series = name_series.dropna().map(_get_pitch_class_from_name).dropna()
    if pc_series.empty:
        return None, None

    counts_pc = pc_series.value_counts().rename('count').reset_index()
    counts_pc.columns = [pc_label, 'count']
    if normalize:
        counts_pc['count_raw'] = counts_pc['count']
        total = float(counts_pc['count_raw'].sum())
        if total > 0.0:
            counts_pc['count'] = counts_pc['count_raw'].astype(float) / total
        else:
            counts_pc['count'] = counts_pc['count_raw'].astype(float)
    counts_pc = sort_pitch_counts(counts_pc, pc_label, order_axis_by)
    return counts_pc, pc_label


def build_pitch_class_distributions(
    source_df: pd.DataFrame,
    pitch_axis: str = 'pitch enharmonic',
    order_axis_by: Optional[str] = None,
    normalize: bool = False,
) -> Tuple[
    Optional[pd.DataFrame],
    Optional[pd.DataFrame],
    Optional[str],
    Optional[str],
]:
    """
    Compute pitch-class distributions for both real and enharmonic spellings,
    when possible, from a notes DataFrame.

    The function looks for:
    - 'Pitch' (real names) and/or 'MIDI' to build a real pitch-class histogram.
    - 'Pitch Enharmonic' to build a written/enharmonic pitch-class histogram.

    `pitch_axis` is used here only to resolve the default pitch-class ordering
    when `order_axis_by` is not provided. This function still builds both
    distributions when the required source columns are available.

    Returns
    -------
    counts_real, counts_enh, label_real, label_enh :
        - counts_real : DataFrame or None
        - counts_enh : DataFrame or None
        - label_real : str or None (column name for real pitch classes)
        - label_enh : str or None (column name for enharmonic pitch classes)
    """
    counts_real: Optional[pd.DataFrame] = None
    label_real: Optional[str] = None
    counts_enh: Optional[pd.DataFrame] = None
    label_enh: Optional[str] = None
    resolved_order = _resolve_pitch_class_order_axis(pitch_axis, order_axis_by)

    # Real pitch classes (collapse by sounding pitch)
    if 'Pitch' in source_df.columns:
        counts_real, label_real = build_pc_counts_from_names(
            source_df['Pitch'],
            'Pitch Class (Real)',
            order_axis_by=resolved_order,
            normalize=bool(normalize),
        )
    elif 'MIDI' in source_df.columns:
        real_names = source_df['MIDI'].dropna().map(midi_to_name)
        counts_real, label_real = build_pc_counts_from_names(
            real_names,
            'Pitch Class (Real from MIDI)',
            order_axis_by=resolved_order,
            normalize=bool(normalize),
        )

    # Enharmonic / written pitch classes (collapse by notation spelling)
    if 'Pitch Enharmonic' in source_df.columns:
        counts_enh, label_enh = build_pc_counts_from_names(
            source_df['Pitch Enharmonic'],
            'Pitch Class (Enharmonic)',
            order_axis_by=resolved_order,
            normalize=bool(normalize),
        )

    return counts_real, counts_enh, label_real, label_enh


def display_pitch_class_distributions(
    source_df: pd.DataFrame,
    *more_source_dfs: pd.DataFrame,
    pitch_axis: str = 'pitch enharmonic',
    order_axis_by: Optional[str] = None,
    backend: str = 'bokeh',
    plot_width: int = 1200,
    plot_height: int = 450,
    show_hover: bool = True,
    show_table: bool = True,
    bar_color: Union[str, Sequence[str]] = '#4682B4',
    source_labels: Optional[Sequence[str]] = None,
    normalize: bool = False,
    float_format: Optional[str] = None,
) -> Mapping[str, Any]:
    """
    Build and display pitch-class distributions (real + enharmonic) from a notes DataFrame.

    Parameters
    ----------
    source_df : pandas.DataFrame
        Notes DataFrame with at least one of: 'MIDI', 'Pitch', 'Pitch Enharmonic'.
    pitch_axis : str
        Used to resolve the default pitch-class x-axis ordering when
        `order_axis_by` is not provided. This function still displays both
        real and enharmonic pitch-class distributions when available.
    order_axis_by : str or None
        Sort order for pitch-class categories. If omitted, a default is chosen
        from `pitch_axis`.
    backend : {'plt', 'bokeh', 'none'}
        Plotting backend for the bar charts.
    plot_width, plot_height : int
        Plot dimensions in pixels.
    show_hover : bool
        Enable hover tooltips (Bokeh backend only).
    show_table : bool
        Whether to display the counts tables.
    normalize : bool
        When True, convert counts to per-source proportions that sum to 1.0.
        Raw counts are preserved in a `count_raw` column.
    float_format : str or None
        Optional Python-style float format for displayed values, e.g. '.3f'.
        Shorthand like '3f' is also accepted and treated as '.3f'.

    Returns
    -------
    dict
        - Single-source:
            {
                'real': DataFrame or None,
                'enharmonic': DataFrame or None,
                'label_real': str or None,
                'label_enh': str or None,
            }
        - Multi-source:
            {
                'real': {label: DataFrame, ...} or {},
                'enharmonic': {label: DataFrame, ...} or {},
                'label_real': str or None,
                'label_enh': str or None,
            }
    """
    # Allow either multiple positional DataFrames or a single tuple/list of
    # DataFrames passed as the first argument.
    resolved_order = _resolve_pitch_class_order_axis(pitch_axis, order_axis_by)

    if not more_source_dfs and not isinstance(source_df, pd.DataFrame):
        if isinstance(source_df, (list, tuple)):
            dfs = list(source_df)
        else:
            dfs = [source_df]
    else:
        dfs = [source_df] + list(more_source_dfs)

    # --------------------------
    # Single-source (backwards-compatible)
    # --------------------------
    if len(dfs) == 1:
        counts_real, counts_enh, label_real, label_enh = build_pitch_class_distributions(
            dfs[0],
            pitch_axis=pitch_axis,
            order_axis_by=resolved_order,
            normalize=bool(normalize),
        )

        any_done = False

        if counts_real is not None and label_real is not None:
            any_done = True
            print(f"=== {_pitch_class_distribution_title('Real', bool(normalize))} ===")
            if show_table:
                columns = [label_real, 'count_raw', 'count'] if normalize else [label_real, 'count']
                table_real = counts_real[columns]
                if normalize:
                    table_real = table_real.rename(columns={'count': 'share'})
                table_real = _format_table_for_display(table_real, float_format)
                try:
                    ipy_display(table_real.set_index(label_real).T)
                except Exception:
                    print(table_real.set_index(label_real).T)

            if not isinstance(bar_color, str):
                try:
                    bar_color_single = str(list(bar_color)[0])  # type: ignore[arg-type]
                except Exception:
                    bar_color_single = '#4682B4'
            else:
                bar_color_single = bar_color

            plot_pitch_distribution(
                counts_real,
                label_real,
                backend=backend,
                plot_width=plot_width,
                plot_height=plot_height,
                show_hover=show_hover,
                bar_color=bar_color_single,
                y_label=('Proportion' if normalize else 'Count'),
                title=_pitch_class_distribution_title('Real', bool(normalize)),
                float_format=float_format,
            )

        if counts_enh is not None and label_enh is not None:
            any_done = True
            print(f"=== {_pitch_class_distribution_title('Enharmonic / Written', bool(normalize))} ===")
            if show_table:
                columns = [label_enh, 'count_raw', 'count'] if normalize else [label_enh, 'count']
                table_enh = counts_enh[columns]
                if normalize:
                    table_enh = table_enh.rename(columns={'count': 'share'})
                table_enh = _format_table_for_display(table_enh, float_format)
                try:
                    ipy_display(table_enh.set_index(label_enh).T)
                except Exception:
                    print(table_enh.set_index(label_enh).T)

            if not isinstance(bar_color, str):
                try:
                    bar_color_single = str(list(bar_color)[0])  # type: ignore[arg-type]
                except Exception:
                    bar_color_single = '#4682B4'
            else:
                bar_color_single = bar_color

            plot_pitch_distribution(
                counts_enh,
                label_enh,
                backend=backend,
                plot_width=plot_width,
                plot_height=plot_height,
                show_hover=show_hover,
                bar_color=bar_color_single,
                y_label=('Proportion' if normalize else 'Count'),
                title=_pitch_class_distribution_title('Enharmonic / Written', bool(normalize)),
                float_format=float_format,
            )

        if not any_done:
            print("No suitable pitch columns found (MIDI, Pitch, or Pitch Enharmonic) to extract pitch classes.")

        return {
            'real': counts_real,
            'enharmonic': counts_enh,
            'label_real': label_real,
            'label_enh': label_enh,
        }

    # --------------------------
    # Multi-source: group plots per distribution type (real / enharmonic)
    # --------------------------
    n_sources = len(dfs)
    if source_labels is not None:
        labels = list(source_labels)[:n_sources]
        if len(labels) < n_sources:
            labels.extend(_guess_labels_for_dfs(dfs[len(labels):], default_prefix="Source"))
    else:
        labels = _guess_labels_for_dfs(dfs, default_prefix="Source")

    real_counts_by_label: dict[str, pd.DataFrame] = {}
    enh_counts_by_label: dict[str, pd.DataFrame] = {}
    label_real_main: Optional[str] = None
    label_enh_main: Optional[str] = None

    for df, lbl in zip(dfs, labels):
        counts_real, counts_enh, label_real, label_enh = build_pitch_class_distributions(
            df,
            pitch_axis=pitch_axis,
            order_axis_by=resolved_order,
            normalize=bool(normalize),
        )

        # Real
        if counts_real is not None and label_real is not None:
            if label_real_main is None:
                label_real_main = label_real
            if label_real != label_real_main:
                counts_real = counts_real.rename(columns={label_real: label_real_main})
            real_counts_by_label[lbl] = counts_real

        # Enharmonic
        if counts_enh is not None and label_enh is not None:
            if label_enh_main is None:
                label_enh_main = label_enh
            if label_enh != label_enh_main:
                counts_enh = counts_enh.rename(columns={label_enh: label_enh_main})
            enh_counts_by_label[lbl] = counts_enh

    # Combined bar plots
    backend_opt = (backend.lower() if isinstance(backend, str) else 'plt')

    # Real pitch-class tables + combined plot
    if label_real_main is not None and real_counts_by_label:
        if show_table:
            for lbl in labels:
                if lbl not in real_counts_by_label:
                    continue
                print(f"=== {_pitch_class_distribution_title('Real', bool(normalize))} - {lbl} ===")
                columns = [label_real_main, 'count_raw', 'count'] if normalize else [label_real_main, 'count']
                table_real = real_counts_by_label[lbl][columns]
                if normalize:
                    table_real = table_real.rename(columns={'count': 'share'})
                table_real = _format_table_for_display(table_real, float_format)
                try:
                    ipy_display(table_real.set_index(label_real_main).T)
                except Exception:
                    print(table_real.set_index(label_real_main).T)

        all_vals_real = pd.concat(
            [df[label_real_main] for df in real_counts_by_label.values()],
            ignore_index=True,
        ).drop_duplicates()
        tmp_real = pd.DataFrame({label_real_main: all_vals_real, 'count': [0] * len(all_vals_real)})
        tmp_real_sorted = sort_pitch_counts(tmp_real, label_real_main, resolved_order)
        categories_real = tmp_real_sorted[label_real_main].tolist()

        series_values_real: list[list[float]] = []
        for lbl in labels:
            if lbl not in real_counts_by_label:
                # series of zeros if this df had no real counts
                series_values_real.append([0.0 for _ in categories_real])
                continue
            df_i = real_counts_by_label[lbl].set_index(label_real_main)['count']
            series_values_real.append([float(df_i.get(cat, 0.0)) for cat in categories_real])

        _plot_multi_bar(
            categories=categories_real,
            series_values=series_values_real,
            series_labels=labels,
            title=_pitch_class_distribution_title('Real', bool(normalize)),
            x_label=label_real_main,
            y_label=('Proportion' if normalize else 'Count'),
            backend=backend_opt,
            plot_width=plot_width,
            plot_height=plot_height,
            show_hover=bool(show_hover),
            bar_color=bar_color,
            default_palette=_DEFAULT_PITCH_PALETTE,
            float_format=float_format,
        )

    # Enharmonic pitch-class tables + combined plot
    if label_enh_main is not None and enh_counts_by_label:
        if show_table:
            for lbl in labels:
                if lbl not in enh_counts_by_label:
                    continue
                print(f"=== {_pitch_class_distribution_title('Enharmonic / Written', bool(normalize))} - {lbl} ===")
                columns = [label_enh_main, 'count_raw', 'count'] if normalize else [label_enh_main, 'count']
                table_enh = enh_counts_by_label[lbl][columns]
                if normalize:
                    table_enh = table_enh.rename(columns={'count': 'share'})
                table_enh = _format_table_for_display(table_enh, float_format)
                try:
                    ipy_display(table_enh.set_index(label_enh_main).T)
                except Exception:
                    print(table_enh.set_index(label_enh_main).T)

        all_vals_enh = pd.concat(
            [df[label_enh_main] for df in enh_counts_by_label.values()],
            ignore_index=True,
        ).drop_duplicates()
        tmp_enh = pd.DataFrame({label_enh_main: all_vals_enh, 'count': [0] * len(all_vals_enh)})
        tmp_enh_sorted = sort_pitch_counts(tmp_enh, label_enh_main, resolved_order)
        categories_enh = tmp_enh_sorted[label_enh_main].tolist()

        series_values_enh: list[list[float]] = []
        for lbl in labels:
            if lbl not in enh_counts_by_label:
                series_values_enh.append([0.0 for _ in categories_enh])
                continue
            df_i = enh_counts_by_label[lbl].set_index(label_enh_main)['count']
            series_values_enh.append([float(df_i.get(cat, 0.0)) for cat in categories_enh])

        _plot_multi_bar(
            categories=categories_enh,
            series_values=series_values_enh,
            series_labels=labels,
            title=_pitch_class_distribution_title('Enharmonic / Written', bool(normalize)),
            x_label=label_enh_main,
            y_label=('Proportion' if normalize else 'Count'),
            backend=backend_opt,
            plot_width=plot_width,
            plot_height=plot_height,
            show_hover=bool(show_hover),
            bar_color=bar_color,
            default_palette=_DEFAULT_PITCH_PALETTE,
            float_format=float_format,
        )

    if not real_counts_by_label and not enh_counts_by_label:
        print("No suitable pitch columns found (MIDI, Pitch, or Pitch Enharmonic) to extract pitch classes.")

    return {
        'real': real_counts_by_label,
        'enharmonic': enh_counts_by_label,
        'label_real': label_real_main,
        'label_enh': label_enh_main,
    }


def _first_existing_column(df: pd.DataFrame, candidates: Sequence[str]) -> Optional[str]:
    for col in candidates:
        if col in df.columns:
            return col
    return None


_SEQUENTIAL_DURATION_COLUMNS = ("Logical Duration", "Duration", "duration")


def _first_valid_duration_column(df: pd.DataFrame, candidates: Sequence[str]) -> Optional[str]:
    existing = [col for col in candidates if col in df.columns]
    for col in existing:
        if np.isfinite(pd.to_numeric(df[col], errors="coerce")).any():
            return col
    return existing[0] if existing else None


def build_duration_counts(
    df: pd.DataFrame,
    drop_zero: bool = True,
    round_decimals: Optional[int] = 4,
    normalize: bool = False,
    duration_column: Optional[str] = None,
) -> Tuple[pd.DataFrame, str]:
    """Count finite non-negative durations, preferring logical tied-note lengths."""
    duration_col = duration_column
    if duration_col is not None and duration_col not in df.columns:
        raise ValueError(f"Duration column {duration_col!r} is not present in the DataFrame.")
    if duration_col is None:
        metric_col = _first_existing_column(df, ('Duration', 'duration', 'durations', 'Durations'))
        duration_col = metric_col
        if 'Logical Duration' in df.columns:
            logical = pd.to_numeric(df['Logical Duration'], errors='coerce')
            if metric_col is None or np.isfinite(logical).any():
                duration_col = 'Logical Duration'
    if duration_col is None:
        raise ValueError(
            "No duration column found. Checked: 'Logical Duration', 'Duration', 'duration', 'durations', 'Durations'."
        )

    ser = pd.to_numeric(df[duration_col], errors='coerce')
    ser = ser[np.isfinite(ser) & (ser >= 0)]
    if round_decimals is not None:
        ser = ser.round(round_decimals)
    ser = ser.mask(ser == 0, 0.0)
    if drop_zero:
        ser = ser[ser != 0]

    # Aggregate and sort by numeric value (ascending)
    counts = ser.value_counts().sort_index()
    
    counts_df = counts.rename('count').reset_index()
    # Ensure columns are named correctly (reset_index names the index column as 'index' if name is None)
    counts_df.columns = [duration_col, 'count']
    if normalize:
        counts_df['count_raw'] = counts_df['count']
        total = float(counts_df['count_raw'].sum())
        if total > 0.0:
            counts_df['count'] = counts_df['count_raw'].astype(float) / total
        else:
            counts_df['count'] = counts_df['count_raw'].astype(float)
    
    return counts_df, duration_col


def plot_duration_distribution(
    counts_df: pd.DataFrame,
    display_col: str,
    backend: str = 'bokeh',
    plot_width: int = 900,
    plot_height: int = 350,
    show_hover: bool = True,
    bar_color: str = '#2E8B57',
    y_label: str = 'Count',
    title: str = 'Duration Distribution',
    float_format: Optional[str] = None,
):
    backend_opt = (backend or 'plt').strip().lower()
    if backend_opt == 'none':
        return None
    x_labels = counts_df[display_col].astype(str).tolist()
    y_values = counts_df['count'].tolist()

    if backend_opt == 'plt':
        import matplotlib.pyplot as plt
        from matplotlib.ticker import FuncFormatter

        fig, ax = plt.subplots(figsize=(plot_width / 100.0, plot_height / 100.0))
        ax.bar(x_labels, y_values, color=bar_color)
        ax.set_xlabel(display_col)
        ax.set_ylabel(y_label)
        ax.set_title(title)
        if _coerce_float_format(float_format) is not None:
            ax.yaxis.set_major_formatter(
                FuncFormatter(lambda v, _pos: _format_number_for_display(v, float_format))
            )
        plt.xticks(rotation=90)
        plt.tight_layout()
        plt.show()
        return None

    if backend_opt == 'bokeh':
        from bokeh.plotting import figure, show
        from bokeh.io import output_notebook
        from bokeh.models import ColumnDataSource, HoverTool, NumeralTickFormatter
        output_notebook()

        source_data = dict(x=x_labels, count=y_values)
        if _coerce_float_format(float_format) is not None:
            source_data['count_display'] = [
                _format_number_for_display(v, float_format) for v in y_values
            ]
        source = ColumnDataSource(source_data)
        p = figure(
            x_range=x_labels,
            height=plot_height,
            width=plot_width,
            title=title,
            toolbar_location='right',
        )
        p.vbar(x='x', top='count', width=0.9, source=source, fill_color=bar_color)
        if show_hover:
             p.add_tools(
                 HoverTool(
                     tooltips=[
                         ("Duration", "@x"),
                         (
                             y_label,
                             '@count_display'
                             if _coerce_float_format(float_format) is not None
                             else '@count',
                         ),
                     ]
                 )
             )
        
        p.xaxis.axis_label = display_col
        p.xaxis.major_label_orientation = 1.0
        p.yaxis.axis_label = y_label
        bokeh_tick_format = _bokeh_tick_format_from_float_format(float_format)
        if bokeh_tick_format is not None:
            p.yaxis.formatter = NumeralTickFormatter(format=bokeh_tick_format)
        p.xgrid.grid_line_color = None
        p.y_range.start = 0
        show(p)
        return p

    raise ValueError(f"Unsupported plotting backend: {backend}. Use 'plt', 'bokeh', or 'none'.")


def display_duration_distribution(
    source_df: pd.DataFrame,
    *more_source_dfs: pd.DataFrame,
    drop_zero: bool = True,
    round_decimals: Optional[int] = 4,
    backend: str = 'plt',
    plot_width: int = 900,
    plot_height: int = 350,
    show_hover: bool = True,
    show_table: bool = True,
    bar_color: Union[str, Sequence[str]] = '#2E8B57',
    source_labels: Optional[Sequence[str]] = None,
    normalize: bool = False,
    float_format: Optional[str] = None,
    duration_column: Optional[str] = None,
) -> Union[pd.DataFrame, Mapping[str, pd.DataFrame]]:
    """
    Build and display a duration distribution table and plot from a DataFrame.

    Parameters
    ----------
    source_df : pandas.DataFrame
        Input DataFrame containing 'Duration' or similar column.
    drop_zero : bool
        Whether to exclude 0.0 durations.
    round_decimals : int or None
        Number of decimals to round durations to.
    backend : {'plt', 'bokeh', 'none'}
        Plotting backend.
    plot_width : int
        Plot width in pixels.
    plot_height : int
        Plot height in pixels.
    show_hover : bool
        Enable hover tooltips (Bokeh only).
    show_table : bool
        Whether to display the counts table.
    normalize : bool
        When True, convert counts to per-source proportions that sum to 1.0.
        Raw counts are preserved in a `count_raw` column.
    float_format : str or None
        Optional Python-style float format for displayed values, e.g. '.3f'.
        Shorthand like '3f' is also accepted and treated as '.3f'.
    duration_column : str or None
        Duration concept to analyze. The default prefers ``'Logical Duration'``
        for full tied notes. Use ``'Duration'`` for metric segments.

    Returns
    -------
    pandas.DataFrame
        - Single-source call: the sorted counts DataFrame.
        - Multi-source call: a dict mapping source label -> corresponding
          counts DataFrame.
    """
    # Allow either multiple positional DataFrames or a single tuple/list of
    # DataFrames passed as the first argument.
    if not more_source_dfs and not isinstance(source_df, pd.DataFrame):
        if isinstance(source_df, (list, tuple)):
            dfs = list(source_df)
        else:
            dfs = [source_df]
    else:
        dfs = [source_df] + list(more_source_dfs)

    # --------------------------
    # Single-source (backwards-compatible)
    # --------------------------
    if len(dfs) == 1:
        counts_df, display_col = build_duration_counts(
            dfs[0],
            drop_zero,
            round_decimals,
            normalize=bool(normalize),
            duration_column=duration_column,
        )

        if show_table:
            table_df = counts_df[[display_col, 'count']].copy()
            if normalize and 'count_raw' in counts_df.columns:
                table_df.insert(1, 'count_raw', counts_df['count_raw'])
                table_df = table_df.rename(columns={'count': 'share'})
            table_df = _format_table_for_display(table_df, float_format)
            try:
                ipy_display(table_df.set_index(display_col))
            except Exception:
                print(table_df.set_index(display_col))

        if not isinstance(bar_color, str):
            try:
                bar_color_single = str(list(bar_color)[0])  # type: ignore[arg-type]
            except Exception:
                bar_color_single = '#2E8B57'
        else:
            bar_color_single = bar_color

        plot_duration_distribution(
            counts_df,
            display_col,
            backend=(backend.lower() if isinstance(backend, str) else 'plt'),
            plot_width=plot_width,
            plot_height=plot_height,
            show_hover=bool(show_hover),
            bar_color=bar_color_single,
            y_label=('Proportion' if normalize else 'Count'),
            title=_duration_distribution_title(bool(normalize)),
            float_format=float_format,
        )

        return counts_df

    # --------------------------
    # Multi-source: build per-source tables and combined bar plot
    # --------------------------
    n_sources = len(dfs)
    if source_labels is not None:
        labels = list(source_labels)[:n_sources]
        if len(labels) < n_sources:
            labels.extend(_guess_labels_for_dfs(dfs[len(labels):], default_prefix="Source"))
    else:
        labels = _guess_labels_for_dfs(dfs, default_prefix="Source")

    per_source_counts: dict[str, pd.DataFrame] = {}
    display_col: Optional[str] = None

    for df, label in zip(dfs, labels):
        counts_df_i, display_col_i = build_duration_counts(
            df,
            drop_zero,
            round_decimals,
            normalize=bool(normalize),
            duration_column=duration_column,
        )
        if display_col is None:
            display_col = display_col_i
        elif display_col_i != display_col:
            counts_df_i = counts_df_i.rename(columns={display_col_i: display_col})
        per_source_counts[label] = counts_df_i

        if show_table:
            print(f"=== Duration Distribution ({label}) ===")
            table_df_i = counts_df_i[[display_col, 'count']].copy()
            if normalize and 'count_raw' in counts_df_i.columns:
                table_df_i.insert(1, 'count_raw', counts_df_i['count_raw'])
                table_df_i = table_df_i.rename(columns={'count': 'share'})
            table_df_i = _format_table_for_display(table_df_i, float_format)
            try:
                ipy_display(table_df_i.set_index(display_col))
            except Exception:
                print(table_df_i.set_index(display_col))

    if display_col is None:
        return {}

    # Union of duration values across all sources, sorted numerically
    all_vals = pd.concat(
        [df_i[display_col] for df_i in per_source_counts.values()],
        ignore_index=True,
    ).drop_duplicates()
    try:
        categories = sorted(all_vals.tolist())
    except Exception:
        categories = [v for v in all_vals.tolist()]

    series_values: list[list[float]] = []
    for label in labels:
        df_i = per_source_counts[label].set_index(display_col)['count']
        series_values.append([float(df_i.get(cat, 0.0)) for cat in categories])

    _plot_multi_bar(
        categories=categories,
        series_values=series_values,
        series_labels=labels,
        title=_duration_distribution_title(bool(normalize)),
        x_label=display_col,
        y_label=('Proportion' if normalize else 'Count'),
        backend=(backend.lower() if isinstance(backend, str) else 'plt'),
        plot_width=plot_width,
        plot_height=plot_height,
        show_hover=bool(show_hover),
        bar_color=bar_color,
        default_palette=_DEFAULT_DURATION_PALETTE,
        float_format=float_format,
    )

    return per_source_counts


def extract_selected_xml_ids(selection: Optional[pd.DataFrame]) -> list[str]:
    """
    Given an optional selection DataFrame, return a list of MEI xml IDs
    formatted with a leading '#', e.g. ['#note-123', '#note-456'].

    This is a small convenience wrapper to keep notebook cells simple.
    """
    if selection is None or selection.empty:
        return []
    if 'xml_id' not in selection.columns:
        return []
    return ['#' + str(x) for x in selection['xml_id'].dropna().tolist()]


# --------------------------------------------------------------------
# Note selection + piano-roll helper (for interactive notebook usage)
# --------------------------------------------------------------------

def _parse_pitch_bound_for_filter(value: Any) -> Optional[int]:
    """Convert a pitch name or numeric bound to MIDI."""
    if isinstance(value, (bool, np.bool_)) or not pd.api.types.is_scalar(value) or pd.isna(value):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return name_to_midi(value)
    return int(numeric) if math.isfinite(numeric) else None


def _parse_pitch_range_for_filter(spec: Any) -> Optional[Tuple[int, int]]:
    """Parse two MIDI or pitch-name bounds, including hyphens within a pitch name."""
    if isinstance(spec, (tuple, list)) and len(spec) == 2:
        splits = [spec]
    elif isinstance(spec, str):
        splits = [(spec[:i], spec[i + 1:]) for i, char in enumerate(spec) if char == '-']
    else:
        return None
    for low, high in splits:
        lo = _parse_pitch_bound_for_filter(low)
        hi = _parse_pitch_bound_for_filter(high)
        if lo is not None and hi is not None:
            return lo, hi
    return None


def display_filtered_piano_roll(
    source_df: pd.DataFrame,
    *,
    measure_range: Optional[Tuple[int, int]] = None,
    onset_range: Optional[Tuple[float, float]] = None,
    voice_query: Optional[Union[str, Sequence[str]]] = None,
    pitch_range: Optional[Union[str, Sequence[Any]]] = None,
    results: Optional[Sequence[Mapping[str, Any]]] = None,
    measure_offsets: Optional[Sequence[float]] = None,
    events_df: Optional[pd.DataFrame] = None,
    plot_parsed_barlines_with_voice_coloring: bool = False,
    plotting_backend: str = 'plt',
    plot_width: Optional[int] = None,
    plot_height: Optional[int] = None,
    colorize_voices: bool = False,
    palette: Optional[Union[str, Sequence[str]]] = None,
    preserve_voice_color_mapping: bool = True,
    zoom_drag_dim: Optional[str] = None,
    zoom_wheel_dim: Optional[str] = None,
    show_measure_lines: bool = True,
    # DataFrame display controls
    display_selection: bool = True,
    display_mode: str = 'head',  # 'head', 'all', 'none'
    display_max_rows: int = 10,
) -> pd.DataFrame:
    """
    Filter a notes DataFrame and display both the selection and a piano-roll plot.

    Parameters
    ----------
    source_df : pandas.DataFrame
        Notes DataFrame containing at least: 'Global Onset', 'Duration', and usually 'MIDI', 'Measure', 'Voice'.
    measure_range : (int, int), optional
        Inclusive measure range (start, end). When None, do not filter by measure.
    onset_range : (float, float), optional
        Exclusive-at-end global onset range [start, end). When None, do not filter by onset.
    voice_query : str or sequence of str, optional
        - If list/tuple: matched via exact `isin` on the 'Voice' column.
        - If str: interpreted as a regex pattern for `str.contains`.
    pitch_range : tuple/list or "low-high" string, optional
        Pitch range filter in MIDI or names, e.g. (60, 72) or "g3-g5".
    results : sequence of dict, optional
        Optional `results` structure returned by the parsing helpers; used to pick
        pre-computed measure offsets matching `source_df`.
    measure_offsets : sequence of float, optional
        Explicit measure offsets. When provided, this overrides lookup via `results`
        or automatic grouping by 'Measure'.
    events_df : pandas.DataFrame, optional
        Parsed events dataframe (typically `df_events`) used to overlay barlines.
        When None, this helper attempts to fetch matching events from `results`.
    plot_parsed_barlines_with_voice_coloring : bool
        If True, pass parsed barline events to `draw_piano_roll` and color them
        according to their Voice labels.
    plotting_backend : {'plt', 'bokeh', 'none'}
        Backend for `draw_piano_roll`.
    plot_width, plot_height : int, optional
        Plot dimensions passed through to `draw_piano_roll`.
    colorize_voices : bool
        If True, color notes by voice labels.
    palette : str | Sequence[str], optional
        Palette passed to `draw_piano_roll` when colorizing voices.
    preserve_voice_color_mapping : bool
        If True (default), keep voice-to-color mapping stable by using voice
        order from `source_df` even when plotting a filtered subset.
    zoom_drag_dim, zoom_wheel_dim : {"width", "height", "both"}, optional
        Zoom configuration forwarded to `draw_piano_roll` (Bokeh backend).
    show_measure_lines : bool
        Whether to show vertical measure guide lines when offsets are available.
    display_selection : bool
        If True, display the filtered selection DataFrame.
    display_mode : {'head', 'all', 'none'}
        - 'head': display up to `display_max_rows` rows (default).
        - 'all': display the entire selection.
        - 'none': skip DataFrame display (plot only).
    display_max_rows : int
        Maximum number of rows to display in 'head' mode.

    Returns
    -------
    pandas.DataFrame
        The filtered selection DataFrame (may be empty).
    """
    selection = source_df.copy()

    # 1. Measure filter
    if measure_range is not None:
        m_lo, m_hi = measure_range
        if 'Measure' in selection.columns:
            labels = selection['Measure']
            numeric = pd.to_numeric(labels, errors='coerce')
            leading_integer = labels.astype('string').str.extract(r'^\s*([+-]?[0-9]+)', expand=False)
            numeric = numeric.fillna(pd.to_numeric(leading_integer, errors='coerce'))
            selection = selection[numeric.between(m_lo, m_hi)]
        print(f"Filtered by Measure [{m_lo}, {m_hi}]: {len(selection)} rows")

    # 2. Onset filter
    if onset_range is not None:
        o_lo, o_hi = onset_range
        if 'Global Onset' in selection.columns:
            selection = selection[
                (selection['Global Onset'] >= o_lo) &
                (selection['Global Onset'] < o_hi)
            ]
        print(f"Filtered by Global Onset [{o_lo}, {o_hi}): {len(selection)} rows")

    # 3. Pitch filter
    _pitch_range_midi = _parse_pitch_range_for_filter(pitch_range)
    if _pitch_range_midi and 'MIDI' in selection.columns:
        p_lo, p_hi = _pitch_range_midi
        selection = selection[
            (selection['MIDI'] >= p_lo) &
            (selection['MIDI'] <= p_hi)
        ]
        print(f"Filtered by Pitch MIDI [{p_lo}, {p_hi}]: {len(selection)} rows")
    elif pitch_range:
        print(f"Warning: could not interpret pitch_range={pitch_range!r}; skipping pitch filter.")

    # 4. Voice filter
    if voice_query is not None and 'Voice' in selection.columns:
        if isinstance(voice_query, (list, tuple, set)):
            selection = selection[selection['Voice'].isin(list(voice_query))]
            print(f"Filtered by Voice list ({len(list(voice_query))} voices): {len(selection)} rows")
        else:
            pattern = str(voice_query)
            selection = selection[
                selection['Voice'].astype(str).str.contains(pattern, regex=True, na=False)
            ]
            print(f"Filtered by Voice ~ /{pattern}/: {len(selection)} rows")

    # 5. Display DataFrame selection
    if display_selection:
        if selection.empty:
            print("Selection is empty!")
        else:
            mode = (display_mode or 'head').strip().lower()
            if mode == 'all':
                ipy_display(selection)
            elif mode == 'none':
                pass
            else:
                # Default: head
                max_rows = int(display_max_rows) if display_max_rows is not None else 10
                ipy_display(selection.head(max_rows))

    backend = (plotting_backend or 'plt').strip().lower()
    if backend == 'none':
        return selection

    # 6. Determine plot window
    if onset_range is not None:
        plot_start, plot_end = onset_range
    else:
        target_for_bounds = selection if not selection.empty else source_df
        try:
            plot_start = float(target_for_bounds['Global Onset'].min())
            plot_end = float((target_for_bounds['Global Onset'] + target_for_bounds['Duration']).max())
        except Exception:
            plot_start, plot_end = 0.0, 10.0

    # 7. Measure guide lines
    measure_offsets_full: Sequence[float] = []
    if measure_offsets is not None:
        measure_offsets_full = list(measure_offsets)
    elif results is not None:
        try:
            res_idx = next(
                (i for i, item in enumerate(results) if item.get('df') is source_df or item.get('df_pitch') is source_df),
                None,
            )
            if res_idx is not None:
                measure_offsets_full = list(results[res_idx]['measure_offsets'])
        except Exception:
            measure_offsets_full = []
    if not measure_offsets_full and 'Measure' in source_df.columns and 'Global Onset' in source_df.columns:
        try:
            measure_offsets_full = (
                source_df.groupby('Measure')['Global Onset']
                .min()
                .sort_values()
                .tolist()
            )
        except Exception:
            measure_offsets_full = []

    eps = 1e-6
    visible_measure_offsets = [
        float(m) for m in measure_offsets_full
        if (m >= plot_start - eps) and (m <= plot_end + eps)
    ]
    if visible_measure_offsets:
        visible_measure_offsets = sorted({round(float(m), 6) for m in visible_measure_offsets})

    # 8. Resolve event overlays (barlines)
    resolved_events_df: Optional[pd.DataFrame] = events_df
    if resolved_events_df is None and results is not None:
        try:
            matched_item = None
            for item in results:
                if item.get('df') is source_df or item.get('df_pitch') is source_df:
                    matched_item = item
                    break
            if matched_item is not None:
                candidate = matched_item.get('df_events')
                if isinstance(candidate, pd.DataFrame):
                    resolved_events_df = candidate
        except Exception:
            resolved_events_df = None

    visible_events_df: Optional[pd.DataFrame] = None
    if bool(plot_parsed_barlines_with_voice_coloring) and isinstance(resolved_events_df, pd.DataFrame):
        try:
            ev = resolved_events_df.copy()
            if 'type' in ev.columns:
                ev = ev[ev['type'].astype(str).str.lower() == 'barline']
            if 'Global Onset' in ev.columns:
                ev = ev[
                    (ev['Global Onset'] >= (plot_start - eps)) &
                    (ev['Global Onset'] <= (plot_end + eps))
                ]
            if voice_query is not None and 'Voice' in ev.columns:
                if isinstance(voice_query, (list, tuple, set)):
                    ev = ev[ev['Voice'].isin(list(voice_query))]
                else:
                    pattern = str(voice_query)
                    ev = ev[ev['Voice'].astype(str).str.contains(pattern, regex=True, na=False)]
            visible_events_df = ev
        except Exception:
            visible_events_df = None

    # When parsed barline overlays are enabled, prefer their onsets for measure guides.
    # This avoids mixing inferred/default grid lines with explicit MEI barline events.
    if bool(plot_parsed_barlines_with_voice_coloring) and isinstance(visible_events_df, pd.DataFrame) and not visible_events_df.empty:
        try:
            parsed_offsets = [
                float(x)
                for x in pd.unique(visible_events_df['Global Onset'])
                if math.isfinite(float(x))
            ]
            if parsed_offsets:
                visible_measure_offsets = sorted({round(x, 6) for x in parsed_offsets})
        except Exception:
            pass

    # 9. Plot
    voice_color_order: Optional[list[str]] = None
    if bool(colorize_voices) and bool(preserve_voice_color_mapping) and 'Voice' in source_df.columns:
        try:
            voice_color_order = [
                str(v)
                for v in pd.unique(source_df['Voice'].dropna())
                if str(v).strip()
            ]
        except Exception:
            voice_color_order = None
    draw_piano_roll(
        selection,
        measure_offsets=visible_measure_offsets,
        barline_events=visible_events_df,
        plot_parsed_barlines_with_voice_coloring=bool(plot_parsed_barlines_with_voice_coloring),
        backend=backend,
        plot_width=plot_width,
        plot_height=plot_height,
        colorize_voices=bool(colorize_voices),
        palette=palette,
        voice_color_order=voice_color_order,
        zoom_drag_dim=zoom_drag_dim,
        zoom_wheel_dim=zoom_wheel_dim,
        show_measure_lines=bool(show_measure_lines),
    )

    return selection


def _summarize_monophony_segments(
    notes: pd.DataFrame,
    *,
    onset_col: str,
    duration_col: str,
    overlap_tolerance: float = 1e-5,
    allow_grace_groups: bool = True,
) -> dict[str, Any]:
    tol = overlap_tolerance
    starts = pd.to_numeric(notes[onset_col], errors="coerce").to_numpy(dtype=float)
    durations = pd.to_numeric(notes[duration_col], errors="coerce").to_numpy(dtype=float)
    ends = starts + durations
    valid = np.isfinite(starts) & np.isfinite(durations) & np.isfinite(ends) & (durations >= 0)
    max_polyphony = int(valid.any())
    num_overlap_spans = 0
    first_overlap: Optional[dict[str, Any]] = None

    def record_overlap(start: float, end: float, count: int) -> None:
        nonlocal max_polyphony, num_overlap_spans, first_overlap
        max_polyphony = max(max_polyphony, count)
        if count > 1:
            num_overlap_spans += 1
            if first_overlap is None or start < first_overlap["start"]:
                first_overlap = {"start": start, "end": end, "active_count": count}

    sounding = valid & (ends > starts)
    events = [(t, 1) for t in starts[sounding]] + [(t, -1) for t in ends[sounding]]
    active_count = 0
    overlap_start: Optional[float] = None
    overlap_peak = 0
    # Apply all changes at a timestamp together to preserve a continuous
    # overlap when one active note ends exactly as another starts.
    for t, changes in groupby(sorted(events), key=lambda event: event[0]):
        active_count += sum(change for _, change in changes)
        if active_count > 1:
            if overlap_start is None:
                overlap_start = float(t)
            overlap_peak = max(overlap_peak, active_count)
        elif overlap_start is not None:
            if t - overlap_start > tol:
                record_overlap(overlap_start, float(t), overlap_peak)
            overlap_start = None
            overlap_peak = 0

    # For instantaneous notes, count nearby grace onsets and sounds whose
    # interior still contains the grace onset after both boundaries are trimmed.
    grace = np.sort(starts[valid & (durations == 0)])
    interior = valid & (starts + tol < ends - tol)
    interior_starts = np.sort(starts[interior] + tol)
    interior_ends = np.sort(ends[interior] - tol)
    grace_starts, grace_indices = np.unique(grace, return_index=True)
    nearby = 1 if allow_grace_groups else (
        np.searchsorted(grace, grace_starts + tol, side="right") - grace_indices
    )
    sustaining = (
        np.searchsorted(interior_starts, grace_starts, side="left")
        - np.searchsorted(interior_ends, grace_starts, side="right")
    )
    for t, count in zip(grace_starts, nearby + sustaining):
        record_overlap(float(t), float(t), int(count))

    return {
        "note_count": int(len(notes)),
        "valid_note_count": int(valid.sum()),
        "is_monophonic": num_overlap_spans == 0,
        "max_polyphony": max_polyphony,
        "num_overlap_spans": num_overlap_spans,
        "first_overlap": first_overlap,
    }


def _validate_sequential_onset(notes: pd.DataFrame, onset_col: str) -> None:
    if onset_col in ("Local Onset", "local_onset"):
        measure_col = _first_existing_column(notes, ("Measure", "measure"))
        if measure_col is not None and notes[measure_col].nunique() > 1:
            raise ValueError(f"{onset_col!r} is measure-relative. Use a global onset column for multiple measures.")


def check_monophonic_input(
    notes: pd.DataFrame,
    *,
    label: str = "selection",
    onset_candidates: Sequence[str] = ("Global Onset", "Onset", "global_onset", "Local Onset", "local_onset"),
    duration_candidates: Sequence[str] = _SEQUENTIAL_DURATION_COLUMNS,
    voice_candidates: Sequence[str] = ("Voice", "voice"),
    by_voice: bool = True,
    raise_on_polyphony: bool = False,
    overlap_tolerance: float = 1e-5,
    allow_grace_groups: bool = True,
) -> Mapping[str, Any]:
    """
    Check whether the analyzed note stream is monophonic.

    When `by_voice=True` and a matching voice column exists, the check is
    performed separately for each voice. This allows multiple voices to
    overlap in time while still enforcing monophony within each individual
    melodic stream.

    `overlap_tolerance` is measured in quarter lengths. Set
    `allow_grace_groups=False` to count zero-duration notes within that
    tolerance of one another as simultaneous. Zero-duration notes inside a
    sustained note are always checked. Returns per-group diagnostics. If
    `raise_on_polyphony=True`, a `ValueError` is raised when overlap is found.
    """
    if not math.isfinite(overlap_tolerance) or overlap_tolerance < 0:
        raise ValueError("overlap_tolerance must be finite and non-negative.")
    if notes is None or len(notes) == 0:
        return {
            "label": label,
            "is_monophonic": True,
            "checked_by_voice": False,
            "onset_column": None,
            "duration_column": None,
            "voice_column": None,
            "note_count": 0,
            "valid_note_count": 0,
            "max_polyphony": 0,
            "num_overlap_spans": 0,
            "first_overlap": None,
            "groups": [],
        }

    onset_col = _first_existing_column(notes, onset_candidates)
    if onset_col is None:
        raise ValueError(f"Could not find an onset column. Tried: {list(onset_candidates)}")
    _validate_sequential_onset(notes, onset_col)

    duration_col = _first_valid_duration_column(notes, duration_candidates)
    if duration_col is None:
        raise ValueError(f"Could not find a duration column. Tried: {list(duration_candidates)}")

    voice_col = _first_existing_column(notes, voice_candidates)
    use_voice_groups = bool(by_voice and voice_col is not None)
    if use_voice_groups:
        grouped_iter = notes.groupby(voice_col, dropna=False, observed=True)
    else:
        grouped_iter = [(None, notes)]

    group_summaries: list[dict[str, Any]] = []
    first_overlap: Optional[dict[str, Any]] = None
    max_polyphony = 0
    num_overlap_spans = 0
    valid_note_count = 0

    for group_name, group_df in grouped_iter:
        summary = _summarize_monophony_segments(
            group_df,
            onset_col=onset_col,
            duration_col=duration_col,
            overlap_tolerance=overlap_tolerance,
            allow_grace_groups=allow_grace_groups,
        )
        group_summary = {
            "group": group_name,
            **summary,
        }
        group_summaries.append(group_summary)
        valid_note_count += int(summary["valid_note_count"])
        max_polyphony = max(max_polyphony, int(summary["max_polyphony"]))
        num_overlap_spans += int(summary["num_overlap_spans"])
        if first_overlap is None and summary["first_overlap"] is not None:
            first_overlap = {
                "group": group_name,
                **dict(summary["first_overlap"]),
            }

    is_monophonic = all(bool(item["is_monophonic"]) for item in group_summaries)
    result = {
        "label": label,
        "is_monophonic": is_monophonic,
        "checked_by_voice": use_voice_groups,
        "onset_column": onset_col,
        "duration_column": duration_col,
        "voice_column": voice_col,
        "note_count": int(len(notes)),
        "valid_note_count": valid_note_count,
        "max_polyphony": max_polyphony,
        "num_overlap_spans": num_overlap_spans,
        "first_overlap": first_overlap,
        "groups": group_summaries,
    }

    if raise_on_polyphony and not is_monophonic:
        overlap = first_overlap or {}
        start = overlap.get("start")
        end = overlap.get("end")
        group_name = overlap.get("group")
        scope = f"voice {group_name!r}" if use_voice_groups else "the analyzed stream"
        raise ValueError(
            f"Non-monophonic input detected for {label!r}: overlap found in {scope}. "
            f"First overlap span: [{start}, {end}] with max polyphony {max_polyphony}."
        )

    return result


def _sequential_coordinates(notes, onset_candidates, midi_candidates):
    onset_col = _first_existing_column(notes, onset_candidates)
    midi_col = _first_existing_column(notes, midi_candidates)
    if onset_col is None or midi_col is None:
        raise ValueError("Need onset and MIDI columns for sequential analysis.")
    _validate_sequential_onset(notes, onset_col)
    onset = pd.to_numeric(notes[onset_col], errors="coerce")
    midi = pd.to_numeric(notes[midi_col], errors="coerce")
    return onset_col, onset, midi, np.isfinite(onset) & np.isfinite(midi)


def _prepare_sequential_notes(
    notes: pd.DataFrame,
    *,
    label: str,
    onset_candidates: Sequence[str],
    duration_candidates: Sequence[str],
    midi_candidates: Sequence[str],
    voice_candidates: Sequence[str],
    by_voice: bool,
    require_monophonic: bool,
    include_grace_notes: bool,
    drop_tied_continuations: bool,
    break_on_rest: bool,
    max_gap: Optional[float],
    overlap_tolerance: float,
) -> Tuple[Optional[pd.DataFrame], Optional[str], Optional[float]]:
    onset_col, onset, midi, valid = _sequential_coordinates(notes, onset_candidates, midi_candidates)
    duration_col = _first_valid_duration_column(notes, duration_candidates)
    voice_col = _first_existing_column(notes, voice_candidates) if by_voice else None
    if not math.isfinite(overlap_tolerance) or overlap_tolerance < 0:
        raise ValueError("overlap_tolerance must be finite and non-negative.")
    if max_gap is not None and (not math.isfinite(max_gap) or max_gap < 0):
        raise ValueError("max_gap must be finite and non-negative.")
    gap_limit = 0.0 if max_gap is None and break_on_rest else max_gap
    if gap_limit is not None and duration_col is None:
        raise ValueError("break_on_rest and max_gap require a duration column.")

    work = notes.copy()
    work["_orig_pos"] = np.arange(len(work))
    work["_onset"] = onset
    work["_midi"] = midi
    if not valid.any():
        return None, voice_col, gap_limit
    work = work.loc[valid].copy()

    if require_monophonic:
        if duration_col is None:
            raise ValueError(
                "Could not verify monophony safely because no duration column was found. "
                f"Tried: {list(duration_candidates)}"
            )
        check_monophonic_input(
            work,
            label=label,
            onset_candidates=(onset_col,),
            duration_candidates=(duration_col,),
            voice_candidates=(voice_col,) if voice_col is not None else (),
            by_voice=by_voice,
            raise_on_polyphony=True,
            overlap_tolerance=overlap_tolerance,
        )
    is_grace = pd.Series(False, index=work.index)
    if "grace" in work.columns:
        is_grace = work["grace"].eq(True).fillna(False)
    if duration_col is not None:
        duration = pd.to_numeric(work[duration_col], errors="coerce")
        is_grace |= duration.le(0).fillna(False)
        work["_end"] = work["_onset"] + duration.where(np.isfinite(duration))
    work["_is_not_grace"] = (~is_grace).astype(int)
    if not include_grace_notes:
        work = work.loc[~is_grace]
    if drop_tied_continuations and "tied" in work.columns:
        tied = work["tied"].astype("string").str.strip().str.lower()
        work = work.loc[~tied.isin(_TIED_CONTINUATIONS)]
    return work, voice_col, gap_limit


_TIED_CONTINUATIONS = frozenset({"stop", "both", "continue", "middle", "medial", "terminal", "m", "t"})


def _sequential_note_pairs(
    notes: pd.DataFrame,
    *,
    voice_col: Optional[str],
    gap_limit: Optional[float],
    overlap_tolerance: float,
) -> Tuple[list[float], list[float]]:
    groups = notes.groupby(voice_col, dropna=False, observed=True) if voice_col is not None else [(None, notes)]
    previous: list[float] = []
    following: list[float] = []
    for _, group in groups:
        if len(group) < 2:
            continue
        ordered = group.sort_values(["_onset", "_is_not_grace", "_orig_pos"], kind="mergesort")
        pairs = ordered.assign(_prev_midi=ordered["_midi"].shift()).iloc[1:]
        if gap_limit is not None:
            gaps = ordered["_onset"] - ordered["_end"].shift()
            pairs = pairs.loc[~gaps.iloc[1:].gt(gap_limit + overlap_tolerance).fillna(False)]
        previous.extend(pairs["_prev_midi"].tolist())
        following.extend(pairs["_midi"].tolist())
    return previous, following


def melodic_interval_distribution(
    notes: pd.DataFrame,
    *,
    label: str = "selection",
    onset_candidates: Sequence[str] = ("Global Onset", "Onset", "global_onset", "Local Onset", "local_onset"),
    duration_candidates: Sequence[str] = _SEQUENTIAL_DURATION_COLUMNS,
    midi_candidates: Sequence[str] = ("MIDI", "midi"),
    voice_candidates: Sequence[str] = ("Voice", "voice"),
    by_voice: bool = True,
    require_monophonic: bool = True,
    include_grace_notes: bool = False,
    drop_tied_continuations: bool = True,
    break_on_rest: bool = False,
    max_gap: Optional[float] = None,
    overlap_tolerance: float = 1e-5,
) -> Tuple[pd.DataFrame, pd.Series]:
    """
    Compute melodic interval distribution from successive notes.

    Intervals are measured in semitones between consecutive notes. When
    `by_voice=True` and a matching voice column exists, successive intervals
    are computed separately per voice and pooled into one distribution.

    If `require_monophonic=True`, each analyzed stream must be monophonic.
    This uses `check_monophonic_input(...)` and raises when overlaps are
    detected in the active analysis stream(s). Grace notes and tied continuations
    are excluded by default. Use `break_on_rest` or `max_gap` (in quarter
    lengths) to exclude pairs separated by a gap in sounding duration.
    """
    if notes is None or len(notes) == 0:
        raise ValueError("Empty notes selection.")

    work, voice_col, gap_limit = _prepare_sequential_notes(
        notes,
        label=label,
        onset_candidates=onset_candidates,
        duration_candidates=duration_candidates,
        midi_candidates=midi_candidates,
        voice_candidates=voice_candidates,
        by_voice=by_voice,
        require_monophonic=require_monophonic,
        include_grace_notes=include_grace_notes,
        drop_tied_continuations=drop_tied_continuations,
        break_on_rest=break_on_rest,
        max_gap=max_gap,
        overlap_tolerance=overlap_tolerance,
    )
    if work is None:
        raise ValueError("No valid onset/MIDI rows after filtering.")
    previous, following = _sequential_note_pairs(
        work, voice_col=voice_col, gap_limit=gap_limit, overlap_tolerance=overlap_tolerance,
    )
    intervals = pd.Series(
        [current - prior for prior, current in zip(previous, following)],
        name="interval_semitones",
        dtype=float,
    )

    def label_interval(semitones: float) -> str:
        """
        Map semitone distance to a signed interval label like +M3 or -P8.

        Compound intervals are folded into octaves and keep their direction.
        """
        if semitones == 0:
            return "P1"
        sign = "+" if semitones > 0 else "-"
        distance = abs(semitones)
        n = round(distance)
        if distance != n:
            text = f"{distance:g}"
            if float(text) != distance:
                text = f"{distance:.6f}".rstrip("0").rstrip(".")
            return f"{sign}{text} st"

        base_map = {
            0: ("P", 1),
            1: ("m", 2),
            2: ("M", 2),
            3: ("m", 3),
            4: ("M", 3),
            5: ("P", 4),
            6: ("d", 5),
            7: ("P", 5),
            8: ("m", 6),
            9: ("M", 6),
            10: ("m", 7),
            11: ("M", 7),
        }

        octaves, rem = divmod(n, 12)
        if rem == 0:
            quality, simple_number = ("P", 1)
        else:
            quality, simple_number = base_map.get(rem, (None, None))

        if quality is None or simple_number is None:
            return f"{sign}{n} st"

        interval_number = simple_number + 7 * octaves
        return f"{sign}{quality}{interval_number}"

    if intervals.empty:
        dist_df = pd.DataFrame(
            columns=["interval", "count", "mean_semitones"]
        )
        return dist_df, intervals

    dist_df = (
        intervals.round(6).value_counts(sort=False).sort_index()
        .rename_axis("mean_semitones").rename("count").reset_index()
    )
    dist_df.insert(0, "interval", dist_df["mean_semitones"].map(label_interval))
    dist_df = dist_df[["interval", "count", "mean_semitones"]]

    return dist_df, intervals


def _melodic_interval_distribution_title(normalize: bool) -> str:
    if normalize:
        return "Melodic Interval Distribution (Normalized)"
    return "Melodic Interval Distribution"


def _normalize_melodic_interval_counts(counts_df: pd.DataFrame, normalize: bool) -> pd.DataFrame:
    out = counts_df.copy()
    if normalize:
        out["count_raw"] = out["count"]
        total = float(out["count_raw"].sum())
        if total > 0.0:
            out["count"] = out["count_raw"].astype(float) / total
        else:
            out["count"] = out["count_raw"].astype(float)
    return out


def _sort_melodic_interval_counts(counts_df: pd.DataFrame) -> pd.DataFrame:
    out = counts_df.copy()
    if "mean_semitones" in out.columns:
        return out.sort_values(["mean_semitones", "interval"], kind="mergesort").reset_index(drop=True)
    return out.sort_values(["interval"], kind="mergesort").reset_index(drop=True)


def display_melodic_interval_distribution(
    source_df: pd.DataFrame,
    *more_source_dfs: pd.DataFrame,
    source_labels: Optional[Sequence[str]] = None,
    onset_candidates: Sequence[str] = ("Global Onset", "Onset", "global_onset", "Local Onset", "local_onset"),
    duration_candidates: Sequence[str] = _SEQUENTIAL_DURATION_COLUMNS,
    midi_candidates: Sequence[str] = ("MIDI", "midi"),
    voice_candidates: Sequence[str] = ("Voice", "voice"),
    by_voice: bool = True,
    require_monophonic: bool = True,
    include_grace_notes: bool = False,
    drop_tied_continuations: bool = True,
    break_on_rest: bool = False,
    max_gap: Optional[float] = None,
    overlap_tolerance: float = 1e-5,
    normalize: bool = False,
    backend: str = "plt",
    plot_width: int = 900,
    plot_height: int = 350,
    show_hover: bool = True,
    show_table: bool = True,
    bar_color: Union[str, Sequence[str]] = "#4682B4",
    float_format: Optional[str] = None,
) -> Union[pd.DataFrame, Mapping[str, pd.DataFrame]]:
    """
    Build and display a melodic interval distribution table and plot.

    Single-source calls return one interval distribution DataFrame. Multi-source
    calls return a mapping of source label -> interval distribution DataFrame.
    When `normalize=True`, counts are converted to per-source proportions and
    raw counts are preserved in `count_raw`. Sequential note and gap options
    are forwarded to `melodic_interval_distribution`.
    """
    if not more_source_dfs and not isinstance(source_df, pd.DataFrame):
        if isinstance(source_df, (list, tuple)):
            dfs = list(source_df)
        else:
            dfs = [source_df]
    else:
        dfs = [source_df] + list(more_source_dfs)

    if source_labels is not None:
        labels = list(source_labels)[:len(dfs)]
        if len(labels) < len(dfs):
            labels.extend(_guess_labels_for_dfs(dfs[len(labels):], default_prefix="Source"))
    else:
        labels = _guess_labels_for_dfs(dfs, default_prefix="Source")

    if len(dfs) == 1:
        counts_df, _intervals = melodic_interval_distribution(
            dfs[0],
            label=labels[0],
            onset_candidates=onset_candidates,
            duration_candidates=duration_candidates,
            midi_candidates=midi_candidates,
            voice_candidates=voice_candidates,
            by_voice=bool(by_voice),
            require_monophonic=bool(require_monophonic),
            include_grace_notes=include_grace_notes,
            drop_tied_continuations=drop_tied_continuations,
            break_on_rest=break_on_rest,
            max_gap=max_gap,
            overlap_tolerance=overlap_tolerance,
        )
        counts_df = _normalize_melodic_interval_counts(counts_df, bool(normalize))
        counts_df = _sort_melodic_interval_counts(counts_df)

        if show_table:
            table_df = counts_df[["interval", "count", "mean_semitones"]].copy()
            if normalize and "count_raw" in counts_df.columns:
                table_df.insert(1, "count_raw", counts_df["count_raw"])
                table_df = table_df.rename(columns={"count": "share"})
            table_df = _format_table_for_display(table_df, float_format)
            try:
                ipy_display(table_df.set_index("interval"))
            except Exception:
                print(table_df.set_index("interval"))

        if not isinstance(bar_color, str):
            try:
                bar_color_single = str(list(bar_color)[0])  # type: ignore[arg-type]
            except Exception:
                bar_color_single = "#4682B4"
        else:
            bar_color_single = bar_color

        plot_pitch_distribution(
            counts_df,
            "interval",
            backend=(backend.lower() if isinstance(backend, str) else "plt"),
            plot_width=plot_width,
            plot_height=plot_height,
            show_hover=bool(show_hover),
            bar_color=bar_color_single,
            y_label=("Proportion" if normalize else "Count"),
            title=_melodic_interval_distribution_title(bool(normalize)),
            float_format=float_format,
        )
        return counts_df

    per_source_counts: dict[str, pd.DataFrame] = {}
    category_mean: dict[str, float] = {}

    for df, label in zip(dfs, labels):
        counts_df_i, _intervals_i = melodic_interval_distribution(
            df,
            label=label,
            onset_candidates=onset_candidates,
            duration_candidates=duration_candidates,
            midi_candidates=midi_candidates,
            voice_candidates=voice_candidates,
            by_voice=bool(by_voice),
            require_monophonic=bool(require_monophonic),
            include_grace_notes=include_grace_notes,
            drop_tied_continuations=drop_tied_continuations,
            break_on_rest=break_on_rest,
            max_gap=max_gap,
            overlap_tolerance=overlap_tolerance,
        )
        counts_df_i = _normalize_melodic_interval_counts(counts_df_i, bool(normalize))
        counts_df_i = _sort_melodic_interval_counts(counts_df_i)
        per_source_counts[label] = counts_df_i

        if "mean_semitones" in counts_df_i.columns:
            for row in counts_df_i[["interval", "mean_semitones"]].itertuples(index=False):
                if row[0] not in category_mean:
                    category_mean[str(row[0])] = float(row[1])

        if show_table:
            print(f"=== Melodic Interval Distribution ({label}) ===")
            table_df_i = counts_df_i[["interval", "count", "mean_semitones"]].copy()
            if normalize and "count_raw" in counts_df_i.columns:
                table_df_i.insert(1, "count_raw", counts_df_i["count_raw"])
                table_df_i = table_df_i.rename(columns={"count": "share"})
            table_df_i = _format_table_for_display(table_df_i, float_format)
            try:
                ipy_display(table_df_i.set_index("interval"))
            except Exception:
                print(table_df_i.set_index("interval"))

    if not per_source_counts:
        return {}

    categories = sorted(
        category_mean.keys(),
        key=lambda k: (category_mean.get(k, 0.0), k),
    )

    series_values: list[list[float]] = []
    for label in labels:
        df_i = per_source_counts[label].set_index("interval")["count"]
        series_values.append([float(df_i.get(cat, 0.0)) for cat in categories])

    _plot_multi_bar(
        categories=categories,
        series_values=series_values,
        series_labels=labels,
        title=_melodic_interval_distribution_title(bool(normalize)),
        x_label="interval",
        y_label=("Proportion" if normalize else "Count"),
        backend=(backend.lower() if isinstance(backend, str) else "plt"),
        plot_width=plot_width,
        plot_height=plot_height,
        show_hover=bool(show_hover),
        bar_color=bar_color,
        default_palette=_DEFAULT_PITCH_PALETTE,
        float_format=float_format,
    )

    return per_source_counts


def _transition_normalization_mode(
    normalize: Union[bool, str, None], normalize_rows: Optional[bool],
) -> Union[bool, str, None]:
    if normalize_rows is True:
        return "row"
    if normalize_rows is False:
        return "count"
    return normalize


def _normalize_transition_matrix(mat: pd.DataFrame, mode: Union[bool, str, None]) -> pd.DataFrame:
    if mode is True:
        m = "row"
    elif mode is False or mode is None:
        m = "count"
    else:
        m = str(mode).strip().lower()
    if m in ("count", "counts", "none", ""):
        return mat
    if mat.empty:
        return mat
    if m in ("row", "rows", "rowwise"):
        mat_float = mat.astype(float)
        denom = mat_float.sum(axis=1).astype(float).replace(0.0, float("nan"))
        return mat_float.div(denom, axis=0).fillna(0.0)
    if m in ("column", "columns", "col", "cols", "colwise", "columnwise"):
        mat_float = mat.astype(float)
        denom = mat_float.sum(axis=0).astype(float).replace(0.0, float("nan"))
        return mat_float.div(denom, axis=1).fillna(0.0)
    if m in ("all", "global", "total"):
        mat_float = mat.astype(float)
        total = float(mat_float.values.sum())
        return (mat_float / total) if total > 0 else mat_float * 0.0
    raise ValueError(
        "Unsupported normalize="
        f"{mode!r}. Use False/None/'count', True/'row', 'column', or 'all'."
    )


def build_successive_pitch_transitions(
    notes: pd.DataFrame,
    *,
    label: str = "selection",
    onset_candidates: Sequence[str] = ("Global Onset", "Onset", "global_onset", "Local Onset", "local_onset"),
    duration_candidates: Sequence[str] = _SEQUENTIAL_DURATION_COLUMNS,
    midi_candidates: Sequence[str] = ("MIDI", "midi"),
    voice_candidates: Sequence[str] = ("Voice", "voice"),
    by_voice: bool = True,
    normalize: Union[bool, str, None] = False,
    normalize_rows: Optional[bool] = None,
    require_monophonic: bool = True,
    include_grace_notes: bool = False,
    drop_tied_continuations: bool = True,
    break_on_rest: bool = False,
    max_gap: Optional[float] = None,
    overlap_tolerance: float = 1e-5,
    max_pitches: Optional[int] = None,
) -> dict[str, Any]:
    """Build absolute-pitch and pitch-class bigrams without plotting.

    Parameters
    ----------
    notes : pandas.DataFrame
        Note events with onset and MIDI columns.
    label : str, default "selection"
        Selection label used in monophony errors.
    onset_candidates, duration_candidates, midi_candidates, voice_candidates : sequence of str
        Columns to try, in priority order, for each input field.
    by_voice : bool, default True
        Pair notes within each voice when a voice column is available.
    normalize : bool, str or None, default False
        False, None or "count" returns counts. True or "row" conditions on
        the previous pitch. "column" conditions on the next pitch. "all"
        divides by the total number of transitions. Empty margins stay zero.
    normalize_rows : bool or None, default None
        When supplied, overrides `normalize` with row probabilities (True)
        or counts (False).
    require_monophonic : bool, default True
        Verify each analyzed stream is monophonic, using note durations.
    include_grace_notes : bool, default False
        Include grace notes when forming pairs.
    drop_tied_continuations : bool, default True
        Exclude the continuation and end events of tied notes.
    break_on_rest : bool, default False
        Exclude pairs separated by silence unless `max_gap` allows it.
    max_gap : float or None, default None
        Largest allowed gap in quarter lengths. Requires durations.
    overlap_tolerance : float, default 1e-5
        Tolerance in quarter lengths for gaps and overlaps.
    max_pitches : int or None, default None
        Positive limit on the displayed pitch axes, ranked by incoming plus
        outgoing counts. Slicing follows normalization.

    Returns
    -------
    dict
        `pitch_matrix` and `pc_matrix` use the requested normalization.
        `pitch_counts` and `pc_counts` retain the full integer counts.
        Rows are previous pitches, columns are next pitches, and both axes
        use pitch names. Pitch-class matrices include all twelve classes.
        When no pairs exist, all four matrices are None and
        `transition_count` is zero.
    """
    empty = dict(pitch_matrix=None, pc_matrix=None, pitch_counts=None, pc_counts=None,
                 transition_count=0)
    if notes is None or len(notes) == 0:
        return empty

    work, voice_col, gap_limit = _prepare_sequential_notes(
        notes,
        label=label,
        onset_candidates=onset_candidates,
        duration_candidates=duration_candidates,
        midi_candidates=midi_candidates,
        voice_candidates=voice_candidates,
        by_voice=by_voice,
        require_monophonic=require_monophonic,
        include_grace_notes=include_grace_notes,
        drop_tied_continuations=drop_tied_continuations,
        break_on_rest=break_on_rest,
        max_gap=max_gap,
        overlap_tolerance=overlap_tolerance,
    )
    if work is None:
        return empty
    previous, following = _sequential_note_pairs(
        work, voice_col=voice_col, gap_limit=gap_limit, overlap_tolerance=overlap_tolerance,
    )
    if not previous:
        return empty

    prev_m = pd.Series(previous).round().astype(int)
    next_m = pd.Series(following).round().astype(int)
    midis = sorted(set(prev_m) | set(next_m))
    pitches = [midi_to_name(midi) or str(midi) for midi in midis]
    pitch_counts = pd.crosstab(prev_m, next_m).reindex(index=midis, columns=midis, fill_value=0)
    pitch_counts.index = pitches
    pitch_counts.columns = pitches

    pc_counts = pd.crosstab(prev_m % 12, next_m % 12).reindex(
        index=range(12), columns=range(12), fill_value=0,
    )
    pc_counts.index = _PC_TO_NOTE
    pc_counts.columns = _PC_TO_NOTE

    mode = _transition_normalization_mode(normalize, normalize_rows)
    pitch_matrix = _normalize_transition_matrix(pitch_counts, mode)
    pc_matrix = _normalize_transition_matrix(pc_counts, mode)
    if max_pitches is not None:
        try:
            k = int(max_pitches)
        except (TypeError, ValueError, OverflowError):
            k = 0
        if k > 0:
            frequency = pitch_counts.sum(axis=0) + pitch_counts.sum(axis=1)
            keep = frequency.sort_values(ascending=False, kind="stable").head(k).index
            keep = pitch_counts.index[pitch_counts.index.isin(keep)]
            pitch_matrix = pitch_matrix.loc[keep, keep]

    return dict(pitch_matrix=pitch_matrix, pc_matrix=pc_matrix, pitch_counts=pitch_counts,
                pc_counts=pc_counts, transition_count=len(previous))


def display_successive_pitch_transition_heatmaps(
    source: Union[pd.DataFrame, Sequence[pd.DataFrame]],
    *,
    source_labels: Optional[Sequence[str]] = None,
    onset_candidates: Sequence[str] = ("Global Onset", "Onset", "global_onset", "Local Onset", "local_onset"),
    duration_candidates: Sequence[str] = _SEQUENTIAL_DURATION_COLUMNS,
    midi_candidates: Sequence[str] = ("MIDI", "midi"),
    voice_candidates: Sequence[str] = ("Voice", "voice"),
    by_voice: bool = True,
    normalize: Union[bool, str, None] = False,  # False/'count' | True/'row' | 'column' | 'all'
    normalize_rows: Optional[bool] = None,
    require_monophonic: bool = True,
    include_grace_notes: bool = False,
    drop_tied_continuations: bool = True,
    break_on_rest: bool = False,
    max_gap: Optional[float] = None,
    overlap_tolerance: float = 1e-5,
    max_pitches: Optional[int] = None,
    backend: str = "bokeh",
    plot_width: int = 1000,
    plot_height_pitch: int = 700,
    plot_height_pc: int = 450,
    show_hover: bool = True,
    show_table: bool = True,
    float_format: Optional[str] = None,
):
    """
    Build and visualize successive-pitch transition matrices (bigram heatmaps):
    - absolute pitch (by MIDI -> rendered as pitch labels like C#4)
    - pitch class (0..11)

    The matrix is: rows = previous, cols = next.

    normalize:
      Primary normalization control:
      - `False`, `None`, or 'count': raw counts (no normalization)
      - `True` or 'row': row-normalized probabilities (P(next | prev))
      - 'column': column-normalized probabilities (P(prev | next))
      - 'all': global-normalized probabilities over the full heatmap
      Default is `False` (raw counts).
    normalize_rows:
      Backwards-compatible boolean alias.
      - `True` forces row-normalized probabilities.
      - `False` forces raw counts.
      - `None` leaves `normalize` unchanged.
      If provided, this takes precedence over `normalize`.
    require_monophonic:
      If True, validate that each analyzed stream is monophonic before
      building bigrams. When `by_voice=True` and a voice column exists,
      the check is applied separately per voice; overlaps across different
      voices are then allowed. If no duration column is available, the
      function raises because monophony cannot be verified safely.
    include_grace_notes, drop_tied_continuations, break_on_rest, max_gap, overlap_tolerance:
      These options have the same meaning as in `melodic_interval_distribution`.
    max_pitches:
      Limit the pitch axes by transition frequency after normalization.
    float_format:
      Optional Python-style float format for displayed values, e.g. '.3f'.
      Shorthand like '3f' is also accepted and treated as '.3f'.
    """

    def _as_df_list(src: Union[pd.DataFrame, Sequence[pd.DataFrame]]) -> list[pd.DataFrame]:
        if isinstance(src, pd.DataFrame):
            return [src]
        return [df for df in src]

    def _bokeh_heatmap(
        mat: pd.DataFrame,
        *,
        title: str,
        x_label: str,
        y_label: str,
        plot_width_: int,
        plot_height_: int,
        show_hover_: bool,
        float_format_: Optional[str],
    ):
        from bokeh.plotting import figure, show
        from bokeh.io import output_notebook
        from bokeh.models import (
            ColumnDataSource,
            HoverTool,
            LinearColorMapper,
            ColorBar,
            BasicTicker,
            NumeralTickFormatter,
        )
        from bokeh.palettes import Viridis256

        output_notebook()

        if mat is None or mat.empty:
            print(f"{title}: empty matrix -> nothing to plot.")
            return None

        xs = [str(c) for c in mat.columns.tolist()]
        ys = [str(r) for r in mat.index.tolist()]

        df_long = (
            mat.stack()
            .rename("value")
            .reset_index()
            .rename(columns={"level_0": "prev", "level_1": "next"})
        )
        df_long["prev"] = df_long["prev"].astype(str)
        df_long["next"] = df_long["next"].astype(str)
        raw_counts = pd.api.types.is_integer_dtype(df_long["value"])
        if not raw_counts and _coerce_float_format(float_format_) is not None:
            df_long["value_display"] = df_long["value"].map(
                lambda v: _format_number_for_display(v, float_format_)
            )

        vmin = float(df_long["value"].min()) if len(df_long) else 0.0
        vmax = float(df_long["value"].max()) if len(df_long) else 0.0
        if vmax == vmin:
            vmax = vmin + 1e-12

        mapper = LinearColorMapper(palette=Viridis256, low=vmin, high=vmax)

        p = figure(
            title=title,
            x_range=xs,
            y_range=ys,
            height=plot_height_,
            width=plot_width_,
            toolbar_location="right",
            x_axis_label=x_label,
            y_axis_label=y_label,
        )
        src = ColumnDataSource(df_long)
        r = p.rect(
            x="next",
            y="prev",
            width=1,
            height=1,
            source=src,
            line_color=None,
            fill_color={"field": "value", "transform": mapper},
        )

        if show_hover_:
            p.add_tools(
                HoverTool(
                    renderers=[r],
                    tooltips=[
                        ("prev", "@prev"),
                        ("next", "@next"),
                        (
                            "value",
                            "@value" if raw_counts else
                            ("@value_display" if "value_display" in df_long else "@value{0.000}"),
                        ),
                    ],
                )
            )

        p.xaxis.major_label_orientation = 1.0
        p.xgrid.grid_line_color = None
        p.ygrid.grid_line_color = None

        color_bar = ColorBar(
            color_mapper=mapper,
            ticker=BasicTicker(desired_num_ticks=10),
            location=(0, 0),
        )
        bokeh_tick_format = "0" if raw_counts else _bokeh_tick_format_from_float_format(float_format_)
        if bokeh_tick_format is not None:
            color_bar.formatter = NumeralTickFormatter(format=bokeh_tick_format)
        p.add_layout(color_bar, "right")
        show(p)
        return p

    def _plt_heatmap(
        mat: pd.DataFrame,
        *,
        title: str,
        x_label: str,
        y_label: str,
        plot_width_: int,
        plot_height_: int,
        float_format_: Optional[str],
    ):
        import matplotlib.pyplot as plt
        import numpy as np
        from matplotlib.ticker import FuncFormatter

        if mat is None or mat.empty:
            print(f"{title}: empty matrix -> nothing to plot.")
            return None

        fig, ax = plt.subplots(figsize=(plot_width_ / 100.0, plot_height_ / 100.0))
        data = mat.to_numpy(dtype=float)
        im = ax.imshow(data, aspect="auto", origin="lower", cmap="viridis")

        ax.set_title(title)
        ax.set_xlabel(x_label)
        ax.set_ylabel(y_label)

        ax.set_xticks(np.arange(len(mat.columns)))
        ax.set_xticklabels([str(c) for c in mat.columns], rotation=90)
        ax.set_yticks(np.arange(len(mat.index)))
        ax.set_yticklabels([str(r) for r in mat.index])

        cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        if _coerce_float_format(float_format_) is not None:
            cbar.ax.yaxis.set_major_formatter(
                FuncFormatter(lambda v, _pos: _format_number_for_display(v, float_format_))
            )
        plt.tight_layout()
        plt.show()
        return fig

    dfs = _as_df_list(source)
    if source_labels is not None:
        labels = list(source_labels)[:len(dfs)]
        if len(labels) < len(dfs):
            labels.extend(_guess_labels_for_dfs(dfs[len(labels):], default_prefix="Source"))
    else:
        labels = _guess_labels_for_dfs(dfs, default_prefix="Source")
    backend_opt = (backend or "bokeh").strip().lower()
    normalize_mode = _transition_normalization_mode(normalize, normalize_rows)

    outputs: list[dict[str, Any]] = []

    for df, lbl in zip(dfs, labels):
        transitions = build_successive_pitch_transitions(
            df,
            label=lbl,
            onset_candidates=onset_candidates,
            duration_candidates=duration_candidates,
            midi_candidates=midi_candidates,
            voice_candidates=voice_candidates,
            by_voice=by_voice,
            normalize=normalize_mode,
            require_monophonic=require_monophonic,
            include_grace_notes=include_grace_notes,
            drop_tied_continuations=drop_tied_continuations,
            break_on_rest=break_on_rest,
            max_gap=max_gap,
            overlap_tolerance=overlap_tolerance,
            max_pitches=max_pitches,
        )
        mat_pitch_named, mat_pc_named = transitions["pitch_matrix"], transitions["pc_matrix"]
        if mat_pitch_named is None:
            print(f"=== Successive Pitch Transitions ({lbl}) ===")
            if df is None or len(df) == 0:
                print("Empty selection -> nothing to analyze.")
            elif not _sequential_coordinates(df, onset_candidates, midi_candidates)[-1].any():
                print("No valid onset/MIDI rows after filtering.")
            else:
                print("Not enough notes to form successive transitions.")
            outputs.append({"label": lbl, "pitch_matrix": None, "pc_matrix": None})
            continue

        print(f"=== Successive Pitch Transitions ({lbl}) ===")
        if show_table:
            print("Absolute pitch transition matrix (rows=prev, cols=next):")
            ipy_display(_format_table_for_display(mat_pitch_named, float_format))
            print("Pitch-class transition matrix (rows=prev, cols=next):")
            ipy_display(_format_table_for_display(mat_pc_named, float_format))

        if normalize_mode is True:
            norm_tag = "row"
        elif normalize_mode is False or normalize_mode is None:
            norm_tag = "count"
        else:
            norm_tag = str(normalize_mode).strip().lower() or "count"
        pitch_title = f"Successive pitch transitions — {lbl} ({norm_tag})"
        pc_title = f"Successive pitch-class transitions — {lbl} ({norm_tag})"

        if backend_opt == "plt":
            _plt_heatmap(
                mat_pitch_named,
                title=pitch_title,
                x_label="Next pitch",
                y_label="Previous pitch",
                plot_width_=plot_width,
                plot_height_=plot_height_pitch,
                float_format_=float_format,
            )
            _plt_heatmap(
                mat_pc_named,
                title=pc_title,
                x_label="Next pitch class",
                y_label="Previous pitch class",
                plot_width_=plot_width,
                plot_height_=plot_height_pc,
                float_format_=float_format,
            )
        elif backend_opt == "bokeh":
            _bokeh_heatmap(
                mat_pitch_named,
                title=pitch_title,
                x_label="Next pitch",
                y_label="Previous pitch",
                plot_width_=plot_width,
                plot_height_=plot_height_pitch,
                show_hover_=bool(show_hover),
                float_format_=float_format,
            )
            _bokeh_heatmap(
                mat_pc_named,
                title=pc_title,
                x_label="Next pitch class",
                y_label="Previous pitch class",
                plot_width_=plot_width,
                plot_height_=plot_height_pc,
                show_hover_=bool(show_hover),
                float_format_=float_format,
            )
        elif backend_opt == "none":
            pass
        else:
            raise ValueError(f"Unsupported plotting backend: {backend}. Use 'plt', 'bokeh', or 'none'.")

        outputs.append({"label": lbl, "pitch_matrix": mat_pitch_named, "pc_matrix": mat_pc_named})

    return outputs


# --------------------------------------------------------------------
# Onset-position-within-measure histogram
# --------------------------------------------------------------------

_ONSET_DEFAULT_BAR_COLOR: Tuple[str, ...] = ('#4682B4', '#adf542')

_ONSET_PICKUP_TYPES = frozenset({'upbeat', 'pickup', 'anacrusis'})
_ONSET_NONCONFORMING_METCON = frozenset({'false', '0', 'no'})
_ONSET_CONFORMING_METCON = frozenset({'true', '1', 'yes'})
_ONSET_TOLERANCE = 1e-6
_UNKNOWN_SPAN_KEY = -1.0

_ONSET_COUNTS_COLUMNS = (
    'source',
    'meter_group',
    'time_signature_info',
    'measure_count',
    'total_distance_quarters',
    'measure_start_source',
    'measure_span_quarters',
    'measure_handling',
    'onset_within_measure',
    'count_raw',
    'share',
    'count',
)


def _onset_clean_meta(value: Any) -> str:
    if value is None:
        return ''
    try:
        if pd.isna(value):
            return ''
    except Exception:
        pass
    return str(value).strip().lower()


def _format_onset_bin_label(value: float) -> str:
    label = f'{value:.6f}'.rstrip('0').rstrip('.')
    return '0' if label == '-0' else label


def _onset_meter_label(span: float, float_format: Optional[str]) -> str:
    span = float(span)
    if not math.isfinite(span) or span == _UNKNOWN_SPAN_KEY:
        return 'unknown meter span'
    ql_text = (
        _format_number_for_display(span, float_format)
        if _coerce_float_format(float_format) is not None
        else _format_onset_bin_label(span)
    )
    if span == 3.0:
        return f'~3/4 or 6/8 ({ql_text} quarter lengths)'
    if span > 0 and span.is_integer():
        return f'~{int(span)}/4 ({ql_text} quarter lengths)'
    eighths = span * 2.0
    if eighths > 0 and eighths.is_integer():
        return f'~{int(eighths)}/8 ({ql_text} quarter lengths)'
    return f'{ql_text} quarter lengths'


def _onset_meter_labels(spans: Sequence[float], float_format: Optional[str]) -> dict[float, str]:
    labels = {span: _onset_meter_label(span, float_format) for span in spans}
    repeated = pd.Series(list(labels.values()), dtype='object').duplicated(keep=False)
    for span, duplicate in zip(labels, repeated):
        if duplicate:
            labels[span] = _onset_meter_label(span, None)
    return labels


def _onset_regular_span(spans: Sequence[Any]) -> float:
    clean = pd.Series([
        round(float(span), 6)
        for span in spans
        if pd.notna(span) and math.isfinite(float(span)) and span > 0
    ])
    if clean.empty:
        return float('nan')
    return float(clean.value_counts().idxmax())


def _onset_positive_min_step(values: Sequence[Any]) -> float:
    clean = sorted({round(float(v), 6) for v in values if pd.notna(v)})
    if len(clean) < 2:
        return float('nan')
    diffs = [round(b - a, 6) for a, b in zip(clean, clean[1:]) if b - a > 1e-6]
    return min(diffs) if diffs else float('nan')


def _onset_source_end(reference_df: pd.DataFrame, events_df: Optional[pd.DataFrame]) -> float:
    ends = []
    for frame, positive_only in ((reference_df, False), (events_df, True)):
        if frame is None or frame.empty:
            continue
        if positive_only and 'type' in frame.columns:
            # Measure rows describe meter and ties/slurs describe attachments.
            # Their nominal lengths can extend past the actual timed score.
            event_type = frame['type'].astype('string').str.strip().str.lower()
            timed_types = {'note', 'chord', 'rest', 'mrest', 'multirest', 'space', 'mspace'}
            frame = frame[event_type.isin(timed_types) | event_type.isna() | event_type.eq('')]
        global_col = _first_existing_column(frame, ('Global Onset', 'global_onset', 'Onset'))
        if global_col is None:
            continue
        onset = pd.to_numeric(frame[global_col], errors='coerce')
        if positive_only:
            duration_col = _first_existing_column(frame, ('Duration', 'duration'))
        else:
            duration_col = _first_valid_duration_column(frame, _SEQUENTIAL_DURATION_COLUMNS)
        if duration_col is not None:
            duration = pd.to_numeric(frame[duration_col], errors='coerce')
            valid_duration = np.isfinite(duration) & (duration > 0)
            if positive_only:
                onset = onset[valid_duration] + duration[valid_duration]
            else:
                onset = onset + duration.where(valid_duration, 0)
        elif positive_only:
            continue
        ends.append(onset[np.isfinite(onset)].max())
    return float(pd.Series(ends, dtype=float).max())


def _onset_fallback_measure_starts(reference_df: Optional[pd.DataFrame]) -> list[float]:
    if reference_df is None:
        return []
    measure_col = _first_existing_column(reference_df, ['Measure', 'measure'])
    global_col = _first_existing_column(reference_df, ['Global Onset', 'global_onset', 'Onset'])
    if measure_col is None or global_col is None:
        return []
    onsets = pd.to_numeric(reference_df[global_col], errors='coerce')
    ref = pd.DataFrame({'measure': reference_df[measure_col], 'onset': onsets})
    ref = ref[np.isfinite(ref['onset'])]
    first_onset = ref.groupby('measure', sort=False, observed=True)['onset'].min().sort_values()
    local_col = _first_existing_column(reference_df, ['Local Onset', 'local_onset'])
    if local_col is not None:
        local = pd.to_numeric(reference_df[local_col], errors='coerce')
        valid_local = np.isfinite(local) & (local >= 0) & (onsets >= 0)
        adjusted = (onsets - local).where(valid_local)
        inferred = adjusted.groupby(reference_df[measure_col], sort=False, observed=True).min()
        inferred = inferred.reindex(first_onset.index)
        previous = first_onset.shift(fill_value=-np.inf)
        use_inferred = (first_onset >= 0) & (inferred > previous) & (inferred <= first_onset)
        first_onset = first_onset.where(~use_inferred, inferred)
    return sorted(first_onset.round(6).unique().tolist())


def _onset_resolve_measure_starts(
    reference_df: Optional[pd.DataFrame],
    measure_offsets: Optional[Sequence[Any]],
) -> Tuple[list[float], str]:
    if measure_offsets is not None:
        clean: list[float] = []
        for value in measure_offsets:
            try:
                v = float(value)
            except Exception:
                continue
            if np.isfinite(v):
                clean.append(round(v, 6))
        if clean:
            return sorted(set(clean)), 'measure_offsets'
    fallback = _onset_fallback_measure_starts(reference_df)
    if fallback:
        return fallback, 'first_onset_per_measure'
    return [], 'unavailable'


def _onset_metadata_by_measure_start(
    events_df: Optional[pd.DataFrame],
    use_measure_metadata: bool,
) -> dict:
    if not use_measure_metadata or events_df is None or not isinstance(events_df, pd.DataFrame):
        return {}
    required = {'type', 'Global Onset'}
    if not required.issubset(set(events_df.columns)):
        return {}
    measures = events_df[events_df['type'].astype(str).str.lower() == 'measure'].copy()
    if measures.empty:
        return {}
    measures['_measure_start_key'] = pd.to_numeric(measures['Global Onset'], errors='coerce').round(6)
    measures = measures.dropna(subset=['_measure_start_key'])
    metadata: dict[float, dict[str, Any]] = {}
    for _, row in measures.iterrows():
        key = float(row['_measure_start_key'])
        earlier_metcon = _onset_clean_meta(metadata.get(key, {}).get('measure_metcon'))
        current_metcon = _onset_clean_meta(row.get('measure_metcon'))
        if earlier_metcon in _ONSET_CONFORMING_METCON and current_metcon not in _ONSET_CONFORMING_METCON:
            continue
        metadata[key] = {
            'measure_type': row.get('measure_type', pd.NA),
            'measure_metcon': row.get('measure_metcon', pd.NA),
            'measure_join': row.get('measure_join', pd.NA),
            'measure_n': row.get('measure_n', pd.NA),
        }
    return metadata


def _onset_classify_measure(
    row: Mapping[str, Any],
    regular_span: float,
    spans: np.ndarray,
    edge_mode: str,
    use_measure_metadata: bool,
) -> str:
    span = row.get('measure_span_quarters', float('nan'))
    measure_type = _onset_clean_meta(row.get('measure_type'))
    metcon = _onset_clean_meta(row.get('measure_metcon'))
    measure_index = int(row.get('inferred_measure_index'))
    is_short = pd.notna(span) and pd.notna(regular_span) and float(span) < float(regular_span) - _ONSET_TOLERANCE
    is_nonconforming = metcon in _ONSET_NONCONFORMING_METCON
    is_pickup_type = measure_type in _ONSET_PICKUP_TYPES

    if not is_short or (use_measure_metadata and metcon in _ONSET_CONFORMING_METCON):
        return 'regular'
    if measure_index == 1:
        explicit_pickup = use_measure_metadata and (is_pickup_type or is_nonconforming)
        if edge_mode == 'merge_to_regular':
            if explicit_pickup:
                return 'pickup_right_aligned'
            if len(spans) >= 2 and math.isfinite(spans[1]) and span < spans[1] - _ONSET_TOLERANCE:
                return 'pickup_right_aligned_inferred'
            return 'regular'
        return 'pickup_split_as_meter' if explicit_pickup else 'regular'
    if measure_index == len(spans):
        explicit_final = use_measure_metadata and is_nonconforming
        if edge_mode == 'merge_to_regular':
            if explicit_final:
                return 'incomplete_final_left_aligned'
            if len(spans) >= 2 and math.isfinite(spans[-2]) and span < spans[-2] - _ONSET_TOLERANCE:
                return 'incomplete_final_left_aligned_inferred'
            return 'regular'
        return 'incomplete_final_split_as_meter' if explicit_final else 'regular'
    return 'short_internal_split_as_meter'


def _onset_packed_measure_slices(
    spans: np.ndarray, regular_span: float, all_nonconforming: bool,
) -> Iterator[slice]:
    lower = regular_span - _ONSET_TOLERANCE
    upper = regular_span + _ONSET_TOLERANCE
    total = math.fsum(spans)
    if lower <= total <= upper:
        yield slice(0, len(spans))
        return
    uniform = spans.max() <= spans.min() + _ONSET_TOLERANCE
    if total < lower or (uniform and not all_nonconforming):
        return

    # A sliding window finds consecutive exact sub-runs. Once one is packed,
    # start a new window so each split measure keeps its own downbeat.
    start = 0
    span_sum = 0.0
    for end, span in enumerate(spans):
        span_sum += span
        while span_sum > upper and start < end:
            span_sum -= spans[start]
            start += 1
        if start < end and lower <= span_sum <= upper:
            yield slice(start, end + 1)
            start = end + 1
            span_sum = 0.0


def _onset_measure_table(
    starts: np.ndarray,
    spans: np.ndarray,
    metadata: Mapping[float, Mapping[str, Any]],
    regular_span: float,
    edge_mode: str,
    use_measure_metadata: bool,
) -> pd.DataFrame:
    spans = spans.round(6)
    measures = pd.DataFrame({
        'inferred_measure_index': np.arange(1, len(starts) + 1),
        'inferred_measure_start': starts,
        'measure_span_quarters': spans,
    })
    for name in ('measure_type', 'measure_metcon', 'measure_join', 'measure_n'):
        measures[name] = [metadata.get(start, {}).get(name, pd.NA) for start in starts]
    measures['measure_handling'] = measures.apply(
        lambda row: _onset_classify_measure(row, regular_span, spans, edge_mode, use_measure_metadata),
        axis=1,
    )
    measures['onset_offset'] = 0.0
    measures['display_span_quarters'] = measures['measure_span_quarters']
    if edge_mode != 'merge_to_regular' or not math.isfinite(regular_span):
        return measures

    # Keep contiguous bars in a regular opening or closing meter section,
    # even when another meter is more common across the score.
    handling = measures['measure_handling']
    opening = np.logical_and.accumulate(np.isclose(spans, spans[0], atol=_ONSET_TOLERANCE, rtol=0))
    closing = np.logical_and.accumulate(np.isclose(spans[::-1], spans[-1], atol=_ONSET_TOLERANCE, rtol=0))[::-1]
    edge_section = (opening & (handling.iat[0] == 'regular')) | (closing & (handling.iat[-1] == 'regular'))
    measures.loc[edge_section & handling.eq('short_internal_split_as_meter'), 'measure_handling'] = 'regular'

    # Check every remaining run of short internal bars. A conforming bar
    # rules out packing that run, including all its neighbors.
    short = (measures['measure_span_quarters'] < regular_span - _ONSET_TOLERANCE) & ~edge_section
    short.iloc[[0, -1]] = False
    metcon = measures['measure_metcon'].map(_onset_clean_meta)
    runs = short.ne(short.shift(fill_value=False)).cumsum()
    for _, run in measures.loc[short].groupby(runs[short]):
        run_metcon = metcon.loc[run.index]
        if len(run) < 2 or (use_measure_metadata and run_metcon.isin(_ONSET_CONFORMING_METCON).any()):
            continue
        all_nonconforming = use_measure_metadata and run_metcon.isin(_ONSET_NONCONFORMING_METCON).all()
        run_spans = run['measure_span_quarters']
        for packed in _onset_packed_measure_slices(run_spans.to_numpy(), regular_span, all_nonconforming):
            packed_spans = run_spans.iloc[packed]
            measures.loc[packed_spans.index, 'measure_handling'] = 'short_internal_merged'
            measures.loc[packed_spans.index, 'onset_offset'] = packed_spans.cumsum() - packed_spans

    handling = measures['measure_handling']
    pickup = handling.str.startswith('pickup_right_aligned')
    measures.loc[pickup, 'onset_offset'] = regular_span - measures.loc[pickup, 'measure_span_quarters']
    align = pickup | handling.str.startswith('incomplete_final_left_aligned') | handling.eq('short_internal_merged')
    unknown_final = measures['measure_span_quarters'].isna()
    measures.loc[align | unknown_final, 'display_span_quarters'] = regular_span
    return measures


def _onset_multi_meter_warning(label: str, meter_groups: Sequence[str]) -> Optional[str]:
    if len(meter_groups) <= 1:
        return None
    return (
        f"Warning: {label!r} contains multiple inferred measure spans/time signatures after "
        f"metadata handling: {', '.join(meter_groups)}. "
        'Histograms will be drawn separately by time signature.'
    )


def build_onset_position_counts(
    df: pd.DataFrame,
    *,
    label: str = 'Source',
    reference_df: Optional[pd.DataFrame] = None,
    events_df: Optional[pd.DataFrame] = None,
    measure_offsets: Optional[Sequence[Any]] = None,
    bin_size: float = 0.25,
    normalize: bool = True,
    edge_measure_mode: str = 'merge_to_regular',
    use_measure_metadata: bool = True,
    float_format: Optional[str] = None,
) -> Tuple[pd.DataFrame, dict]:
    """Compute an onset-within-measure histogram for a single source.

    Parameters
    ----------
    df : pandas.DataFrame
        Notes/pitches DataFrame (must contain a `Global Onset` column).
    label : str
        Label used to identify the source in the returned counts table.
    reference_df : pandas.DataFrame, optional
        Full source DataFrame used as a reference for measure-start fallback
        and total distance, including the final note's logical duration when
        available. Defaults to `df`.
    events_df : pandas.DataFrame, optional
        Events DataFrame containing `type='measure'` rows with `measure_type`,
        `measure_metcon`, `measure_join`, `measure_n` metadata. Used when
        `use_measure_metadata` is True.
    measure_offsets : sequence of float, optional
        Pre-parsed barline offsets (e.g. `result['measure_offsets']`). Preferred
        over inferring measure starts from the DataFrame.
    bin_size : float
        Rhythmic grid in quarter lengths (e.g. 0.25 for sixteenth notes).
    normalize : bool
        When True the `count` column holds proportions per (source, meter_group).
    edge_measure_mode : {'merge_to_regular', 'split_by_span'}
        With `merge_to_regular`, pickups are right-aligned and incomplete
        final measures are left-aligned. Without metadata a short edge bar
        must also be shorter than its neighbor to qualify. Consecutive short
        internal bars can be packed into one or more regular measures when
        their spans sum exactly to the regular span and the run has no
        explicitly conforming bars.
    use_measure_metadata : bool
        When True, MEI measure metadata in `events_df` is consulted to detect
        pickups and incomplete final measures, and to preserve conforming bars.
        Positive durations of timed notes, chords, rests and spaces also
        contribute to the source end.
    float_format : str or None
        Optional Python-style float format for the meter group label.

    Returns
    -------
    counts : pandas.DataFrame
        Long-form histogram with one row per (meter_group, onset_within_measure).
    summary : dict
        Diagnostic summary with measure-start source, regular span, warnings,
        and a per-measure debug DataFrame.
    """
    tol = _ONSET_TOLERANCE
    try:
        step = float(bin_size)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("bin_size must be finite and positive.") from None
    if isinstance(bin_size, (bool, np.bool_)) or not math.isfinite(step) or step <= 0:
        raise ValueError("bin_size must be finite and positive.")

    edge_mode = str(edge_measure_mode).strip().lower()
    if edge_mode not in {'merge_to_regular', 'split_by_span'}:
        raise ValueError("edge_measure_mode must be 'merge_to_regular' or 'split_by_span'.")

    global_col = _first_existing_column(df, ['Global Onset', 'global_onset', 'Onset'])
    if global_col is None:
        raise ValueError(f'{label}: no Global Onset column found.')

    if reference_df is None:
        reference_df = df
    starts, start_source = _onset_resolve_measure_starts(reference_df, measure_offsets)
    if not starts:
        raise ValueError(f'{label}: could not determine measure starts.')

    starts_arr = np.array(starts, dtype=float)
    source_end = _onset_source_end(reference_df, events_df)
    source_distance = round(source_end - starts_arr[0], 6)
    final_span = source_end - starts_arr[-1] if source_end > starts_arr[-1] + tol else np.nan
    spans_arr = np.append(np.diff(starts_arr), final_span)
    regular_span = _onset_regular_span(spans_arr)
    measures = _onset_measure_table(
        starts_arr, spans_arr, _onset_metadata_by_measure_start(events_df, use_measure_metadata),
        regular_span, edge_mode, use_measure_metadata,
    )

    empty = pd.DataFrame(columns=list(_ONSET_COUNTS_COLUMNS))
    onset_values = pd.to_numeric(df[global_col], errors='coerce').to_numpy(dtype=float)
    measure_idx = np.searchsorted(starts_arr, onset_values + tol, side='right') - 1
    valid = np.isfinite(onset_values) & (measure_idx >= 0)
    if not valid.any():
        return empty, {}

    measure_idx = measure_idx[valid]
    work = measures.iloc[measure_idx].reset_index(drop=True)
    raw = onset_values[valid] - starts_arr[measure_idx]
    raw[(raw >= -tol) & (raw < 0)] = 0.0
    work['onset_within_measure_raw'] = raw + work['onset_offset']

    smallest_onset_step = _onset_positive_min_step(work['onset_within_measure_raw'])
    bin_warning: Optional[str] = None
    if pd.notna(smallest_onset_step) and step > float(smallest_onset_step) + 1e-9:
        bin_warning = (
            f"Warning: bin_size={step:g} is coarser than the smallest detected "
            f"onset-position step in {label!r} ({smallest_onset_step:g}). Some positions will be merged."
        )

    raw = work['onset_within_measure_raw']
    # Steps below this precision cannot produce distinct six-decimal bins.
    quantized = ((raw / step).round() * step).round(6) if step >= 1e-9 else raw.round(6)
    effective_span = work['display_span_quarters']
    at_end = np.isfinite(effective_span) & (effective_span > 0) & (quantized >= effective_span - tol)

    def last_bin(span: float) -> float:
        if step >= 1e-9:
            clamped = round(math.floor((span - 1e-9) / step) * step, 6)
            if clamped < span:
                return max(0.0, clamped)
        # Very fine steps can round that last grid point back to the boundary.
        return max(0.0, round(span - tol, 6))

    quantized.loc[at_end] = effective_span[at_end].map(last_bin)
    work['onset_within_measure'] = quantized.mask(quantized == 0, 0.0)
    work['span_key'] = effective_span.round(6).fillna(_UNKNOWN_SPAN_KEY)
    meter_labels = _onset_meter_labels(work['span_key'].unique(), float_format)
    represented_meter_groups = list(meter_labels.values())
    multi_meter_warning = _onset_multi_meter_warning(label, represented_meter_groups)

    measure_debug = (
        work.groupby('inferred_measure_index', dropna=False)
        .agg(
            measure_start=('inferred_measure_start', 'first'),
            measure_span_quarters=('measure_span_quarters', 'first'),
            display_span_quarters=('display_span_quarters', 'first'),
            measure_handling=('measure_handling', 'first'),
            measure_type=('measure_type', 'first'),
            measure_metcon=('measure_metcon', 'first'),
            measure_join=('measure_join', 'first'),
            measure_n=('measure_n', 'first'),
            first_onset_within_measure=('onset_within_measure', 'min'),
            last_onset_within_measure=('onset_within_measure', 'max'),
            onset_count=('onset_within_measure', 'size'),
        )
        .reset_index()
    )

    metadata_hits = int(
        work[['measure_type', 'measure_metcon', 'measure_join', 'measure_n']]
        .notna()
        .any(axis=1)
        .sum()
    )

    counts = (
        work.groupby(['span_key', 'onset_within_measure'])
        .size()
        .rename('count_raw')
        .reset_index()
    )
    counts['source'] = label
    counts['meter_group'] = counts['span_key'].map(meter_labels)
    counts['time_signature_info'] = counts['meter_group']
    counts['total_distance_quarters'] = source_distance
    counts['measure_start_source'] = start_source
    meter = work.groupby('span_key')
    counts['measure_count'] = counts['span_key'].map(meter['inferred_measure_index'].nunique())
    counts['measure_span_quarters'] = counts['span_key'].mask(counts['span_key'] == _UNKNOWN_SPAN_KEY)
    handling = meter['measure_handling'].agg(lambda values: ', '.join(sorted(set(values))))
    counts['measure_handling'] = counts['span_key'].map(handling)
    counts['share'] = counts['count_raw'] / counts.groupby('span_key')['count_raw'].transform('sum')
    counts['count'] = counts['share'] if normalize else counts['count_raw']
    counts = counts[list(_ONSET_COUNTS_COLUMNS)].sort_values(['meter_group', 'onset_within_measure']).reset_index(drop=True)

    measure_metadata_rows = 0
    if events_df is not None and isinstance(events_df, pd.DataFrame):
        type_series = events_df.get('type', pd.Series(dtype=object))
        measure_metadata_rows = int((type_series.astype(str).str.lower() == 'measure').sum())

    summary = {
        'label': label,
        'measure_start_source': start_source,
        'total_distance_quarters': source_distance,
        'meter_groups': represented_meter_groups,
        'smallest_onset_step': smallest_onset_step,
        'regular_span_quarters': regular_span,
        'measure_metadata_rows': measure_metadata_rows,
        'measure_metadata_note_hits': metadata_hits,
        'measure_handling': sorted({str(v) for v in work['measure_handling'].dropna().tolist()}),
        'edge_measure_mode': edge_mode,
        'bin_size': step,
        'normalize': bool(normalize),
        'measure_debug': measure_debug,
        'bin_warning': bin_warning,
        'multi_meter_warning': multi_meter_warning,
    }
    return counts, summary


def _onset_resolve_source_metadata(
    source_dfs: Sequence[pd.DataFrame],
    *,
    dfs_by_name: Optional[Mapping[str, pd.DataFrame]] = None,
    results: Optional[Sequence[Mapping[str, Any]]] = None,
    selection: Optional[pd.DataFrame] = None,
    full_df: Optional[pd.DataFrame] = None,
) -> Tuple[list[Optional[pd.DataFrame]], list[Optional[pd.DataFrame]], list[Optional[list[float]]]]:
    """Best-effort resolution of `(reference_df, events_df, measure_offsets)` per
    source by inspecting the standard parsed-result structures used by the
    notebook tutorials (`dfs_by_name`, `results`, `selection`, full source DF).
    """
    refs: list[Optional[pd.DataFrame]] = []
    events: list[Optional[pd.DataFrame]] = []
    offsets: list[Optional[list[float]]] = []
    for df in source_dfs:
        ref = df
        if selection is not None and full_df is not None and df is selection:
            ref = full_df
        result_name: Optional[str] = None
        if dfs_by_name is not None:
            for key, value in dfs_by_name.items():
                if key.endswith('_pitch') and value is ref:
                    result_name = key[:-6]
                    break
        ev_df: Optional[pd.DataFrame] = None
        offs: Optional[list[float]] = None
        if result_name and results is not None:
            for result in results:
                if result.get('name') == result_name:
                    candidate = result.get('df_events')
                    if isinstance(candidate, pd.DataFrame):
                        ev_df = candidate
                    raw_offsets = result.get('measure_offsets') or []
                    if raw_offsets:
                        offs = list(raw_offsets)
                    break
        if ev_df is None and result_name and dfs_by_name is not None:
            candidate = dfs_by_name.get(f'{result_name}_events')
            if isinstance(candidate, pd.DataFrame):
                ev_df = candidate
        refs.append(ref)
        events.append(ev_df)
        offsets.append(offs)
    return refs, events, offsets


def display_onset_position_histogram(
    source_df: Union[pd.DataFrame, Sequence[pd.DataFrame]],
    *more_source_dfs: pd.DataFrame,
    source_labels: Optional[Sequence[str]] = None,
    reference_dfs: Optional[Union[pd.DataFrame, Sequence[Optional[pd.DataFrame]]]] = None,
    events_dfs: Optional[Union[pd.DataFrame, Sequence[Optional[pd.DataFrame]]]] = None,
    measure_offsets: Optional[Union[Sequence[float], Sequence[Optional[Sequence[Any]]]]] = None,
    dfs_by_name: Optional[Mapping[str, pd.DataFrame]] = None,
    results: Optional[Sequence[Mapping[str, Any]]] = None,
    selection: Optional[pd.DataFrame] = None,
    full_df: Optional[pd.DataFrame] = None,
    bin_size: float = 0.25,
    normalize: bool = True,
    edge_measure_mode: str = 'merge_to_regular',
    use_measure_metadata: bool = True,
    backend: str = 'bokeh',
    plot_width: int = 1200,
    plot_height: int = 350,
    show_hover: bool = True,
    show_table: bool = True,
    show_measure_debug: bool = True,
    bar_color: Union[str, Sequence[str]] = _ONSET_DEFAULT_BAR_COLOR,
    float_format: Optional[str] = None,
) -> Union[pd.DataFrame, Mapping[str, pd.DataFrame]]:
    """Build and display an onset-within-measure histogram for one or more sources.

    Per-source measurement metadata can either be passed explicitly via
    `reference_dfs` / `events_dfs` / `measure_offsets`, or auto-resolved by
    inspecting the notebook's `dfs_by_name`, `results`, `selection`, and
    full-source DataFrame (`full_df`, typically `SOURCE_DF`).

    With `edge_measure_mode='merge_to_regular'`:
      - Pickup measures are right-aligned into the regular grid.
      - Incomplete final measures are left-aligned.
      - Opening and closing meter sections keep their own grid.
      - Split internal bars can be packed into successive regular measures.

    Returns the counts DataFrame for a single source, or a dict mapping label
    to counts DataFrame for multiple sources.
    """
    if not more_source_dfs and not isinstance(source_df, pd.DataFrame):
        if isinstance(source_df, (list, tuple)):
            dfs = list(source_df)
        else:
            dfs = [source_df]
    else:
        dfs = [source_df] + list(more_source_dfs)

    n_sources = len(dfs)
    if source_labels is not None:
        labels = list(source_labels)[:n_sources]
        if len(labels) < n_sources:
            labels.extend(_guess_labels_for_dfs(dfs[len(labels):], default_prefix='Source'))
    else:
        labels = _guess_labels_for_dfs(dfs, default_prefix='Source')

    needs_resolve = reference_dfs is None or events_dfs is None or measure_offsets is None
    if needs_resolve:
        auto_refs, auto_events, auto_offsets = _onset_resolve_source_metadata(
            dfs,
            dfs_by_name=dfs_by_name,
            results=results,
            selection=selection,
            full_df=full_df,
        )
    else:
        auto_refs = [None] * n_sources
        auto_events = [None] * n_sources
        auto_offsets = [None] * n_sources

    def _pick(seq, fallback):
        if seq is None:
            return list(fallback)
        chosen = list(seq)[:n_sources]
        chosen.extend(fallback[len(chosen):])
        return chosen

    if isinstance(reference_dfs, pd.DataFrame):
        reference_dfs = [reference_dfs]
    if isinstance(events_dfs, pd.DataFrame):
        events_dfs = [events_dfs]
    if n_sources == 1 and measure_offsets is not None:
        measure_offsets = list(measure_offsets)
        if measure_offsets and all(pd.api.types.is_scalar(value) for value in measure_offsets):
            measure_offsets = [measure_offsets]

    refs_list = _pick(reference_dfs, auto_refs)
    events_list = _pick(events_dfs, auto_events)
    offsets_list = _pick(measure_offsets, auto_offsets)

    counts_by_label: dict[str, pd.DataFrame] = {}
    summaries: dict[str, dict] = {}

    for label, df, ref, ev, offs in zip(labels, dfs, refs_list, events_list, offsets_list):
        counts, summary = build_onset_position_counts(
            df,
            label=label,
            reference_df=ref if ref is not None else df,
            events_df=ev,
            measure_offsets=offs,
            bin_size=bin_size,
            normalize=normalize,
            edge_measure_mode=edge_measure_mode,
            use_measure_metadata=use_measure_metadata,
            float_format=float_format,
        )
        counts_by_label[label] = counts
        summaries[label] = summary

    # Disambiguate span labels across sources as well as within each source.
    span_keys = {
        label: counts['measure_span_quarters'].fillna(_UNKNOWN_SPAN_KEY)
        for label, counts in counts_by_label.items()
    }
    meter_labels = _onset_meter_labels(
        sorted({span for keys in span_keys.values() for span in keys}), float_format,
    )
    for label, counts in counts_by_label.items():
        summary = summaries[label]
        counts['meter_group'] = span_keys[label].map(meter_labels)
        counts['time_signature_info'] = counts['meter_group']
        if summary:
            summary['meter_groups'] = counts['meter_group'].unique().tolist()
        if summary.get('bin_warning'):
            print(summary['bin_warning'])
        if summary.get('multi_meter_warning'):
            print(_onset_multi_meter_warning(label, summary['meter_groups']))

        if show_table:
            print(f'=== Onset Position Histogram ({label}) ===')
            represented_total = (
                int(counts[['meter_group', 'measure_count']].drop_duplicates()['measure_count'].sum())
                if len(counts)
                else 0
            )
            print(f'Measures represented: {represented_total}')
            print(f"Measure start source: {summary.get('measure_start_source', 'unavailable')}")
            print(f"Time signature / measure span(s): {', '.join(summary.get('meter_groups') or ['unknown'])}")
            print(
                'Regular inferred span: '
                f"{_format_number_for_display(summary.get('regular_span_quarters'), float_format)} quarter lengths"
            )
            print(
                'Total loaded-source distance: '
                f"{_format_number_for_display(summary.get('total_distance_quarters'), float_format)} quarter lengths"
            )
            print(f"MEI measure metadata rows: {summary.get('measure_metadata_rows', 0)}")
            print(f"Edge measure mode: {summary.get('edge_measure_mode', 'unknown')}")
            print(f"Metadata-informed handling: {', '.join(summary.get('measure_handling') or ['none'])}")
            smallest_step = summary.get('smallest_onset_step', float('nan'))
            if pd.notna(smallest_step):
                print(
                    'Smallest detected onset-position step: '
                    f'{_format_number_for_display(smallest_step, float_format)} quarter lengths'
                )
            debug_df = summary.get('measure_debug')
            if show_measure_debug and isinstance(debug_df, pd.DataFrame) and len(debug_df):
                print('Measure handling debug:')
                try:
                    ipy_display(_format_table_for_display(debug_df, float_format))
                except Exception:
                    print(_format_table_for_display(debug_df, float_format))
            if len(counts):
                table_cols = [
                    'source', 'time_signature_info', 'measure_count',
                    'total_distance_quarters', 'measure_start_source',
                    'measure_handling', 'onset_within_measure',
                    'count_raw', 'share', 'count',
                ]
                table_df = counts[table_cols].copy()
                try:
                    ipy_display(_format_table_for_display(table_df, float_format))
                except Exception:
                    print(_format_table_for_display(table_df, float_format))

    if summaries:
        all_meter_groups = sorted(set().union(*[set(s.get('meter_groups') or []) for s in summaries.values()]))
        if len(all_meter_groups) > 1:
            print(
                'Warning: selected sources include multiple inferred time signatures/measure spans: '
                + ', '.join(all_meter_groups)
                + '. Combined histograms will be split by time signature.'
            )

    backend_opt = (backend or 'bokeh').strip().lower()
    if backend_opt != 'none' and counts_by_label:
        color_by_label = dict(zip(labels, _normalize_color_input(bar_color, n_sources, _DEFAULT_PITCH_PALETTE)))
        for span_key, meter_group in sorted(meter_labels.items(), key=lambda item: item[1]):
            group_counts = {
                lab: df.loc[span_keys[lab] == span_key]
                for lab, df in counts_by_label.items()
            }
            group_counts = {lab: df for lab, df in group_counts.items() if not df.empty}
            if not group_counts:
                continue
            active_labels = [lab for lab in labels if lab in group_counts]
            categories = sorted(set().union(*[
                set(df['onset_within_measure'].tolist())
                for df in group_counts.values()
            ]))
            x_labels = [_format_onset_bin_label(value) for value in categories]
            title = f'Onset Position Histogram - {meter_group}'
            if len(meter_labels) > 1:
                print(f'Drawing separate combined plot for {meter_group}.')
            series_values: list[list[float]] = []
            for lab in active_labels:
                indexed = group_counts[lab].set_index('onset_within_measure')['count']
                series_values.append([float(indexed.get(value, 0.0)) for value in categories])
            _plot_multi_bar(
                categories=x_labels,
                series_values=series_values,
                series_labels=active_labels,
                title=title,
                x_label='Onset within Measure (quarter lengths)',
                y_label=('Proportion' if normalize else 'Count'),
                backend=backend_opt,
                plot_width=plot_width,
                plot_height=plot_height,
                show_hover=bool(show_hover),
                bar_color=[color_by_label[lab] for lab in active_labels],
                default_palette=_DEFAULT_PITCH_PALETTE,
                float_format=float_format,
            )

    if len(counts_by_label) == 1:
        return next(iter(counts_by_label.values()))
    return counts_by_label


def _entropy_base(base: float) -> float:
    try:
        base = float(base)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("base must be finite and greater than 1.") from exc
    if not math.isfinite(base) or base <= 1:
        raise ValueError("base must be finite and greater than 1.")
    return base


def _entropy_support_size(support_size: Optional[int], default: int, observed: int) -> int:
    if support_size is None:
        return default
    if (isinstance(support_size, (bool, np.bool_)) or not isinstance(support_size, Integral)
            or support_size < max(1, observed)):
        raise ValueError(f"support_size must be an integer >= {max(1, observed)}.")
    return int(support_size)


def _distribution_value_column(frame: pd.DataFrame, value_column: Optional[str]):
    if value_column is None:
        if "count" in frame.columns:
            value_column = "count"
        else:
            numeric = frame.select_dtypes(include="number").columns
            if len(numeric) != 1:
                raise ValueError("Specify value_column when there is no count or unique numeric column.")
            value_column = numeric[0]
    if value_column not in frame or not isinstance(frame[value_column], pd.Series):
        raise ValueError(f"value_column {value_column!r} must identify exactly one column.")
    return value_column


def _distribution_weights(values, ndim: int, name: str) -> np.ndarray:
    try:
        if np.iscomplexobj(values):
            raise ValueError("Complex weights are unsupported.")
        values = np.asarray(values, dtype=float)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} must contain finite, nonnegative numeric weights.") from exc
    if values.ndim != ndim:
        raise ValueError(f"{name} must be {ndim}D.")
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError(f"{name} must contain finite, nonnegative numeric weights.")
    return values


def _probabilities(weights: np.ndarray) -> tuple[np.ndarray, float]:
    peak = float(weights.max(initial=0.0))
    if peak == 0:
        return weights.copy(), 0.0
    scaled = weights / peak
    with np.errstate(over="ignore"):
        total = float(weights.sum())
    return scaled / scaled.sum(), total


def _entropy(probabilities: np.ndarray, log_base: float) -> np.ndarray:
    logs = np.log(probabilities, where=probabilities > 0, out=np.zeros_like(probabilities))
    return -(probabilities * logs).sum(axis=-1) / log_base


def shannon_entropy(
    counts_or_probs,
    *,
    base: float = 2.0,
    support_size: Optional[int] = None,
    value_column: Optional[str] = None,
) -> dict[str, Any]:
    """Measure the diversity of a distribution over categories.

    Parameters
    ----------
    counts_or_probs : sequence, numpy.ndarray, pandas.Series, mapping or pandas.DataFrame
        One-dimensional finite, nonnegative counts, probabilities or weights.
    base : float, default 2
        Finite logarithm base greater than 1. Base 2 reports bits.
    support_size : int or None, default None
        Alphabet size for normalization. Defaults to the number of supplied
        entries, including zero-weight bins. An explicit size must cover
        all positive-weight categories and be at least one.
    value_column : str or None, default None
        DataFrame weight column. Defaults to "count" when present, or the
        unique numeric column.

    Returns
    -------
    dict
        `entropy`, `max_entropy`, `normalized_entropy`, `perplexity`,
        `observed_categories`, `support_size`, `total_weight`, and `base`.
        An empty or zero-weight distribution has undefined entropy,
        normalized entropy and perplexity, returned as NaN.
    """
    base = _entropy_base(base)
    if isinstance(counts_or_probs, pd.DataFrame):
        counts_or_probs = counts_or_probs[_distribution_value_column(counts_or_probs, value_column)]
    elif isinstance(counts_or_probs, Mapping):
        counts_or_probs = list(counts_or_probs.values())
    values = _distribution_weights(counts_or_probs, 1, "counts_or_probs")
    observed = int(np.count_nonzero(values))
    size = _entropy_support_size(support_size, len(values), observed)
    log_base = math.log(base)
    maximum = math.log(size) / log_base if size > 1 else 0.0
    probabilities, total = _probabilities(values)
    entropy = normalized = perplexity = math.nan
    if total > 0:
        entropy = float(_entropy(probabilities, log_base)) or 0.0
        normalized = min(1.0, max(0.0, entropy / maximum)) if size > 1 else 0.0
        perplexity = base ** entropy
    return dict(entropy=entropy, max_entropy=maximum, normalized_entropy=normalized,
                perplexity=perplexity, observed_categories=observed, support_size=size,
                total_weight=total, base=base)


def _stationary_state_weights(
    probabilities: np.ndarray, active: np.ndarray, counts: np.ndarray,
) -> np.ndarray:
    if probabilities.shape[0] != probabilities.shape[1]:
        raise ValueError("Stationary weighting requires a square transition matrix.")
    if not active.any():
        raise ValueError("Stationary weighting requires at least one active state.")
    if counts[np.ix_(active, ~active)].any():
        raise ValueError("Active states transition to dangling states with no outgoing transitions.")

    chain = probabilities[np.ix_(active, active)]
    # Solve the balance equations directly, including for periodic chains.
    # Compute the diagonal from leaving probabilities to avoid cancellation
    # when a state's self-transition probability is close to one.
    balance = chain.copy()
    np.fill_diagonal(balance, 0)
    np.fill_diagonal(balance, -balance.sum(axis=1))
    # Each balance equation can be scaled independently. Keep rare but
    # nonzero transitions visible alongside the normalization equation.
    scale = np.abs(balance).max(axis=0)
    balance /= np.where(scale > 0, scale, 1)
    system = np.vstack([balance.T, np.ones(len(chain))])
    target = np.zeros(len(chain) + 1)
    target[-1] = 1
    try:
        weights, _, rank, _ = np.linalg.lstsq(system, target, rcond=None)
    except np.linalg.LinAlgError as exc:
        raise ValueError("Could not solve for stationary state weights.") from exc
    if rank < len(chain):
        raise ValueError("Stationary state weights are ambiguous or numerically undetermined.")
    if (weights < -1e-8).any() or not np.isfinite(weights).all():
        raise ValueError("Invalid stationary state weights.")
    weights, _ = _probabilities(weights.clip(min=0))
    if abs(weights @ chain - weights).sum() >= 1e-8:
        raise ValueError("Stationary state weights did not satisfy the balance equations.")
    return weights


def markov_transition_entropy(
    transitions,
    *,
    base: float = 2.0,
    stationary_weights: Union[str, Sequence[float], Mapping[Any, float], pd.Series] = "empirical",
    support_size: Optional[int] = None,
) -> dict[str, Any]:
    """Compute conditional entropies and their weighted mean for a transition matrix.

    Parameters
    ----------
    transitions : pandas.DataFrame or numpy.ndarray
        Two-dimensional finite, nonnegative counts or probabilities.
        Rows represent previous states and columns represent next states.
        For stationary weighting, corresponding rows and columns must
        represent the same states in the same order.
    base : float, default 2
        Finite logarithm base greater than 1.
    stationary_weights : {"empirical", "uniform", "stationary"} or sequence or mapping or pandas.Series
        "empirical" uses outgoing row totals. Counts and globally normalized
        joint probabilities preserve empirical row frequencies. In a
        row-normalized matrix, active rows instead receive equal weight.
        "uniform" weights active rows equally. "stationary" solves for the
        unique stationary distribution of a square chain with at least one
        active row and no transitions to rows without outgoing transitions.
        Explicit mappings and Series align by row label (or integer row
        position for arrays), with omitted labels receiving zero weight.
        Sequences follow row order. Explicit weights must have positive
        total and assign zero weight to rows without outgoing transitions.
    support_size : int or None, default None
        Target alphabet size, defaulting to the number of columns. An
        explicit size must be at least one and cover all active columns.

    Returns
    -------
    dict
        `entropy_rate`, `max_entropy`, `normalized_entropy_rate`,
        `perplexity`, `row_entropies`, `state_weights`, `active_states`,
        `support_size`, `total_transitions`, and `base`. Both Series use
        the row index. Rows without outgoing transitions have NaN entropy
        and zero weight. With empirical or uniform weights, a matrix with
        no transitions has NaN rate, normalized rate and perplexity.
    """
    base = _entropy_base(base)
    matrix = _distribution_weights(transitions, 2, "transitions")
    index = transitions.index if isinstance(transitions, pd.DataFrame) else pd.RangeIndex(matrix.shape[0])
    active_columns = int(np.count_nonzero(matrix.any(axis=0)))
    size = _entropy_support_size(support_size, matrix.shape[1], active_columns)
    log_base = math.log(base)
    maximum = math.log(size) / log_base if size > 1 else 0.0

    peaks = matrix.max(axis=1, initial=0.0)
    active = peaks > 0
    scaled = matrix[active] / peaks[active, None]
    row_sums = scaled.sum(axis=1)
    probabilities = np.zeros_like(matrix)
    probabilities[active] = scaled / row_sums[:, None]
    row_entropies = np.full(len(matrix), np.nan)
    row_entropies[active] = _entropy(probabilities[active], log_base)
    row_entropies[row_entropies == 0] = 0.0

    peak = float(peaks.max(initial=0.0))
    outgoing = (peaks[active] / peak) * row_sums if peak else np.empty(0)
    empirical, _ = _probabilities(outgoing)
    weights = np.zeros(len(matrix))
    if isinstance(stationary_weights, str):
        if stationary_weights == "empirical":
            weights[active] = empirical
        elif stationary_weights == "uniform":
            if active.any():
                weights[active] = 1.0 / active.sum()
        elif stationary_weights == "stationary":
            if isinstance(transitions, pd.DataFrame) and not transitions.index.equals(transitions.columns):
                raise ValueError("Stationary weighting requires identical row and column labels in the same order.")
            # Check dangling edges before normalizing, which can underflow.
            weights[active] = _stationary_state_weights(probabilities, active, matrix)
        else:
            raise ValueError("stationary_weights must be empirical, uniform, stationary, or explicit weights.")
    else:
        supplied = stationary_weights
        if isinstance(supplied, (Mapping, pd.Series)):
            supplied = pd.Series(supplied) if isinstance(supplied, Mapping) else supplied
            if not index.is_unique or not supplied.index.is_unique or not supplied.index.isin(index).all():
                raise ValueError("Explicit stationary_weights must use unique, known row labels.")
            supplied = supplied.reindex(index, fill_value=0.0)
        supplied = _distribution_weights(supplied, 1, "stationary_weights")
        if len(supplied) != len(index):
            raise ValueError("Explicit stationary_weights must have one weight per row.")
        if (supplied[~active] > 0).any():
            raise ValueError("Explicit stationary_weights assign weight to a zero-outgoing row.")
        weights, weight_total = _probabilities(supplied)
        if weight_total == 0:
            raise ValueError("Explicit stationary_weights must have positive total weight.")

    rate = normalized = perplexity = math.nan
    if active.any():
        rate = float(weights[active] @ row_entropies[active]) or 0.0
        normalized = min(1.0, max(0.0, rate / maximum)) if size > 1 else 0.0
        perplexity = base ** rate
    with np.errstate(over="ignore"):
        total = float(matrix.sum())
    return dict(entropy_rate=rate, max_entropy=maximum, normalized_entropy_rate=normalized,
                perplexity=perplexity, row_entropies=pd.Series(row_entropies, index=index),
                state_weights=pd.Series(weights, index=index), active_states=int(active.sum()),
                support_size=size, total_transitions=total, base=base)


_DISTRIBUTION_LABEL_COLUMNS = (
    "Pitch", "Pitch Enharmonic", "MIDI", "Pitch Class", "Pitch Class (Real)",
    "Pitch Class (Real from MIDI)", "Pitch Class (Enharmonic)", "interval",
    "semitones", "onset_within_measure", "Logical Duration", "Duration",
    "duration", "Durations", "durations",
)


def _js_distribution(distribution, value_column, label_column):
    index = None
    if isinstance(distribution, pd.DataFrame):
        column = _distribution_value_column(distribution, value_column)
        others = distribution.columns.drop(column)
        if label_column is None:
            if len(others) == 1:
                label_column = others[0]
            elif len(others) > 1:
                known = others[others.isin(_DISTRIBUTION_LABEL_COLUMNS)]
                if set(known) == {"interval", "semitones"}:
                    label_column = "interval"
                elif len(known) == 1:
                    label_column = known[0]
                else:
                    raise ValueError("Specify label_column to identify the distribution categories.")
        index = distribution.index
        if label_column is not None:
            if label_column not in others or not isinstance(distribution[label_column], pd.Series):
                raise ValueError(f"label_column {label_column!r} must identify one non-value column.")
            index = pd.Index(distribution[label_column])
        distribution = distribution[column]
    elif isinstance(distribution, Mapping):
        index = pd.Index(list(distribution), tupleize_cols=False)
        distribution = list(distribution.values())
    elif isinstance(distribution, pd.Series):
        index = distribution.index
    values = _distribution_weights(distribution, 1, "distribution")
    if index is None:
        return values
    if not index.is_unique:
        raise ValueError("Distribution category labels must be unique.")
    return pd.Series(values, index=index)


def jensen_shannon_divergence(
    dist_p,
    dist_q,
    *,
    base: float = 2.0,
    value_column: Optional[str] = None,
    label_column: Optional[str] = None,
) -> dict[str, Any]:
    """Compare two distributions using Jensen–Shannon divergence and distance.

    Parameters
    ----------
    dist_p, dist_q : sequence, numpy.ndarray, pandas.Series, mapping or pandas.DataFrame
        Finite, nonnegative weights with positive totals. Labeled inputs
        align by the union of their unique categories. Positional inputs
        must both have the same nonzero length.
    base : float, default 2
        Finite logarithm base greater than 1. Base 2 bounds divergence in [0, 1].
    value_column : str or None, default None
        DataFrame weight column. Defaults to "count" or the unique numeric column.
    label_column : str or None, default None
        DataFrame category column. By default uses the sole non-value column,
        a recognized CAMAT category column, or the index if only values are present.

    Returns
    -------
    dict
        `divergence`, `distance`, `normalized_divergence`,
        `normalized_distance`, `shared_categories`, `union_categories`,
        and `base`. Distance is the square root of divergence. Normalized
        distances and divergences range from zero (identical) to one
        (disjoint). Category counts use positive weights.
    """
    base = _entropy_base(base)
    p = _js_distribution(dist_p, value_column, label_column)
    q = _js_distribution(dist_q, value_column, label_column)
    if isinstance(p, pd.Series) != isinstance(q, pd.Series):
        raise ValueError("Use either two labeled distributions or two positional distributions.")
    if isinstance(p, pd.Series):
        labels = p.index.union(q.index, sort=False)
        p = p.reindex(labels, fill_value=0).to_numpy()
        q = q.reindex(labels, fill_value=0).to_numpy()
    elif len(p) != len(q) or not len(p):
        raise ValueError("Positional distributions must have the same nonzero length.")
    shared = int(np.count_nonzero((p > 0) & (q > 0)))
    union = int(np.count_nonzero((p > 0) | (q > 0)))
    p, p_total = _probabilities(p)
    q, q_total = _probabilities(q)
    if p_total == 0 or q_total == 0:
        raise ValueError("Both distributions must have positive total weight.")

    log_two = math.log(2)
    normalized = 0.0
    if not np.array_equal(p, q):
        # Equivalent to the entropy difference, without subtracting large
        # entropies when the distributions are close.
        combined = p + q
        terms = []
        for probs in (p, q):
            positive = probs > 0
            mass = probs[positive]
            terms.append(float(mass @ (np.log(mass / combined[positive]) + log_two)))
        normalized = min(1.0, max(0.0, sum(terms) / (2 * log_two)))
    divergence = normalized * (log_two / math.log(base))
    return dict(divergence=divergence, distance=math.sqrt(divergence),
                normalized_divergence=normalized, normalized_distance=math.sqrt(normalized),
                shared_categories=shared, union_categories=union, base=base)


__all__ = [
    'parse_pitch_name',
    'name_to_midi',
    'midi_to_name',
    'build_pitch_counts',
    'sort_pitch_counts',
    'plot_pitch_distribution',
    'display_pitch_distribution',
    'build_pc_counts_from_names',
    'build_pitch_class_distributions',
    'display_pitch_class_distributions',
    'build_duration_counts',
    'plot_duration_distribution',
    'display_duration_distribution',
    'extract_selected_xml_ids',
    'display_filtered_piano_roll',
    'check_monophonic_input',
    'melodic_interval_distribution',
    'display_melodic_interval_distribution',
    'build_successive_pitch_transitions',
    'display_successive_pitch_transition_heatmaps',
    'shannon_entropy',
    'markov_transition_entropy',
    'jensen_shannon_divergence',
    'build_onset_position_counts',
    'display_onset_position_histogram',
]
