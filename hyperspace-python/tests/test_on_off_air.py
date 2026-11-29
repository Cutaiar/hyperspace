"""Plan 44 D5d: the two `Deck`s as the owner sees them. HOLD, TAKE and DROP are gone
(the owner, 2026-11-04); two verbs remain, the crossfade and "copy on air to off air",
and the panel may look at either deck.

The absolute rule first: no patch reaches the other deck, by any road, either way
round. Then what `test_hold.py` promised, as promises of the new model; each names the
old test it replaces (DECISION-REGISTER row 697). Then the desk, the library verbs, the
frame's first line and the head.
"""

from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from test_midi import cc, push
from test_ui_shell import frame
from test_ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture
from test_undo import DT, boot

from hyperspace import (
    apc40,
    app,
    lfo,
    routing,
    ui_graph,
    undo,
)
from hyperspace.deck import Deck, MetaController
from hyperspace.learn import blocked
from hyperspace.outputs import Preview, Switches, View, preview_size
from hyperspace.routing import (
    Binding,
    Bindings,
    factory_desk,
    is_meta_row,
    meta_refusal,
    meta_row_refusal,
)

SIZE = (160, 100)
T = 7.0


# ------------------------------------------------------------------- rigs


def _picture(ctx, d, t: float = T) -> np.ndarray:
    tex = ctx.texture(SIZE, 4)
    fbo = ctx.framebuffer([tex])
    fbo.use()
    ctx.viewport = (0, 0, *SIZE)
    v = View(Switches(), SIZE, target=fbo, viewport=(0, 0, *SIZE))
    d.renderer.draw_outputs(d.view, *SIZE, 1.0, [v], t_now=t)
    assert not v.error, v.error
    got = np.frombuffer(fbo.read(components=4), np.uint8).reshape(SIZE[1], SIZE[0], 4).copy()
    fbo.release()
    tex.release()
    return got


def _state(d) -> dict:
    """What a patch is, on one deck: nothing here may move when the other acts."""
    t = d.table
    return {"bases": d.reg.snapshot(part="patch"),
            "routes": [b.to_json() for b in t.routes()],
            "desk": [b.to_json() for b in t.desk()],
            "modifiers": t.modifiers_doc(d.reg),
            "macros": t.macros_doc(),
            "modgraph": d.router._modgraph_key(),
            "spec": d.loaded_patch.graph.spec,
            "name": d.loaded_patch.current,
            "turn": list(d.view.ang),
            "steps": [s.label for s in d.undo.stack]}


# ---------------------------------------------------- the leak test, both ways


# road → (what it does, a set-up before the other deck is looked at)


# --------------------------------------------------- what test_hold promised, rewritten


def test_the_two_verbs_on_the_rows_of_the_desk(tmp_path):
    """Was `test_learned_desk_buttons_light_while_held`: what the desk has now is its
    crossfader and its MASTER, the factory's rows over fake ports, each moving the
    meta controller's param whichever deck the desk's player is on."""
    r = boot(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, two, mix=r.mix)
    r.midi.point(meta.pointer("apc40"), meta.panel_pointer)
    r.mix.xfade = 0.0
    for on_air in (True, False):
        r.mix.xfade = 0.0
        if not on_air:
            meta.register("apc40", 2)
            meta.move_player(2, "off_air")
        assert (r.midi.reg is r.reg) is on_air
        xf, dim = r.reg["output.xfade"], r.reg["output.dim"]
        rows = {b.target: b for b in r.midi.table.bindings}
        rows["output.xfade"].caught = rows["output.dim"].caught = False
        push(r, cc(apc40.CC_XFADE, 0), cc(apc40.CC_XFADE, 64))
        assert xf.value == pytest.approx(64 / 127, abs=0.01), on_air
        push(r, cc(apc40.CC_MASTER, 127), cc(apc40.CC_MASTER, 64))
        assert dim.value == pytest.approx(64 / 127, abs=0.02), on_air
    undo.install(None)


def test_preview_size_keeps_the_aspect_under_both_caps():
    """Kept from `test_hold`: the deck off air's backdrop still draws at it."""
    assert preview_size((1920, 1080), None) == (1280, 720)
    assert preview_size((1920, 1080), (960, 540)) == (960, 540)
    assert preview_size((640, 360), None) == (640, 360)


