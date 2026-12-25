"""Regression tests for the statistics APIs and their notebook entry points."""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import bokeh.io
import bokeh.plotting
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
from bokeh.core.validation import check_integrity
from bokeh.models import HoverTool, NumeralTickFormatter
from matplotlib.colors import to_rgb
from pandas.testing import assert_frame_equal

import camat
from camat import analysis_utils as au
from camat.verovio_backend import _verovio_common_mei_dataframes


ROOT = Path(__file__).resolve().parents[1]


def notes(onsets, durations, midis, **columns):
    return pd.DataFrame({
        "Global Onset": onsets,
        "Duration": durations,
        "MIDI": midis,
        "Pitch": [au.midi_to_name(midi) for midi in midis],
        **columns,
    })


def measure_notes(spans):
    starts = np.r_[0.0, np.cumsum(spans)[:-1]]
    return notes(starts, spans, [60] * len(starts), Measure=range(1, len(starts) + 1)), starts


def debug(summary):
    return summary["measure_debug"].set_index("inferred_measure_index")


@pytest.fixture
def plots(monkeypatch):
    captured = {"bokeh": [], "plt": []}
    monkeypatch.setattr(bokeh.io, "output_notebook", lambda *args, **kwargs: None)
    monkeypatch.setattr(bokeh.plotting, "show", captured["bokeh"].append)
    monkeypatch.setattr(plt, "show", lambda *args, **kwargs: captured["plt"].append(plt.gcf()))
    yield captured
    plt.close("all")


def test_statistics_exports_match_package():
    names = {name for name, (module, _) in camat._LAZY_ATTRS.items() if module == "analysis_utils"}
    assert len(au.__all__) == len(names) == 25
    assert set(au.__all__) == names
    for name in names:
        assert getattr(au, name) is getattr(camat, name)


@pytest.mark.parametrize(("spelling", "parts", "midi"), [
    ("B-4", ("B", "b", 4), 70),
    ("E--3", ("E", "bb", 3), 50),
    ("B-", ("B", "b", None), None),
    ("C-1", ("C", "", -1), 0),
    ("C#-1", ("C", "#", -1), 1),
    ("B-1", ("B", "", -1), 11),
    ("  d♯4 ", ("D", "#", 4), 63),
    ("C###x4", ("C", "#####", 4), 65),
    ("Cbbbbbb4", ("C", "bbbbb", 4), 55),
    ("C♯♮4", ("C", "", 4), 60),
    ("Bass", (None, "", None), None),
    ("C4foo", (None, "", None), None),
    (None, (None, "", None), None),
])
def test_pitch_parsing(spelling, parts, midi):
    assert au.parse_pitch_name(spelling) == parts
    assert au.name_to_midi(spelling) == midi


def test_midi_round_trip_and_bounds():
    assert [au.name_to_midi(au.midi_to_name(midi)) for midi in range(128)] == list(range(128))
    assert all(au.midi_to_name(value) is None for value in [-1, 128, None, np.nan])


@pytest.mark.parametrize("normalize", [False, True])
def test_pitch_counts_exclude_missing_blank_and_unobserved_categories(normalize):
    df = pd.DataFrame({"Pitch": pd.Categorical(
        ["C4", "C4", "D4", None, np.nan, "", " \t"], categories=["C4", "D4", "", " \t", "E4"],
    )})
    counts, col = au.build_pitch_counts(df, "pitch", normalize=normalize)
    assert col == "Pitch"
    assert counts[col].tolist() == ["C4", "D4"]
    count_col = "count_raw" if normalize else "count"
    assert counts[count_col].tolist() == [2, 1]
    if normalize:
        assert counts["count"].sum() == pytest.approx(1.0)
    empty, _ = au.build_pitch_counts(df.iloc[3:], "pitch", normalize=normalize)
    assert empty.empty
    assert empty.columns.tolist() == counts.columns.tolist()
    midi_counts, col = au.build_pitch_counts(pd.DataFrame({"Pitch Enharmonic": ["B-4", None]}), "midi")
    assert midi_counts.to_dict("list") == {col: [70.0], "count": [1]}


@pytest.mark.parametrize("order", ["midi", "pitch by octave", "pitch by octave enharmonic", "pitch by name", "default"])
def test_sort_pitch_preserves_columns_and_resets_index(order):
    counts = pd.DataFrame({
        "Pitch": ["C10", "C2", "C#####2", "Cbbbbb2", "Cbbbb2"],
        "count": [1, 2, 3, 4, 5],
        "sort_midi": list("abcde"),
    }, index=[3, 2, 4, 4, 0])
    sorted_counts = au.sort_pitch_counts(counts, "Pitch", order)
    assert sorted_counts.columns.tolist() == counts.columns.tolist()
    assert sorted_counts.index.tolist() == list(range(len(counts)))
    assert sorted_counts.sort_values("count")["sort_midi"].tolist() == list("abcde")
    expected = ["Cbbbbb2", "Cbbbb2", "C2", "C#####2", "C10"]
    if order == "pitch by name":
        expected = ["Cbbbbb2", "Cbbbb2", "C2", "C10", "C#####2"]
    assert sorted_counts["Pitch"].tolist() == expected


def test_pitch_class_counts_and_views_ignore_invalid_names():
    df = pd.DataFrame({
        "MIDI": [61, 61, 60],
        "Pitch": ["C#4", "C#4", "Bass"],
        "Pitch Enharmonic": ["Db4", "Db5", "C4foo"],
    })
    real, enh, real_col, enh_col = au.build_pitch_class_distributions(df, order_axis_by="midi", normalize=True)
    assert real.to_dict("list") == {real_col: ["C#"], "count": [1.0], "count_raw": [2]}
    assert enh.to_dict("list") == {enh_col: ["Db"], "count": [1.0], "count_raw": [2]}
    assert au.build_pc_counts_from_names(pd.Series(["Bass", "C4foo", None]), "PC") == (None, None)
    midi_real, _, col, _ = au.build_pitch_class_distributions(df[["MIDI"]])
    assert midi_real.set_index(col)["count"].to_dict() == {"C": 1, "C#": 2}


@pytest.mark.parametrize("normalize", [False, True])
@pytest.mark.parametrize("multi", [False, True])
def test_pitch_class_display_projects_table_columns(monkeypatch, normalize, multi):
    display_tables = []
    monkeypatch.setattr(au, "ipy_display", display_tables.append)
    original = au.build_pitch_class_distributions

    def add_extra_column(*args, **kwargs):
        real, enh, real_col, enh_col = original(*args, **kwargs)
        return real.assign(extra=42), enh.assign(extra=42), real_col, enh_col

    monkeypatch.setattr(au, "build_pitch_class_distributions", add_extra_column)
    first = pd.DataFrame({"Pitch": ["C#4", "C#5"], "Pitch Enharmonic": ["Db4", "Db5"]})
    second = first.copy()
    sources = (first, second) if multi else (first,)
    result = au.display_pitch_class_distributions(*sources, backend="none", normalize=normalize)
    assert result["label_enh"] == "Pitch Class (Enharmonic)"
    assert len(display_tables) == (4 if multi else 2)
    assert all(list(table.index) == (["count_raw", "share"] if normalize else ["count"]) for table in display_tables)


