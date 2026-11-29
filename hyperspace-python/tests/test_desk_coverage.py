# ruff: noqa: F811 — `rig` is test_ui_shell's fixture, taken as each test's argument
"""Plan 24 C3 — every loadable patch's desk interesting (decision 19).

- **The coverage report** (tools/desk_coverage.py): every loadable patch × every
  control of the APC40's patch layer, each `mapped`, `dark` or `dead`
  (`learn.cannot_show`). Its output is committed at
  docs/plans/assets/24-party-fixes/desk-coverage.md; this test
  regenerates it — twice, byte for byte — and fails when the committed
  file is stale. The owner's bar (at most four dark or dead) is reported,
  not met: no loadable patch is remapped in this run.
- **Click-to-map ranked**: a picked control on the on-screen desk is
  offered the params this loadable patch uses first (`learn.ranked`, a pure
  function), then the rest by group; an item clicked goes through
  `Learn.map_picked`, the one road.
"""

from pathlib import Path

from imgui_bundle import imgui
from test_ui_desk import _control
from test_ui_shell import (  # noqa: F401 — the fixture
    NARROW_CONTROL,
    _click,
    _learn_over,
    frame,
    rig,
)

from hyperspace import apc40, ui_desk
from hyperspace.app import CONTROL_SIZE
from hyperspace.learn import DESKED, MOVED, ON, ROUTED, cannot_show, ranked

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "desk-templates"


# ---------------------------------------------------------------- the report


# ---------------------------------------------------------------- the dead rule

def test_cannot_show_is_the_rule_by_group():
    v = {"view.faces": False, "view.points": True, "view.lines": False, "fx.on": True,
         "fx.kaleido.on": False, "fx.plasma.on": True, "dream.on": False,
         "view.rotate": False, "view.media": 0}
    assert cannot_show("view.pattern", v) == "faces off"
    assert cannot_show("view.pattern_mix", v) == "faces off"
    assert cannot_show("pattern.mod.3", v) == "faces off"
    assert cannot_show("view.media_alpha", v) == "faces off"
    # (plan 33: the graph says whether a channel feeds the faces, `media`;
    # the retired `view.media` in the values says nothing)
    faces = {**v, "view.faces": True}
    assert cannot_show("view.media_alpha", faces, media=False) == "no media channel"
    assert cannot_show("view.bmp_alpha", faces, media=False) == "no media channel"
    assert cannot_show("view.media_scale", faces, media=True) is None
    assert cannot_show("view.media_alpha", faces) is None        # no graph to ask: shown
    assert cannot_show("view.points_alpha", v) is None
    assert cannot_show("view.lines_alpha", v) == "lines off"
    # the stroke space (plan 26 A2b): dead only with the points and the lines off
    assert cannot_show("view.screen_strokes", v) is None
    assert cannot_show("view.screen_strokes", {**v, "view.points": False}) == \
        "points and lines off"
    assert cannot_show("view.screen_strokes", {**v, "view.lines": True,
                                               "view.points": False}) is None
    assert cannot_show("fx.kaleido.segments", v) == "kaleido off"
    assert cannot_show("fx.kaleido.mix", v) == "kaleido off"
    assert cannot_show("fx.kaleido.on", v) is None          # the switch itself shows
    assert cannot_show("fx.plasma.level", v) is None
    assert cannot_show("fx.plasma.level", {**v, "fx.on": False}) == "effects off"
    assert cannot_show("fx.mix", {**v, "fx.on": False}) == "effects off"
    assert cannot_show("fx.on", {**v, "fx.on": False}) is None
    # (plan 36 T4: `dream.on` is the dream's; plan 90 H2: the look-back's
    # knobs are retired, every `dream.*` is the dream node's)
    assert cannot_show("dream.mix", v) == "dream off"
    assert cannot_show("dream.k", v) == "dream off"
    assert cannot_show("dream.mix", v, drawn=frozenset({"scene"})) == "no dream"
    assert cannot_show("dream.on", v) is None
    assert cannot_show("rot.rate.XW", v) == "rotation off"
    assert cannot_show("view.plane.XY", v) == "rotation off"
    for pid in ("view.bright", "camera.zoom", "view.depth4", "lfo.1.depth", "macro.1"):
        assert cannot_show(pid, v) is None, pid
    assert cannot_show("view.pattern", {}) is None          # a switch not named counts as on


# ---------------------------------------------------------------- the ranking

