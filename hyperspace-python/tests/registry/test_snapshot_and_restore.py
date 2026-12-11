"""What a patch holds: snapshot by group, ids and part, and restore."""

import pytest
from support.params import make

from hyperspace import hands, lfo, routing, tempo
from hyperspace.overlay import Output
from hyperspace.params import (
    part_of,
    part_of_id,
)
from hyperspace.view import shape_of


@pytest.fixture()
def rig(tmp_path):
    reg, view, *rest = make(tmp_path)
    # a file-path param: the registry declares no TEXT param of its own,
    # so the kind is held to its contract on one declared here
    view.test_file = ""
    reg.text("view.test_file", "Test file", lambda: view.test_file,
             lambda v: setattr(view, "test_file", v), group="view")
    return (reg, view, *rest)


def _full_registry(tmp_path):
    """Every param the app registers: build_registry, the hands setup, the
    clock, the LFOs, the render window's output and the desk's own pair
    over a table (headless)."""
    reg = make(tmp_path)[0]
    routing.register_desk(reg, routing.Bindings())
    hands.register(reg, hands.HandSettings())
    clock = tempo.Clock()
    tempo.register(reg, clock)
    lfo.register(reg, lfo.LFOs(), clock)
    Output(None, None).register(reg)
    return reg


def test_snapshot_and_restore_round_trip_and_name_the_unknown_ids(rig):
    reg, view, _control, _audio, _ = rig
    shape_of(view).bright, shape_of(view).form, shape_of(view).faces = 1.5, 7, True
    reg["shape.1.position.y"].set_value(-4.0)    # world units, ±12
    reg["band.analyzer.2.atk"].set_norm(0.3)
    reg["view.test_file"].set("a.png")
    snap = reg.snapshot()
    for absent in ("band.sel.atk", "band.ctl.2.atk", "preset.select", "shape.1.reset", "shape.1.phase.XY"):
        assert absent not in snap, absent
    assert snap["shape.1.bright"] == 1.5 and snap["shape.1.form"] == 7
    assert snap["shape.1.faces"] is True and snap["view.test_file"] == "a.png"
    assert set(reg.snapshot("camera")) == {p.id for p in reg.group("camera") if p.persist}
    # scramble, restore, compare
    shape_of(view).bright, shape_of(view).form, shape_of(view).faces, view.test_file = 0.4, 1, False, ""
    shape_of(view).pan[1] = 0.0
    reg["band.analyzer.2.atk"].set_norm(0.9)
    missing = reg.restore({**snap, "gone.param": 1})
    assert missing == ["gone.param"]
    assert (shape_of(view).bright, shape_of(view).form, shape_of(view).faces,
            shape_of(view).pan[1]) == (1.5, 7, True, -4.0)
    assert view.test_file == "a.png"
    assert reg["band.analyzer.2.atk"].norm == pytest.approx(0.3, abs=1.0 / reg["band.analyzer.2.atk"].steps)
    assert reg.snapshot() == snap


def test_snapshot_by_part_partitions_the_whole_and_the_meta_flag_keeps_files_whole(tmp_path):
    """The performance and meta controller parts partition the whole snapshot;
    the macros are in the whole one and in the patch part."""
    reg = _full_registry(tmp_path)
    whole = reg.snapshot()
    perf, sess = reg.snapshot(part="patch"), reg.snapshot(part="shared_meta")
    assert perf and sess and not set(perf) & set(sess)
    assert {**perf, **sess} == whole
    assert all(part_of(reg[k]) == "patch" for k in perf)
    assert all(part_of(reg[k]) == "shared_meta" for k in sess)
    macros = {f"macro.{k}" for k in range(1, 9)}
    assert macros <= set(whole) and macros <= set(perf)
    assert "tempo.bpm" in sess and "band.analyzer.dyn" in sess and "lfo.1.depth" in perf
    # a hands node's look and a cloud's are the loadable patch's, declared as
    # the graph names the node; the mirror is the tracker's, the room's
    assert "hands.1.alpha" not in whole and part_of_id("hands.1.alpha") == "patch"
    assert "cloud.1.size" not in whole and part_of_id("cloud.1.size") == "patch"
    assert "hands.mirror" in sess and "hands.mirror" not in perf
    assert part_of_id("hands.2.on") == "patch" and part_of_id("hands.smooth") == "shared_meta"
    # the filters combine
    assert reg.snapshot("macro", part="shared_meta") == {}
    assert reg.snapshot("view", part="patch") == reg.snapshot("view")
    # the meta flag moves nothing a file holds: the same ids stay saved
    for pid in ("band.analyzer.gain", "band.analyzer.0.post", "tempo.bpm", "output.bg",
                "output.alpha", "band.analyzer.dyn", "band.analyzer.layout"):
        assert reg[pid].persist and pid in sess, pid
    assert not reg["tempo.nudge"].persist and "tempo.nudge" not in sess
