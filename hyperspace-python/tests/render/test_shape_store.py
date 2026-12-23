"""The shape store (`hyperspace/shapestore.py`): what it gives back is what is
built, a file that is not this code's is never read, and it is built by a
process of its own.

`geometry`'s caches and its store are swapped per test (`fresh`), so nothing
here empties the ones the rest of the suite uses.
"""

import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import numpy as np
import pytest

from hyperspace import geometry as G
from hyperspace import shapestore as S

PKG = Path(S.__file__).parent
CACHES = ("_cache", "_face_cache", "_tri_cache", "_uv_cache")
# one of each structure: a polytope, a surface with its own faces, a curve, a
# compound shape, and a shape whose V ends in points that are no corners
KINDS = [G.shape_index(n) for n in ("Tesseract", "Trefoil knot", "Hopf fibration")] + [
    next(i for i, s in enumerate(G.SHAPES) if s.layers),
    G.shape_index("Snub icosidodecadodecahedron")]


@pytest.fixture
def fresh(monkeypatch):
    """Empty `geometry`'s caches and put a store (or none) behind them."""
    def do(store):
        for name in CACHES:
            monkeypatch.setattr(G, name, {})
        monkeypatch.setattr(G, "stored", store)
        monkeypatch.setattr(S, "_taken", store)
    do(None)
    return do


def parts(i):
    return {"geom": G.geom(i), "faces": G.faces(i), "tris": G.face_triangles(i),
            "uvs": G.face_uvs(i)}


def same(a, b, at=""):
    """Equal to the bit, and of the same types all the way down."""
    assert type(a) is type(b), at
    if isinstance(a, np.ndarray):
        assert (a.dtype, a.shape) == (b.dtype, b.shape), at
        assert a.tobytes() == b.tobytes(), at
        assert b.flags.writeable and b.flags.aligned and b.flags.c_contiguous, at
    elif isinstance(a, dict):
        assert list(a) == list(b), at
        for k in a:
            same(a[k], b[k], f"{at}.{k}")
    elif isinstance(a, (list, tuple)):
        assert len(a) == len(b), at
        for k, (x, y) in enumerate(zip(a, b, strict=True)):
            same(x, y, f"{at}[{k}]")
    else:
        assert a == b, at


def small(home, monkeypatch, of=(0, 1)):
    """A whole file of a few shapes, and its path."""
    monkeypatch.setattr(G, "SHAPES", [G.SHAPES[i] for i in of])
    path = S.path_in(home)
    S.write(path, S.KEY, [S._record(i) for i in range(len(of))])
    return path


@pytest.mark.slow
def test_every_shape_reads_back_as_it_is_built(tmp_path, fresh):
    """The real builder, in a package that holds only `SOURCES`: a module the
    shapes came to depend on and the key left out would fail its import."""
    lone = tmp_path / "lone" / "hyperspace"
    lone.mkdir(parents=True)
    for name in ("__init__", *S.SOURCES):
        shutil.copy(PKG / f"{name}.py", lone)
    path = S.path_in(tmp_path)
    done = subprocess.run(S.command_for(path, S.KEY), capture_output=True, text=True, check=False,
                          env={**os.environ, "PYTHONPATH": str(lone.parent)})
    assert done.returncode == 0, done.stderr
    assert os.listdir(path.parent) == [path.name]

    built = [parts(i) for i in range(len(G.SHAPES))]
    fresh(None)
    assert S.start(tmp_path) is None        # there at once: no builder, no thread
    assert len(G.stored) == len(G.SHAPES)
    for i, want in enumerate(built):
        same(want, parts(i), G.SHAPES[i].name)


@pytest.mark.parametrize("i", KINDS, ids=lambda i: G.SHAPES[i].name)
def test_each_kind_of_shape_reads_back_as_it_is_built(tmp_path, fresh, i):
    want = parts(i)
    record = S._record(i)
    path = S.path_in(tmp_path)
    S.write(path, S.KEY, [record] * (i + 1))
    store = S.read(path, S.KEY)
    fresh(store)
    same(want, parts(i))
    # what is handed out is the caller's own: writing on it reaches no other reader
    G.geom(i)["V"][:] = 7.0
    G.face_triangles(i)[:] = 0
    G.faces(i).clear()
    fresh(store)
    same(want, parts(i))


def test_a_file_of_another_key_is_not_read(tmp_path, fresh, monkeypatch):
    path = small(tmp_path, monkeypatch)
    assert S.read(path, S.KEY) is not None
    assert S.read(path, bytes(32)) is None


def test_the_key_moves_with_the_source_numpy_and_the_format(monkeypatch, tmp_path):
    for name in S.SOURCES:
        shutil.copy(PKG / f"{name}.py", tmp_path)
    monkeypatch.setattr(S, "__file__", str(tmp_path / "shapestore.py"))
    assert S.key_now() == S.KEY
    for name in S.SOURCES:
        f = tmp_path / f"{name}.py"
        text = f.read_bytes()
        f.write_bytes(text + b"\n")
        assert S.key_now() != S.KEY, name
        f.write_bytes(text)
    with monkeypatch.context() as m:
        m.setattr(np, "__version__", "0")
        assert S.key_now() != S.KEY
    with monkeypatch.context() as m:
        m.setattr(S, "FORMAT", S.FORMAT + 1)
        assert S.key_now() != S.KEY
    assert S.key_now() == S.KEY
    (tmp_path / "geometry.py").unlink()
    assert S.key_now() == b""


