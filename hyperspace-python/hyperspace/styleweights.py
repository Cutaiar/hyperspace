"""The Style effect's network weights: the authors' checkpoint downloaded on
first use and read without TensorFlow.

It is a TensorFlow one of 600 MB, most of it training state and another network.
`weights` fetches it, checks it is the one this was made with, and keeps the
44 MB `stylenet.Net` reads as ``style.npz`` in the weights folder. Its index is a
LevelDB table of protocol buffers (`read_checkpoint`), its data the arrays one
after another."""

from __future__ import annotations

import hashlib
import os
import shutil
import struct
import tarfile
import tempfile
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

URL = ("https://storage.googleapis.com/download.magenta.tensorflow.org/models/"
       "arbitrary_style_transfer.tar.gz")
DATA_SHA256 = "7f541df174fd2b70131d21f1ee196e42e070cb78dd37b54e5319608eed010ede"
FILE = "style.npz"
KEPT = ("InceptionV3/", "Conv/", "transformer/", "style_params/")      # what the network reads
TRAINING = ("Adam", "Momentum", "RMSProp", "_power")


def _varint(b: bytes, i: int) -> tuple[int, int]:
    out = shift = 0
    while True:
        out |= (b[i] & 0x7F) << shift
        shift += 7
        i += 1
        if not b[i - 1] & 0x80:
            return out, i


def _fields(b: bytes) -> list[tuple[int, Any]]:
    """A protocol buffer's fields, (number, value): a whole number or bytes."""
    out, i = [], 0
    while i < len(b):
        tag, i = _varint(b, i)
        kind = tag & 7
        if kind == 0:
            v, i = _varint(b, i)
        elif kind == 2:
            n, i = _varint(b, i)
            v, i = b[i:i + n], i + n
        elif kind == 5:
            v, i = b[i:i + 4], i + 4
        else:
            raise ValueError(f"wire type {kind}")
        out.append((tag >> 3, v))
    return out


def _block(b: bytes, at: int, size: int) -> list[tuple[bytes, bytes]]:
    """One block of a LevelDB table: its keys and values."""
    if b[at + size] != 0:
        raise ValueError("a compressed checkpoint index")
    d = b[at:at + size]
    end = size - 4 - 4 * struct.unpack("<I", d[-4:])[0]
    out, i, key = [], 0, b""
    while i < end:
        shared, i = _varint(d, i)
        more, i = _varint(d, i)
        n, i = _varint(d, i)
        key = key[:shared] + d[i:i + more]
        i += more
        out.append((key, d[i:i + n]))
        i += n
    return out


def read_checkpoint(index: Path, data: Path, wanted: Callable[[str], bool]) -> dict[str, np.ndarray]:
    """The float tensors of a TensorFlow checkpoint of one data file whose names
    are `wanted`."""
    b = index.read_bytes()
    foot = b[-48:]
    if struct.unpack("<Q", foot[-8:])[0] != 0xDB4775248B80FB57:
        raise ValueError(f"{index.name} is no checkpoint index")
    _, i = _varint(foot, 0)
    _, i = _varint(foot, i)
    at, i = _varint(foot, i)
    size, _ = _varint(foot, i)
    out = {}
    with open(data, "rb") as f:
        for _, handle in _block(b, at, size):
            at, i = _varint(handle, 0)
            size, _ = _varint(handle, i)
            for key, entry in _block(b, at, size):
                name = key.decode()
                if not name or not wanted(name):
                    continue
                got = dict(_fields(entry))
                if got.get(1) != 1:                     # 1: 32-bit floats
                    continue
                shape = [dict(_fields(v)).get(1, 0) for n, v in _fields(got.get(2, b"")) if n == 2]
                f.seek(got.get(4, 0))
                out[name] = np.frombuffer(f.read(got[5]), "<f4").reshape(shape).copy()
    return out


def convert(index: Path, data: Path, to: Path) -> None:
    """The authors' checkpoint, what the network reads of it, as `to`."""
    kept = read_checkpoint(index, data, lambda k: k.startswith(KEPT) and not any(t in k for t in TRAINING))
    part = to.with_suffix(".part.npz")
    np.savez(part, allow_pickle=False, **kept)
    os.replace(part, to)


def weights(folder: Path, say: Callable[[str], None] = lambda _: None) -> Path:
    """``style.npz`` in `folder`, downloaded and converted when it is not there
    (600 MB, once); `say` is told how far it is."""
    to = folder / FILE
    if to.exists():
        return to
    folder.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="style-", dir=folder))
    try:
        found: dict[str, Path] = {}
        with urllib.request.urlopen(URL, timeout=30) as web, \
                tarfile.open(fileobj=web, mode="r|gz") as tar:
            for m in tar:
                kind = next((k for k in (".index", ".data-00000-of-00001") if m.name.endswith(k)), None)
                src = tar.extractfile(m) if kind and m.isfile() else None
                if kind is None or src is None:
                    continue
                found[kind] = tmp / kind[1:]
                with open(found[kind], "wb") as f:
                    done = 0
                    while part := src.read(1 << 22):
                        f.write(part)
                        done += len(part)
                        if kind != ".index":
                            say(f"downloading the network, {done / max(m.size, 1):.0%}")
        if len(found) != 2:
            raise ValueError("the download holds no checkpoint")
        data = found[".data-00000-of-00001"]
        with open(data, "rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != DATA_SHA256:
                raise ValueError("the downloaded checkpoint is not the one this was made with")
        say("unpacking the network")
        convert(found[".index"], data, to)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return to