def test_duration_selection_rounding_and_normalization():
    df = pd.DataFrame({
        "Logical Duration": [np.inf, -np.inf, -1.0, np.nan, 1e-7, -0.0, "0.5", 0.5, 1.0],
        "Duration": [2.0] * 9,
    })
    counts, col = au.build_duration_counts(df, normalize=True)
    assert col == "Logical Duration"
    assert counts[col].tolist() == [0.5, 1.0]
    assert counts["count_raw"].tolist() == [2, 1]
    assert counts["count"].tolist() == pytest.approx([2 / 3, 1 / 3])
    with_zero, _ = au.build_duration_counts(df, drop_zero=False)
    assert with_zero.iloc[0][col] == 0.0 and math.copysign(1, with_zero.iloc[0][col]) == 1
    assert with_zero["count"].tolist() == [2, 2, 1]
    explicit, which = au.build_duration_counts(df, duration_column="Duration")
    assert explicit.to_dict("list") == {which: [2.0], "count": [9]}
    with pytest.raises(ValueError, match="missing"):
        au.build_duration_counts(df, duration_column="missing")
    df[col] = np.inf
    assert au.build_duration_counts(df)[1] == "Duration"
    only_logical, which = au.build_duration_counts(df[[col]])
    assert only_logical.empty and which == col


@pytest.mark.parametrize(("spans", "metcon", "expected"), [
    ([4, 2, 2, 2, 2, 4], None, {2.0, 4.0}),
    ([4, 4, 2, 2, 2, 2, 4, 4], None, {2.0, 4.0}),
    ([4, 4, 4, 2, 2, 2, 2, 4, 4], None, {2.0, 4.0}),
    ([4, 2, 2, 2, 2, 4], "true", {2.0, 4.0}),
    ([4, 2, 4], None, {2.0, 4.0}),
    ([4, 2, 2, 4], "YES", {2.0, 4.0}),
    ([4, 3, 3, 4], None, {3.0, 4.0}),
    ([2, 4, 4, 4, 2], "1", {2.0, 4.0}),
])
def test_meter_changes_keep_their_own_downbeats(spans, metcon, expected):
    df, offsets = measure_notes(spans)
    events = pd.DataFrame({"Global Onset": offsets, "type": "measure", "measure_metcon": metcon})
    counts, summary = au.build_onset_position_counts(df, measure_offsets=offsets, events_df=events)
    assert set(counts["measure_span_quarters"]) == expected
    assert counts["onset_within_measure"].eq(0.0).all()
    assert counts["count_raw"].sum() == len(spans)
    assert counts.groupby("meter_group")["share"].sum().eq(1.0).all()
    if metcon is not None:
        assert summary["measure_handling"] == ["regular"]
    if 3 in expected:
        assert any("~3/4 or 6/8" in group for group in summary["meter_groups"])


def test_complete_reference_run_is_packed_only_if_no_bar_conforms():
    df, offsets = measure_notes([4, 3, 1, 4, 4])
    selected = df[df["Measure"] == 3]
    counts, summary = au.build_onset_position_counts(selected, reference_df=df, normalize=False)
    assert counts["onset_within_measure"].tolist() == [3.0]
    bar = debug(summary).loc[3]
    assert bar["measure_span_quarters"] == 1.0
    assert bar["display_span_quarters"] == 4.0
    assert bar["measure_handling"] == "short_internal_merged"

    events = pd.DataFrame({"Global Onset": [4.0, 4.0], "type": "measure", "measure_metcon": ["true", None]})
    for metadata, mode in [(True, "merge_to_regular"), (False, "split_by_span")]:
        counts, _ = au.build_onset_position_counts(
            selected, reference_df=df, measure_offsets=offsets, events_df=events,
            use_measure_metadata=metadata, edge_measure_mode=mode,
        )
        assert counts["measure_span_quarters"].tolist() == [1.0]
        assert counts["onset_within_measure"].tolist() == [0.0]
    ignored, _ = au.build_onset_position_counts(
        selected, reference_df=df, events_df=events, use_measure_metadata=False,
    )
    assert ignored["onset_within_measure"].tolist() == [3.0]


@pytest.mark.parametrize("spans", [
    [3, 3, 3, 4, 4, 4, 4],
    [4, 4, 4, 4, 3, 3, 3],
    [2, 2, 2, 4, 4, 4, 4],
])
def test_uniform_edge_meter_sections_stay_regular(spans):
    df, offsets = measure_notes(spans)
    counts, summary = au.build_onset_position_counts(df, measure_offsets=offsets)
    assert counts["onset_within_measure"].eq(0.0).all()
    assert set(counts["measure_span_quarters"]) == set(spans)
    rows = debug(summary)
    assert rows["display_span_quarters"].tolist() == spans
    assert rows["measure_handling"].eq("regular").all()


def test_explicit_edge_metadata_still_aligns_short_measures():
    df, offsets = measure_notes([3, 3, 4, 4, 4, 4, 4, 3, 3])
    events = pd.DataFrame({
        "type": ["measure", "measure"],
        "Global Onset": offsets[[0, -1]],
        "measure_type": ["pickup", None],
        "measure_metcon": [None, "false"],
    })
    _, summary = au.build_onset_position_counts(df, measure_offsets=offsets, events_df=events)
    edges = debug(summary).iloc[[0, -1]]
    assert edges["measure_handling"].tolist() == ["pickup_right_aligned", "incomplete_final_left_aligned"]
    assert edges["display_span_quarters"].tolist() == [4.0, 4.0]
    assert edges["first_onset_within_measure"].tolist() == [1.0, 0.0]


@pytest.mark.parametrize(("short_spans", "metcon", "positions", "merged"), [
    ([3, 1, 3, 1], None, [0.0, 3.0, 0.0, 3.0], [True] * 4),
    ([3, 1, 2], None, [0.0, 3.0, 0.0], [True, True, False]),
    ([2, 3, 1], None, [0.0, 0.0, 3.0], [False, True, True]),
    ([2, 2, 2, 2], None, [0.0] * 4, [False] * 4),
    ([2, 2, 2, 2], ["no", "false", "0", "no"], [0.0, 2.0, 0.0, 2.0], [True] * 4),
    ([3, 1, 3, 1], ["true", None, None, None], [0.0] * 4, [False] * 4),
])
def test_split_internal_measures_use_exact_nonoverlapping_subruns(short_spans, metcon, positions, merged):
    df, offsets = measure_notes([4, 4, *short_spans, 4, 4])
    events = pd.DataFrame({"type": "measure", "Global Onset": offsets[2:-2], "measure_metcon": metcon})
    counts, summary = au.build_onset_position_counts(df, measure_offsets=offsets, events_df=events)
    run = debug(summary).iloc[2:-2]
    assert run["first_onset_within_measure"].tolist() == positions
    assert run["measure_handling"].eq("short_internal_merged").tolist() == merged
    assert run["display_span_quarters"].tolist() == [
        4.0 if packed else span for span, packed in zip(short_spans, merged)
    ]
    assert counts["count_raw"].sum() == len(df)


def test_onset_tolerance_and_last_bin_clamp():
    df = notes([-2e-6, -1e-9, 3.875, 4 - 1e-15, 7.875], [0, 1, 0.125, 1, 0.125], [60] * 5)
    counts, summary = au.build_onset_position_counts(df, measure_offsets=[0, 4], normalize=False)
    assert counts["onset_within_measure"].tolist() == [0.0, 3.75]
    assert counts["count"].tolist() == [2, 2]
    assert debug(summary)["onset_count"].tolist() == [2, 2]
    assert debug(summary)["first_onset_within_measure"].tolist() == [0.0, 0.0]


