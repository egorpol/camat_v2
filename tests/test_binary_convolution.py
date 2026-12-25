from __future__ import annotations

import numpy as np
import pytest

from camat.binary_convolution import (
    EXAMPLE_PATTERNS,
    animate_sliding_window,
    binary_score_details,
    choose_placements,
    make_random_host,
    plot_kernel_augmentations,
    plot_kernel_scales,
    resolve_example_pattern,
)


@pytest.mark.parametrize("max_frames", [1, 5, None])
def test_animation_checkpoints_fill_all_previous_placements_and_replay(max_frames):
    anim, scores = animate_sliding_window(np.eye(6), np.eye(2), max_frames=max_frames)
    assert scores.shape == (5, 5)
    frames = list(anim.new_frame_seq())
    assert len(frames) == (25 if max_frames is None else max_frames)
    anim._init_draw()
    _, image = anim._func(frames[-1])
    np.testing.assert_array_equal(image.get_array(), scores)
    _, image = anim._func(frames[0])
    replay = image.get_array()
    if max_frames == 1:
        np.testing.assert_array_equal(replay, scores)
    else:
        assert replay[0, 0] == scores[0, 0]
        assert np.ma.count_masked(replay) == 24
        _, image = anim._func(frames[1])
        assert np.ma.count(image.get_array()) == (7 if max_frames == 5 else 2)


@pytest.mark.parametrize("max_frames", [0, -1, 2.5, 2.0, True, np.nan])
def test_animation_validates_max_frames(max_frames):
    with pytest.raises(ValueError, match="max_frames"):
        animate_sliding_window(np.eye(3), np.eye(2), max_frames=max_frames)


def test_animation_rejects_zero_valid_placements():
    with pytest.raises(ValueError, match="no valid placements"):
        animate_sliding_window(np.eye(2), np.eye(3))


def test_score_details_handles_constants_and_clips_self_matches():
    rng = np.random.default_rng(42)
    constant = np.full((3, 3), .1)
    kernel = np.eye(3)
    for left, right in [(constant, constant), (constant, kernel), (kernel, constant)]:
        details = binary_score_details(left, right)
        assert details["normalized_cross_correlation"] == 0.0
        assert details["cross_covariance"] == 0.0
    for _ in range(25):
        pattern = rng.integers(0, 2, (7, 9))
        assert binary_score_details(pattern, pattern)["normalized_cross_correlation"] == 1.
        assert binary_score_details(pattern, 1 - pattern)["normalized_cross_correlation"] == -1.


def test_score_details_reports_weighted_sets_and_validates_inputs():
    kernel, window = [[1., .5, 0.]], [[.5, .5, 1.]]
    details = binary_score_details(kernel, window, tversky_alpha=.5, tversky_beta=2)
    assert details["shared"] == .75 and details["missing"] == .75 and details["extra"] == 1.25
    assert details["precision"] == .75 / 2
    assert details["iou"] == .75 / 2.75
    assert details["f1"] == 1.5 / 3.5
    assert details["tversky"] == .75 / (.75 + .5 * .75 + 2 * 1.25)
    empty = binary_score_details([[0]], [[0]], tversky_alpha=0, tversky_beta=0)
    assert all(empty[name] == 0 for name in ["precision", "iou", "f1", "tversky"])
    with pytest.raises(ValueError, match="tversky_alpha"):
        binary_score_details(kernel, window, tversky_alpha=np.nan)
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        binary_score_details(kernel, [[2, 0, 0]])


def test_resolve_example_pattern_returns_copy() -> None:
    key, kernel = resolve_example_pattern("motif")
    assert key == "motif"
    assert kernel.shape == EXAMPLE_PATTERNS["motif"].shape
    kernel[0, 0] = 0
    assert EXAMPLE_PATTERNS["motif"][0, 0] == 1.0


def test_make_random_host_plants_perfect_match() -> None:
    rng = np.random.default_rng(0)
    _, kernel = resolve_example_pattern("motif")
    host, planted = make_random_host(0.0, kernel, rng, shape=(10, 18), plant=True)
    assert planted
    i, j = planted[0]
    r, c = kernel.shape
    assert np.array_equal(host[i : i + r, j : j + c], kernel)
    hits = choose_placements(host, kernel, "planted", rng, 1, planted, (0, 0))
    assert hits == planted[:1]


def test_make_random_host_density_bounds() -> None:
    rng = np.random.default_rng(1)
    _, kernel = resolve_example_pattern("hold")
    with pytest.raises(ValueError, match="density"):
        make_random_host(1.2, kernel, rng)


@pytest.mark.parametrize("method", ["nearest", "bilinear", "area"])
def test_scale_plot_uses_selected_search_resize_method(monkeypatch, method) -> None:
    from matplotlib import pyplot as plt
    from camat.pattern_search import resize_kernel

    kernel = np.eye(3)
    host = kernel.repeat(2, axis=0).repeat(2, axis=1)
    monkeypatch.setattr(plt, "show", lambda: None)
    try:
        kwargs = {} if method == "nearest" else {"kernel_resize_method": method}
        plot_kernel_scales(host, kernel, scales=[2], scale_axes=["both"], **kwargs)
        image = plt.gcf().axes[0].images[0]
        expected = (resize_kernel(kernel, 2, 2, method=method) >= .5).astype(float)
        np.testing.assert_array_equal(image.get_array(), expected)
        assert image.get_interpolation() == "nearest"
    finally:
        plt.close("all")


