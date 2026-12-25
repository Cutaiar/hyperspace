"""The plugin against a running engine: the real processor, driven as a host
and a person drive it (`rig.cpp`), and a real Hyperspace control server, its
frames on a thread (`support.wire.Engine`). What is checked is the engine's own
params, never the plugin's word for them.

Run from `hyperspace-python`, with the rig built (README, "Building"):

    HSVST_RIG=<path to hsvst_rig> uv run pytest ../hyperspace-vst/tests -c pyproject.toml
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2] / "hyperspace-python"
sys.path[:0] = [str(APP), str(APP / "tests")]

from support.wire import Engine as Hyperspace

from hyperspace.learn import centred_target
from hyperspace.params import part_of

RIG = os.environ.get("HSVST_RIG")
pytestmark = pytest.mark.skipif(not RIG, reason="HSVST_RIG names no built rig")

BRIGHT, SPEED = "shape.1.bright", "shape.1.speed"
LOADABLE = APP / "loadable" / "kinetic"


class Plugin:
    """One plugin in a process of its own, a line in and a line of JSON out."""

    def __init__(self, folder: Path):
        cmd = [RIG]
        if not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
            cmd = ["xvfb-run", "-a", RIG]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                  env={**os.environ, "HYPERSPACE_CONTROL": str(folder)})

    def do(self, *words: object):
        self.p.stdin.write(" ".join(map(str, words)) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def until(self, want, wait: float = 10.0) -> dict:
        end = time.monotonic() + wait
        while True:
            v = self.do("view")
            if want(v):
                return v
            assert time.monotonic() < end, f"never came: {v}"
            time.sleep(0.02)

    def live(self) -> dict:
        return self.until(lambda v: v["link"] == "live" and v["params"] and v["patch"])

    def slot(self, n: int) -> dict:
        return next((s for s in self.do("view")["slots"] if s["slot"] == n), {})

    def close(self) -> None:
        if self.p.poll() is None:
            self.p.stdin.write("quit\n")
            self.p.stdin.flush()
            self.p.wait(timeout=10)


@pytest.fixture()
def engine(tmp_path):
    e = Hyperspace(tmp_path / "home").start(hz=250)
    yield e
    assert not e.errors
    e.close()


@pytest.fixture()
def plugins():
    made: list[Plugin] = []

    def make(folder: Path) -> Plugin:
        made.append(Plugin(folder))
        return made[-1]
    yield make
    for p in made:
        p.close()


def value(e, pid: str) -> float:
    with e.held() as r:
        return r.reg[pid].value


def base(e, pid: str) -> float:
    with e.held() as r:
        return r.reg[pid].base


def near(e, pid: str, want: float, wait: float = 5.0) -> None:
    end = time.monotonic() + wait
    while abs(value(e, pid) - want) > max(abs(want), 1.0) * 1e-2:
        assert time.monotonic() < end, f"{pid} stands at {value(e, pid)}, not {want}"
        time.sleep(0.01)


def at(e, pid: str, norm: float) -> float:
    """What `pid` reads with its fader at `norm`."""
    with e.held() as r:
        p = r.reg[pid]
        was = p.base
        p.set_norm(norm)
        got = p.base
        p.set(was)
        return got


def panel_loads(e, name: str) -> None:
    with e.held() as r:
        folder = Path(r.lib.path_of("loadable", "kinetic/kinetic-tunnel")).parent
        shutil.copy(LOADABLE / f"{name}.json", folder / f"{name}.json")
        r.loaded_patch.load(f"kinetic/{name}")


def routes(e) -> dict[str, str]:
    with e.held() as r:
        return {b.source.rpartition(".")[2]: b.target for b in r.table.routes() if b.source.startswith("control:daw-main.")}


def mapped(p: Plugin, slot: int, pid: str) -> dict:
    p.do("map", slot, pid)
    return p.until(lambda v: any(s["slot"] == slot and s["id"] == pid for s in v["slots"]) and v["current"] >= 0
                   and v["loading"] < 0)


def shown(p: Plugin, slot: int) -> dict:
    """Slot `slot`, once the window has a reading of its param."""
    p.until(lambda v: any(s["slot"] == slot and s["text"] for s in v["slots"]))
    return p.slot(slot)


OTHER = next(f.stem for f in sorted(LOADABLE.glob("*.json")) if f.stem != "kinetic-tunnel")


def test_a_slot_the_daw_moves_is_the_params_fader_and_its_base_is_the_patchs(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    top, was = at(engine, BRIGHT, 1.0), base(engine, BRIGHT)
    v = mapped(p, 1, BRIGHT)
    assert routes(engine) == {"1": BRIGHT}
    assert v["places"] == [[0, "kinetic/kinetic-tunnel"]]
    p.until(lambda v: v["patch_param"] == "1 kinetic/kinetic-tunnel")
    p.until(lambda v: any(s["name"].startswith("1 ") for s in v["slots"]))
    time.sleep(0.3)
    s = p.slot(1)
    assert not s["driven"] and value(engine, BRIGHT) == pytest.approx(was)    # mapping alone moves nothing
    assert s["text"].startswith(f"{was:.2f}")
    p.do("set", 1, 1.0)
    near(engine, BRIGHT, top)
    assert base(engine, BRIGHT) == pytest.approx(was)
    p.do("letgo", 1)
    near(engine, BRIGHT, was)


def test_a_switch_lets_go_of_what_the_daw_has_not_moved_there_and_comes_back_to_what_it_has(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    p.do("set", 1, 1.0)
    first = at(engine, BRIGHT, 1.0)
    near(engine, BRIGHT, first)

    panel_loads(engine, OTHER)
    p.until(lambda v: v["patch"] == f"kinetic/{OTHER}" and v["current"] == -1)
    authored = base(engine, BRIGHT)
    near(engine, BRIGHT, authored)
    p.do("add")
    v = p.until(lambda v: v["current"] == 1)
    assert [name for _, name in v["places"]] == ["kinetic/kinetic-tunnel", f"kinetic/{OTHER}"]
    assert routes(engine) == {"1": BRIGHT}                    # the slot stays on the param it had
    time.sleep(0.3)
    assert value(engine, BRIGHT) == pytest.approx(authored, rel=1e-2)    # the patch as it was authored

    p.do("patch", 0)
    p.until(lambda v: v["current"] == 0 and v["loading"] < 0)
    near(engine, BRIGHT, first)
    p.do("patch", 1)
    p.until(lambda v: v["current"] == 1 and v["loading"] < 0)
    near(engine, BRIGHT, authored)
    p.do("set", 1, 0.0)
    near(engine, BRIGHT, at(engine, BRIGHT, 0.0))


def test_no_frame_of_a_switch_shows_the_new_patch_at_the_old_slots_value(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    panel_loads(engine, OTHER)
    p.until(lambda v: v["patch"] == f"kinetic/{OTHER}" and v["current"] == -1)
    authored = base(engine, BRIGHT)
    p.do("add")
    p.until(lambda v: v["current"] == 1)
    p.do("patch", 0)
    p.until(lambda v: v["current"] == 0 and v["loading"] < 0)
    p.do("set", 1, 1.0)
    near(engine, BRIGHT, at(engine, BRIGHT, 1.0))
    seen: list[tuple[str, float]] = []
    frame = engine.frame

    def watched() -> None:
        frame()
        seen.append((engine.r.lib.current("loadable"), engine.r.reg[BRIGHT].value))
    engine.frame = watched
    p.do("patch", 1)
    p.until(lambda v: v["current"] == 1 and v["loading"] < 0)
    time.sleep(0.2)
    engine.frame = frame
    after = [v for name, v in seen if name == f"kinetic/{OTHER}"]
    assert after and max(abs(v - authored) for v in after) < 0.05 * max(1.0, abs(authored))


def test_a_project_reopened_loads_its_patch_with_its_slots_where_they_were(engine, plugins, tmp_path):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    mapped(p, 7, SPEED)
    p.do("set", 1, 1.0)
    with engine.held() as r:                                 # an edit on the panel after the patch joined the set
        r.reg["shape.1.hue"].set_norm(0.77) if "shape.1.hue" in r.reg else r.reg[SPEED].set_norm(0.77)
        edited = "shape.1.hue" if "shape.1.hue" in r.reg else SPEED
        want = r.reg[edited].base
    time.sleep(2.5)
    saved = tmp_path / "project"
    assert p.do("save", saved) is True
    p.close()
    top = at(engine, BRIGHT, 1.0)

    panel_loads(engine, OTHER)
    assert routes(engine) == {}
    again = plugins(engine.dir)
    again.do("open", saved)
    v = again.until(lambda v: v["link"] == "live" and v["current"] == 0 and v["loading"] < 0)
    assert v["patch"] == "kinetic/kinetic-tunnel"
    assert routes(engine) == {"1": BRIGHT, "7": SPEED}
    assert base(engine, edited) == pytest.approx(want)
    near(engine, BRIGHT, top)


def test_a_param_something_else_moves_is_refused_in_words_and_the_slot_stays_empty(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    with engine.held() as r:
        taken = r.table.routes()[0].target
    p.do("map", 3, taken)
    v = p.until(lambda v: "one performer" in v["words"])
    assert routes(engine) == {} and not v["slots"] and v["places"] == []


def test_mapping_again_moves_the_slot_and_a_param_sits_on_one_slot(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    mapped(p, 1, SPEED)
    assert routes(engine) == {"1": SPEED}
    mapped(p, 2, SPEED)
    assert routes(engine) == {"2": SPEED}
    p.do("unmap", 2)
    p.until(lambda v: not v["slots"])
    assert routes(engine) == {}


def test_a_slot_learned_on_the_panel_puts_the_patch_in_the_project(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    p.do("set", 5, 0.1)
    time.sleep(0.2)
    with engine.held() as r:
        r.learn.arm(BRIGHT)
    time.sleep(0.1)
    p.do("set", 5, 0.8)
    v = p.until(lambda v: v["current"] == 0)
    assert routes(engine) == {"5": BRIGHT} and v["slots"][0]["driven"]


def test_a_patch_with_slots_already_joins_the_project_when_the_daw_moves_one(engine, plugins):
    a = plugins(engine.dir)
    a.live()
    mapped(a, 1, BRIGHT)
    a.close()
    b = plugins(engine.dir)
    v = b.live()
    time.sleep(0.5)
    assert v["slots"][0]["id"] == BRIGHT and b.do("view")["places"] == []     # looking at it adds nothing
    b.do("set", 1, 1.0)
    v = b.until(lambda v: v["current"] == 0)
    assert v["slots"][0]["driven"]
    near(engine, BRIGHT, at(engine, BRIGHT, 1.0))


def test_a_slot_moved_at_the_moment_of_a_switch_is_moved_in_the_patch_switched_to(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    was = base(engine, BRIGHT)
    panel_loads(engine, OTHER)
    p.until(lambda v: v["patch"] == f"kinetic/{OTHER}" and v["current"] == -1)
    p.do("add")
    p.until(lambda v: v["current"] == 1)
    p.p.stdin.write("patch 0\npatch 1\npatch 0\npatch 1\nset 1 1.0\n")
    p.p.stdin.flush()
    for _ in range(5):
        p.p.stdout.readline()
    p.until(lambda v: v["current"] == 1 and v["loading"] < 0 and v["slots"][0]["driven"])
    near(engine, BRIGHT, at(engine, BRIGHT, 1.0))
    p.do("patch", 0)
    v = p.until(lambda v: v["current"] == 0 and v["loading"] < 0)
    assert not v["slots"][0]["driven"]
    near(engine, BRIGHT, was)


def test_a_patch_loaded_again_from_the_library_leaves_the_projects_copy_alone(engine, plugins, tmp_path):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    with engine.held() as r:
        r.loaded_patch.load("kinetic/kinetic-tunnel")
    p.until(lambda v: v["current"] == -1)
    p.do("save", tmp_path / "project")
    kept = json.loads((tmp_path / "project").read_text())["set"]["patches"][0]["patch"]
    assert "control:daw-main.1" in kept
    p.do("add")                                              # its slots laid back
    p.until(lambda v: v["current"] == 0)
    assert routes(engine) == {"1": BRIGHT}


def near_routes(e, want: dict[str, str], wait: float = 5.0) -> None:
    end = time.monotonic() + wait
    while routes(e) != want and time.monotonic() < end:
        time.sleep(0.02)
    assert routes(e) == want


def saved(p: Plugin, f: Path) -> list[dict | None]:
    p.do("save", f)
    return json.loads(f.read_text())["set"]["patches"]


def two_patches(e, p: Plugin) -> None:
    """The project's patches 0 (slot 1 on Brightness) and 1, 1 loaded."""
    p.live()
    mapped(p, 1, BRIGHT)
    panel_loads(e, OTHER)
    p.until(lambda v: v["patch"] == f"kinetic/{OTHER}" and v["current"] == -1)
    p.do("add")
    p.until(lambda v: v["current"] == 1)