@pytest.mark.parametrize("with_duration", [False, True])
@pytest.mark.parametrize("mode", ["merge_to_regular", "split_by_span"])
def test_unknown_final_measure_is_preserved(with_duration, mode):
    df, offsets = measure_notes([4, 4, 0])
    if not with_duration:
        df = df.drop(columns="Duration")
    counts, summary = au.build_onset_position_counts(df, measure_offsets=offsets, edge_measure_mode=mode)
    assert counts["count_raw"].sum() == 3
    assert pd.isna(debug(summary).loc[3, "measure_span_quarters"])
    if mode == "merge_to_regular":
        assert debug(summary).loc[3, "display_span_quarters"] == 4.0
    else:
        assert "unknown meter span" in summary["meter_groups"]


def test_single_zero_length_measure_and_final_rest():
    single, _ = measure_notes([0])
    counts, summary = au.build_onset_position_counts(single)
    assert counts["onset_within_measure"].tolist() == [0.0]
    assert summary["meter_groups"] == ["unknown meter span"]

    df, offsets = measure_notes([4, 4, 1])
    events = pd.DataFrame({
        "type": ["rest", "rest", "rest"], "Global Onset": [9.0, 90.0, 100.0],
        "Duration": [3.0, np.inf, -3.0], "Logical Duration": [30.0, 3.0, 3.0],
    })
    _, summary = au.build_onset_position_counts(df, measure_offsets=offsets, events_df=events)
    assert summary["total_distance_quarters"] == 12.0
    assert debug(summary).loc[3, ["measure_span_quarters", "measure_handling"]].tolist() == [4.0, "regular"]


@pytest.mark.parametrize(("logical", "span", "handling"), [
    ([4.0, 4.0, 4.0], 4.0, "regular"),
    ([np.nan, np.inf, np.nan], 1.0, "incomplete_final_left_aligned_inferred"),
])
def test_onset_source_end_prefers_full_logical_duration_of_final_tie(logical, span, handling):
    df, offsets = measure_notes([4, 4, 1])
    df["Logical Duration"] = logical
    _, summary = au.build_onset_position_counts(df, measure_offsets=offsets)
    final = debug(summary).loc[3]
    assert summary["total_distance_quarters"] == 8.0 + span
    assert final["measure_span_quarters"] == span
    assert final["measure_handling"] == handling


@pytest.mark.parametrize("step", [False, True, np.bool_(True), 0, -0.25, np.nan, np.inf, -np.inf, None])
def test_invalid_onset_bin_sizes(step):
    df, offsets = measure_notes([4, 4])
    with pytest.raises(ValueError, match="bin_size"):
        au.build_onset_position_counts(df, measure_offsets=offsets, bin_size=step)


def test_onset_numeric_grouping_and_label_collisions(plots):
    df, offsets = measure_notes([2.1, 2.4])
    counts, summary = au.build_onset_position_counts(
        df, measure_offsets=offsets, edge_measure_mode="split_by_span", float_format=".0f",
    )
    assert tuple(counts.columns) == au._ONSET_COUNTS_COLUMNS
    assert set(summary["meter_groups"]) == {"2.1 quarter lengths", "2.4 quarter lengths"}
    assert counts.set_index("meter_group")["measure_span_quarters"].to_dict() == {
        "2.1 quarter lengths": 2.1, "2.4 quarter lengths": 2.4,
    }
    assert counts["share"].tolist() == [1.0, 1.0]
    left, _ = measure_notes([2.1])
    right, _ = measure_notes([2.4])
    output = au.display_onset_position_histogram(
        left, right, backend="bokeh", show_table=False, float_format=".0f", bar_color=["red", "orange"],
    )
    assert list(output) == ["left", "right"]
    figures = plots["bokeh"]
    assert len(figures) == 2
    assert figures[0].renderers[0].glyph.fill_color == "red"
    assert figures[1].renderers[0].glyph.fill_color == "orange"


def test_onset_fallback_local_starts_and_single_dataframe_arguments(plots):
    df = notes(
        [-1.0, 0.5, 1.0, 4.5, 5.0, 8.0],
        [0.5, 0.5, 3, 0.5, 3, 4],
        [60] * 6,
        Measure=[0, "1", "1", "2a", "2a", 3],
        local_onset=[3, 0.5, 1, 0.5, 1, 0],
    )
    events = pd.DataFrame({"Global Onset": [-1.0], "type": ["measure"], "measure_type": ["pickup"]})
    _, summary = au.build_onset_position_counts(df, events_df=events)
    rows = debug(summary)
    assert rows["measure_start"].tolist() == [-1, 0, 4, 8]
    assert rows["first_onset_within_measure"].tolist() == [3.0, 0.5, 0.5, 0.0]
    assert rows.at[1, "measure_handling"] == "pickup_right_aligned"
    assert summary["measure_metadata_note_hits"] == 1
    displayed = au.display_onset_position_histogram(
        df.iloc[[0, 3]], reference_dfs=df, events_dfs=events, measure_offsets=[-1.0, 0.0, 4.0, 8.0],
        backend="none", show_table=False,
    )
    assert displayed["onset_within_measure"].tolist() == [0.5, 3.0]
    assert not any(plots.values())
    fine = notes([-0.0, 0.25, 1, 1.004], [1, 1, 1, 3], [60] * 4, Measure=[1] * 4)
    au.display_onset_position_histogram(fine, bin_size=0.004, backend="bokeh", show_table=False)
    plot, = plots["bokeh"]
    assert plot.x_range.factors == ["0", "0.248", "1", "1.004"]
    assert not check_integrity([plot.x_range]).error
    assert [au._format_onset_bin_label(v) for v in [-0.0, 0.25, 1.004]] == ["0", "0.25", "1.004"]


def test_monophony_checks_rounded_triplets_and_logical_duration():
    triplets = notes([0, 0.333333, 0.666667], [0.333334, 0.333334, 0.333333], [60, 62, 64])
    assert au.check_monophonic_input(triplets)["is_monophonic"]
    assert not au.check_monophonic_input(triplets, overlap_tolerance=1e-7)["is_monophonic"]
    tied = notes([0, 1], [1, 1], [60, 64], **{"Logical Duration": [2, 1]})
    with pytest.raises(ValueError, match="Non-monophonic"):
        au.check_monophonic_input(tied, raise_on_polyphony=True)
    assert au.check_monophonic_input(tied, duration_candidates=["Duration"])["is_monophonic"]
    tied["Logical Duration"] = np.inf
    fallback = au.check_monophonic_input(tied)
    assert fallback["duration_column"] == "Duration" and fallback["is_monophonic"]
    tied["Voice"] = ["S", "A"]
    tied["Logical Duration"] = [2, 1]
    groups = au.check_monophonic_input(tied)
    assert groups["is_monophonic"] and groups["checked_by_voice"] and len(groups["groups"]) == 2