def _draws(monkeypatch, log, size=None):
    from test_app_boundary import _Ctx, _rig_root, _rig_slots, _SwapGlfw

    g = _SwapGlfw(log, {"w1": size} if size else None or {})
    monkeypatch.setattr(app, "glfw", g)
    return _Ctx(log), _rig_slots("x"), _rig_root(log, (), g)


class _Tap:
    tex = "tap-tex"

    def fit(self, size):
        return "fbo"


def _fade_stub(log, off):
    return NS(off_air=off, k=0.0, warm_deck=None, begin_frame=lambda: None,
              warm=lambda *a: False, draw=lambda *a: False,
              preview=lambda pv, *a: (log.append("preview"), pv.publish("deck-tex", 0.0), True)[-1])


def test_off_air_the_outputs_draw_on_air_and_the_backdrop_is_the_panels_deck(monkeypatch):
    """Was `test_held_the_outputs_draw_the_program_and_the_preview_follows`: every output
    from the on-air renderer, output 1 riding the inset (`monitor`), the page's backdrop
    the deck off air's own picture, one flush."""
    log: list[str] = []
    ctx, slots, root = _draws(monkeypatch, log, (1600, 1000))
    calls = []
    main = NS(bg_alpha=1.0, max_frame=None,
              draw_outputs=lambda s, w, h, dpr, views, t_now=None: calls.append(views))
    off = object()
    preview, monitor = Preview(), Preview()
    preview.tap, monitor.tap = _Tap(), object()
    preview.want()
    monitor.want()
    app._draw_render(main, ctx, object(), slots, root, flush=lambda: log.append("flush"),
                     preview=preview, monitor=monitor, fade=_fade_stub(log, off), panel_deck=off)
    assert len(calls) == 1 and calls[0][0].publish == [monitor]
    assert calls[0][0].tap is monitor.tap
    assert "preview" in log and preview.tex == "deck-tex"
    assert not preview.wanted and not monitor.wanted and log.count("flush") == 1


def test_with_the_page_closed_the_deck_off_air_draws_nothing(monkeypatch):
    """Was `test_held_with_the_page_closed_draws_no_preview`."""
    log: list[str] = []
    ctx, slots, root = _draws(monkeypatch, log)
    off = object()
    main = NS(bg_alpha=1.0, draw_outputs=lambda *a, **k: log.append("draw"))
    app._draw_render(main, ctx, object(), slots, root, flush=lambda: log.append("flush"),
                     preview=Preview(), monitor=Preview(), fade=_fade_stub(log, off), panel_deck=off)
    assert log.count("draw") == 1 and "preview" not in log and "flush" not in log


def test_on_the_on_air_deck_the_backdrop_is_output_1_and_no_inset(monkeypatch):
    log: list[str] = []
    ctx, slots, root = _draws(monkeypatch, log)
    calls = []
    on, off = object(), object()
    main = NS(bg_alpha=1.0, draw_outputs=lambda s, w, h, dpr, views, t_now=None: calls.append(views))
    preview, monitor = Preview(), Preview()
    preview.tap = object()
    preview.want()
    monitor.want()
    app._draw_render(main, ctx, object(), slots, root, flush=lambda: None, preview=preview,
                     monitor=monitor, fade=_fade_stub(log, off), panel_deck=on)
    assert calls[0][0].publish == [preview] and monitor.wanted


@pytest.mark.empty_frame
def test_the_on_air_inset_and_red_frame_draw_only_off_air(shell_rig):  # noqa: F811
    """Was `test_the_projector_inset_draws_framed_while_held`."""
    from imgui_bundle import imgui

    asked = []
    mon = NS(tex=NS(glo=7, size=(160, 90)), want=lambda: asked.append(True))
    one, two = object(), object()
    panel = NS(meta=NS(panel=two, on_air=one, deck_name=lambda deck: "deck 1"), monitor=mon)
    imgui.new_frame()
    imgui.begin("probe")
    try:
        dl = imgui.get_window_draw_list()
        before = dl.vtx_buffer.size()
        ui_graph._monitor(NS(meta=NS(panel=one, on_air=one), monitor=mon), (0.0, 0.0), (800.0, 600.0))
        assert not asked and dl.vtx_buffer.size() == before
        ui_graph._monitor(panel, (0.0, 0.0), (800.0, 600.0))
        assert asked == [True] and dl.vtx_buffer.size() > before
    finally:
        imgui.end()
        imgui.end_frame()


