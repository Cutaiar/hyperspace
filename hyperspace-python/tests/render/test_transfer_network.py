"""The Transfer effect's network, but for its weights: what the control does to a
picture, what is kept of the footage, and how the one-step weights go in."""

from __future__ import annotations

import numpy as np
import pytest

try:
    import torch

    from hyperspace import transfernet as tn
except ImportError:
    torch = tn = None

pytestmark = pytest.mark.skipif(torch is None, reason="torch is not installed")

KNOBS = {"scale": 1.0, "detail": 0.5, "follow": 0.0}
SIZE = (192, 128)


def _noise(h, w, c=3, seed=0):
    return torch.rand((1, c, h, w), generator=torch.Generator().manual_seed(seed))


def _smooth(h, w, c=3, seed=0):
    return torch.nn.functional.interpolate(_noise(h // 16, w // 16, c, seed), (h, w), mode="bilinear")


@pytest.mark.parametrize("size", [(37, 50), (128, 192), (160, 300)])
def test_a_resize_is_pytorchs_own(size):
    x = _noise(96, 144)
    mine, theirs = tn.resized(x, size, "linear"), torch.nn.functional.interpolate(
        x, size, mode="bilinear", align_corners=False, antialias=True)
    assert torch.allclose(mine, theirs, atol=1e-4)


def test_a_cubic_one_up_and_an_even_shrink_are_too():
    x = _noise(48, 72)
    f = torch.nn.functional.interpolate
    inside = (..., slice(8, -8), slice(8, -8))              # (the edges are weighted another way)
    assert torch.allclose(tn.resized(x, (100, 170), "cubic")[inside],
                          f(x, (100, 170), mode="bicubic", align_corners=False)[inside], atol=1e-4)
    assert torch.allclose(tn.resized(x, (16, 24), "area"), f(x, (16, 24), mode="area"), atol=1e-5)
    assert abs(float(tn.resized(x, (17, 23), "area").mean() - x.mean())) < 1e-3


def test_a_blur_keeps_the_light_and_a_wide_one_leaves_little():
    x = _noise(128, 192)
    for s in (0.0, 1.0, 9.0, 60.0):
        assert abs(float(tn.blur(x, s).mean() - x.mean())) < 5e-3
    assert float(tn.blur(x, 60.0).std()) < 0.02


# ---- the control

def test_the_push_is_even_over_the_frame_and_leaves_out_what_is_broad():
    footage = torch.full((1, 3, SIZE[1], SIZE[0]), 0.5)
    push = tn.push_of(_smooth(SIZE[1], SIZE[0]), footage, KNOBS)
    assert push.shape == (1, 1, SIZE[1], SIZE[0]) and float(push.abs().max()) <= 1.0
    halves = [float(p.abs().mean()) for p in push.chunk(2, -1)]
    assert min(halves) > 0.5 * max(halves) > 0.1
    assert abs(float(push.mean())) < 0.1


def test_a_control_with_nothing_on_it_pushes_nothing():
    footage = _smooth(SIZE[1], SIZE[0])
    for grey in (0.0, 0.4, 1.0):
        flat = torch.full((1, 3, 90, 160), grey)
        assert float(tn.push_of(flat, footage, {**KNOBS, "follow": 1.0}).abs().max()) < 1e-3


def test_at_scale_1_the_control_is_there_once_and_under_it_mirrored():
    ramp = torch.linspace(0, 1, 192)[None, None, None].expand(1, 1, 128, 192)
    once = tn._sized(ramp, SIZE, 1.0)[0, 0, 64]
    assert bool((once.diff() >= -1e-5).all())
    half = tn._sized(ramp, SIZE, 0.5)[0, 0, 64]
    assert bool((half[50:142].diff() >= -1e-5).all()) and bool((half[:40].diff() <= 1e-5).all())


def test_follow_bends_the_control_along_the_footage_alone():
    control, footage = _smooth(*SIZE[::-1], seed=1), _smooth(*SIZE[::-1], seed=2)
    still, bent = (tn.push_of(control, footage, {**KNOBS, "follow": f}) for f in (0.0, 1.0))
    assert float((still - bent).abs().mean()) > 0.02
    flat = torch.full_like(footage, 0.5)
    assert torch.allclose(tn.push_of(control, flat, {**KNOBS, "follow": 1.0}), tn.push_of(control, flat, KNOBS), atol=1e-4)


# ---- the footage kept

def test_the_larger_a_change_the_less_of_it_stays():
    x = torch.arange(96.0).expand(64, 96)
    left = []
    for across in (3, 12, 48, 96):
        change = torch.sin(2 * np.pi * x / across)[None, None]
        left.append(float(tn.by_size(change, tn.KEPT).std() / change.std()))
    assert left == sorted(left, reverse=True) and left[0] > 0.8 and left[-1] < 0.15


def test_tokens_kept_in_a_byte_each_come_back_close():
    x = torch.randn((1, 500, 64), generator=torch.Generator().manual_seed(0)) * torch.linspace(0.01, 5, 64)
    got = tn.packed(x)
    assert got[0].dtype is torch.uint8
    assert ((tn.unpacked(got, x) - x).abs().amax(1) <= got[2][:, 0] * 0.51).all()


def test_its_sizes_are_whole_cells_near_the_footages_shape():
    assert tn.work_size((1280, 720), "normal") == (768, 448)
    for size in ((1280, 720), (720, 720), (720, 1280), (1700, 720)):
        for q in tn.AREA:
            w, h = tn.work_size(size, q)
            assert w % tn.CELL == h % tn.CELL == 0 and abs(w / h - size[0] / size[1]) < 0.35


def test_more_freedom_starts_from_more_noise():
    low, high = tn.noise_levels(0.0, "normal"), tn.noise_levels(1.0, "normal")
    assert len(low) == 3 and len(tn.noise_levels(0.5, "fast")) == 2
    assert list(low) == sorted(low, reverse=True) and all(a < b for a, b in zip(low, high, strict=True))


# ---- the one-step weights

def test_the_one_step_weights_go_into_the_layers_they_name():
    net = torch.nn.ModuleDict({"a": torch.nn.ModuleDict({"to_q": torch.nn.Linear(4, 6, bias=False)}),
                               "b": torch.nn.Conv2d(3, 5, 3)})
    before = {k: v.clone() for k, v in net.state_dict().items()}
    down, up = torch.randn(2, 4), torch.randn(6, 2)
    cd, cu = torch.randn(2, 3, 3, 3), torch.randn(5, 2, 1, 1)
    n = tn.merge_lora(net, {"lora_unet_a_to_q.lora_down.weight": down, "lora_unet_a_to_q.lora_up.weight": up,
                            "lora_unet_a_to_q.alpha": torch.tensor(1.0),
                            "lora_unet_b.lora_down.weight": cd, "lora_unet_b.lora_up.weight": cu})
    assert n == 2
    assert torch.allclose(net["a"]["to_q"].weight, before["a.to_q.weight"] + 0.5 * up @ down, atol=1e-5)
    x = torch.randn(1, 3, 8, 8)
    plain = torch.nn.functional.conv2d(x, before["b.weight"], before["b.bias"])
    added = torch.nn.functional.conv2d(torch.nn.functional.conv2d(x, cd), cu)
    assert torch.allclose(net["b"](x), plain + added, atol=1e-4)
