"""What a patch holds: snapshot by group, ids and part, restore, and the saved units marker."""

from __future__ import annotations

import pytest

from hyperspace.fx import FxState
from hyperspace.params import DEPTH_TAPER, DEPTH_UNIT, UNITS, part_of, part_of_id, retaper_depths
from registry._1 import full_registry, modulation_rig, panel_rig  # noqa: F401
from tools.migration import loadables


@pytest.fixture(scope="module")
def files():
    return FxState().files


def test_snapshot_and_restore_round_trip_and_name_the_unknown_ids(rig):
    reg, view, _control, _audio, _ = rig
    view.bright, view.shape, view.faces = 1.5, 7, True
    reg["camera.pan.y"].set_value(-4.0)    # world units, ±12
    reg["band.2.atk"].set_norm(0.3)
    reg["view.test_file"].set("a.png")
    snap = reg.snapshot()
    for absent in ("band.sel.atk", "preset.select", "camera.reset", "rot.phase.XY"):
        assert absent not in snap, absent
    assert snap["view.bright"] == 1.5 and snap["view.shape"] == 7
    assert snap["view.faces"] is True and snap["view.test_file"] == "a.png"
    assert set(reg.snapshot("camera")) == {p.id for p in reg.group("camera") if p.persist}
    # scramble, restore, compare
    view.bright, view.shape, view.faces, view.test_file = 0.4, 1, False, ""
    view.pan[1] = 0.0
    reg["band.2.atk"].set_norm(0.9)
    missing = reg.restore({**snap, "gone.param": 1})
    assert missing == ["gone.param"]
    assert (view.bright, view.shape, view.faces, view.pan[1]) == (1.5, 7, True, -4.0)
    assert view.test_file == "a.png"
    assert reg["band.2.atk"].norm == pytest.approx(0.3, abs=1.0 / reg["band.2.atk"].steps)
    assert reg.snapshot() == snap


def test_snapshot_by_part_partitions_the_whole_and_the_meta_flag_keeps_files_whole(tmp_path, shell_rig):
    """The performance and meta controller parts partition the whole snapshot;
    the macros are in the whole one and in the patch part."""
    reg = full_registry(tmp_path)
    whole = reg.snapshot()
    perf, sess = reg.snapshot(part="patch"), reg.snapshot(part="shared_meta")
    assert perf and sess and not set(perf) & set(sess)
    assert {**perf, **sess} == whole
    assert all(part_of(reg[k]) == "patch" for k in perf)
    assert all(part_of(reg[k]) == "shared_meta" for k in sess)
    macros = {f"macro.{k}" for k in range(1, 9)}
    assert macros <= set(whole) and macros <= set(perf)
    assert "tempo.bpm" in sess and "scene.select" in sess and "lfo.1.depth" in perf
    # the hands' look and the clouds' are the
    # loadable patch's, but for the mirror — the room's (`SHARED_META_KEYS`)
    assert "ghost.alpha" in perf and "ghost.style" in perf
    # (a cloud's params are declared as the graph names it, a patch group's)
    assert "cloud.size" not in whole and part_of_id("cloud.size") == "patch"
    assert "ghost.mirror" in sess and "ghost.mirror" not in perf
    assert part_of_id("ghost.2.mirror") == "shared_meta" and part_of_id("ghost.2.on") == "patch"
    # the filters combine
    assert reg.snapshot("macro", part="shared_meta") == {}
    assert reg.snapshot("view", part="patch") == reg.snapshot("view")
    with pytest.raises(KeyError):
        reg.snapshot(part="nowhere")
    # nothing saved moves with the meta flag: the same ids stay saved
    reg = shell_rig.reg
    held = reg.snapshot(part="shared_meta")
    for pid in ("master.gain", "band.0.post", "tempo.bpm", "output.bg",
                "output.alpha", "scene.select"):
        assert reg[pid].persist and pid in held, pid
    assert not reg["tempo.nudge"].persist and "tempo.nudge" not in held


def test_a_marked_document_passes_as_the_same_object_and_an_unmarked_one_is_converted_on_a_copy(files):
    doc = {"values": {}, "units": {"camera.pan": "world", DEPTH_UNIT: DEPTH_TAPER},
           "routes": [{"source": "hand:right.y", "target": "fx.warp.amount", "op": "push",
                       "value": 0.3}]}
    assert retaper_depths(doc, files) == (doc, [])
    assert retaper_depths(doc, files)[0] is doc
    assert UNITS[DEPTH_UNIT] == DEPTH_TAPER
    # a `units` that is not an object is no marker (as the pan's is not)
    odd = {"values": {}, "units": "world", "routes": [
        {"source": "hand:right.y", "target": "fx.warp.amount", "op": "push", "value": 0.3}]}
    out, moved = retaper_depths(odd, files)
    assert out["units"] == {DEPTH_UNIT: DEPTH_TAPER} and len(moved) == 1
    assert odd["units"] == "world" and odd["routes"][0]["value"] == 0.3     # the caller's is untouched
    # and a second pass over the result finds nothing to do
    assert retaper_depths(out, files) == (out, [])
    # the pan's marker: a marked or pan-less document passes as it is
    marked = {"values": {"camera.pan.x": 3.0}, "units": {"camera.pan": "world"}}
    assert loadables.pan_world(marked) == (marked, False)
    assert loadables.pan_world(marked)[0] is marked
    plain = {"values": {"view.bright": 1.0}, "macros": {}}
    assert loadables.pan_world(plain) == (plain, False)
    sub = {"base": "camera.pan.x", "from": 0.25, "to": 0.75}
    old = {"values": {"camera.pan.x": 324.0, "camera.pan.y": 0.0},
           "macros": {"macro.1": {"label": "", "subs": [dict(sub)]}}}
    new, changed = loadables.pan_world(old)
    assert changed and new is not old
    # a subscriber's ends are fractions of the range (`Sub.at` lands a norm)
    assert new["macros"]["macro.1"]["subs"] == [sub]
    assert old["values"]["camera.pan.x"] == 324.0      # a copy: the file's dict is untouched
