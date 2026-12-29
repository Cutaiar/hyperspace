"""Every shape's built geometry in one file, so a launch reads the shapes
instead of building them.

Building all of `geometry.SHAPES` is seconds of Python, and Python on any
thread of the engine's process makes the frame thread wait for the GIL. What
is built depends on nothing but the code, so it is kept in this Mac's home
(`<home>/shape-cache/shapes.bin`) and built outside the engine:

- **A launch** calls `start`. A file made by this code is read whole (one
  read and one digest, neither holding the GIL) and handed to `geometry`,
  whose caches take each shape from it the first time that shape is asked for
  (`Store.geom`, `faces`, `triangles`, `uvs`: one JSON parse and a few array
  copies). Nothing walks all the shapes.
- **No file, or one that is not this code's**: `start` runs this module as a
  process of its own at the lowest priority (`main`) and returns at once.
  Until its file lands, a shape a frame needs is built by `geometry` as if
  there were no store. The process ends with the engine that started it.

**The file is only ever this code's** (`KEY`): a digest of the source of
every module the shapes are built by (`SOURCES`), the Python and numpy that ran
them, the machine's kind and `FORMAT`. The builder is told the key to build
for and writes nothing if its own differs, before or after. `KEY` is taken
again whenever a hot reload runs one of `SOURCES`, and the store in hand goes
unless it still matches.

**The file**: `MAGIC`, the key, the sha256 of all that follows, then how many
shapes, each shape's place, and its record: a JSON header (scalars, face
cycles, and each array's dtype, shape and place) and the arrays' bytes. JSON
gives back every int, float, str and bool as it was. A file that is short,
altered or another key's opens as None. It is safe to delete.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import struct
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np

from . import (
    fractal,  # noqa: F401  (geometry's fractals are built by it, whole before KEY is taken)
    geometry,
)

FORMAT = 1
MAGIC = b"HSSHAPES"
# the modules a shape's arrays are computed by, and this one, which writes them
SOURCES = ("paramspec", "geometry", "fractal", "shapestore")
HEAD = struct.Struct("<8s32s32s")        # MAGIC, the key, the sha256 of the rest


def key_now() -> bytes:
    """The key of the code on disk (32 bytes), b"" when its source cannot be
    read: then there is no store."""
    h = hashlib.sha256(repr((FORMAT, sys.version, np.__version__, sys.platform,
                             platform.machine())).encode())
    try:
        for name in SOURCES:
            h.update(hashlib.sha256(Path(__file__).with_name(f"{name}.py").read_bytes()).digest())
    except OSError:
        return b""
    return h.digest()


KEY = key_now()


def path_in(home: Path) -> Path:
    return Path(home) / "shape-cache" / "shapes.bin"


# ---------------------------------------------------------------- one shape

def _record(i: int) -> bytes:
    """Shape i, built, as its record."""
    blob: list[bytes] = []
    at = 0

    def put(a: np.ndarray) -> list:
        nonlocal at
        data = a.tobytes()
        place = [a.dtype.str, a.shape, at]
        blob.append(data)
        at += len(data)
        return place

    g = geometry.geom(i)
    head: dict = {
        # geom's keys in their order, an array's value left to "arrays"
        "geom": {k: None if isinstance(v, np.ndarray) else v
                 for k, v in g.items() if k != "style"},
        "arrays": {k: put(v) for k, v in g.items() if isinstance(v, np.ndarray)},
        "tris": put(geometry.face_triangles(i)),
        "uvs": put(geometry.face_uvs(i)),
    }
    if "style" in g:
        head["style"] = {k: put(v) for k, v in g["style"].items()}
    if "F" not in g:                    # with it, `geometry.faces` copies those cycles
        head["faces"] = geometry.faces(i)
    text = json.dumps(head, separators=(",", ":")).encode()
    return struct.pack("<Q", len(text)) + text + b"".join(blob)


class Store:
    """A file's shapes, each read when asked for. What a call returns is the
    caller's own: new lists and new writable arrays."""

    def __init__(self, data: bytes):
        self.key = data[8:40]
        self._data = data
        (n,) = struct.unpack_from("<Q", data, HEAD.size)
        self._at = struct.unpack_from(f"<{n}Q", data, HEAD.size + 8)
        self._heads: dict[int, tuple[dict, int]] = {}

    def __len__(self) -> int:
        return len(self._at)

    def _head(self, i: int) -> tuple[dict, int]:
        """Shape i's header and where its arrays start."""
        got = self._heads.get(i)
        if got is None:
            at = self._at[i]
            (n,) = struct.unpack_from("<Q", self._data, at)
            at += 8
            got = self._heads[i] = json.loads(self._data[at:at + n]), at + n
        return got

    def _array(self, place: list, base: int) -> np.ndarray:
        dtype, shape, at = place
        a = np.ndarray(shape, np.dtype(dtype), self._data, base + at)
        return a.copy()

    def geom(self, i: int) -> dict:
        head, base = self._head(i)
        g = {k: self._array(head["arrays"][k], base) if k in head["arrays"] else v
             for k, v in head["geom"].items()}
        if "F" in g:
            g["F"] = [list(c) for c in g["F"]]
        if "layers" in g:
            g["layers"] = [tuple(row) for row in g["layers"]]
        if "style" in head:
            g["style"] = {k: self._array(p, base) for k, p in head["style"].items()}
        return g

    def faces(self, i: int) -> list[list[int]]:
        return [list(c) for c in self._head(i)[0]["faces"]]

    def triangles(self, i: int) -> np.ndarray:
        head, base = self._head(i)
        return self._array(head["tris"], base)

    def uvs(self, i: int) -> np.ndarray:
        """The last of a shape's parts `geometry` asks for: its header goes."""
        head, base = self._head(i)
        self._heads.pop(i, None)
        return self._array(head["uvs"], base)


