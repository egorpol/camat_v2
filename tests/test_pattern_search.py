from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from camat.pattern_search import (
    _host_axis_labels,
    compute_metrics_for_variant,
    convolution_map,
    count_kernel_placements,
    kernel_placement_starts,
    pad_for_same,
    resize_kernel,
    run_pattern_search,
    score_kernel_at,
)


MATRIX = np.array([[1, 0, 1, 0], [0, 1, 0, 1]], dtype=float)
KERNEL = np.array([[1, 0], [0, 1]], dtype=float)


def _overlap(padding: str):
    results, scaled, variant, raw = run_pattern_search(
        MATRIX,
        KERNEL,
        metrics_to_run=["normalized_overlap"],
        backend="none",
        top_n_matches=1,
        padding=padding,
    )
    return results, scaled, variant, raw


def test_valid_padding_keeps_previous_shape() -> None:
    results, scaled, variant, raw = _overlap("valid")
    assert variant is not None
    df = results[variant]["normalized_overlap"]
    assert df.shape == (1, 3)
    assert raw is not None and raw.shape == (1, 3)
    assert list(df.index) == [0]
    assert list(df.columns) == [0, 1, 2]
    assert df.loc[0, 0] == pytest.approx(1.0)
    assert scaled[variant].shape == KERNEL.shape


def test_same_padding_matches_host_shape_and_interior_scores() -> None:
    results_v, _, variant_v, _ = _overlap("valid")
    results_s, _, variant_s, raw_s = _overlap("same")
    df_v = results_v[variant_v]["normalized_overlap"]
    df_s = results_s[variant_s]["normalized_overlap"]
    assert df_s.shape == MATRIX.shape
    assert raw_s is not None and raw_s.shape == MATRIX.shape
    # Host top-left (0, 0) is interior; score matches valid convolution.
    assert df_s.loc[0, 0] == pytest.approx(float(df_v.loc[0, 0]))
    assert -1 in list(df_s.index)
    assert -1 in list(df_s.columns)


def test_count_kernel_placements_valid_and_same() -> None:
    assert count_kernel_placements((2, 4), (2, 2), padding="valid") == (1, 3, 3)
    assert count_kernel_placements((2, 4), (2, 2), padding="same") == (2, 4, 8)
    assert count_kernel_placements((2, 4), (2, 2), padding="valid", stride_x=2) == (1, 2, 2)


def test_pad_for_same_output_size() -> None:
    padded, pad_y, pad_x = pad_for_same(MATRIX, KERNEL)
    assert pad_y == 1 and pad_x == 1
    assert padded.shape == (3, 5)
    assert np.array_equal(padded[1:3, 1:5], MATRIX)


def test_invalid_padding_raises() -> None:
    with pytest.raises(ValueError, match="padding"):
        run_pattern_search(
            MATRIX,
            KERNEL,
            metrics_to_run=["normalized_overlap"],
            backend="none",
            padding="full",
        )


def test_convolution_map_matches_run_pattern_search() -> None:
    for padding in ("valid", "same"):
        scores, rows, cols, meta = convolution_map(MATRIX, KERNEL, padding=padding)
        results, _, variant, _ = _overlap(padding)
        df = results[variant]["normalized_overlap"]
        assert scores.shape == df.shape
        assert np.allclose(scores, df.to_numpy(dtype=float))
        assert len(rows) == scores.shape[0]
        assert len(cols) == scores.shape[1]
        if padding == "valid":
            assert meta["pad_y"] == 0 and meta["pad_x"] == 0
            assert meta["padded_shape"] == MATRIX.shape
        else:
            assert meta["padded_shape"][0] > MATRIX.shape[0]


def test_score_kernel_at_perfect_diagonal() -> None:
    window, product, raw, norm = score_kernel_at(MATRIX, KERNEL, 0, 0)
    assert window.shape == KERNEL.shape
    assert raw == pytest.approx(2.0)
    assert norm == pytest.approx(1.0)
    assert np.array_equal(product, KERNEL)