@pytest.mark.parametrize(("onsets", "durations", "expected", "strict"), [
    ([0, 1, 1 + 1e-6, 1], [1, 0, 0, 1], 1, 2),
    ([0, 0.5], [1, 0], 2, 2),
    ([0, 0.5, 0.5, 0.5], [1, 0, 0, 0], 2, 4),
    ([0, 0], [1, 0], 1, 1),
    ([0, 1 - 1e-6], [1, 0], 1, 1),
])
def test_monophony_grace_notes(onsets, durations, expected, strict):
    df = notes(onsets, durations, [60] * len(onsets))
    report = au.check_monophonic_input(df)
    opt_in = au.check_monophonic_input(df, allow_grace_groups=False)
    assert report["valid_note_count"] == len(df)
    assert report["max_polyphony"] == expected
    assert report["is_monophonic"] == (expected == 1)
    assert opt_in["max_polyphony"] == strict
    assert opt_in["is_monophonic"] == (strict == 1)
    if strict > 1:
        assert opt_in["first_overlap"]["active_count"] == strict
    if expected > 1:
        assert report["first_overlap"]["active_count"] == expected
        with pytest.raises(ValueError, match="Non-monophonic"):
            au.melodic_interval_distribution(df)
        with pytest.raises(ValueError, match="Non-monophonic"):
            au.display_successive_pitch_transition_heatmaps(df, backend="none", show_table=False)


@pytest.mark.parametrize(("onsets", "durations", "peak"), [
    ([0.0, 0.5], [1.0, 1.0], 2),
    ([0.0, 0.5, 0.75, 0.875], [1.0, 0.25, 0.75, 0.0625], 3),
])
def test_monophony_reports_exact_contiguous_overlap_and_peak(onsets, durations, peak):
    df = notes(onsets, durations, [60] * len(onsets))
    result = au.check_monophonic_input(df, by_voice=False)
    assert result["first_overlap"] == {"group": None, "start": 0.5, "end": 1.0, "active_count": peak}
    assert result["num_overlap_spans"] == 1
    assert result["max_polyphony"] == peak


def test_unpitched_rows_are_excluded_before_sequential_monophony_check():
    df = notes([0, 0.25, 1], [1, 0.5, 1], [60, np.nan, 64])
    assert not au.check_monophonic_input(df)["is_monophonic"]
    assert au.melodic_interval_distribution(df)[1].tolist() == [4.0]
    result, = au.display_successive_pitch_transition_heatmaps(df, backend="none", show_table=False)
    assert result["pitch_matrix"].loc["C4", "E4"] == 1


def test_grace_order_and_tie_continuation_filters():
    grace = notes([0, 1, 1], [1, 1, 0], [60, 60, 62], grace=[pd.NA, pd.NA, True])
    assert au.melodic_interval_distribution(grace)[1].tolist() == [0.0]
    counts, intervals = au.melodic_interval_distribution(grace, include_grace_notes=True)
    assert intervals.tolist() == [2.0, -2.0]
    assert counts["interval"].tolist() == ["-M2", "+M2"]
    plotted_counts = au.display_melodic_interval_distribution(grace, include_grace_notes=True, backend="none", show_table=False)
    assert_frame_equal(counts, plotted_counts)
    transitions = au.display_successive_pitch_transition_heatmaps(
        grace, include_grace_notes=True, backend="none", show_table=False,
    )[0]["pitch_matrix"]
    assert transitions.loc["C4", "D4"] == transitions.loc["D4", "C4"] == 1
    same_time = notes([0, 0, 1], [1, 1, 1], [67, 60, 64])
    assert au.melodic_interval_distribution(same_time, require_monophonic=False)[1].tolist() == [-7.0, 4.0]
    flags = ["start", " STOP ", "Both", "continue", "middle", "medial", "terminal", "m", "t", None]
    tied = notes(list(range(10)), [1] * 10, [60] * 9 + [64], tied=flags)
    assert au.melodic_interval_distribution(tied)[1].tolist() == [4.0]
    assert au.melodic_interval_distribution(tied, drop_tied_continuations=False)[1].tolist() == [0.0] * 8 + [4.0]
    default = au.display_successive_pitch_transition_heatmaps(tied, backend="none", show_table=False)
    assert default[0]["pitch_matrix"].loc["C4", "C4"] == 0


@pytest.mark.parametrize(("options", "expected"), [
    ({}, [2.0, 10.0, 2.0]),
    ({"break_on_rest": True}, [2.0, 2.0]),
    ({"max_gap": 1.99}, [2.0, 2.0]),
    ({"max_gap": 2.0}, [2.0, 10.0, 2.0]),
])
def test_gap_rules_shared_by_intervals_and_transitions(options, expected):
    df = notes([0, 1, 4, 5], [1, 1, 1, 1], [60, 62, 72, 74])
    assert au.melodic_interval_distribution(df, **options)[1].tolist() == expected
    matrix = au.display_successive_pitch_transition_heatmaps(
        df, backend="none", show_table=False, **options,
    )[0]["pitch_matrix"]
    assert matrix.loc["D4", "C5"] == int(10.0 in expected)
    assert matrix.to_numpy().sum() == len(expected)


def test_break_on_rest_uses_overlap_tolerance_once():
    df = notes([0.0, 1.15, 2.2], [1.0] * 3, [60, 64, 67])
    options = {"break_on_rest": True, "overlap_tolerance": 0.1}
    assert au.melodic_interval_distribution(df, **options)[1].tolist() == [3.0]
    result, = au.display_successive_pitch_transition_heatmaps(df, backend="none", show_table=False, **options)
    pitch = result["pitch_matrix"]
    assert pitch.index.tolist() == pitch.columns.tolist() == ["E4", "G4"]
    assert pitch.loc["E4", "G4"] == 1


def test_transition_axes_exclude_pitch_in_single_note_voice():
    df = notes([0, 1, 0], [1, 1, 1], [60, 64, 71], Voice=["A", "A", "B"])
    result, = au.display_successive_pitch_transition_heatmaps(df, backend="none", show_table=False)
    pitch = result["pitch_matrix"]
    assert pitch.index.tolist() == pitch.columns.tolist() == ["C4", "E4"]
    assert pitch.loc["C4", "E4"] == 1


@pytest.mark.parametrize("function", [au.melodic_interval_distribution, au.display_successive_pitch_transition_heatmaps])
def test_sequential_column_guards(function):
    df = pd.DataFrame({"local_onset": [0.0, 0.0], "measure": [1, "2a"], "MIDI": [60, 62]})
    with pytest.raises(ValueError, match="measure-relative"):
        function(df, require_monophonic=False)
    with pytest.raises(ValueError, match="require a duration column"):
        function(df.assign(measure=1), require_monophonic=False, max_gap=0.25)


def test_fractional_intervals_keep_numeric_grouping_and_direction():
    df = notes([0, 1, 2, 3, 4], [1] * 5, [60, 60.2, 60, 60, 60.2000001])
    counts, _ = au.melodic_interval_distribution(df)
    assert counts.to_dict("list") == {
        "interval": ["-0.2 st", "P1", "+0.2 st"],
        "count": [1, 1, 2],
        "mean_semitones": [-0.2, 0.0, 0.2],
    }