def test_a_damaged_file_is_no_store(tmp_path, fresh, monkeypatch):
    path = small(tmp_path, monkeypatch)
    whole = path.read_bytes()
    flipped = bytearray(whole)
    flipped[len(whole) // 2] ^= 1
    for bad in (b"", whole[:20], whole[:S.HEAD.size], whole[:-1], whole + b"\0",
                bytes(flipped), b"X" + whole[1:]):
        path.write_bytes(bad)
        assert S.read(path, S.KEY) is None
    path.unlink()
    assert S.read(path, S.KEY) is None
    path.mkdir()
    assert S.read(path, S.KEY) is None


def test_a_write_that_fails_leaves_the_file_that_was_there(tmp_path, fresh, monkeypatch):
    path = small(tmp_path, monkeypatch)
    was = path.read_bytes()

    def full(*_):
        raise OSError("disk full")

    monkeypatch.setattr(S.os, "replace", full)
    with pytest.raises(OSError, match="disk full"):
        S.write(path, S.KEY, [])
    assert path.read_bytes() == was and os.listdir(path.parent) == [path.name]


def test_the_builder_writes_nothing_for_another_key_or_an_engine_that_has_gone(
        tmp_path, fresh, monkeypatch):
    monkeypatch.setattr(G, "SHAPES", G.SHAPES[:2])
    path = S.path_in(tmp_path)
    assert S.main([str(path), bytes(32).hex()]) == 3
    with monkeypatch.context() as m:                    # the source saved during the build
        m.setattr(S, "key_now", lambda: bytes(32))
        assert S.main([str(path), S.KEY.hex()]) == 3
    with monkeypatch.context() as m:
        pids = iter((100, 1))
        m.setattr(S.os, "getppid", lambda: next(pids))
        assert S.main([str(path), S.KEY.hex()]) == 4
    assert not path.exists()
    assert S.main([str(path), S.KEY.hex()]) == 0
    assert len(S.read(path, S.KEY)) == 2


def test_a_builder_that_cannot_run_leaves_shapes_built_as_they_are_asked_for(
        tmp_path, fresh, monkeypatch, capfd):
    for cmd in ([str(tmp_path / "no-such-program")], [sys.executable, "-c", "raise SystemExit(5)"]):
        monkeypatch.setattr(S, "command_for", lambda path, key, cmd=cmd: cmd)
        S.start(tmp_path).join(60)
        assert G.stored is None and "shape store" in capfd.readouterr().err
    assert G.geom(0)["n"] > 0
    monkeypatch.setattr(S, "KEY", b"")                  # the source cannot be read
    assert S.start(tmp_path) is None and G.stored is None


def test_a_store_built_for_code_since_replaced_is_not_taken(tmp_path, fresh, monkeypatch):
    path = small(tmp_path, monkeypatch)
    store = S.read(path, S.KEY)
    monkeypatch.setattr(S, "KEY", bytes(32))
    assert not S._take(store) and G.stored is None


RELOADS = """
import os, sys, time
from pathlib import Path
from hyperspace import geometry as G, shapestore as S
from hyperspace.hotreload import HotReloader

home, pkg = Path(sys.argv[1]), Path(G.__file__).parent
watch = HotReloader(lambda: [], modules=S.SOURCES)
later = [time.time()]

def save(name, add=""):
    f = pkg / f"{name}.py"
    f.write_text(f.read_text() + add)
    later[0] += 10
    os.utime(f, (later[0], later[0]))
    assert watch.poll(later[0]), watch.error

t = S.start(home)                       # a first launch: nothing there
t.join(60)
assert len(G.stored) == 3 and S.start(home) is None
key = S.KEY
save("paramspec")                       # saved, unchanged: the shapes read are as good
assert G._cache == {} and len(G.stored) == 3 and S.KEY == key
save("geometry", "\\nSHAPES = SHAPES[1:]\\n")
assert G.stored is None and S.KEY != key
assert G.geom(0)["n"] == len(G.SHAPES[0].build()["V"])
S.start(home).join(60)                  # the old code's file: built again
assert len(G.stored) == 2
save("fractal", "\\n# edited\\n")       # after geometry in the order: it is not run again
assert G.stored is None
print("done")
"""


@pytest.mark.slow
def test_a_first_launch_builds_the_file_and_a_hot_reload_never_reads_a_stale_one(tmp_path):
    """The real builder and reloader on a copy of the package with three shapes."""
    pkg = tmp_path / "copy" / "hyperspace"
    pkg.mkdir(parents=True)
    for name in ("__init__", "hotreload", *S.SOURCES):
        shutil.copy(PKG / f"{name}.py", pkg)
    with open(pkg / "geometry.py", "a") as f:
        f.write("\nSHAPES = SHAPES[:3]\n")
    done = subprocess.run([sys.executable, "-P", "-c", textwrap.dedent(RELOADS), str(tmp_path)],
                          capture_output=True, text=True, check=False,
                          env={**os.environ, "PYTHONPATH": str(pkg.parent)})
    assert done.stdout == "done\n", done.stderr