def test_kernel_placement_starts_valid_and_same() -> None:
    rows, cols = kernel_placement_starts((2, 4), (2, 2), padding="valid")
    assert rows == [0]
    assert cols == [0, 1, 2]
    rows_s, cols_s = kernel_placement_starts((2, 4), (2, 2), padding="same")
    assert rows_s == [0, 1]
    assert cols_s == [0, 1, 2, 3]
    n_row, n_col, n_total = count_kernel_placements((2, 4), (2, 2), padding="same")
    assert (n_row, n_col, n_total) == (len(rows_s), len(cols_s), 8)


def test_resize_kernel_legacy_bilinear_is_explicit() -> None:
    kernel = np.array([[1, 0, 1, 0, 1, 0]], dtype=float)
    # 6 * 0.75 = 4.5 → Python 3 rounds halves to even → 4 columns.
    compressed = resize_kernel(kernel, 1.0, 0.75, method="bilinear")
    assert compressed.shape == (1, 4)
    identity = resize_kernel(kernel, 1.0, 1.0)
    assert np.array_equal(identity, kernel)
    doubled = resize_kernel(kernel, 1.0, 2.0, method="bilinear")
    assert doubled.shape == (1, 12)
    assert doubled[0, 0] == pytest.approx(1.0)
    assert doubled[0, -1] == pytest.approx(0.0)
    # Corner-preserving bilinear is not nearest-neighbour block repeat.
    assert not np.allclose(doubled, np.repeat(kernel, 2, axis=1))


def _bach_motif() -> np.ndarray:
    # Opening V1 motif from the explainer, without parsing/network dependencies.
    kernel = np.zeros((6, 16))
    kernel[0, :8] = 1
    kernel[5, 8:10] = 1
    kernel[3, 10:12] = 1
    kernel[2, 12:] = 1
    return kernel


@pytest.mark.parametrize("scale_y,scale_x", [(1, 2), (2, 1), (2, 2), (3, 2)])
def test_integer_enlargement_repeats_every_cell(scale_y, scale_x) -> None:
    kernel = _bach_motif()
    expected = kernel.repeat(scale_y, axis=0).repeat(scale_x, axis=1)
    enlarged = resize_kernel(kernel, scale_y, scale_x)
    np.testing.assert_array_equal(enlarged, expected)
    assert enlarged.sum() == 16 * scale_y * scale_x
    assert not np.shares_memory(enlarged, kernel)
    np.testing.assert_array_equal(
        resize_kernel(enlarged, 1 / scale_y, 1 / scale_x), kernel
    )


def test_nearest_fractional_resize_and_singleton_axes() -> None:
    # 6 * .75 = 4.5 rounds to 4; output centres select source columns 0,2,3,5.
    kernel = np.array([[1, 0, 1, 0, 1, 0]])
    np.testing.assert_array_equal(resize_kernel(kernel, 1, .75), [[1, 1, 0, 0]])
    # Exact boundary ties select the higher source index, including size 1.
    np.testing.assert_array_equal(resize_kernel(kernel, 1, .01), [[0]])
    np.testing.assert_array_equal(resize_kernel([[1]], 2, 3), np.ones((2, 3)))
    identity = resize_kernel(kernel, 1, 1)
    np.testing.assert_array_equal(identity, kernel)
    assert not np.shares_memory(identity, kernel)


@pytest.mark.parametrize("factor", [0, -1, np.nan, np.inf, -np.inf])
def test_invalid_resize_factors_fail_in_both_entry_points(factor) -> None:
    with pytest.raises(ValueError, match="finite and positive"):
        resize_kernel(KERNEL, factor, 1)
    with pytest.raises(ValueError, match="finite and positive"):
        run_pattern_search(
            MATRIX, KERNEL, metrics_to_run=["normalized_overlap"],
            kernel_scale_factors=[factor], backend="none",
        )