def test_a_patch_with_no_slots_keeps_its_edits_when_the_library_loads_it_again(engine, plugins, tmp_path):
    p = plugins(engine.dir)
    p.live()
    p.do("add")
    p.until(lambda v: v["current"] == 0)
    with engine.held() as r:
        r.reg[BRIGHT].set(3.0)
    time.sleep(2.0)
    kept = saved(p, tmp_path / "a")
    assert '"shape.1.bright": 3.0' in kept[0]["patch"]
    with engine.held() as r:
        r.loaded_patch.load("kinetic/kinetic-tunnel")
    p.until(lambda v: v["current"] == -1)
    assert saved(p, tmp_path / "b") == kept
    with engine.held() as r:
        assert r.undo.undo()                                  # the load taken back: the project's copy again
    p.until(lambda v: v["current"] == 0)


def test_an_undo_back_to_the_librarys_patch_leaves_the_projects_copy_alone(engine, plugins, tmp_path):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    p.until(lambda v: v["current"] == 0)
    with engine.held() as r:
        r.loaded_patch.load("kinetic/kinetic-tunnel")
    p.until(lambda v: v["current"] == -1)
    kept = saved(p, tmp_path / "a")
    p.do("choose", 0)
    p.until(lambda v: v["current"] == 0 and v["loading"] < 0)
    near_routes(engine, {"1": BRIGHT})
    with engine.held() as r:
        assert r.undo.undo()
    p.until(lambda v: v["current"] == -1)
    assert saved(p, tmp_path / "b") == kept


