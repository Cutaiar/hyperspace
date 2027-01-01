"""The Style effect's network: its weights are read from the authors' checkpoint,
and only from that one; and the look keeps its rules whatever the network draws."""

from __future__ import annotations

import hashlib
import io
import struct
import tarfile

import numpy as np
import pytest

from hyperspace import stylehook, styleweights


def _varint(n):
    out = b""
    while True:
        out += bytes([n & 0x7F | (0x80 if n > 0x7F else 0)])
        n >>= 7
        if not n:
            return out


def _block(items):
    """A table's block: each key whole but for what it shares with the last."""
    out, last = b"", b""
    for key, value in items:
        shared = next((i for i, (a, b) in enumerate(zip(key, last, strict=False)) if a != b), min(len(key), len(last)))
        out += _varint(shared) + _varint(len(key) - shared) + _varint(len(value)) + key[shared:] + value
        last = key
    return out + struct.pack("<II", 0, 1)


def _checkpoint(arrays):
    """(index, data): `arrays` as TensorFlow writes them."""
    data, entries = b"", [(b"", b"\x08\x01")]
    for name, a in sorted(arrays.items()):
        raw = a.astype("<f4").tobytes()
        shape = b"".join(b"\x12" + _varint(len(d)) + d for d in (b"\x08" + _varint(n) for n in a.shape))
        entry = b"\x08\x01" + b"\x12" + _varint(len(shape)) + shape
        entry += (b"\x20" + _varint(len(data)) if data else b"") + b"\x28" + _varint(len(raw)) + b"\x35abcd"
        entries.append((name.encode(), entry))
        data += raw
    block = _block(entries)
    index = block + b"\0crc_"
    top = _block([(b"z", _varint(0) + _varint(len(block)))])
    at = len(index)
    index += top + b"\0crc_"
    foot = _varint(0) + _varint(0) + _varint(at) + _varint(len(top))
    return index + foot.ljust(40, b"\0") + struct.pack("<Q", 0xDB4775248B80FB57), data


ARRAYS = {"transformer/a/weights": np.arange(24.0).reshape(2, 3, 4), "transformer/a/weights/Adam": np.ones(3),
          "Conv/biases": np.array([0.5, -2.0]), "vgg_16/fc6/weights": np.ones((4, 4))}


@pytest.fixture
def web(tmp_path, monkeypatch):
    """The authors' download, stood in for by a file; its data's hash the one looked for."""
    index, data = _checkpoint(ARRAYS)
    path = tmp_path / "style.tar.gz"
    with tarfile.open(path, "w:gz") as tar:
        for name, raw in (("m/model.ckpt.meta", b"x"), ("m/model.ckpt.data-00000-of-00001", data),
                          ("m/model.ckpt.index", index)):
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))
    monkeypatch.setattr(styleweights, "URL", path.as_uri())
    monkeypatch.setattr(styleweights, "DATA_SHA256", hashlib.sha256(data).hexdigest())
    return path


def test_the_weights_are_fetched_once_and_hold_what_the_network_reads(web, tmp_path):
    said = []
    got = styleweights.weights(tmp_path / "w", said.append)
    with np.load(got) as z:
        assert set(z.files) == {"transformer/a/weights", "Conv/biases"}
        assert all(np.array_equal(z[k], ARRAYS[k]) for k in z.files)
    assert any("downloading" in s for s in said)
    assert [p.name for p in (tmp_path / "w").iterdir()] == ["style.npz"]
    web.unlink()
    assert styleweights.weights(tmp_path / "w") == got