@pytest.mark.parametrize("kernel", [[], [1, 0], np.empty((0, 2)), np.ones((1, 1, 1))])
def test_resize_rejects_empty_or_non_matrix_kernel(kernel) -> None:
    with pytest.raises(ValueError, match="nonempty 2D"):
        resize_kernel(kernel, 2, 2)


def test_resize_rejects_unknown_method_even_at_identity() -> None:
    with pytest.raises(ValueError, match="method"):
        resize_kernel(KERNEL, 1, 1, method="typo")


@pytest.mark.parametrize("padding", ["valid", "same"])
@pytest.mark.parametrize("method", ["nearest", "bilinear"])
def test_search_finds_independently_planted_doubled_motif(padding, method) -> None:
    kernel = _bach_motif()
    expected = kernel.repeat(2, axis=0).repeat(2, axis=1)
    # At (2,4), the plant is on both stride lattices, including the same border.
    host = np.zeros((18, 40))
    host[2:14, 4:36] = expected
    results, kernels, key, raw = run_pattern_search(
        host, kernel,
        metrics_to_run=["normalized_overlap", "normalized_cross_correlation"],
        kernel_scale_factors=[2], kernel_scale_axes=["both"],
        kernel_resize_method=method, stride_y=2, stride_x=2,
        padding=padding, backend="none", top_n_matches=0,
    )
    assert results[key]["normalized_overlap"].loc[2, 4] == pytest.approx(1)
    ncc = results[key]["normalized_cross_correlation"].loc[2, 4]
    if method == "nearest":
        np.testing.assert_array_equal(kernels[key], expected)
        assert raw.loc[2, 4] == 64
        assert ncc == pytest.approx(1)
    else:
        # Legacy loses four 1s. Containment alone cannot detect this distortion.
        assert np.count_nonzero(kernels[key] != expected) == 4
        assert raw.loc[2, 4] == 60
        assert ncc < 1


def test_normalized_overlap_allows_extra_host_notes() -> None:
    scores, *_ = convolution_map(np.ones((2, 2)), KERNEL)
    assert scores[0, 0] == 1
    assert not np.array_equal(np.ones((2, 2)), KERNEL)


@pytest.mark.parametrize("padding", ["valid", "same"])
@pytest.mark.parametrize("stride", [(1, 1), (2, 3)])
@pytest.mark.parametrize("weights", ["binary", "soft_kernel", "soft_both"])
def test_all_metrics_match_direct_window_reference(padding, stride, weights) -> None:
    rng = np.random.default_rng(31)
    host = rng.random((7, 11))
    if weights != "soft_both":
        host = (host > .6).astype(float)
    kernel = rng.random((3, 4))
    if weights == "binary":
        kernel = (kernel > .6).astype(float)
    names = ["normalized_overlap", "precision", "iou", "jaccard", "f1", "dice", "tversky",
             "cross_covariance", "normalized_cross_correlation"]
    arrays, _, rows, cols, py, px, work = compute_metrics_for_variant(
        host, kernel, metrics=names, padding=padding,
        stride_y=stride[0], stride_x=stride[1], tversky_alpha=.75, tversky_beta=1.5,
    )
    expected = {name: np.zeros((len(rows), len(cols))) for name in names}
    centered_kernel = kernel - kernel.mean()
    for ri, row in enumerate(rows):
        for ci, col in enumerate(cols):
            window = work[row:row + 3, col:col + 4]
            centered_window = window - window.mean()
            cov = (centered_window * centered_kernel).sum()
            denom = np.linalg.norm(centered_window) * np.linalg.norm(centered_kernel)
            tp, k_sum, w_sum = (window * kernel).sum(), kernel.sum(), window.sum()
            expected["normalized_overlap"][ri, ci] = tp / k_sum
            expected["precision"][ri, ci] = tp / w_sum if w_sum else 0
            expected["iou"][ri, ci] = expected["jaccard"][ri, ci] = tp / (k_sum + w_sum - tp)
            expected["f1"][ri, ci] = expected["dice"][ri, ci] = 2 * tp / (k_sum + w_sum)
            expected["tversky"][ri, ci] = tp / (tp + .75 * (k_sum - tp) + 1.5 * (w_sum - tp))
            expected["cross_covariance"][ri, ci] = cov
            expected["normalized_cross_correlation"][ri, ci] = cov / denom if denom else 0
    for name in names:
        np.testing.assert_allclose(arrays[name], expected[name], atol=1e-12)
    scores, *_ = convolution_map(
        host, kernel, padding=padding, stride_y=stride[0], stride_x=stride[1],
    )
    np.testing.assert_allclose(scores, expected["normalized_overlap"], atol=1e-12)
    raw, *_ = convolution_map(
        host, kernel, padding=padding, stride_y=stride[0], stride_x=stride[1], normalize=False,
    )
    np.testing.assert_allclose(raw, expected["normalized_overlap"] * kernel.sum(), atol=1e-12)


