from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from camat.pattern_search import resize_kernel, run_pattern_search, transform_kernel


@pytest.fixture
def motif():
    kernel = np.zeros((6, 16))
    kernel[0, :8] = 1
    kernel[5, 8:10] = 1
    kernel[3, 10:12] = 1
    kernel[2, 12:] = 1
    return kernel


@pytest.mark.parametrize("dtype", [np.int8, np.uint8, np.float32])
@pytest.mark.parametrize("encoding", ["auto", "ternary"])
def test_ternary_retrograde_keeps_distinct_repeated_notes(dtype, encoding):
    kernel = np.array([[0, 2, 1, 1, 2, 1, 0],
                       [2, 2, 0, 2, 1, 1, 1],
                       [0, 0, 0, 0, 0, 0, 0]], dtype=dtype)
    expected = [[0, 2, 1, 2, 1, 1, 0],
                [2, 1, 1, 1, 0, 2, 2],
                [0, 0, 0, 0, 0, 0, 0]]
    reversed_grid = transform_kernel(kernel, "retrograde", encoding=encoding)
    np.testing.assert_array_equal(reversed_grid, expected)
    np.testing.assert_array_equal(reversed_grid > 0, (kernel > 0)[:, ::-1])
    np.testing.assert_array_equal(transform_kernel(reversed_grid, "R", encoding=encoding), kernel)
    np.testing.assert_array_equal(transform_kernel(kernel, "RI", encoding=encoding), reversed_grid[::-1])
    np.testing.assert_array_equal(transform_kernel(reversed_grid, "I"), transform_kernel(kernel, "RI"))
    assert reversed_grid.dtype == kernel.dtype and not np.shares_memory(reversed_grid, kernel)


def test_ternary_retrograde_keeps_cropped_sustains_without_inventing_onsets():
    kernel = np.array([[1, 1, 0, 2, 1], [1, 1, 0, 0, 0], [1, 1, 2, 1, 1]])
    np.testing.assert_array_equal(transform_kernel(kernel, "R"),
                                  [[2, 1, 0, 1, 1], [0, 0, 0, 1, 1], [2, 1, 1, 1, 1]])
    for mode in ("raw", "binary"):
        np.testing.assert_array_equal(transform_kernel(kernel, "R", encoding=mode), kernel[:, ::-1])
    raw = np.array([[2, .5, 0], [4, 0, 1]])
    np.testing.assert_array_equal(transform_kernel(raw, "R"), raw[:, ::-1])
    prime = transform_kernel(kernel, "identity")
    assert not np.shares_memory(prime, kernel)
    np.testing.assert_array_equal(prime, kernel)


@pytest.mark.parametrize(("pivot", "axis"), [("C", 0), ("D♭", 2), ("C♯", 2), ("F#", 0), (0.5, 1), (5.5, 11)])
def test_chroma_inversion_pitch_class_axis_and_row_order(pivot, axis):
    grid = np.zeros((12, 4), dtype=int)
    grid[0, :2] = [2, 1]
    grid[7, 2:] = [2, 2]
    inverted = transform_kernel(grid, "I", representation="chroma", pivot=pivot)
    expected = np.zeros_like(grid)
    expected[axis, :2] = [2, 1]
    expected[(axis - 7) % 12, 2:] = [2, 2]
    np.testing.assert_array_equal(inverted, expected)
    np.testing.assert_array_equal(transform_kernel(inverted, "I", representation="chroma", pivot=pivot), grid)
    ri = transform_kernel(grid, "RI", representation="chroma", pivot=pivot)
    descending = transform_kernel(grid[::-1], "retrograde-inversion", representation="chroma",
                                  row_order="high_to_low", pivot=pivot)
    np.testing.assert_array_equal(ri, descending[::-1])
    np.testing.assert_array_equal(ri, transform_kernel(inverted, "R", representation="chroma"))


@pytest.mark.parametrize(("options", "message"), [
    ({"representation": "unknown"}, "representation"),
    ({"row_order": None}, "row_order"),
    ({"transformation": "reverse-depth"}, "Unknown transformation"),
    ({"encoding": "unknown"}, "encoding"),
    ({"representation": "chroma"}, "12 pitch-class rows"),
    ({"pivot": "C4"}, "no pitch-axis labels"),
])
def test_transform_kernel_validates_options(options, message):
    with pytest.raises(ValueError, match=message):
        transform_kernel(np.zeros((2, 3)), **options)