def test_a_save_on_the_panel_leaves_the_project_on_its_patch(engine, plugins, tmp_path):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    with engine.held() as r:
        r.reg[SPEED].set(0.25)
        r.loaded_patch.save_as("kinetic/kinetic-tunnel")
    time.sleep(2.0)
    assert p.do("view")["current"] == 0
    assert '"shape.1.speed": 0.25' in saved(p, tmp_path / "a")[0]["patch"]


def test_a_param_the_engine_refuses_leaves_the_slot_on_what_it_had(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    p.do("set", 1, 1.0)
    near(engine, BRIGHT, at(engine, BRIGHT, 1.0))
    with engine.held() as r:
        taken = next(b.target for b in r.table.routes() if not b.source.startswith("control:"))
    p.do("map", 1, taken)
    v = p.until(lambda v: v["words"])
    time.sleep(0.5)
    assert routes(engine) == {"1": BRIGHT} and v["slots"][0]["driven"]
    near(engine, BRIGHT, at(engine, BRIGHT, 1.0))


def test_a_param_moves_from_one_slot_to_another_and_one_undo_puts_it_back(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    mapped(p, 2, SPEED)
    mapped(p, 2, BRIGHT)
    assert routes(engine) == {"2": BRIGHT}
    with engine.held() as r:
        assert r.undo.undo()
        assert {b.target for b in r.table.routes() if b.source.startswith("control:")} == {BRIGHT, SPEED}


def test_a_slot_learned_on_a_param_centred_on_zero_is_its_whole_fader(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    p.do("set", 5, 0.4)
    time.sleep(0.2)
    with engine.held() as r:
        taken = {b.target for b in r.table.routes()}
        yaw = next(x.id for x in r.reg if x.modulatable and centred_target(x) and not x.alias
                   and part_of(x) == "patch" and x.id not in taken)
        r.learn.arm(yaw)
    time.sleep(0.1)
    p.do("set", 5, 0.9)
    p.until(lambda v: v["current"] == 0)
    assert routes(engine) == {"5": yaw}
    for norm in (0.0, 1.0):
        p.do("set", 5, norm)
        near(engine, yaw, at(engine, yaw, norm))


def test_the_list_of_params_catches_up_after_quick_loads(engine, plugins):
    p = plugins(engine.dir)
    full = p.live()["params"]
    time.sleep(2.2)
    panel_loads(engine, OTHER)
    p.until(lambda v: v["params"] not in (0, full))
    with engine.held() as r:                                 # sooner than the engine describes again
        r.loaded_patch.load("kinetic/kinetic-tunnel")
    p.until(lambda v: v["params"] == full)


def test_an_offline_render_moves_nothing(engine, plugins):
    p = plugins(engine.dir)
    two_patches(engine, p)
    p.do("patch", 0)
    p.until(lambda v: v["current"] == 0 and v["loading"] < 0)
    p.do("set", 1, 1.0)
    top = at(engine, BRIGHT, 1.0)
    near(engine, BRIGHT, top)
    p.do("offline", "on")
    p.do("set", 1, 0.0)
    p.do("patch", 1)
    time.sleep(0.6)
    assert p.do("view")["current"] == 0 and value(engine, BRIGHT) == pytest.approx(top, rel=1e-2)
    p.do("offline", "off")
    time.sleep(0.6)
    assert p.do("view")["current"] == 0 and value(engine, BRIGHT) == pytest.approx(top, rel=1e-2)
    p.do("patch", 0)
    p.do("set", 1, 0.5)
    near(engine, BRIGHT, at(engine, BRIGHT, 0.5))


def test_a_project_saved_after_a_bounce_holds_what_was_there_before_it(engine, plugins, tmp_path):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    p.do("set", 1, 1.0)
    near(engine, BRIGHT, at(engine, BRIGHT, 1.0))
    p.do("save", tmp_path / "before")
    p.do("offline", "on")
    p.do("set", 1, 0.0)
    p.do("patch", 5)
    p.do("save", tmp_path / "during")
    p.do("offline", "off")
    p.do("save", tmp_path / "after")
    was, during, after = (json.loads((tmp_path / f).read_text()) for f in ("before", "during", "after"))
    assert was["slots"][0] == 1.0
    assert (was["slots"], was["patch"]) == (during["slots"], during["patch"]) == (after["slots"], after["patch"])


def test_a_project_opened_beside_another_changes_nothing_until_it_takes_over(engine, plugins, tmp_path):
    a = plugins(engine.dir)
    two_patches(engine, a)
    a.do("save", tmp_path / "project")
    b = plugins(engine.dir)
    b.do("open", tmp_path / "project")
    b.do("patch", 0)
    b.until(lambda v: v["link"] == "idle", wait=15)
    time.sleep(2.5)
    v = a.do("view")
    assert (v["link"], v["patch"], v["current"]) == ("live", f"kinetic/{OTHER}", 1)
    b.do("takeover")
    b.until(lambda v: v["link"] == "live" and v["current"] >= 0 and v["loading"] < 0, wait=15)
    b.do("patch", 0)
    b.until(lambda v: v["current"] == 0 and v["loading"] < 0)
    a.until(lambda v: v["link"] == "idle", wait=15)
    a.do("takeover")                                         # and its own patch is back with it
    v = a.until(lambda v: v["link"] == "live" and v["current"] == 1 and v["loading"] < 0, wait=15)
    assert v["patch"] == f"kinetic/{OTHER}"
    a.close()                                                # nobody has it: the one that waits does
    b.until(lambda v: v["link"] == "live" and v["current"] == 0 and v["loading"] < 0, wait=15)


def test_taking_a_patch_out_leaves_the_others_where_the_automation_names_them(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    p.do("add")
    p.until(lambda v: v["current"] == 0)
    panel_loads(engine, OTHER)
    p.until(lambda v: v["patch"] == f"kinetic/{OTHER}" and v["current"] == -1)
    p.do("add")
    p.until(lambda v: v["current"] == 1)
    p.do("remove", 0)
    v = p.until(lambda v: len(v["places"]) == 1)
    assert v["places"] == [[1, f"kinetic/{OTHER}"]] and v["current"] == 1


def test_the_second_plugin_waits_until_it_is_told_to_take_over(engine, plugins):
    a = plugins(engine.dir)
    a.live()
    b = plugins(engine.dir)
    b.until(lambda v: v["link"] == "idle", wait=15)
    time.sleep(1.5)
    assert a.do("view")["link"] == "live"
    b.do("takeover")
    a.until(lambda v: v["link"] == "idle", wait=15)
    b.until(lambda v: v["link"] == "live", wait=15)
    time.sleep(2.0)
    assert (a.do("view")["link"], b.do("view")["link"]) == ("idle", "live")


def test_an_engine_that_goes_and_comes_back_gets_the_projects_patch_again(tmp_path, plugins):
    e = Hyperspace(tmp_path / "home").start(hz=250)
    folder = e.dir
    p = plugins(folder)
    p.live()
    mapped(p, 1, BRIGHT)
    p.do("set", 1, 1.0)
    top = at(e, BRIGHT, 1.0)
    near(e, BRIGHT, top)
    time.sleep(1.2)
    e.close()
    p.until(lambda v: v["link"] == "waiting", wait=15)
    again = Hyperspace(tmp_path / "home2", entry={"dir": str(folder)}).start(hz=250)
    try:
        assert routes(again) == {}
        p.until(lambda v: v["link"] == "live" and v["current"] == 0 and v["loading"] < 0, wait=15)
        assert routes(again) == {"1": BRIGHT}
        near(again, BRIGHT, top)
    finally:
        again.close()
        shutil.rmtree(folder, ignore_errors=True)


# ---- the window ----

NAME, CONTROL = (40, -26), (40, 40)                          # places on a slot, from its corner


def test_a_right_click_on_a_slot_or_the_patches_opens_the_hosts_menu_for_that_parameter(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    p.do("hostmenu", "on")
    name = p.slot(1)["name"]
    p.do("click", "slot1", *CONTROL, "right")
    p.do("click", "slot1", *NAME, "right")
    p.do("click", "slot2", *CONTROL, "right")
    p.do("click", "patches", 40, 10, "right")
    p.do("click", "patches", 40, -5, "right")
    assert p.do("menus") == [name, name, "Slot 2", "Patch", "Patch"]
    assert routes(engine) == {"1": BRIGHT}


@pytest.mark.parametrize("kind", ["off", "empty"])
def test_a_right_click_chooses_what_the_slot_moves_where_the_host_has_no_menu(engine, plugins, kind):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    p.do("hostmenu", kind)
    p.do("click", "slot1", *CONTROL, "right")
    p.do("click", "clear", 5, 5)
    p.until(lambda v: not v["slots"])
    assert p.do("menus") == [] and routes(engine) == {}


def test_a_click_on_a_slots_name_changes_clears_or_lets_go_of_it_and_one_on_its_control_does_not(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    p.do("click", "slot1", *CONTROL)
    assert p.do("rows") == [] and routes(engine) == {"1": BRIGHT}
    own = base(engine, BRIGHT)
    p.do("set", 1, 1.0)
    near(engine, BRIGHT, at(engine, BRIGHT, 1.0))
    p.do("click", "slot1", *NAME)
    p.do("click", "letgo", 5, 5)
    near(engine, BRIGHT, own)
    assert not p.slot(1)["driven"] and routes(engine) == {"1": BRIGHT}
    p.do("click", "slot1", *NAME)
    p.do("click", "letgo", 5, 5)                             # the patch's already: no such button
    assert p.do("choose_row", "Shape_1/Speed")
    p.until(lambda v: v["slots"] and v["slots"][0]["id"] == SPEED)
    p.do("click", "slot1", *NAME)
    p.do("click", "clear", 5, 5)
    p.until(lambda v: not v["slots"])
    assert routes(engine) == {}


def test_a_hand_that_slips_on_a_slots_name_still_chooses_and_moves_nothing(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    mapped(p, 1, BRIGHT)
    was = shown(p, 1)
    p.do("click", "slot1", *NAME, "slip")
    assert p.do("rows")
    got = p.slot(1)
    assert got["host"] == was["host"] and not got["driven"]
    p.do("click", "slot1", *CONTROL, "slip")                 # its control is what a drag moves
    p.until(lambda v: v["slots"][0]["driven"] and v["slots"][0]["host"] > was["host"])


def test_a_switch_let_go_of_is_taken_again_by_a_click_to_the_value_the_daw_had(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    on = "hueturn.1.on"
    mapped(p, 1, on)
    shown(p, 1)
    own = base(engine, on)
    p.do("click", "slot1", *CONTROL)
    near(engine, on, 1 - own)
    p.do("click", "slot1", *NAME)
    p.do("click", "letgo", 5, 5)
    near(engine, on, own)
    p.until(lambda v: not v["slots"][0]["driven"])
    p.do("click", "slot1", *CONTROL)
    near(engine, on, 1 - own)
    assert p.slot(1)["driven"]


def test_the_params_are_listed_under_their_nodes_shut_until_one_is_opened(engine, plugins):
    p = plugins(engine.dir)
    total = p.live()["params"]
    p.do("click", "slot1", *CONTROL)                         # an empty slot: anywhere on it
    shut = p.do("rows")
    assert len(shut) == len(set(shut)) < total / 5
    assert shut.index("Shape 1") < shut.index("LFO 1") and {"Camera 1", "Hue turn 1", "Env 2", "Macros"} <= set(shut)
    assert p.do("choose_row", "Hue_turn_1")
    rows = p.do("rows")
    at_ = rows.index("Hue turn 1")
    inside = rows[at_ + 1:at_ + 1 + len(rows) - len(shut)]
    assert {"Blend", "Mix", "On", "Speed"} <= set(inside) and rows[:at_ + 1] + rows[at_ + 1 + len(inside):] == shut
    assert p.do("choose_row", "Hue_turn_1") and p.do("rows") == shut
    for n in shut:                                           # every param is under one of them
        p.do("choose_row", n.replace(" ", "_"))
    assert len(p.do("rows")) == len(shut) + total


def test_typing_opens_the_nodes_it_finds_something_in_and_a_slot_in_use_opens_at_its_own(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    p.do("click", "slot1", *CONTROL)
    p.do("type", "hue speed")
    assert p.do("rows") == ["Hue turn 1", "Speed"]
    p.do("type", "nothing is called this")
    assert p.do("rows") == []
    p.do("type", "bright")
    assert p.do("rows")[:2] == ["Shape 1", "Brightness"]
    p.do("choose_row", "Shape_1/Brightness")
    p.until(lambda v: v["slots"] and v["slots"][0]["id"] == BRIGHT)
    p.do("click", "slot2", *CONTROL)
    shut = p.do("rows")
    p.do("click", "slot1", *NAME)
    rows = p.do("rows")
    assert "Brightness" in rows and len(rows) > len(shut) and "Blend" not in rows


def test_a_patch_is_taken_out_by_a_second_click_on_its_cross(engine, plugins):
    p = plugins(engine.dir)
    two_patches(engine, p)
    p.do("click", "patches", -10, 10)
    assert [n for n, _ in p.do("view")["places"]] == [0, 1]
    p.do("click", "patches", -10, 26 + 10)                   # the other one's: asked anew
    assert [n for n, _ in p.do("view")["places"]] == [0, 1]
    p.do("click", "patches", -10, 26 + 10)
    p.until(lambda v: [n for n, _ in v["places"]] == [0])
    p.do("click", "patches", 40, 10)                         # a click on the name still loads it
    p.until(lambda v: v["current"] == 0 and v["loading"] < 0)


def clock_of(e):
    with e.held() as r:
        return r.clock.bpm, r.clock.meter_words, r.clock.bar()


def until(ok, said, wait: float = 5.0) -> None:
    end = time.monotonic() + wait
    while not ok():
        assert time.monotonic() < end, said()
        time.sleep(0.01)


def test_the_clock_takes_the_daws_tempo_and_bar(engine, plugins):
    p = plugins(engine.dir)
    p.live()
    p.do("block", 93, 8.0, 8.0, 3, 4, "stopped")
    until(lambda: clock_of(engine)[:2] == (93.0, "3/4"), lambda: clock_of(engine))
    # playing, a beat and a half into a bar: the clock's bar runs on from there
    p.do("block", 120, 9.5, 8.0, 4, 4, "playing")
    began = time.monotonic()

    def off() -> float:
        bpm, meter, bar = clock_of(engine)
        want = 1.5 + (time.monotonic() - began) * 2.0
        return abs((bar - want + 2.0) % 4.0 - 2.0) if (bpm, meter) == (120.0, "4/4") else 99.0
    until(lambda: off() < 0.25, lambda: clock_of(engine))