def test_convolution_map_empty_when_kernel_does_not_fit() -> None:
    scores, rows, cols, _ = convolution_map(
        np.ones((2, 2)), np.ones((3, 2)), padding="valid"
    )
    assert scores.shape == (0, 0)
    assert rows == []
    assert cols == []


@pytest.mark.parametrize("convert", [list, pd.DataFrame])
def test_metrics_coerce_array_likes_and_keep_requested_order(convert):
    matrices = [[1., 0., 1.], [0., 1., 0.]], [[1., 0.], [0., 1.]]
    metrics = ["iou", "cross_covariance", "iou", "normalized_overlap", "normalized_cross_correlation"]
    expected = compute_metrics_for_variant(*matrices, metrics=metrics)
    arrays, frames, rows, cols, py, px, work = compute_metrics_for_variant(
        *(convert(grid) for grid in matrices), metrics=metrics
    )
    assert list(arrays) == list(frames) == list(dict.fromkeys(metrics))
    assert (rows, cols, py, px) == expected[2:6]
    np.testing.assert_array_equal(work, matrices[0])
    for metric in arrays:
        np.testing.assert_array_equal(arrays[metric], expected[0][metric])
        pd.testing.assert_frame_equal(frames[metric], expected[1][metric])


@pytest.mark.parametrize("bad_grid", [[[np.nan]], [[np.inf]], [1], np.empty((1, 0))])
def test_compute_metrics_rejects_bad_inputs(bad_grid):
    with pytest.raises(ValueError, match="matrix"):
        compute_metrics_for_variant(bad_grid, KERNEL)
    with pytest.raises(ValueError, match="scaled_kernel"):
        compute_metrics_for_variant(MATRIX, bad_grid)


def test_search_rejects_unknown_metrics_and_zero_source():
    with pytest.raises(ValueError, match="Unknown metric 'typo'"):
        compute_metrics_for_variant(MATRIX, KERNEL, metrics=["iou", "typo"])
    with pytest.raises(ValueError, match="Unknown metric 'typo'"):
        run_pattern_search(MATRIX, KERNEL, metrics_to_run=["iou", "typo"], backend="none")
    with pytest.raises(ValueError, match="all zeros"):
        run_pattern_search(MATRIX, np.zeros_like(KERNEL), metrics_to_run=["iou"], backend="none")


@pytest.mark.parametrize("metric", ["precision", "iou", "jaccard", "f1", "dice", "tversky"])
def test_set_metrics_validate_bounds_and_handle_empty_sets(metric):
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        compute_metrics_for_variant(-MATRIX, KERNEL, metrics=[metric])
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        run_pattern_search(MATRIX, 2 * KERNEL, metrics_to_run=[metric], backend="none")
    scores, *_ = compute_metrics_for_variant(np.zeros_like(MATRIX), np.zeros_like(KERNEL),
                                              metrics=[metric], tversky_alpha=0, tversky_beta=0)
    np.testing.assert_array_equal(scores[metric], 0)