def test_the_frame_is_under_a_popup_and_out_of_panel_graph(shell_rig, monkeypatch):  # noqa: F811
    """On the page's list, so a popup lies over it, and among what `replay` cuts out."""
    r = shell_rig
    frame(r.panel, "graph")
    frame(r.panel, "graph")
    on = r.panel.canvas_px[4]
    monkeypatch.setattr(ui_graph, "panel_off_air", lambda panel: True)
    frame(r.panel, "graph")
    frame(r.panel, "graph")
    off = r.panel.canvas_px[4]
    assert off[1] - off[0] > on[1] - on[0]         # the frame's indices, cut out too


# ------------------------------------------------------- the reserved desk controls


def test_only_the_first_desk_of_the_apc_profile_is_reserved():
    """Another desk's CC 14 and 15 are its own, as SHIFT's note is."""
    t = Bindings.factory("apc40")
    t.midi_roles = ("apc40", "launch")
    for source in (f"cc@launch:0:{apc40.CC_XFADE}", f"cc@launch:0:{apc40.CC_MASTER}"):
        assert not t.is_invariant(Binding(source, "x", "abs", layer="preset")), source
        assert blocked(t, source) is None
    assert t.is_invariant(Binding(f"cc@apc40:0:{apc40.CC_XFADE}", "x", "abs", layer="preset"))
    other = Bindings([], profile="launchpad")
    assert not other.is_invariant(Binding(f"cc:0:{apc40.CC_XFADE}", "x", "abs", layer="preset"))


def test_a_generic_desks_rows_on_those_numbers_are_not_moved():
    rows = [Binding(f"cc:0:{apc40.CC_MASTER}", "master.gain", "abs"),
            Binding(f"cc:0:{apc40.CC_XFADE}", "output.dim", "abs")]
    got, _notes = routing.remap_factory(rows, "launchpad")
    assert [(b.source, b.target) for b in got[:2]] == [(b.source, b.target) for b in rows]


def test_a_deleted_reserved_row_comes_back_at_the_next_load_and_a_changed_one_stays():
    table = Bindings.factory("apc40")
    gone = f"cc:0:{apc40.CC_XFADE}"
    rows = [b for b in table.bindings if b.is_midi and b.source != gone]
    got, notes = routing.remap_factory(rows)
    (row,) = [b for b in got if b.source == gone]
    assert row.target == "output.xfade" and row.ring == 0 and row.pickup
    assert any(gone in n and "reserved" in n for n in notes)
    assert routing.remap_factory(got)[1] == []
    mine = [Binding(gone, "view.bright", "abs"), *rows]
    assert [b.target for b in routing.remap_factory(mine)[0] if b.source == gone] == ["view.bright"]


def _timed_rig(tmp_path):
    r = boot(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, two, mix=r.mix)
    r.midi.point(meta.pointer("apc40"), meta.panel_pointer)
    r.reg["output.xfade_s"].set(30.0)
    meta.crossfade()
    meta.tick(0.0, DT)
    meta.tick(10.0, DT)
    assert r.mix.xfade == pytest.approx(1 / 3, abs=0.01)
    r.midi.poll()                                      # the moved value uncatches the fader
    return r, meta


def test_a_hand_on_the_desks_fader_ends_a_timed_fade_far_from_its_value(tmp_path):
    """Soft pickup alone would ignore it until it crossed the moving value."""
    r, meta = _timed_rig(tmp_path)
    xf = r.reg["output.xfade"]
    at = xf.value
    (row,) = [b for b in r.midi.table.bindings if b.target == "output.xfade"]
    assert not row.caught
    push(r, cc(apc40.CC_XFADE, 110), cc(apc40.CC_XFADE, 113))    # far above the value
    assert meta.timed is None and xf.value == pytest.approx(at)
    meta.tick(20.0, DT)
    assert xf.value == pytest.approx(at)                         # ended where it was
    push(r, cc(apc40.CC_XFADE, 30))                              # across it: caught
    assert row.caught
    undo.install(None)


def test_a_pot_jittering_at_rest_leaves_a_timed_fade_running(tmp_path):
    r, meta = _timed_rig(tmp_path)
    for v in (0, 1, 0, 2, 1, 2, 0):
        push(r, cc(apc40.CC_XFADE, v + 110))
    assert meta.timed is not None
    meta.tick(40.0, DT)
    assert r.mix.xfade == 1.0
    undo.install(None)


