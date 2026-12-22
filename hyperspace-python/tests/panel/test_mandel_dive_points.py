"""The Mandelbrot's strip: the dive-point picker and Snap, by the mouse, each one
step of undo."""

from __future__ import annotations

from hyperspace import mandel as M
from hyperspace import undo
from panel._1 import strip

N = "mandel.1"


def test_the_picker_and_snap_work_from_the_strip(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, N) as (r, d, _st):
        d.run(d.wait(2))
        d.run(d.pick(f"{N}.dive_at", 2), d.park())
        at = M.DIVE_POINTS[1].at
        assert (r.reg[f"{N}.centre_x"].base, r.reg[f"{N}.centre_y"].base) == (at.real, at.imag)
        u = undo.Undo(r.reg, r.router.table)
        u.tick(100.0)
        u.tick(200.0)
        steps = len(u.stack)
        r.reg[f"{N}.centre_x"].set(-0.75)
        r.reg[f"{N}.centre_y"].set(0.1)
        r.reg[f"{N}.zoom"].set(20.0)
        u.tick(300.0)
        u.tick(400.0)
        assert len(u.stack) == steps + 1
        d.run(d.click(f"{N}.dive_snap"), d.park())
        u.tick(500.0)
        u.tick(600.0)
        assert r.reg[f"{N}.centre_x"].base != -0.75
        assert r.reg[f"{N}.zoom"].base == 20.0
        assert len(u.stack) == steps + 2 and u.undo()
        assert (r.reg[f"{N}.centre_x"].base, r.reg[f"{N}.centre_y"].base) == (-0.75, 0.1)


def test_the_row_sits_right_above_dive(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, N) as (_r, d, _st):
        d.run(d.wait(2))
        top = {k: d.rects[f"{N}.{k}"][1] for k in ("tier", "dive_at", "dive_snap", "dive_next", "dive", "c_drive_x")}
        assert top["tier"] < top["dive_at"] < top["dive"] < top["c_drive_x"]
        assert abs(top["dive_at"] - top["dive_snap"]) < top["dive"] - top["dive_at"]
        assert top["dive_next"] == top["dive_snap"]
        between = [k for k, r in d.rects.items()
                   if k.startswith(f"{N}.") and top["dive_snap"] < r[1] < top["dive"]
                   and k not in (f"{N}.dive_at", f"{N}.dive_snap", f"{N}.dive_next")]
        assert not between