@pytest.mark.parametrize("parameter,value", [("tversky_alpha", -1), ("tversky_beta", np.nan), ("tversky_alpha", np.inf)])
def test_pattern_entry_points_validate_tversky_weights(parameter, value):
    with pytest.raises(ValueError, match=parameter):
        compute_metrics_for_variant(MATRIX, KERNEL, metrics=["tversky"], **{parameter: value})
    with pytest.raises(ValueError, match=parameter):
        run_pattern_search(MATRIX, KERNEL, metrics_to_run=["tversky"], backend="none", **{parameter: value})


def test_same_padding_preserves_named_pickup_and_descending_pitch_axes():
    host = pd.DataFrame(np.ones((3, 4)), index=pd.Index([72, 71, 70], name="MIDI"),
                        columns=pd.Index([-1.0, -.75, -.5, -.25], name="Time"))
    results, _, key, raw = run_pattern_search(
        host, KERNEL, metrics_to_run=["iou", "normalized_overlap", "iou"], padding="same", backend="none",
    )
    assert list(results[key]) == ["iou", "normalized_overlap"]
    for frame in [*results[key].values(), raw]:
        pd.testing.assert_index_equal(frame.index, pd.Index([73, 72, 71], name="MIDI"))
        pd.testing.assert_index_equal(frame.columns, pd.Index([-1.25, -1.0, -.75, -.5], name="Time"))


@pytest.mark.parametrize("labels,expected", [
    ([0, 1, 2], [-1, 0, 1, 2, 3]),
    ([.1, .2, .3], [0., .1, .2, .3, .4]),
    ([8, 6, 3], [10, 8, 6, 3, 0]),
    ([0., .25, 1.], [-.25, 0., .25, 1., 1.75]),
    ([3, 1, 2], ["pad(-1)", 3, 1, 2, "pad(3)"]),
    (["pad(-1)", "B", "pad(3)"], ["pad(-1)_", "pad(-1)", "B", "pad(3)", "pad(3)_"]),
    ([3], [2, 3, 4]),
    ([.5], [-.5, .5, 1.5]),
])
def test_axis_labels_extrapolate_or_use_unique_sentinels(labels, expected):
    actual = _host_axis_labels(labels, list(range(len(expected))), 1)
    assert actual == expected
    assert [type(label) for label in actual] == [type(label) for label in expected]


def test_run_reuses_raw_overlap(monkeypatch):
    from camat import pattern_search

    original = pattern_search._window_overlap
    calls = []

    def count_overlap(windows, kernel):
        calls.append(kernel.shape)
        return original(windows, kernel)

    monkeypatch.setattr(pattern_search, "_window_overlap", count_overlap)
    results, _, key, raw = run_pattern_search(MATRIX, KERNEL, metrics_to_run=["normalized_overlap"], backend="none")
    assert calls == [KERNEL.shape]
    pd.testing.assert_frame_equal(raw, results[key]["normalized_overlap"] * KERNEL.sum())


def test_ncc_is_exact_for_constants_and_preserves_a_small_signal_near_an_outlier():
    metric = "normalized_cross_correlation"
    host = np.full((20, 20), .1)
    kernel = np.eye(3)
    scores, *_ = compute_metrics_for_variant(host, kernel, metrics=[metric])
    np.testing.assert_array_equal(scores[metric], 0)
    scores, *_ = compute_metrics_for_variant(MATRIX, np.full(KERNEL.shape, .1), metrics=[metric])
    np.testing.assert_array_equal(scores[metric], 0)
    host[0, 0] = 1e8
    scores, *_ = compute_metrics_for_variant(host, kernel, metrics=[metric])
    assert scores[metric][0, 0] > 0
    assert np.count_nonzero(scores[metric]) == 1
    host[-3:, -3:] = 1e-7 * kernel
    scores, *_ = compute_metrics_for_variant(host, kernel, metrics=[metric])
    assert scores[metric][-1, -1] == 1.0
    scores, *_ = compute_metrics_for_variant(1e-7 * kernel, kernel, metrics=[metric])
    assert scores[metric][0, 0] == 1.0


