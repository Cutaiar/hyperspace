"""The compiled landmark search (`mandelnative`, ``native/hs_mandel``) answers as `mandel`'s Python
does: the landmark found, the one a view is centred on, one followed, and how far a term may go."""

from __future__ import annotations

import os
import random

import pytest

from hyperspace import mandel as M
from hyperspace import mandelnative as N

RANGES = {"c_x": (-2.0, 2.0), "c_y": (-2.0, 2.0), "z0_x": (-2.0, 2.0), "z0_y": (-2.0, 2.0), "slice": (0.0, 1.0)}
NAMES = [p.name for p in M.DIVE_POINTS]


@pytest.fixture(autouse=True)
def _built(request):
    if not N.built() and "no_library" not in request.node.name:
        if os.environ.get("CI"):
            pytest.fail(N.WHY_NOT)
        pytest.skip(N.WHY_NOT)


@pytest.fixture()
def both(monkeypatch):
    """What `ask()` gives compiled, and in Python."""
    def run(ask):
        compiled = ask()
        with monkeypatch.context() as m:
            m.setattr(N, "LIB", None)
            return compiled, ask()
    return run


def view(name: str, zoom: float, off: complex = 0j) -> dict:
    """The view a dive point gives at `zoom`, moved `off` view heights."""
    pt = next(p for p in M.DIVE_POINTS if p.name == name)
    c = pt.c or -0.8 + 0.156j
    at = pt.at + off * M.view_height(zoom)
    return {"centre_x": at.real, "centre_y": at.imag, "zoom": zoom, "z0_x": pt.z0.real, "z0_y": pt.z0.imag,
            "c_x": c.real, "c_y": c.imag, "slice": pt.slice, "power": pt.power, "iters": 1024.0}


def same(a: M.Snap | None, b: M.Snap | None) -> bool:
    if a is None or b is None:
        return a is b
    # a long way onto a cycle magnifies the point's last bit, so its multiplier is only roughly known
    near = 1e-6 if b.start < 32 else M.HOLD_TURN
    return ((a.start, a.period) == (b.start, b.period) and abs(a.at - b.at) < 1e-13
            and abs(a.by - b.by) < near * abs(b.by))


@pytest.mark.parametrize("name", NAMES)
def test_a_search_finds_the_same_landmark(both, name):
    for zoom in (1.0, 3e3, 1e6):
        v = view(name, zoom, 0.23 - 0.17j)
        got, want = both(lambda v=v, zoom=zoom: M._snap_in(v, M.view_height(zoom), M.HOLD_STARTS, M.HOP_ORBIT))
        assert same(got, want), (zoom, got, want)


@pytest.mark.parametrize("name", NAMES)
def test_a_view_is_centred_on_the_same_landmark(both, name):
    for off in (0j, 0.004j, 0.3 + 0j):
        got, want = both(lambda off=off: M.centred(view(name, 1e8, off)))
        assert same(got, want), (off, got, want)


@pytest.mark.parametrize("name", NAMES)
def test_a_landmark_is_followed_to_the_same_place_or_the_same_wall(both, name):
    v = view(name, 1e8)
    mark = M._snap_in(v, 0.5, M.HOLD_STARTS, M.HOP_ORBIT)
    assert mark is not None
    rng, a, found = random.Random(name), M.terms_of(v), 0
    for far in (1e-6, 1e-3, 1e-2, 0.1, 0.5):
        b = (*(x + rng.uniform(-far, far) for x in a[:4]), min(max(a[4] + rng.uniform(-far, far), 0.0), 1.0), a[5])
        got, want = both(lambda b=b: M.follow(mark, a, b))
        assert same(got, want), (far, got, want)
        found += got is not None
    assert found


def drained(walk):
    while True:
        try:
            next(walk)
        except StopIteration as done:
            return done.value


@pytest.mark.parametrize("hold", (0.0, 0.5, 1.0))
@pytest.mark.parametrize("name", NAMES)
def test_a_term_may_go_as_far_and_is_stopped_by_the_same(name, hold):
    v = view(name, 1e6)
    mark = M._snap_in(v, 0.5, M.HOLD_STARTS, M.HOP_ORBIT)
    assert mark is not None
    at = M.terms_of(v)
    rays = [(i, end, (abs(end - at[i]) if hold == 1.0 else M.view_height(1e6)) * M.REACH_FIRST)
            for k, i in M._read(at) for end in RANGES[k]]
    got = N.march(M._rules(), M._plain(mark), at, (M.REACH_VIEW * M.view_height(1e6), hold, 4096.0, 1e8), rays)
    for (i, end, first), (far, why) in zip(rays, got, strict=True):
        want, stop = drained(M._march(mark, at, i, end, first, v, hold, 4096.0, 1e8))
        assert M._WHY[why] == stop
        assert far == pytest.approx(want, rel=2 * M.REACH_FINE, abs=1e-14), M.TERM_KEYS[i]


def test_more_rays_than_lanes_each_get_their_own_answer():
    v = view("Tilt spiral", 1e6)
    mark, at = M.centred(v), M.terms_of(v)
    assert mark is not None
    ask = (M._rules(), M._plain(mark), at, (1.0, 1.0, 4096.0, 1e8))
    rays = [(i, end, 0.05) for i in range(5) for end in (0.0, 0.9)] * 3 + [(0, at[0], 0.0)]
    got = N.march(*ask, rays)
    assert got == [N.march(*ask, [r])[0] for r in rays]
    assert got[-1] == (0.0, 0)


def test_no_library_and_one_of_another_build_are_said_with_what_to_do(tmp_path, monkeypatch, capsys):
    lib, why = N._load(tmp_path / "none.so")
    assert lib is None and N.BUILD_HINT in why
    (tmp_path / "bad.so").write_bytes(b"not a library")
    assert N._load(tmp_path / "bad.so")[0] is None
    if N.built():
        monkeypatch.setattr(N, "ABI", N.ABI + 1)
        lib, why = N._load(N.PATH)
        assert lib is None and "ABI" in why and N.BUILD_HINT in why
    monkeypatch.setattr(N, "LIB", None)
    monkeypatch.setattr(N, "_said", False)
    N.say_why_not()
    N.say_why_not()
    assert capsys.readouterr().err.count("\n") == 1
