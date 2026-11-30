"""Click-to-map: picking a control then a param, and the ranked offer of what a
patch can show."""

from support.loadable import boot as loadable_boot
from support.undo import boot, labels, settle

from hyperspace import apc40, learn, ui_desk
from hyperspace.learn import DESKED, MOVED, ON, ROUTED, Learn, cannot_show, ranked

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


def test_a_picked_blocked_control_is_refused_in_the_learns_words_and_stays_picked(tmp_path):
    """`ui_desk.mappable` gives the reason before the click, and
    `map_picked` refuses in the knob learn's words — the table untouched,
    no undo step, no learn left armed, the control still picked."""
    r = boot(tmp_path / "home")
    table, lrn, u = r.table, r.learn, r.undo

    def rows():
        return [(b.to_json(), b.layer) for b in table.bindings]

    def control(glyph):
        return next(c for c in apc40.LAYOUT if c.glyph == glyph)
    settle(r)
    u.clear()
    before = rows()
    # MASTER: the track faders are layered
    s3 = control("SM")
    # one rule, asked before the click and refused by after it (`learn.blocked`)
    assert learn.blocked(table, s3.source) == "invariant"
    assert learn.blocked(table, "cc:0:48") is None
    assert ui_desk.mappable(table, s3) == "SM (MASTER fader) is invariant (the meta controller's)"
    lrn.pick(s3.source)
    assert not lrn.map_picked("view.speed", apc40)
    assert lrn.refused and lrn.last == "SM (MASTER fader) is invariant (the meta controller's) — not learned"
    assert lrn.control == s3.source and lrn.learning is None and rows() == before
    # every invariant control: MASTER (S1–S8 are layered), the bank row, SHIFT, TAP,
    # METRONOME, NUDGE, the transport, the crossfader, OVERDUB (the clip-stop
    # row is free),
    # clip rows 4 and 5, and the bank's slots 9–24
    for glyph in ("SM", "G1·1", "G1·8", "⇧", "B20", "B12", "B21", "B22", "B13", "B14",
                  "X", "B11", "G4·1", "G5·8"):
        c = control(glyph)
        assert "is invariant (the meta controller's)" in (ui_desk.mappable(table, c) or ""), glyph
        lrn.pick(c.source)
        assert not lrn.map_picked("view.speed", apc40) and lrn.refused, glyph
    assert rows() == before
    # the global layer: nothing is mapped while it is up, a free knob included
    k1, k6 = control("K1"), control("K6")
    assert ui_desk.mappable(table, k1) is None and ui_desk.mappable(table, k6) is None
    table.set_layer("global")
    assert learn.blocked(table, k1.source) == "global"
    assert learn.blocked(table, s3.source) == "invariant"       # invariant on both layers
    assert ui_desk.mappable(table, k1) == (
        "K1 (track knob 1) is on the global layer (the meta controller's) — latch SHIFT off to map "
        "into the patch")
    assert ui_desk.mappable(table, k6) is not None
    lrn.pick(k1.source)
    assert not lrn.map_picked("view.depth4", apc40)
    assert lrn.refused and lrn.last == (
        "K1 (track knob 1) is on the global layer (the meta controller's) — latch SHIFT off to learn "
        "into the patch")
    assert lrn.control == k1.source and lrn.learning is None and rows() == before
    settle(r)
    assert labels(r) == []
    # SHIFT off: the same pick lands
    table.set_layer("preset")
    assert lrn.map_picked("view.depth4", apc40) and lrn.control is None
    assert [b.source for b in table.desk() if b.target == "view.depth4" and b.kind == "cc"] \
        == [k1.source]


def test_a_picked_control_is_refused_on_a_meta_param_and_nothing_is_left_armed(tmp_path):
    r = loadable_boot(tmp_path)
    lrn = Learn(r.reg, r.router.table)
    lrn.pick("cc:3:16")
    assert lrn.map_picked("master.trim") is False
    assert lrn.refused and "master.trim is the meta controller's" in lrn.last
    assert lrn.control == "cc:3:16" and lrn.learning is None


def test_cannot_show_names_why_a_patch_cannot_show_a_param():
    v = {"view.faces": False, "view.points": True, "view.lines": False, "fx.on": True,
         "fx.kaleido.on": False, "fx.plasma.on": True, "dream.on": False,
         "view.rotate": False, "view.media": 0}
    assert cannot_show("view.pattern", v) == "faces off"
    assert cannot_show("view.pattern_mix", v) == "faces off"
    assert cannot_show("pattern.mod.3", v) == "faces off"
    assert cannot_show("view.media_alpha", v) == "faces off"
    # (the graph says whether a channel feeds the faces, `media`;
    # the retired `view.media` in the values says nothing)
    faces = {**v, "view.faces": True}
    assert cannot_show("view.media_alpha", faces, media=False) == "no media channel"
    assert cannot_show("view.bmp_alpha", faces, media=False) == "no media channel"
    assert cannot_show("view.media_scale", faces, media=True) is None
    assert cannot_show("view.media_alpha", faces) is None        # no graph to ask: shown
    assert cannot_show("view.points_alpha", v) is None
    assert cannot_show("view.lines_alpha", v) == "lines off"
    # the stroke space: dead only with the points and the lines off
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
    # (`dream.on` is the dream's; every `dream.*` is the dream node's)
    assert cannot_show("dream.mix", v) == "dream off"
    assert cannot_show("dream.k", v) == "dream off"
    assert cannot_show("dream.mix", v, drawn=frozenset({"scene"})) == "no dream"
    assert cannot_show("dream.on", v) is None
    assert cannot_show("rot.rate.XW", v) == "rotation off"
    assert cannot_show("view.plane.XY", v) == "rotation off"
    for pid in ("view.bright", "camera.zoom", "view.depth4", "lfo.1.depth", "macro.1"):
        assert cannot_show(pid, v) is None, pid
    assert cannot_show("view.pattern", {}) is None          # a switch not named counts as on


def test_the_offer_ranks_a_patches_params_in_tiers_then_the_rest_by_group():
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
    # pure, and a routed param the patch cannot show is not in the used tiers
    args = (PARAMS, dict(VALUES), dict(DEFAULTS), {"fx.dream.mix"}, set())
    a = ranked(*args)
    assert ranked(*args) == a and args[1] == VALUES          # the same answer, nothing moved
    assert "fx.dream.mix" not in [p for p, _ in a[0]]           # routed, but the dream is off
    used, _rest = ranked(PARAMS, {**VALUES, "fx.dream.on": True}, DEFAULTS, {"fx.dream.mix"}, set())
    assert used[0] == ("fx.dream.mix", ROUTED)
    # a caller's own rule
    used, _ = ranked(PARAMS, VALUES, DEFAULTS, set(), set(), shows=lambda pid: "no")
    assert used == []