@pytest.mark.parametrize("soft", [False, True])
def test_fft_scores_match_selected_direct_placements(soft):
    rng = np.random.default_rng(3)
    host, kernel = rng.random((60, 500)), rng.random((15, 48))
    if not soft:
        host, kernel = (host >= .6).astype(float), (kernel >= .6).astype(float)
    host[20:35, 100:148] = kernel
    names = ["normalized_overlap", "precision", "cross_covariance", "normalized_cross_correlation"]
    maps, *_ = compute_metrics_for_variant(host, kernel, metrics=names)
    raw, *_ = convolution_map(host, kernel, normalize=False)
    k0 = kernel - kernel.mean()
    for row, col in [(0, 0), (12, 340), (20, 100), (45, 452)]:
        window = host[row:row+15, col:col+48]
        shared = (window * kernel).sum()
        w0 = window - window.mean()
        covariance = (w0 * k0).sum()
        expected = [shared / kernel.sum(), shared / window.sum(), covariance,
                    covariance / (np.linalg.norm(w0) * np.linalg.norm(k0))]
        np.testing.assert_allclose([maps[m][row, col] for m in names], expected, atol=1e-12, rtol=0)
        assert raw[row, col] == pytest.approx(shared, abs=1e-12)
    correlation = maps["normalized_cross_correlation"]
    assert correlation[20, 100] == 1.0
    assert ((correlation >= -1) & (correlation <= 1)).all()


def test_soft_precision_preserves_quiet_windows_after_a_dense_prefix():
    host = np.full((30, 200), 1e-14)
    host[0, :150] = 1.
    host[-8:, -20:] = 0.
    kernel = np.full((8, 20), .5)
    scores, *_ = compute_metrics_for_variant(host, kernel, metrics=["precision", "tversky"],
                                              tversky_alpha=0, tversky_beta=0)
    assert scores["precision"][10, 10] == pytest.approx(.5, abs=1e-12)
    assert scores["tversky"][10, 10] == 1.
    assert scores["precision"][-1, -1] == scores["tversky"][-1, -1] == 0.


def test_fft_nonbinary_zero_blocks_have_exact_zero_overlap():
    rng = np.random.default_rng(17)
    host = rng.random((60, 500))
    host[:, 200:300] = 0.0
    kernel = (rng.random((15, 48)) >= 0.7).astype(float)
    maps, *_ = compute_metrics_for_variant(host, kernel, metrics=["normalized_overlap"])
    conv, *_ = convolution_map(host, kernel, normalize=False)
    results, _, key, raw = run_pattern_search(
        host, kernel, metrics_to_run=["normalized_overlap"], backend="none", top_n_matches=0
    )
    # Windows completely inside columns 200..299 (cols 200..252) must be exact 0.0.
    np.testing.assert_array_equal(maps["normalized_overlap"][:, 200:253], 0.0)
    np.testing.assert_array_equal(conv[:, 200:253], 0.0)
    np.testing.assert_array_equal(raw.iloc[:, 200:253].to_numpy(), 0.0)
    assert float(maps["normalized_overlap"].min()) >= 0.0
    assert float(results[key]["normalized_overlap"].to_numpy().min()) >= 0.0


def test_ncc_zeroes_one_ulp_computed_constant_arrays():
    near_const = np.array([[0.1 + 0.2, 0.3], [0.3, 0.3]], dtype=float)
    var_grid = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=float)
    for host, kern in ((near_const, var_grid), (var_grid, near_const), (near_const, near_const)):
        arrs, *_ = compute_metrics_for_variant(host, kern, metrics=["normalized_cross_correlation"])
        assert arrs["normalized_cross_correlation"][0, 0] == 0.0
    # Also inside a larger non-constant host.
    host_mixed = np.zeros((4, 4), dtype=float)
    host_mixed[0, 0] = 1.0
    host_mixed[2:, 2:] = near_const
    arrs, *_ = compute_metrics_for_variant(host_mixed, var_grid, metrics=["normalized_cross_correlation"])
    assert arrs["normalized_cross_correlation"][2, 2] == 0.0