def test_the_sheet_says_what_the_keys_do():
    from hyperspace.ui import CHEATSHEET

    words = dict(row for row in CHEATSHEET if isinstance(row, tuple) and len(row) == 2)
    assert "off air" in words["F1–F8"] and "off air" in words["Home"]
    assert not any("refused" in w for w in words.values())


# ----------------------------------------------------------------- the library verbs


def _press(reg, verb, k=0):
    if verb == "preset.select":
        reg[verb].set(k)
    else:
        reg[verb].fire()


def _quiet(d):
    d.undo.tick(50.0)
    d.undo.tick(51.0)


def _clip(k):
    n, ch = apc40.BANK_PADS[k]
    return n, ch


def _library_verb(pid):
    """`preset.*`: the whole group is refused now (row 746), which replaced row 752's list."""
    return pid.startswith("preset.")


# ------------------------------------------- no patch's row can press any `preset.*` (row 746)

CARRIED = ["preset.select", "preset.next", "preset.prev", "preset.home", "preset.load.0",
           "preset.list.next", "preset.list.prev"]


@pytest.mark.parametrize("verb", CARRIED)
def test_a_loadable_cannot_carry_a_row_on_a_library_verb_by_any_door(verb):
    """The absolute rule: from a row a verb lands on the other deck, so a row a loadable patch
    carries would be one patch changing another. Refused in words at each door."""
    t = Bindings()
    for row in (Binding("note:0:60", verb, "toggle", layer="preset"),
                Binding("seq:0", verb, "push", 1.0), Binding("lfo:0", verb, "position", 1.0)):
        assert not is_meta_row(row) and "no patch's row" in meta_row_refusal(row)
        with pytest.raises(ValueError, match="no patch's row"):
            t.add(row)
    assert t.set_desk([Binding("note:0:60", verb, "toggle")]) and not t.desk()
    assert meta_refusal(verb) is not None
    # (the meta controller's own rows pass: invariant, global layer, a key, a pad)
    for row in (Binding("note:0:61", verb, "toggle"), Binding("note:0:62", verb, "toggle", layer="global"),
                Binding("key:F9", verb, "fire"), Binding("pad:S", verb, "fire")):
        assert is_meta_row(row) and meta_row_refusal(row) is None


    # (row 746: a desk Learn on one lands a person's row: tests/test_layer_boundary.py)


SAVES = ["preset.save.0", "preset.save.7", "preset.save_new"]


@pytest.mark.parametrize("verb", SAVES)
def test_a_loadable_cannot_carry_a_row_on_a_save_verb_by_any_door(verb):
    """A look's own row writing over another look's file breaks the absolute rule."""
    t = Bindings()
    for row in (Binding("note:0:60", verb, "toggle", layer="preset"),
                Binding("note:0:60", verb, "hold", layer="preset"),
                Binding("seq:0", verb, "push", 1.0), Binding("lfo:0", verb, "position", 1.0)):
        assert not is_meta_row(row) and "no patch's row" in meta_row_refusal(row)
        with pytest.raises(ValueError, match="no patch's row"):
            t.add(row)
    assert t.set_desk([Binding("note:0:60", verb, "toggle")]) and not t.desk()
    for row in (Binding("note:0:61", verb, "hold"), Binding("note:0:62", verb, "hold", layer="global"),
                Binding("key:SHIFT+F9", verb, "fire"), Binding("pad@edge:MENU", verb, "hold")):
        assert is_meta_row(row) and meta_row_refusal(row) is None


def test_no_factory_row_or_shipped_file_carries_a_load_or_save_row():
    """The factory's load rows are all invariant and its save rows are keys, so the
    meta controller's; no shipped JSON's `desk` or `routes` has one."""
    rows = [b for b in factory_desk() if _library_verb(b.target)]
    assert len(rows) > 24 and all(b.layer is None for b in rows)
    assert all(is_meta_row(b) for b in Bindings.factory().bindings if _library_verb(b.target))
    files = [*Path(app.__file__).parent.rglob("*.json")]
    assert files
    for f in files:
        try:
            doc = json.loads(f.read_text())
        except ValueError:
            continue
        if not isinstance(doc, dict):
            continue
        for row in (*(doc.get("desk") or ()), *(doc.get("routes") or ())):
            target = row.get("target") if isinstance(row, dict) else None
            assert not (target and _library_verb(target)), (f, row)