@pytest.mark.parametrize(("mode", "expected"), [("row", 2 / 3), ("column", 1.0), ("all", 2 / 5)])
def test_transition_normalization_precedes_top_k(mode, expected):
    df = notes(list(range(6)), [1] * 6, [60, 67, 60, 67, 60, 64])
    result = au.display_successive_pitch_transition_heatmaps(
        df, normalize=mode, max_pitches=2, backend="none", show_table=False,
    )[0]
    pitch, pc = result["pitch_matrix"], result["pc_matrix"]
    assert pitch.index.tolist() == pitch.columns.tolist() == ["C4", "G4"]
    assert pitch.loc["C4", "G4"] == pytest.approx(expected)
    assert pc.shape == (12, 12) and pc.loc["C", "G"] == pytest.approx(expected)
    built = au.build_successive_pitch_transitions(df, normalize=mode, max_pitches=2)
    assert_frame_equal(built["pitch_matrix"], pitch)
    assert_frame_equal(built["pc_matrix"], pc)
    assert built["transition_count"] == 5
    assert built["pitch_counts"].index.tolist() == ["C4", "E4", "G4"]
    assert built["pitch_counts"].loc["C4", "E4"] == 1
    assert built["pitch_counts"].loc["C4", "G4"] == built["pc_counts"].loc["C", "G"] == 2
    assert np.issubdtype(built["pc_counts"].to_numpy().dtype, np.integer)


@pytest.mark.parametrize("mode", [False, None, "count"])
def test_transition_counts_and_deterministic_pitch_limits(mode):
    df = notes([0, 1, 2], [1, 1, 1], [67, 60, 64])
    result = au.display_successive_pitch_transition_heatmaps(
        df, normalize=mode, max_pitches=2, backend="none", show_table=False,
    )[0]
    pitch, pc = result["pitch_matrix"], result["pc_matrix"]
    assert pitch.index.tolist() == pitch.columns.tolist() == ["C4", "E4"]
    assert pitch.loc["C4", "E4"] == pc.loc["C", "E"] == 1
    assert all(pd.api.types.is_integer_dtype(dtype) for dtype in [*pitch.dtypes, *pc.dtypes])


@pytest.mark.parametrize(("df", "message"), [
    (pd.DataFrame(), "Empty selection"),
    (notes([0, 1], [1, 1], [np.nan, np.nan]), "No valid onset/MIDI rows"),
    (notes([0], [1], [60]), "Not enough notes"),
])
def test_transition_builder_is_silent_and_display_keeps_empty_diagnostics(df, message, capsys):
    result = au.build_successive_pitch_transitions(df)
    assert result == dict(pitch_matrix=None, pc_matrix=None, pitch_counts=None, pc_counts=None,
                          transition_count=0)
    assert capsys.readouterr().out == ""
    shown, = au.display_successive_pitch_transition_heatmaps(df, source_labels=["test"], backend="none")
    assert shown == dict(label="test", pitch_matrix=None, pc_matrix=None)
    assert message in capsys.readouterr().out


def test_transition_builder_preserves_normalization_validation_and_alias_precedence():
    df = notes([0, 1, 2], [1, 1, 1], [60, 60, 62])
    with pytest.raises(ValueError, match="Unsupported normalize"):
        au.build_successive_pitch_transitions(df, normalize="invalid")
    built = au.build_successive_pitch_transitions(df, normalize="invalid", normalize_rows=True)
    assert built["pitch_counts"].loc["C4", "D4"] == 1
    assert built["pitch_matrix"].loc["C4", "D4"] == 0.5


@pytest.mark.parametrize("values", [
    [6, 6, 0, 0], np.array([3, 3, 0, 0]), pd.Series([1, 1, 0, 0]),
    {"C": 1, "D": 1, "E": 0, "F": 0},
    pd.DataFrame({"Pitch": ["C", "D", "E", "F"], "count": [1, 1, 0, 0], "other": 1}),
])
def test_shannon_entropy_uses_supplied_bins_and_log_base(values):
    result = au.shannon_entropy(values)
    assert result["entropy"] == pytest.approx(1)
    assert result["max_entropy"] == pytest.approx(2)
    assert result["normalized_entropy"] == pytest.approx(0.5)
    assert result["perplexity"] == pytest.approx(2)
    assert result["observed_categories"] == 2 and result["support_size"] == 4
    in_nats = au.shannon_entropy(values, base=math.e, support_size=2)
    assert in_nats["entropy"] == pytest.approx(math.log(2))
    assert in_nats["normalized_entropy"] == pytest.approx(1)
    assert in_nats["perplexity"] == pytest.approx(2)


def test_shannon_entropy_empty_constant_and_custom_values():
    for values, size in [([], 0), ([0] * 12, 12), (pd.DataFrame({"count": []}), 0)]:
        result = au.shannon_entropy(values)
        assert all(math.isnan(result[key]) for key in ("entropy", "normalized_entropy", "perplexity"))
        assert result["support_size"] == size
        assert result["observed_categories"] == result["total_weight"] == 0
    assert au.shannon_entropy([], support_size=8)["max_entropy"] == pytest.approx(3)
    constant = au.shannon_entropy(pd.DataFrame({"PC": ["D"], "custom": [4]}))
    assert math.copysign(1, constant["entropy"]) == 1
    assert constant["entropy"] == constant["normalized_entropy"] == 0
    assert constant["perplexity"] == 1 and constant["total_weight"] == 4
    assert au.shannon_entropy(pd.DataFrame({"count": [1, 1], "freq": [8, 0]}),
                              value_column="freq")["entropy"] == 0
    assert au.shannon_entropy([1e308, 1e308])["entropy"] == 1


@pytest.mark.parametrize("base", [0, -1, 0.5, 1, np.nan, np.inf, "unknown"])
def test_information_helpers_reject_invalid_log_bases(base):
    for fn, args in [(au.shannon_entropy, ([1],)), (au.markov_transition_entropy, ([[1]],)),
                     (au.jensen_shannon_divergence, ([1], [1]))]:
        with pytest.raises(ValueError, match="base"):
            fn(*args, base=base)


@pytest.mark.parametrize("bad_weight", [-1, np.nan, np.inf, -np.inf, 1j])
def test_information_helpers_reject_invalid_weights(bad_weight):
    for fn, args in [(au.shannon_entropy, ([bad_weight],)), (au.markov_transition_entropy, ([[bad_weight]],)),
                     (au.jensen_shannon_divergence, ([1], [bad_weight]))]:
        with pytest.raises(ValueError, match="finite, nonnegative"):
            fn(*args)


@pytest.mark.parametrize("size", [0, 1, 2.5, True, np.inf])
def test_entropy_helpers_validate_explicit_support(size):
    with pytest.raises(ValueError, match="support_size"):
        au.shannon_entropy([1, 1, 0], support_size=size)
    with pytest.raises(ValueError, match="support_size"):
        au.markov_transition_entropy([[1, 1, 0]], support_size=size)