def test_default_variant_key_unchanged_for_inferred_descending_kernel_at_unit_scale():
    kernel = pd.DataFrame(np.eye(2), index=[64, 63])
    _, _, key, _ = run_pattern_search(
        np.eye(4), kernel, metrics_to_run=["normalized_overlap"], backend="none", top_n_matches=0
    )
    assert key == "axis=x, factor=1, scale_y=1.000, scale_x=1.000"


def test_search_transforms_ternary_kernel_before_resizing_and_preserves_variant_order():
    kernel = np.array([[0, 2, 1, 1, 2, 1, 0], [0, 0, 2, 1, 0, 0, 0]])
    expected = np.array([[0, 0, 0, 2, 1, 0, 0], [0, 2, 1, 2, 1, 1, 0]]).repeat(2, axis=1)
    host = np.zeros((4, 22))
    host[1:3, 5:19] = expected > 0
    results, kernels, key, _ = run_pattern_search(
        host, kernel, kernel_scale_factors=[2], kernel_transformations=["prime", "ri", "RI", "R"],
        binarize_scaled_kernel=False, metrics_to_run=["normalized_overlap"],
        backend="none", top_n_matches=0,
    )
    assert [name.split(", ")[-1] for name in results] == ["transform=P", "transform=RI", "transform=R"]
    assert key.endswith("transform=R")
    ri = next(name for name in results if name.endswith("transform=RI"))
    np.testing.assert_array_equal(kernels[ri], expected)
    assert results[ri]["normalized_overlap"].loc[1, 5] == pytest.approx(1)


def test_search_kernel_encoding_raw_preserves_weighted_grid_values():
    weighted = np.array([[1.0, 2.0, 2.0, 1.0]])
    _, kernels, key, _ = run_pattern_search(
        np.ones((2, 6)), weighted, kernel_transformations="R", kernel_encoding="raw",
        binarize_scaled_kernel=False, metrics_to_run=["normalized_overlap"],
        backend="none", top_n_matches=0,
    )
    np.testing.assert_array_equal(kernels[key], [[1.0, 2.0, 2.0, 1.0]])


def test_search_chroma_inversion_uses_inferred_pitch_order_and_explicit_axis():
    kernel = np.zeros((12, 3))
    kernel[11, :2] = 1  # C
    kernel[4, 2] = 1    # G
    expected = np.zeros_like(kernel)
    expected[7, :2] = 1  # C -> E around D
    expected[2, 2] = 1   # G -> A around D
    results, kernels, key, _ = run_pattern_search(
        expected, pd.DataFrame(kernel, index=range(11, -1, -1)),
        kernel_representation="chroma", kernel_transformations="I", kernel_inversion_pivot="D",
        metrics_to_run=["normalized_overlap"], backend="none", top_n_matches=0,
    )
    assert key.endswith(", transform=I, pivot=D")
    np.testing.assert_array_equal(kernels[key], expected)
    assert results[key]["normalized_overlap"].iloc[0, 0] == 1


@pytest.mark.parametrize(("options", "error"), [
    ({"kernel_transformations": []}, "at least one"),
    ({"kernel_transformations": ["R", "unknown"]}, "Unknown transformation"),
    ({"kernel_transformations": "RI", "kernel_representation": "chroma"}, "explicit pitch-class pivot"),
])
def test_run_pattern_search_validates_transformations(options, error):
    with pytest.raises(ValueError, match=error):
        run_pattern_search(np.eye(12), np.eye(12), metrics_to_run=["normalized_overlap"],
                           backend="none", **options)