# --------------------------------------------------------- the frame and the panel


def test_a_raising_tick_costs_the_frame_nothing():
    """(The guard every block of `frame` has: a hot reload's fix comes next save.)"""
    tree = ast.parse(inspect.getsource(app.frame))
    first = next(n for n in tree.body[0].body if isinstance(n, ast.If))
    assert any(isinstance(n, ast.Try) for n in first.body)


# ------------------------------------------------------- review of db415ae

def _caught_at_zero(tmp_path):
    """A 30-second fade asked from 0 with the desk's fader caught at 0, the first case."""
    r = boot(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, two, mix=r.mix)
    r.midi.point(meta.pointer("apc40"), meta.panel_pointer)
    push(r, cc(apc40.CC_XFADE, 0))
    (row,) = [b for b in r.midi.table.bindings if b.target == "output.xfade"]
    assert row.caught
    r.reg["output.xfade_s"].set(30.0)
    meta.crossfade()
    meta.tick(0.0, DT)
    return r, meta


def test_a_pots_jitter_caught_at_the_end_leaves_a_timed_fade_running(tmp_path):
    """Finding 1. One step, even a caught one, is written by nobody, and `tick` runs on."""
    r, meta = _caught_at_zero(tmp_path)
    for step in (0, 1, 0, 2, 1):
        push(r, cc(apc40.CC_XFADE, step))
        meta.tick(0.1, DT)
        assert meta.timed is not None
    meta.tick(15.0, DT)
    assert r.mix.xfade == pytest.approx(0.5, abs=0.01)
    meta.tick(31.0, DT)
    assert r.mix.xfade == 1.0
    undo.install(None)


def test_a_fader_resting_where_the_fade_passes_does_not_strand_it(tmp_path):
    """Finding 1. It would catch as the value crosses it, and end the fade between the ends."""
    r, meta = _timed_rig(tmp_path)
    (row,) = [b for b in r.midi.table.bindings if b.target == "output.xfade"]
    rest = 64
    push(r, cc(apc40.CC_XFADE, rest))
    for t, jitter in ((15.5, 65), (16.0, 64)):        # the value passes the pot's 0.5
        meta.tick(t, DT)
        r.midi.poll()
        push(r, cc(apc40.CC_XFADE, jitter))
        assert meta.timed is not None and not row.caught
    meta.tick(31.0, DT)
    assert r.mix.xfade == 1.0
    undo.install(None)


def test_a_real_move_still_ends_it_where_it_is(tmp_path):
    r, meta = _caught_at_zero(tmp_path)
    push(r, cc(apc40.CC_XFADE, 1), cc(apc40.CC_XFADE, 4))
    assert meta.timed is None
    undo.install(None)


def test_a_layered_row_on_a_reserved_control_never_acts_its_row_disabled():
    """Finding 3: `dispatch`, `active` and the graph's shadow all ask what `is_invariant` says."""
    t = Bindings([Binding(f"cc:0:{apc40.CC_XFADE}", "output.xfade", "abs", enabled=False),
                  Binding(f"cc:0:{apc40.CC_XFADE}", "view.bright", "abs", layer="global"),
                  Binding("cc:0:1", "view.speed", "abs", layer="global")])
    t.set_layer("global")
    assert t.dispatch("cc", 0, apc40.CC_XFADE) == []
    assert [b.target for b in t.active() if b.layer == "global"] == ["view.speed"]
    assert t.is_invariant(t.bindings[1], [])
    other = Bindings([Binding(f"cc:0:{apc40.CC_XFADE}", "view.bright", "abs", layer="global")],
                     profile="generic")
    other.set_layer("global")
    assert [b.target for b in other.dispatch("cc", 0, apc40.CC_XFADE)] == ["view.bright"]


def test_a_generic_table_gains_no_apc_rows():
    """Finding 5."""
    rows, notes = routing.remap_factory([], "generic")
    assert not [b for b in rows if b.is_midi] and not [n for n in notes if "APC40" in n]
    rows, _ = routing.remap_factory([], "apc40")
    assert any(b.target == "preset.select" for b in rows)


def test_the_leftover_words_are_gone():
    """Finding 8."""
    from hyperspace import replay

    assert "held PROJECTOR" not in replay.__doc__ and "ON AIR inset" in replay.__doc__
    assert "output.dim" in meta_row_refusal.__doc__