def test_markov_weights_use_outgoing_counts_and_align_by_label():
    counts = pd.DataFrame([[2, 2, 0], [0, 0, 1], [0, 0, 0]], index=["C", "D", "E"])
    result = au.markov_transition_entropy(counts)
    assert result["active_states"] == 2 and result["total_transitions"] == 5
    assert result["support_size"] == 3
    np.testing.assert_array_equal(result["row_entropies"], [1, 0, np.nan])
    np.testing.assert_allclose(result["state_weights"], [0.8, 0.2, 0])
    assert result["entropy_rate"] == pytest.approx(0.8)
    assert result["perplexity"] == pytest.approx(2 ** 0.8)
    assert result["state_weights"].index.equals(counts.index)
    assert au.markov_transition_entropy(counts / 5)["entropy_rate"] == pytest.approx(0.8)
    row_normalized = counts.div(counts.sum(axis=1).replace(0, 1), axis=0)
    for matrix, weighting in [(row_normalized, "empirical"), (counts, "uniform")]:
        assert au.markov_transition_entropy(matrix, stationary_weights=weighting)["entropy_rate"] == 0.5
    for weights in [{"D": 3, "C": 1}, pd.Series({"D": 3, "C": 1}), [1, 3, 0]]:
        weighted = au.markov_transition_entropy(counts, stationary_weights=weights)
        assert weighted["entropy_rate"] == 0.25
        np.testing.assert_array_equal(weighted["state_weights"], [0.25, 0.75, 0])
    for weights in [{"E": 1}, {"unknown": 1}, [], [0, 0, 0], [-1, 1, 0], "unknown"]:
        with pytest.raises(ValueError, match="stationary_weights"):
            au.markov_transition_entropy(counts, stationary_weights=weights)


def test_markov_stationary_handles_periodicity_and_differs_from_empirical_weighting():
    cycle = [[0, 17, 0], [0, 0, 3], [1, 0, 0]]
    periodic = au.markov_transition_entropy(cycle, stationary_weights="stationary")
    np.testing.assert_allclose(periodic["state_weights"], [1 / 3] * 3)
    assert periodic["entropy_rate"] == 0
    chain = np.array([[1, 1], [1, 3]])
    result = au.markov_transition_entropy(chain, stationary_weights="stationary")
    np.testing.assert_allclose(result["state_weights"], [1 / 3, 2 / 3])
    assert result["entropy_rate"] == pytest.approx((1 + 2 * au.shannon_entropy([1, 3])["entropy"]) / 3)
    transient = au.markov_transition_entropy([[0, 1], [0, 1]], stationary_weights="stationary")
    np.testing.assert_allclose(transient["state_weights"], [0, 1], atol=1e-12)
    inactive = au.markov_transition_entropy(np.diag([1, 0]), stationary_weights="stationary")
    np.testing.assert_array_equal(inactive["state_weights"], [1, 0])
    slow = au.markov_transition_entropy([[1, 1e-20], [2e-20, 1]], stationary_weights="stationary")
    np.testing.assert_allclose(slow["state_weights"], [2 / 3, 1 / 3])


@pytest.mark.parametrize(("values", "message"), [
    ([[1, 1]], "square"),
    ([[0, 1], [0, 0]], "dangling"),
    (np.eye(3), "ambiguous"),
    (np.zeros((2, 2)), "at least one active"),
    (pd.DataFrame([[1, 2], [3, 4]], index=["C", "D"], columns=["D", "C"]), "identical row and column labels"),
])
def test_markov_stationary_rejects_invalid_or_ambiguous_chains(values, message):
    with pytest.raises(ValueError, match=message):
        au.markov_transition_entropy(values, stationary_weights="stationary")


@pytest.mark.parametrize("matrix", [np.zeros((0, 3)), np.zeros((2, 0)), np.zeros((2, 3))])
def test_markov_empty_and_zero_transition_matrices(matrix):
    result = au.markov_transition_entropy(matrix)
    assert all(math.isnan(result[key]) for key in ("entropy_rate", "normalized_entropy_rate", "perplexity"))
    assert result["active_states"] == result["total_transitions"] == 0
    assert result["support_size"] == matrix.shape[1]
    assert len(result["state_weights"]) == matrix.shape[0]
    assert result["row_entropies"].isna().all()
    assert (result["state_weights"] == 0).all()


def test_jensen_shannon_labeled_alignment_and_units():
    p = pd.DataFrame({"Pitch": ["G", "C", "D"], "count_raw": [0, 3, 1], "count": [0, .75, .25]})
    q = pd.Series({"E": 2, "D": 2})
    result = au.jensen_shannon_divergence(p, q)
    positional = au.jensen_shannon_divergence([.75, .25, 0], [0, .5, .5])
    assert result == pytest.approx(positional)
    assert result == pytest.approx(au.jensen_shannon_divergence(q, p))
    assert result["shared_categories"] == 1 and result["union_categories"] == 3
    assert au.jensen_shannon_divergence(p, {"D": 5, "C": 15})["divergence"] == 0
    disjoint = au.jensen_shannon_divergence({"C": 7}, {"D": 1}, base=math.e)
    assert disjoint["divergence"] == pytest.approx(math.log(2))
    assert disjoint["distance"] == pytest.approx(math.sqrt(math.log(2)))
    assert disjoint["normalized_divergence"] == disjoint["normalized_distance"] == 1
    custom = pd.DataFrame({"labels": ["C", "D"], "weights": [3, 1], "irrelevant": [8, 9]})
    assert au.jensen_shannon_divergence(custom, {"D": 1, "C": 3}, value_column="weights",
                                       label_column="labels")["distance"] == 0
    indexed = pd.DataFrame({"amount": [1, 3]}, index=["D", "C"])
    assert au.jensen_shannon_divergence(indexed, p)["distance"] == 0
    iv_a, _ = au.melodic_interval_distribution(notes([0, 1, 2], [1, 1, 1], [60, 62, 64]))
    iv_b, _ = au.melodic_interval_distribution(notes([0, 1, 2], [1, 1, 1], [60, 62, 60]))
    iv_jsd = au.jensen_shannon_divergence(iv_a, iv_b)
    assert iv_jsd["shared_categories"] == 1 and iv_jsd["union_categories"] == 2
    assert iv_jsd["divergence"] == pytest.approx(au.jensen_shannon_divergence([1, 0], [0.5, 0.5])["divergence"])


@pytest.mark.parametrize(("p", "q", "message"), [
    ([], [], "nonzero length"), ([1], [1, 2], "same nonzero length"),
    ({"C": 1}, [1], "labeled"), ({"C": 0}, {"C": 1}, "positive total weight"),
    (pd.Series([1, 1], index=["C", "C"]), {"C": 1}, "unique"),
    (pd.DataFrame({"onset_within_measure": [1, 1], "meter_group": ["2/4", "3/4"], "count": [2, 1]}),
     {1: 1}, "unique"),
    (pd.DataFrame({"amount": [1], "weight": [2]}), {1: 1}, "value_column"),
    (pd.DataFrame({"count": [1], "foo": ["C"], "bar": ["D"]}), {1: 1}, "label_column"),
])
def test_jensen_shannon_rejects_ambiguous_or_empty_distributions(p, q, message):
    with pytest.raises(ValueError, match=message):
        au.jensen_shannon_divergence(p, q)


@pytest.mark.parametrize(("color", "expected"), [
    ("#FA8072", "salmon"), ("FA8072", "salmon"), ("#f80", "#ff8800"),
    ("orange", "orange"), ("purple", "purple"), ("salmon", "salmon"), ("oops!!", "black"),
])
def test_color_parsing(color, expected):
    assert au._hex_to_rgb(color) == to_rgb(expected)
    assert au._normalize_color_input(color, 2, [])[:1] == [color]


@pytest.mark.parametrize("invalid", [np.nan, np.inf, -np.inf, pd.NA, True, np.bool_(False), "nan", "inf"])
def test_invalid_pitch_filter_bounds(invalid):
    assert au._parse_pitch_bound_for_filter(invalid) is None