# ----------------------------------------------------------------- the file

def read(path: Path, key: bytes) -> Store | None:
    """The store in `path` if it is whole and `key`'s, else None."""
    try:
        with open(path, "rb") as f:
            head = f.read(HEAD.size)
            if len(head) < HEAD.size:
                return None
            magic, its, digest = HEAD.unpack(head)
            if magic != MAGIC or its != key:
                return None
            data = head + f.read()
    except OSError:
        return None
    if hashlib.sha256(memoryview(data)[HEAD.size:]).digest() != digest:
        return None
    return Store(data)


def write(path: Path, key: bytes, records: list[bytes]) -> None:
    """The records as the file at `path`, whole or not at all."""
    at = HEAD.size + 8 * (1 + len(records))
    places = [len(records)]
    for r in records:
        places.append(at)
        at += len(r)
    body = struct.pack(f"<{len(places)}Q", *places) + b"".join(records)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    try:
        tmp.write_bytes(HEAD.pack(MAGIC, key, hashlib.sha256(body).digest()) + body)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------- the engine

def start(home: Path) -> threading.Thread | None:
    """Give `geometry` the store in `home`, now if its file is this code's.
    If not, have it built and take it when it lands: the thread returned
    waits for the builder and holds up nothing, a quit included."""
    path = path_in(home)
    if not KEY or _take(read(path, KEY)):
        return None
    t = threading.Thread(target=_build, args=(path, KEY), name="shape-store", daemon=True)
    t.start()
    return t


def _take(store: Store | None) -> bool:
    """Hand `store` to `geometry`, unless it is none or not this code's."""
    global _taken
    if store is None or store.key != KEY:
        return False
    geometry.stored = _taken = store
    return True


def command_for(path: Path, key: bytes) -> list[str]:
    return [sys.executable, "-P", "-m", f"{__package__}.shapestore", str(path), key.hex()]


def _build(path: Path, key: bytes) -> None:
    """Run the builder and take what it wrote."""
    root = str(Path(__file__).parent.parent)      # the builder imports this same package
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "VECLIB_MAXIMUM_THREADS": "1",
           "PYTHONPATH": os.pathsep.join(filter(None, (root, os.environ.get("PYTHONPATH"))))}
    try:
        code = subprocess.Popen(command_for(path, key), env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).wait()
    except OSError as e:
        print(f"shape store: no builder: {e}", file=sys.stderr)
        return
    if code == 0:
        _take(read(path, key))
    elif code > 0 and key == KEY:                 # (an edit mid-build is no failure)
        print(f"shape store: the builder ended with {code}; shapes are built as they are "
              f"drawn", file=sys.stderr)


# -------------------------------------------------------------- the builder

def _step_aside() -> None:
    """Run only on time nothing else wants."""
    try:
        os.nice(19)
        if sys.platform == "darwin":              # the efficiency cores, and slow I/O
            os.setpriority(os.PRIO_DARWIN_PROCESS, 0, os.PRIO_DARWIN_BG)
    except OSError:
        pass


def main(argv: list[str]) -> int:
    """``<file> <key in hex>``: build every shape and write the file. Writes
    nothing when this code's key is not the one asked for (the source was saved
    since), or when the process that asked has gone."""
    path, key = Path(argv[0]), bytes.fromhex(argv[1])
    asked = os.getppid()
    records = []
    if KEY != key:
        return 3
    for i in range(len(geometry.SHAPES)):
        records.append(_record(i))
        if os.getppid() != asked:
            return 4
    if key_now() != key:
        return 3
    write(path, key, records)
    return 0


# A hot reload runs this module again after any of SOURCES, with a new KEY if
# their text changed: the store in hand goes back to `geometry` or goes.
_taken: Store | None = globals().get("_taken")
if not _take(_taken):
    geometry.stored = _taken = None


if __name__ == "__main__":
    _step_aside()
    sys.exit(main(sys.argv[1:]))