@pytest.mark.parametrize("pivot", [True, np.bool_(False), 0.3, np.nan, np.inf, "C4", "unknown"])
def test_chroma_pivot_is_validated_even_for_prime(pivot):
    with pytest.raises(ValueError, match="pivot"):
        transform_kernel(np.zeros((12, 3)), representation="chroma", pivot=pivot)


@pytest.mark.parametrize("bad_value", [np.inf, np.nan, -1, 1.1, 3])
def test_explicit_ternary_encoding_validates_all_cells(bad_value):
    with pytest.raises(ValueError, match="only 0, 1, or 2"):
        transform_kernel(np.array([[0, 2, bad_value]]), encoding="ternary")


def test_chroma_inversion_requires_pivot_but_retrograde_does_not():
    grid = np.eye(12)
    with pytest.raises(ValueError, match="explicit pitch-class pivot"):
        transform_kernel(grid, "I", representation="chroma")
    np.testing.assert_array_equal(transform_kernel(grid, "R", representation="chroma"), grid[:, ::-1])


@pytest.mark.parametrize("method", ["nearest", "bilinear", "area"])
@pytest.mark.parametrize("factor,height,destinations", [(1.5, 9, [0, 8, 4, 3]), (2, 11, [0, 10, 6, 4])])
def test_interval_scaling_moves_each_note_once(motif, method, factor, height, destinations):
    expected = np.zeros((height, 16))
    for dest, source in zip(destinations, [0, 5, 3, 2]):
        expected[dest] = motif[source]
    result = resize_kernel(motif, factor, 1, pitch_mode="intervals", method=method)
    np.testing.assert_array_equal(result, expected)
    assert result.sum() == 16
    np.testing.assert_array_equal(result.sum(axis=0), np.ones(16))


@pytest.mark.parametrize("method", ["nearest", "bilinear", "area"])
def test_fixed_pitch_does_not_move_or_thicken_notes(motif, method):
    result = resize_kernel(motif, 2.5, 1, pitch_mode="fixed", method=method)
    np.testing.assert_array_equal(result, motif)
    assert not np.shares_memory(result, motif)


@pytest.mark.parametrize("rounding,height,row", [("nearest", 9, 4), ("floor", 8, 4), ("ceil", 9, 5)])
def test_pitch_quantization_is_explicit(rounding, height, row):
    kernel = np.zeros((6, 1))
    kernel[3, 0] = 1
    result = resize_kernel(kernel, 1.5, 1, pitch_mode="intervals", rounding=rounding)
    assert result.shape == (height, 1)
    assert result[row, 0] == 1
    assert result.sum() == 1


def test_compressed_pitch_collisions_merge_by_maximum():
    # Source rows 0 and 1 both quantize to row 0; row 2 maps to row 1.
    kernel = np.array([[.4, .1], [.7, .6], [.3, .8]])
    result = resize_kernel(kernel, .5, 1, pitch_mode="intervals")
    np.testing.assert_array_equal(result, [[.7, .6], [.3, .8]])


def test_line_preservation_does_not_remove_chord_tones():
    kernel = np.array([[1, 0], [1, 1], [0, 1]])
    result = resize_kernel(kernel, 2, 1, pitch_mode="intervals", time_mode="events")
    np.testing.assert_array_equal(result, [[1, 0], [0, 0], [1, 1], [0, 0], [0, 1]])
    np.testing.assert_array_equal(result.sum(axis=0), kernel.sum(axis=0))


@pytest.mark.parametrize("rounding", ["nearest", "floor", "ceil"])
@pytest.mark.parametrize("scale_y,scale_x", [(.5, .5), (1.5, .75), (2, 1.5), (2, 2)])
def test_event_scaling_preserves_monophony(motif, rounding, scale_y, scale_x):
    result = resize_kernel(
        motif, scale_y, scale_x, pitch_mode="intervals", time_mode="events",
        method="bilinear", rounding=rounding,
    )
    assert np.all((result == 0) | (result == 1))
    # The input has no rests: common boundary mapping still partitions time.
    np.testing.assert_array_equal(result.sum(axis=0), np.ones(result.shape[1]))


@pytest.mark.parametrize("method", ["bilinear", "area"])
def test_event_mode_avoids_time_interpolation_chord(method):
    kernel = np.eye(2)
    interpolated = resize_kernel(kernel, 1, 1.5, pitch_mode="fixed", method=method)
    np.testing.assert_array_equal(interpolated[:, 1], [.5, .5])
    assert (interpolated[:, 1] >= .5).sum() == 2
    events = resize_kernel(kernel, 1, 1.5, pitch_mode="fixed", time_mode="events")
    np.testing.assert_array_equal(events, [[1, 1, 0], [0, 0, 1]])


