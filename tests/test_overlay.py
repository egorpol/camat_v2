import numpy as np
import pandas as pd
import pytest

from camat.overlay import build_match_records, compute_top_matches_df, overlay_top_matches_on_piano_roll


def test_top_matches_preserve_coordinate_labels_and_fixed_output_names():
    scores = pd.DataFrame([[np.inf, .25, .6], [1., np.nan, .8]],
                          index=pd.Index([-1, 0], name="score_norm"),
                          columns=pd.Index([-2, 0, 3], name="score_norm"))
    top = compute_top_matches_df(scores, top_n=3, min_score=.5, score_quantile=.5)
    assert top.columns.tolist() == ["row_idx", "col_idx", "score_norm"]
    assert list(top.itertuples(index=False, name=None)) == [(0, -2, 1.), (0, 3, .8)]


@pytest.mark.parametrize("order, expected", [("high_to_low", (64, 65)), ("low_to_high", (59, 60))])
def test_build_match_records_extrapolates_padded_coordinates_and_applies_origin(order, expected):
    matches = pd.DataFrame({"row_idx": [-1., 5], "col_idx": [-2, 3], "score_norm": [.8, .2]})
    raw = pd.DataFrame([[4.]], index=[-1], columns=[-2])
    records = build_match_records(matches, kernel_array=np.ones((2, 3)), conv_raw_df=raw,
                                  meta={"resolution": .25, "source_time_origin": -1.,
                                        "y_min": 60, "y_max": 64, "row_order": order})
    first, edge = records
    assert (first["time_start"], first["time_end"]) == (-1.5, -.75)
    assert (first["midi_low"], first["midi_high"]) == expected
    assert first["score_raw"] == 4.
    assert (edge["time_start"], edge["time_end"]) == (-.25, .5)
    assert np.isnan(edge["score_raw"])


@pytest.mark.parametrize("coordinate", ["row_idx", "col_idx"])
@pytest.mark.parametrize("invalid", [.5, np.nan, np.inf, "2"])
def test_build_match_records_rejects_non_integer_coordinates(coordinate, invalid):
    matches = pd.DataFrame({"row_idx": [0], "col_idx": [0], "score_norm": [1.]}).assign(**{coordinate: invalid})
    with pytest.raises(ValueError, match=coordinate):
        build_match_records(matches, kernel_array=[[1]], meta={"resolution": 1})


def test_build_match_records_rejects_chroma():
    matches = pd.DataFrame({"row_idx": [0], "col_idx": [0], "score_norm": [1.]})
    with pytest.raises(ValueError, match="Chroma.*MIDI"):
        build_match_records(matches, kernel_array=[[1]], meta={"resolution": 1, "y_mode": "Chroma"})


def test_overlay_range_includes_source_notes_and_padded_match():
    notes = pd.DataFrame({"MIDI": [60, 64], "Pitch": ["C4", "E4"],
                          "Global Onset": [0., 4.], "Duration": [1., 2.]})
    scores = pd.DataFrame([[1.]], index=[-3], columns=[-2])
    plot, matches = overlay_top_matches_on_piano_roll(
        notes, scores, kernel_source=[[1]], meta={"resolution": 1., "y_min": 60}, show=False,
    )
    assert matches.iloc[0]["time_start"] == -2
    assert plot.x_range.start <= -2 and plot.x_range.end >= 6
    assert plot.y_range.start <= 56 and plot.y_range.end >= 65