def test_piano_roll_filters_result_offsets_and_event_overlays(monkeypatch):
    df = notes([0, 1, 2, 3, 4], [1] * 5, [11, 58, 60, 81, 64], Measure=["1", "2", "2a", None, "3"])
    df["Voice"] = ["A", "B", "B", "A", "B"]
    df["xml_id"] = ["n1", "n2", "n2a", "n3", None]
    events = pd.DataFrame({"type": ["barline", "barline", "rest"], "Global Onset": [1.25, 2.0, 2.75], "Voice": ["B", "A", "B"]})
    results = [{"df_pitch": df, "measure_offsets": [0.0, 1.5, 3.0], "df_events": events}]
    calls = []
    monkeypatch.setattr(au, "draw_piano_roll", lambda selection, **kwargs: calls.append(kwargs))
    selection = au.display_filtered_piano_roll(
        df, measure_range=(2, 2), pitch_range="B-3-B-5", voice_query=["B"], onset_range=(1, 3),
        results=results, display_selection=False, colorize_voices=True,
    )
    assert selection["Measure"].tolist() == ["2", "2a"]
    assert au.extract_selected_xml_ids(selection) == ["#n2", "#n2a"]
    assert au.extract_selected_xml_ids(df)[-1] == "#n3"
    assert au.extract_selected_xml_ids(None) == au.extract_selected_xml_ids(selection[["MIDI"]]) == []
    assert calls[-1]["measure_offsets"] == [1.5, 3.0]
    assert calls[-1]["voice_color_order"] == ["A", "B"]
    au.display_filtered_piano_roll(
        df, results=results, onset_range=(1, 3), voice_query="^B$", display_selection=False,
        plot_parsed_barlines_with_voice_coloring=True,
    )
    assert calls[-1]["measure_offsets"] == [1.25]
    assert calls[-1]["barline_events"]["Global Onset"].tolist() == [1.25]
    low = au.display_filtered_piano_roll(df, pitch_range="C-1-C4", plotting_backend="none", display_selection=False)
    assert low["MIDI"].tolist() == [11, 58, 60]
    assert len(calls) == 2


@pytest.mark.parametrize("backend", ["bokeh", "plt", "none"])
def test_plotting_backends_and_label_inference(backend, plots):
    alpha_df, _ = measure_notes([1, 1, 1])
    alpha_df["MIDI"] = [60, 62, 64]
    alpha_df["Pitch"] = ["C4", "D4", "E4"]
    beta_df = alpha_df.iloc[:2].copy()
    opts = {"backend": backend, "show_table": False, "float_format": ".2f"}
    pitch = au.display_pitch_distribution(alpha_df, beta_df, pitch_axis="pitch", order_axis_by="midi", **opts)
    assert list(pitch) == ["alpha_df", "beta_df"]
    au.display_pitch_class_distributions(alpha_df, beta_df, **opts)
    au.display_duration_distribution(alpha_df, beta_df, **opts)
    au.display_melodic_interval_distribution(alpha_df, **opts)
    au.display_successive_pitch_transition_heatmaps(alpha_df, **opts)
    au.display_onset_position_histogram(alpha_df, **opts)
    au.display_filtered_piano_roll(alpha_df, plotting_backend=backend, display_selection=False)
    count_opts = {"backend": backend, "float_format": ".2f"}
    au.plot_pitch_distribution(pitch["alpha_df"], "Pitch", **count_opts)
    dur, col = au.build_duration_counts(alpha_df)
    au.plot_duration_distribution(dur, col, **count_opts)
    if backend == "none":
        assert not any(plots.values())
    else:
        assert len(plots[backend]) == 10
        if backend == "bokeh":
            combined_pitch, _, _, interval, pitch_heatmap, *_ = plots["bokeh"]
            for bar in (combined_pitch, interval, *plots["bokeh"][-2:]):
                assert bar.xaxis.major_label_orientation == 1.0
                assert isinstance(bar.yaxis[0].formatter, NumeralTickFormatter)
                assert bar.yaxis[0].formatter.format == "0.00"
            assert interval.select_one(HoverTool).tooltips[0] == ("interval", "@x")
            assert ("value", "@value") in pitch_heatmap.select_one(HoverTool).tooltips


@pytest.fixture(scope="module")
def bach_result():
    return parse_fixture("test_corpus/parser_robustness/Bach-JS_Ein_feste_Burg.mei")


def parse_fixture(path, **options):
    results, *_ = camat.parse_files(
        [str(ROOT / path)],
        backend="none", display_preview_df_pitch=False, display_preview_df_events=False,
        include_xml_ids=True, parse_enharmonic=True, quiet_native_warnings=True,
        **options,
    )
    return results[0]


def test_bach_reference_pickup_split_bar_and_logical_duration(bach_result):
    df = bach_result["df_pitch"]
    events = bach_result["df_events"]
    offsets = bach_result["measure_offsets"]
    metadata = {"reference_df": df, "events_df": events, "measure_offsets": offsets}
    full, full_summary = au.build_onset_position_counts(df, **metadata)
    assert full["count_raw"].sum() == len(df) == 235
    assert len(offsets) == 14
    full_debug = debug(full_summary)
    assert full_debug.loc[14, "measure_span_quarters"] == 3.0
    assert full_debug.loc[14, "measure_handling"].startswith("incomplete_final_left_aligned")
    assert full_summary["total_distance_quarters"] == 48.0
    fallback = au.build_onset_position_counts(df, events_df=events)[1]
    pickup = debug(fallback).loc[1]
    assert pickup["measure_start"] == -1.0 and pickup["measure_metcon"] == "false"
    expected = full_debug.loc[6]
    assert expected["measure_handling"] == "short_internal_merged"
    assert expected["first_onset_within_measure"] == 3.0
    assert expected["last_onset_within_measure"] == 3.5
    for selection in [df[df["Measure"].between(2, 5)], df[df["Measure"] == 5]]:
        selected, summary = au.build_onset_position_counts(selection, **metadata)
        assert selected["count_raw"].sum() == len(selection)
        assert debug(summary).loc[6].equals(expected)
    logical, col = au.build_duration_counts(df)
    assert col == "Logical Duration"
    assert (logical[col] * logical["count"]).sum() == pytest.approx(192.0)
    assert df["Duration"].sum() == pytest.approx(191.0)


