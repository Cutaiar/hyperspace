"""Click-to-map: picking a control then a param, and the ranked offer of what a
patch can show."""

from support.loadable import boot as loadable_boot
from support.undo import boot, labels, settle

from hyperspace import apc40, learn
from hyperspace.learn import DESKED, MOVED, ON, ROUTED, Learn, cannot_show, ranked
from hyperspace.surface import desks

PARAMS = [("shape.1.bright", "view"), ("shape.1.speed", "view"), ("pattern.1.mode", "view"),
          ("pattern.1.mix", "view"), ("shape.1.scale", "camera"), ("kaleido.1.mix", "fx"),
          ("kaleido.1.segments", "fx"), ("plasma.1.level", "fx"), ("dream.1.mix", "fx"),
          ("band.analyzer.0.post", "analyzer"), ("lfo.1.depth", "lfo"), ("tempo.bpm", "tempo")]
VALUES = {"shape.1.bright": 2.0, "shape.1.speed": 0.5, "pattern.1.mode": 0, "pattern.1.mix": 1.0,
          "shape.1.scale": 1.0, "shape.1.faces": True, "kaleido.1.on": True,
          "kaleido.1.mix": 1.0, "kaleido.1.segments": 6, "plasma.1.on": False,
          "plasma.1.level": 0.2, "dream.1.on": False, "dream.1.mix": 0.5,
          "band.analyzer.0.post": 3.0,
          "lfo.1.depth": 0.0, "tempo.bpm": 120.0}
DEFAULTS = {"shape.1.bright": 1.0, "shape.1.speed": 0.5, "pattern.1.mode": 0, "pattern.1.mix": 1.0,
            "shape.1.scale": 1.0, "kaleido.1.mix": 1.0, "kaleido.1.segments": 6,
            "plasma.1.level": 0.2, "dream.1.mix": 0.3, "lfo.1.depth": 0.0}