def test_event_compression_drops_collapsed_notes_without_extending_them():
    kernel = np.array([[1, 1, 1, 0], [0, 0, 0, 1]])
    result = resize_kernel(kernel, 1, .5, pitch_mode="fixed", time_mode="events")
    np.testing.assert_array_equal(result, [[1, 1], [0, 0]])


@pytest.mark.parametrize("rounding,expected", [
    ("nearest", [[1, 1, 0], [0, 0, 1]]),
    ("floor", [[1, 0, 0], [0, 1, 1]]),
    ("ceil", [[1, 1, 0], [0, 0, 1]]),
])
def test_event_rounding_controls_shared_note_boundary(rounding, expected):
    result = resize_kernel(np.eye(2), 1, 1.5, pitch_mode="fixed", time_mode="events", rounding=rounding)
    np.testing.assert_array_equal(result, expected)


def test_event_mode_preserves_rests_and_separated_runs():
    result = resize_kernel([[1, 0, 1]], 1, 2, pitch_mode="fixed", time_mode="events")
    np.testing.assert_array_equal(result, [[1, 1, 0, 0, 1, 1]])


def test_area_sampling_retains_fractional_coverage_of_short_notes():
    kernel = np.array([[1, 0, 0, 0]])
    np.testing.assert_array_equal(resize_kernel(kernel, 1, .5), [[0, 0]])
    np.testing.assert_allclose(resize_kernel(kernel, 1, .5, method="area"), [[.5, 0]])
    np.testing.assert_allclose(resize_kernel([[1, 0, 1]], 1, 2/3, method="area"), [[2/3, 2/3]])


def test_area_resize_repeats_at_integer_scales_and_preserves_mean_coverage(motif):
    np.testing.assert_array_equal(resize_kernel(motif, 2, 2, method="area"), motif.repeat(2, 0).repeat(2, 1))
    resized = resize_kernel(motif, .75, 1.5, method="area")
    assert resized.mean() == pytest.approx(motif.mean())


@pytest.mark.parametrize("pitch_mode", ["fixed", "intervals", "stretch"])
def test_one_pitch_and_one_time_cell_are_well_defined(pitch_mode):
    result = resize_kernel([[1]], 2, 2, pitch_mode=pitch_mode, time_mode="events")
    np.testing.assert_array_equal(result, np.ones((2 if pitch_mode == "stretch" else 1, 2)))


@pytest.mark.parametrize("padding", ["valid", "same"])
def test_search_finds_planted_interval_and_time_augmentation(motif, padding):
    expected = np.zeros((11, 32))
    expected[0, :16] = 1
    expected[10, 16:20] = 1
    expected[6, 20:24] = 1
    expected[4, 24:] = 1
    host = np.zeros((15, 38))
    host[2:13, 3:35] = expected
    results, kernels, key, raw = run_pattern_search(
        host, motif, metrics_to_run=["normalized_overlap", "normalized_cross_correlation"],
        kernel_scale_factors=[2], kernel_scale_axes=["both"],
        kernel_pitch_mode="intervals", kernel_time_mode="events", kernel_rounding="floor",
        kernel_resize_method="area", padding=padding, backend="none", top_n_matches=0,
    )
    assert "pitch=intervals, time=events, method=area, rounding=floor" in key
    np.testing.assert_array_equal(kernels[key], expected)
    assert raw.loc[2, 3] == 32
    assert results[key]["normalized_overlap"].loc[2, 3] == 1
    assert results[key]["normalized_cross_correlation"].loc[2, 3] == pytest.approx(1)


def test_search_can_keep_area_weights_or_threshold_them():
    kernel = np.array([[1, 0, 0, 0]])
    host = np.array([[1, 0]])
    for binarize, expected in [(False, [[.5, 0]]), (True, [[1, 0]])]:
        results, kernels, key, raw = run_pattern_search(
            host, kernel, metrics_to_run=["normalized_overlap"],
            kernel_scale_factors=[.5], kernel_resize_method="area",
            kernel_pitch_mode="fixed", binarize_scaled_kernel=binarize,
            backend="none", top_n_matches=0,
        )
        np.testing.assert_allclose(kernels[key], expected)
        assert results[key]["normalized_overlap"].iloc[0, 0] == 1
        assert raw.iloc[0, 0] == expected[0][0]