def test_another_file_at_that_address_is_refused_and_leaves_nothing(web, tmp_path, monkeypatch):
    monkeypatch.setattr(styleweights, "DATA_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="not the one"):
        styleweights.weights(tmp_path / "w")
    assert not list((tmp_path / "w").iterdir())


# ---- the look, over a network that only says how it is called

@pytest.fixture
def net():
    pytest.importorskip("torch")
    from hyperspace import stylenet

    return stylenet


class Ink:
    """Draws a flat colour, and gives as a style the mean of what it saw."""

    def __init__(self, colour=0.9):
        self.colour, self.seen, self.drawn = colour, [], []

    def to(self, **_):
        return self

    def vector(self, x):
        self.seen.append(tuple(x.shape))
        return x.mean((1, 2, 3), True)

    def __call__(self, x, v):
        import torch

        self.drawn.append((tuple(x.shape[-2:]), float(v.reshape(-1)[0])))
        return torch.full_like(x, self.colour)


KNOBS = stylehook.params_of({})


def _look(net, ink):
    import torch

    return net.Look(ink, torch.device("cpu"), torch.float32)


def _picture(rng, h=144, w=256):
    a = np.full((h, w, 4), 255, np.uint8)
    a[..., :3] = rng.integers(0, 255, (h // 8, w // 8, 3)).repeat(8, 0).repeat(8, 1)
    return a


def test_the_pictures_own_large_forms_never_change(net):
    a = _picture(np.random.default_rng(1), 288, 512)
    a[:, :256, :3] //= 4
    out = _look(net, Ink()).frame(a, a[:96, :96], KNOBS).numpy().astype(float)
    assert abs(out[..., :3] - a[..., :3]).mean() > 8            # it did redraw it
    assert abs(out[:, :200, :3].mean() - a[:, :200, :3].mean()) < 4
    assert abs(out[:, 312:, :3].mean() - a[:, 312:, :3].mean()) < 4


def test_with_medium_and_fine_at_0_the_picture_is_its_own(net):
    a = _picture(np.random.default_rng(2))
    out = _look(net, Ink()).frame(a, a[:96, :96], {**KNOBS, "medium": 0.0, "fine": 0.0}).numpy()
    assert abs(out[..., :3].astype(int) - a[..., :3]).max() <= 1


def test_a_frozen_look_keeps_its_style_and_reads_no_patch(net):
    ink = Ink()
    look, a = _look(net, ink), _picture(np.random.default_rng(3))
    dark, light = np.full((96, 96, 4), 20, np.uint8), np.full((96, 96, 4), 220, np.uint8)
    look.frame(a, dark, KNOBS)
    style, reads = ink.drawn[-1][1], len(ink.seen)
    look.frame(a, light, {**KNOBS, "freeze": True})
    assert ink.drawn[-1][1] == style and len(ink.seen) == reads
    look.frame(a, light, KNOBS)
    assert ink.drawn[-1][1] > style


def test_mark_size_is_the_size_the_patch_is_read_at_turned_four_ways(net):
    ink, a = Ink(), _picture(np.random.default_rng(4))
    patch = np.zeros((384, 384, 4), np.uint8)
    for marks in (1.0, 1.5, 9.0):
        _look(net, ink).frame(a, patch, {**KNOBS, "marks": marks})
    assert [s[-1] for s in ink.seen] == [256, 96, 384, 144, 384, 384] and {s[0] for s in ink.seen} == {4}


def test_motion_finds_how_far_a_picture_moved(net):
    import torch

    rng = np.random.default_rng(5)
    big = net.soft(torch.from_numpy(rng.random((1, 1, 144, 280), dtype=np.float32)), 3)
    big = (big - big.min()) / (big.max() - big.min())
    flow = net.motion(big[..., 6:262], big[..., :256])          # what is at x now was at x + 6
    assert abs(flow[0, 0, 20:-20, 20:-20].mean() - 6) < 0.5 and abs(flow[0, 1, 20:-20, 20:-20].mean()) < 0.3


def test_an_edge_that_came_into_view_keeps_nothing_of_the_last_picture(net):
    import torch

    look = _look(net, Ink())
    look.last[0] = torch.zeros(1, 3, 16, 32)
    flow = torch.zeros(1, 2, 16, 32)
    flow[:, 0] = 5
    out = look._settled(0, torch.ones(1, 3, 16, 32), flow, 0.5)
    assert (out[..., -5:] == 1).all() and (out[..., :-6] == 0.5).all()


def test_the_worker_and_the_effect_agree_on_what_they_share(net):
    assert tuple(net.SIZES) == stylehook.QUALITY
    assert net.DETAIL_FULL == stylehook.DETAIL_FULL and net.READ_MOST == stylehook.PATCH_SIDE