def test_scale_plot_and_search_share_pitch_time_and_rounding_controls(monkeypatch):
    from matplotlib import pyplot as plt
    from camat.pattern_search import run_pattern_search

    kernel = np.eye(3)
    host = np.zeros((6, 8))
    expected = np.array([[1, 1, 0, 0, 0], [0, 0, 0, 0, 0],
                         [0, 0, 1, 0, 0], [0, 0, 0, 1, 1]])
    host[1:5, 2:7] = expected
    options = dict(kernel_pitch_mode="intervals", kernel_time_mode="events",
                   kernel_rounding="ceil", kernel_resize_method="area")
    monkeypatch.setattr(plt, "show", lambda: None)
    try:
        plot_kernel_scales(host, kernel, scales=[1.5], scale_axes=["both"], **options)
        np.testing.assert_array_equal(plt.gcf().axes[0].images[0].get_array(), expected)
        scores = plt.gcf().axes[1].images[0].get_array()
        results, _, key, _ = run_pattern_search(
            host, kernel, metrics_to_run=["normalized_overlap"],
            kernel_scale_factors=[1.5], kernel_scale_axes=["both"],
            backend="none", top_n_matches=0, **options,
        )
        np.testing.assert_array_equal(scores, results[key]["normalized_overlap"].to_numpy())
    finally:
        plt.close("all")


def test_animation_frame_count_reads_matplotlib_private_save_count():
    import camat.binary_convolution as bc

    class Anim:
        _save_count = 221

    assert bc._animation_frame_count(Anim()) == 221


def test_animation_frame_count_falls_back_to_public_save_count():
    import camat.binary_convolution as bc

    class Anim:
        save_count = 576

    assert bc._animation_frame_count(Anim()) == 576


def test_stdout_tqdm_keeps_a_known_total_on_non_tty(monkeypatch):
    import io

    import tqdm as tqdm_std

    import camat.binary_convolution as bc

    buf = io.StringIO()
    monkeypatch.setattr(bc.sys, "stdout", buf)
    pbar = bc._stdout_tqdm(221, "Encoding valid-padding frames")
    try:
        assert type(pbar) is tqdm_std.tqdm
        assert pbar.disable is False
        assert pbar.total == 221
        pbar.update(10)
        pbar.refresh()
        assert pbar.n == 10
        assert "0/221" in buf.getvalue() or "10/221" in buf.getvalue()
    finally:
        pbar.close()


def test_display_anim_html_closes_bar_before_html_player(monkeypatch):
    import sys
    import types
    from pathlib import Path

    import camat.binary_convolution as bc

    order = []

    class DummyPbar:
        def __init__(self):
            self.n = 0
            self.total = 3

        def reset(self, total=None):
            self.total = total
            self.n = 0

        def update(self, delta):
            self.n += delta

        def close(self):
            order.append(("close", self.n))

    class DummyAnim:
        _save_count = 3

        def save(self, path, **kwargs):
            Path(path).write_text("<html>player</html>")
            callback = kwargs.get("progress_callback")
            for i in range(3):
                callback(i, 3)
            order.append("save-done")

    class DummyWriter:
        def __init__(self, **kwargs):
            self.frame_format = "jpeg"

    ipython = types.ModuleType("IPython")
    display_mod = types.ModuleType("IPython.display")

    def fake_html(text):
        return types.SimpleNamespace(data=text)

    def fake_display(obj):
        order.append(("display", getattr(obj, "data", obj)))

    display_mod.HTML = fake_html
    display_mod.display = fake_display
    monkeypatch.setitem(sys.modules, "IPython", ipython)
    monkeypatch.setitem(sys.modules, "IPython.display", display_mod)
    monkeypatch.setattr(bc, "_stdout_tqdm", lambda *args, **kwargs: DummyPbar())
    monkeypatch.setattr(bc.animation, "HTMLWriter", DummyWriter)

    bc.display_anim_html(DummyAnim(), 120, desc="Encoding")
    close_at = order.index(("close", 3))
    display_at = next(i for i, item in enumerate(order) if item[0] == "display")
    assert order.index("save-done") < close_at < display_at


def test_recipe_comparison_returns_displayed_kernels_without_mutating_recipes(monkeypatch):
    from matplotlib import pyplot as plt

    recipes = {"Line": {"pitch_mode": "intervals", "time_mode": "events"},
               "Band": {"pitch_mode": "stretch", "scale_y": 3}}
    monkeypatch.setattr(plt, "show", lambda: None)
    try:
        kernels = plot_kernel_augmentations(np.eye(2), recipes, scale_y=2, scale_x=1)
        np.testing.assert_array_equal(kernels["Line"], [[1, 0], [0, 0], [0, 1]])
        np.testing.assert_array_equal(kernels["Band"], np.eye(2).repeat(3, axis=0))
        for ax, expected in zip(plt.gcf().axes[1:], kernels.values()):
            np.testing.assert_array_equal(ax.images[0].get_array(), expected)
        assert recipes["Line"] == {"pitch_mode": "intervals", "time_mode": "events"}
    finally:
        plt.close("all")