def test_bach_soprano_and_bass_entropy_benchmarks(bach_result):
    df = bach_result["df_pitch"]
    soprano = df[df["Voice"] == "P1 - Voice 1"]
    bass = df[df["Voice"] == "P2 - Voice 2"]
    pitches, _ = au.build_pitch_counts(soprano, axis_option="pitch")
    soprano_pc, *_ = au.build_pitch_class_distributions(soprano)
    bass_pc, *_ = au.build_pitch_class_distributions(bass)
    for stats, expected in [
        (au.shannon_entropy(pitches), (52, 9, 9, 2.831202, 0.893145, 7.116669)),
        (au.shannon_entropy(soprano_pc, support_size=12), (52, 8, 12, 2.619288, 0.730632, 6.144466)),
        (au.shannon_entropy(bass_pc, support_size=12), (61, 8, 12, 2.799054, 0.780777, 6.959842)),
    ]:
        keys = ("total_weight", "observed_categories", "support_size", "entropy", "normalized_entropy", "perplexity")
        assert tuple(stats[key] for key in keys) == pytest.approx(expected, abs=5e-7, rel=0)

    comparison = au.jensen_shannon_divergence(soprano_pc, bass_pc)
    assert (comparison["shared_categories"], comparison["union_categories"]) == (7, 9)
    assert (comparison["divergence"], comparison["distance"]) == pytest.approx(
        (0.114511, 0.338394), abs=5e-7, rel=0,
    )

    transitions = au.build_successive_pitch_transitions(soprano)
    assert transitions["transition_count"] == 51
    for counts, expected in [
        (transitions["pitch_counts"], (9, 9, 1.199693, 0.378461, 2.296908)),
        (transitions["pc_counts"], (8, 12, 1.234773, 0.344431, 2.353443)),
    ]:
        assert counts.shape == (expected[1], expected[1])
        rate = au.markov_transition_entropy(counts)
        assert rate["total_transitions"] == 51
        keys = ("active_states", "support_size", "entropy_rate", "normalized_entropy_rate", "perplexity")
        assert tuple(rate[key] for key in keys) == pytest.approx(expected, abs=5e-7, rel=0)


def test_buxtehude_opening_seven_bars_keep_their_own_meter_and_downbeats():
    score = parse_fixture("test_corpus/Buxtehude-Anhang-S._185_musicxml_verovio.mei")
    counts, summary = au.build_onset_position_counts(
        score["df_pitch"], events_df=score["df_events"], measure_offsets=score["measure_offsets"],
    )
    opening = debug(summary).loc[1:7]
    assert opening["measure_handling"].eq("regular").all()
    assert opening["display_span_quarters"].eq(3.0).all()
    assert opening["first_onset_within_measure"].eq(0.0).all()
    three_quarter = counts[counts["measure_span_quarters"].eq(3.0)]
    assert three_quarter["meter_group"].str.startswith("~3/4 or 6/8").all()
    assert three_quarter["measure_count"].unique().tolist() == [7]
    assert debug(summary).loc[8:, "display_span_quarters"].tolist() == [4.0] * 10


@pytest.fixture(scope="module")
def hummel_first_voice():
    score = parse_fixture(
        "test_corpus/validation_baseline/Hummel_Preludes_Op67_No11.mei", filter_zero_duration=False,
    )
    return score["df_pitch"].query("Voice == 'P1 - Voice 1'")


@pytest.mark.parametrize(("start", "end", "onset", "size"), [
    (24.0, 26.0, 24.75, 4),
    (26.5, 28.0, 27.5, 21),
])
def test_hummel_melodic_grace_runs_are_monophonic(hummel_first_voice, start, end, onset, size):
    passage = hummel_first_voice[hummel_first_voice["Global Onset"].between(start, end)]
    run = passage[passage["Duration"].eq(0)]
    assert run["Global Onset"].tolist() == [onset] * size
    assert run["grace"].isna().any()
    report = au.check_monophonic_input(passage, by_voice=True)
    assert report["is_monophonic"] and report["max_polyphony"] == 1
    assert au.check_monophonic_input(passage, by_voice=True, allow_grace_groups=False)["max_polyphony"] == size
    _, default_intervals = au.melodic_interval_distribution(passage)
    _, with_grace = au.melodic_interval_distribution(passage, include_grace_notes=True)
    assert len(with_grace) == len(default_intervals) + size
    result, = au.display_successive_pitch_transition_heatmaps(
        passage, backend="none", show_table=False, include_grace_notes=True,
    )
    assert result["pitch_matrix"].to_numpy().sum() == len(with_grace)


def test_real_grace_ties_and_duration_semantics():
    fx = ROOT / "tests/fixtures/duration_semantics.mei"
    collapsed, uncollapsed = [
        _verovio_common_mei_dataframes(
            str(fx), parse_enharmonic=True, include_xml_ids=True, include_note_attachments=True,
            collapse_tied_pitch_events=collapse, quiet_native_warnings=True,
        )[0]
        for collapse in (True, False)
    ]
    assert len(collapsed) == 13 and len(uncollapsed) == 16
    assert collapsed["Duration"].sum() == pytest.approx(8.5)
    counts, col = au.build_duration_counts(collapsed, round_decimals=None)
    assert (counts[col] * counts["count"]).sum() == pytest.approx(11.75)
    assert au.check_monophonic_input(collapsed)["is_monophonic"]
    for gap_options in ({}, {"break_on_rest": True}):
        clean, a = au.melodic_interval_distribution(collapsed, **gap_options)
        unmerged, b = au.melodic_interval_distribution(uncollapsed, **gap_options)
        assert_frame_equal(clean, unmerged)
        assert a.tolist() == b.tolist() and 0.0 not in a.tolist()
        heatmaps = au.display_successive_pitch_transition_heatmaps(
            [collapsed, uncollapsed], backend="none", show_table=False, **gap_options,
        )
        assert_frame_equal(heatmaps[0]["pitch_matrix"], heatmaps[1]["pitch_matrix"])


@pytest.mark.parametrize("measure", [1, 10])
def test_statistics_notebook_custom_voice_and_empty_selection(measure):
    path = ROOT / "notebooks/df_statistics.ipynb"
    nb = json.loads(path.read_text(encoding="utf-8"))
    cells = [cell for cell in nb["cells"] if cell["cell_type"] == "code"]
    assert nb["nbformat"] == 4
    assert all(cell["execution_count"] is None and cell["outputs"] == [] for cell in cells)
    selection_cell, = ["".join(cell["source"]) for cell in cells if "COMPARE_SELECTION = True" in "".join(cell["source"])]
    duration_cell, = ["".join(cell["source"]) for cell in cells if "DURATION_COLUMN =" in "".join(cell["source"])]
    interval_cell, = ["".join(cell["source"]) for cell in cells if "INTERVAL_NORMALIZE =" in "".join(cell["source"])]
    onset_cell, = ["".join(cell["source"]) for cell in cells if "ONSET_BIN_SIZE =" in "".join(cell["source"])]
    assert 'DURATION_COLUMN = "Logical Duration"' in duration_cell

    df = notes([0], [1], [60], Measure=[measure], Voice=["Soprano"])
    scope = {
        "df_pitch": df, "results": [], "PLOTTING_BACKEND": "none",
        "display_filtered_piano_roll": au.display_filtered_piano_roll,
        "display_melodic_interval_distribution": au.display_melodic_interval_distribution,
        "display_onset_position_histogram": au.display_onset_position_histogram,
        "dfs_by_name": {},
    }
    exec(compile(selection_cell, str(path), "exec"), scope)
    assert scope["VOICE_QUERY"] == ["Soprano"]
    if measure == 1:
        assert scope["analysis_labels"] == ["selection", "full score"]
        assert_frame_equal(scope["analysis_sources"][0], df)
    else:
        assert scope["selection"].empty
        assert scope["analysis_sources"] is df
        assert scope["analysis_labels"] == ["full score"]

    exec(compile(interval_cell, str(path), "exec"), scope)
    exec(compile(onset_cell, str(path), "exec"), scope)
    if measure == 10:
        assert scope["interval_counts"].empty
        assert scope["onset_position_counts"]["count_raw"].sum() == 1