@pytest.mark.parametrize("option", ["pitch_mode", "time_mode", "rounding"])
def test_invalid_policy_rejected_by_resize_and_search(option):
    with pytest.raises(ValueError, match=option):
        resize_kernel([[1]], 1, 1, **{option: "typo"})
    with pytest.raises(ValueError, match=option):
        run_pattern_search(
            [[1]], [[1]], metrics_to_run=["normalized_overlap"],
            backend="none", **{"kernel_" + option: "typo"},
        )


def test_events_rejects_soft_values_even_at_identity():
    with pytest.raises(ValueError, match="binary"):
        resize_kernel([[.5]], 1, 1, time_mode="events")


@pytest.mark.parametrize("value", [np.nan, np.inf, -1])
def test_invalid_weights_rejected(value):
    with pytest.raises(ValueError, match="finite and nonnegative"):
        resize_kernel([[value]], 1, 1)


@pytest.mark.parametrize("pitch_mode", ["intervals", "stretch", "fixed"])
@pytest.mark.parametrize("time_mode", ["events", "resample"])
@pytest.mark.parametrize("method", ["nearest", "bilinear", "area"])
@pytest.mark.parametrize("rounding", ["nearest", "floor", "ceil"])
def test_pitch_augmentation_is_row_order_invariant(pitch_mode, time_mode, method, rounding):
    kernel = np.zeros((8, 4))
    kernel[[0, 2, 7], [0, 1, 2]] = 1
    opts = dict(pitch_mode=pitch_mode, time_mode=time_mode, method=method, rounding=rounding)
    low = resize_kernel(kernel, 1.5, 1.5, row_order="low_to_high", **opts)
    high = resize_kernel(kernel[::-1], 1.5, 1.5, row_order="high_to_low", **opts)
    np.testing.assert_array_equal(low, high[::-1])
    if pitch_mode == "intervals":
        np.testing.assert_array_equal(np.flatnonzero(low.any(axis=1)), [0, 3, 11 if rounding == "ceil" else 10])


def test_run_infers_descending_kernel_axis_and_can_override_it():
    kernel = np.zeros((8, 2))
    kernel[[0, 2, 7], 0] = 1
    descending = pd.DataFrame(kernel[::-1], index=list(range(67, 59, -1)))
    opts = dict(metrics_to_run=["normalized_overlap"], kernel_pitch_mode="intervals",
                kernel_scale_factors=[1.5], kernel_scale_axes=["y"], backend="none")
    _, inferred, inferred_key, _ = run_pattern_search(np.ones((15, 2)), descending, **opts)
    _, explicit, explicit_key, _ = run_pattern_search(
        np.ones((15, 2)), descending, kernel_row_order="low_to_high", **opts
    )
    np.testing.assert_array_equal(inferred[inferred_key][::-1], resize_kernel(kernel, 1.5, 1, pitch_mode="intervals"))
    np.testing.assert_array_equal(explicit[explicit_key], resize_kernel(kernel[::-1], 1.5, 1, pitch_mode="intervals"))
    with pytest.raises(ValueError, match="row_order"):
        resize_kernel(kernel, 1, 1, row_order="descending")
    with pytest.raises(ValueError, match="row_order"):
        run_pattern_search(kernel, kernel, kernel_row_order="descending", **opts)


@pytest.mark.parametrize("width,scale,expected_width", [(45, 7 / 5, 63), (49, 1 / 49, 1)])
def test_event_floors_snap_near_integer_boundaries(width, scale, expected_width):
    result = resize_kernel(np.ones((1, width)), 1, scale, pitch_mode="fixed", time_mode="events", rounding="floor")
    np.testing.assert_array_equal(result, np.ones((1, expected_width)))


@pytest.mark.parametrize("method,mode,threshold", [
    ("nearest", "events", 0.0),
    ("area", "resample", 0.75),
])
def test_search_skips_collapsed_and_binarized_empty_variants(method, mode, threshold):
    result, kernels, key, raw = run_pattern_search(
        np.ones((1, 4)), [[1, 0]], metrics_to_run=["normalized_overlap"],
        kernel_scale_factors=[.5, 1], kernel_time_mode=mode, kernel_resize_method=method,
        binarize_threshold=threshold, backend="none",
    )
    assert list(result) == list(kernels) == [key] and "factor=1," in key
    assert raw is not None