def test_a_picked_blocked_control_is_refused_in_the_learns_words_and_stays_picked(tmp_path):
    """`surface.desks.mappable` gives the reason before the click, and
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
    assert desks.mappable(table, s3.source) == "SM (MASTER fader) is invariant (the meta controller's)"
    lrn.pick(s3.source)
    assert not lrn.map_picked("shape.1.speed", apc40)
    assert lrn.refused and lrn.last == "SM (MASTER fader) is invariant (the meta controller's) — not learned"
    assert lrn.control == s3.source and lrn.learning is None and rows() == before
    # every invariant control: MASTER (S1–S8 are layered), the bank row, SHIFT, TAP,
    # METRONOME, NUDGE, the transport, the crossfader, OVERDUB (the clip-stop
    # row is free),
    # clip rows 4 and 5, and the bank's slots 9–24
    for glyph in ("SM", "G1·1", "G1·8", "⇧", "B20", "B12", "B21", "B22", "B13", "B14",
                  "X", "B11", "G4·1", "G5·8"):
        c = control(glyph)
        assert "is invariant (the meta controller's)" in (desks.mappable(table, c.source) or ""), glyph
        lrn.pick(c.source)
        assert not lrn.map_picked("shape.1.speed", apc40) and lrn.refused, glyph
    assert rows() == before
    # the global layer: nothing is mapped while it is up, a free knob included
    k1, k6 = control("K1"), control("K6")
    assert desks.mappable(table, k1.source) is None and desks.mappable(table, k6.source) is None
    table.set_layer("global")
    assert learn.blocked(table, k1.source) == "global"
    assert learn.blocked(table, s3.source) == "invariant"       # invariant on both layers
    assert desks.mappable(table, k1.source) == (
        "K1 (track knob 1) is on the global layer (the meta controller's) — latch SHIFT off to map "
        "into the patch")
    assert desks.mappable(table, k6.source) is not None
    lrn.pick(k1.source)
    assert not lrn.map_picked("shape.1.depth4", apc40)
    assert lrn.refused and lrn.last == (
        "K1 (track knob 1) is on the global layer (the meta controller's) — latch SHIFT off to learn "
        "into the patch")
    assert lrn.control == k1.source and lrn.learning is None and rows() == before
    settle(r)
    assert labels(r) == []
    # SHIFT off: the same pick lands
    table.set_layer("preset")
    assert lrn.map_picked("shape.1.depth4", apc40) and lrn.control is None
    assert [b.source for b in table.desk() if b.target == "shape.1.depth4" and b.kind == "cc"] \
        == [k1.source]


def test_a_picked_control_is_refused_on_a_meta_param_and_nothing_is_left_armed(tmp_path):
    r = loadable_boot(tmp_path)
    lrn = Learn(r.reg, r.router.table)
    lrn.pick("cc:3:16")
    assert lrn.map_picked("band.analyzer.trim") is False
    assert lrn.refused and "band.analyzer.trim is the meta controller's" in lrn.last
    assert lrn.control == "cc:3:16" and lrn.learning is None


def test_cannot_show_names_why_a_patch_cannot_show_a_param():
    v = {"shape.1.faces": False, "shape.1.points": True, "shape.1.lines": False,
         "kaleido.1.on": False, "plasma.1.on": True, "dream.on": False,
         "shape.1.rotate": False, "view.media": 0}
    assert cannot_show("pattern.1.mode", v) == "faces off"
    assert cannot_show("pattern.1.mix", v) == "faces off"
    assert cannot_show("pattern.1.mod.3", v) == "faces off"
    assert cannot_show("pattern.1.media_alpha", v) == "faces off"
    # (the graph says whether a channel feeds the faces, `media`;
    # the retired `view.media` in the values says nothing)
    faces = {**v, "shape.1.faces": True}
    assert cannot_show("pattern.1.media_alpha", faces, media=frozenset()) == "no media channel"
    assert cannot_show("pattern.1.media_scale", faces, media=frozenset({"pattern.1"})) is None
    assert cannot_show("pattern.2.media_scale", faces, media=frozenset({"pattern.1"})) == \
        "no media channel"
    # a pattern shows while any shape's faces are on; a shape's own params read its own switches
    two = {**v, "shape.2.faces": True, "shape.2.lines": True}
    assert cannot_show("pattern.1.mode", two) is None
    assert cannot_show("shape.2.lines_alpha", two) is None
    assert cannot_show("shape.1.lines_alpha", two) == "lines off"
    # `ranked` hands the graph's media patterns to the rule as they are
    params = [("pattern.1.media_alpha", "pattern"), ("pattern.2.media_alpha", "pattern")]
    used, rest = ranked(params, faces, {}, set(), set(), media=frozenset({"pattern.1"}))
    assert [pid for pid, _ in used] == ["pattern.1.media_alpha"]
    assert rest == [("pattern", ["pattern.2.media_alpha"])]
    assert cannot_show("pattern.1.media_alpha", faces) is None        # no graph to ask: shown
    assert cannot_show("shape.1.points_alpha", v) is None
    assert cannot_show("shape.1.lines_alpha", v) == "lines off"
    # the stroke space: dead only with the points and the lines off
    assert cannot_show("shape.1.screen_strokes", v) is None
    assert cannot_show("shape.1.screen_strokes", {**v, "shape.1.points": False}) == \
        "points and lines off"
    assert cannot_show("shape.1.screen_strokes", {**v, "shape.1.lines": True,
                                               "shape.1.points": False}) is None
    assert cannot_show("kaleido.1.segments", v) == "kaleido.1 off"
    assert cannot_show("kaleido.1.mix", v) == "kaleido.1 off"
    assert cannot_show("kaleido.1.on", v) is None          # the switch itself shows
    assert cannot_show("plasma.1.level", v) is None
    assert cannot_show("plasma.1.level", {**v, "plasma.1.on": False}) == "plasma.1 off"
    # (`dream.on` is the dream's; every `dream.*` is the dream node's)
    assert cannot_show("dream.mix", v) == "dream off"
    assert cannot_show("dream.k", v) == "dream off"
    assert cannot_show("dream.mix", v, drawn=frozenset({"scene"})) == "no dream"
    assert cannot_show("dream.on", v) is None
    assert cannot_show("shape.1.rate.XW", v) == "rotation off"
    assert cannot_show("shape.1.plane.XY", v) == "rotation off"
    for pid in ("shape.1.bright", "shape.1.scale", "shape.1.depth4", "lfo.1.depth", "macro.1"):
        assert cannot_show(pid, v) is None, pid
    assert cannot_show("pattern.1.mode", {}) is None          # a switch not named counts as on


def test_the_offer_ranks_a_patches_params_in_tiers_then_the_rest_by_group():
    used, rest = ranked(PARAMS, VALUES, DEFAULTS, routed={"shape.1.scale"},
                        on_desk={"shape.1.speed"})
    assert used == [("shape.1.scale", ROUTED), ("shape.1.bright", MOVED),
                    ("pattern.1.mode", ON), ("pattern.1.mix", ON),
                    ("kaleido.1.mix", ON), ("kaleido.1.segments", ON),
                    ("shape.1.speed", DESKED)]
    # the rest by group, the patch groups first, each in registry order:
    # the plasma is off and the dream is off (dead), so not this loadable patch's;
    # a shared meta param off its value is not "moved" (the loadable patch never sets it)
    assert rest == [("fx", ["plasma.1.level", "dream.1.mix"]),
                    ("lfo", ["lfo.1.depth"]), ("analyzer", ["band.analyzer.0.post"]),
                    ("tempo", ["tempo.bpm"])]
    every = [p for p, _ in used] + [p for _, ids in rest for p in ids]
    assert sorted(every) == sorted(p for p, _ in PARAMS)
    # pure, and a routed param the patch cannot show is not in the used tiers
    args = (PARAMS, dict(VALUES), dict(DEFAULTS), {"dream.1.mix"}, set())
    a = ranked(*args)
    assert ranked(*args) == a and args[1] == VALUES          # the same answer, nothing moved
    assert "dream.1.mix" not in [p for p, _ in a[0]]           # routed, but the dream is off
    used, _rest = ranked(PARAMS, {**VALUES, "dream.1.on": True}, DEFAULTS, {"dream.1.mix"}, set())
    assert used[0] == ("dream.1.mix", ROUTED)
    # a caller's own rule
    used, _ = ranked(PARAMS, VALUES, DEFAULTS, set(), set(), shows=lambda pid: "no")
    assert used == []