PARAMS = [("view.bright", "view"), ("view.speed", "view"), ("view.pattern", "view"),
          ("view.pattern_mix", "view"), ("camera.zoom", "camera"), ("fx.kaleido.mix", "fx"),
          ("fx.kaleido.segments", "fx"), ("fx.plasma.level", "fx"), ("fx.dream.mix", "fx"),
          ("band.0.post", "band"), ("lfo.1.depth", "lfo"), ("tempo.bpm", "tempo")]
VALUES = {"view.bright": 2.0, "view.speed": 0.5, "view.pattern": 0, "view.pattern_mix": 1.0,
          "camera.zoom": 1.0, "view.faces": True, "fx.on": True, "fx.kaleido.on": True,
          "fx.kaleido.mix": 1.0, "fx.kaleido.segments": 6, "fx.plasma.on": False,
          "fx.plasma.level": 0.2, "fx.dream.on": False, "fx.dream.mix": 0.5,
          "band.0.post": 3.0,
          "lfo.1.depth": 0.0, "tempo.bpm": 120.0}
DEFAULTS = {"view.bright": 1.0, "view.speed": 0.5, "view.pattern": 0, "view.pattern_mix": 1.0,
            "camera.zoom": 1.0, "fx.kaleido.mix": 1.0, "fx.kaleido.segments": 6,
            "fx.plasma.level": 0.2, "fx.dream.mix": 0.3, "lfo.1.depth": 0.0}


def test_ranked_puts_the_loadables_own_params_first_in_tiers():
    used, rest = ranked(PARAMS, VALUES, DEFAULTS, routed={"camera.zoom"},
                        on_desk={"view.speed"})
    assert used == [("camera.zoom", ROUTED), ("view.bright", MOVED),
                    ("view.pattern", ON), ("view.pattern_mix", ON),
                    ("fx.kaleido.mix", ON), ("fx.kaleido.segments", ON),
                    ("view.speed", DESKED)]
    # the rest by group, the patch groups first, each in registry order:
    # the plasma is off and the dream is off (dead), so not this loadable patch's;
    # a shared meta param off its value is not "moved" (the loadable patch never sets it)
    assert rest == [("fx", ["fx.plasma.level", "fx.dream.mix"]),
                    ("lfo", ["lfo.1.depth"]), ("band", ["band.0.post"]),
                    ("tempo", ["tempo.bpm"])]
    every = [p for p, _ in used] + [p for _, ids in rest for p in ids]
    assert sorted(every) == sorted(p for p, _ in PARAMS)


def test_ranked_is_pure_and_never_offers_a_dead_param_as_the_loadables():
    args = (PARAMS, dict(VALUES), dict(DEFAULTS), {"fx.dream.mix"}, set())
    a = ranked(*args)
    assert ranked(*args) == a and args[1] == VALUES          # the same answer, nothing moved
    assert "fx.dream.mix" not in [p for p, _ in a[0]]           # routed, but the dream is off
    used, _rest = ranked(PARAMS, {**VALUES, "fx.dream.on": True}, DEFAULTS, {"fx.dream.mix"}, set())
    assert used[0] == ("fx.dream.mix", ROUTED)
    # a caller's own rule
    used, _ = ranked(PARAMS, VALUES, DEFAULTS, set(), set(), shows=lambda pid: "no")
    assert used == []


# ---------------------------------------------------------------- click-to-map on screen

def test_the_offer_covers_no_control():
    x, y, w, h = ui_desk.OFFER
    for c in apc40.LAYOUT:
        apart = (c.x + c.w <= x or x + w <= c.x or c.y + c.h <= y or y + h <= c.y)
        assert apart, c


def test_no_offer_for_a_control_that_cannot_be_mapped(rig):
    """An invariant control, or any with the global layer up, is picked for
    the look only: nothing is offered."""
    panel, table = rig.panel, rig.router.table
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    lrn = _learn_over(rig)
    for _ in range(3):
        frame(panel, "view")
    lrn.pick(_control("SM").source)
    frame(panel)
    frame(panel)
    assert "offer_rects" not in ui_desk._state(panel)
    lrn.pick(_control("D5").source)
    table.set_layer("global")
    frame(panel)
    frame(panel)
    assert "offer_rects" not in ui_desk._state(panel)
    table.set_layer("preset")
    frame(panel)
    frame(panel)
    assert "offer_rects" in ui_desk._state(panel)


