"""The listening verbs and their reads: a tag, its pin and a pointed input,
each a step on the stack that keeps it."""

from __future__ import annotations

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import surface, undo
from hyperspace.listening import Tag
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.routing import Binding
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface.listens import pointable

BRIGHT = "shape.1.bright"
BASS = "lane@analyzer:1"


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.api.control, r.api.audio = r.control, r.audio
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        r.reg.apply()


def _land(r, verb, ident="", by=None, **args):
    by = by or r.panel
    return r.api.land(Batch(by.id, (Command(verb, ident, args),), verb), by)


def _row(r):
    (got,) = r.api.routing(r.panel)["listens"]
    return got


def test_listen_tags_the_param_at_a_lanes_depth_and_undo_takes_it_off(rig):
    before = len(labels(rig))
    assert _land(rig, "listen", BRIGHT, to="audio:bass").ok
    assert rig.table.tags == (Tag(BRIGHT, "audio:bass", "push", 0.12, DEFAULT_ROUTE_FEEL),)
    _frame(rig, SETTLE)
    assert labels(rig)[before:] == ["panel: listen"]
    assert _land(rig, "undo").ok
    assert rig.table.tags == ()
    assert _land(rig, "redo").ok
    assert [t.to for t in rig.table.tags] == ["audio:bass"]


def test_listen_again_changes_only_what_is_given(rig):
    _land(rig, "listen", BRIGHT, to="audio")
    assert _land(rig, "listen", BRIGHT, depth=0.4).ok
    assert _land(rig, "listen", BRIGHT, to="audio:air").ok
    (t,) = rig.table.tags
    assert (t.to, t.depth, t.motion) == ("audio:air", 0.4, DEFAULT_ROUTE_FEEL)
    assert _land(rig, "listen", BRIGHT, to="tempo").ok
    assert (rig.table.tags[0].depth, rig.table.tags[0].motion) == (0.4, None)


@pytest.mark.parametrize(("ident", "args", "code"), [
    (BRIGHT, {"to": "smell"}, "bad-value"), (BRIGHT, {}, "bad-value"),
    (BRIGHT, {"to": "audio", "depth": "x"}, "bad-value"),
    ("gone.1.y", {"to": "audio"}, "no-param"), ("output.dim", {"to": "audio"}, "refused")])
def test_listen_refuses_what_a_tag_cannot_say(rig, ident, args, code):
    assert _land(rig, "listen", ident, **args).refusal.code == code
    assert rig.table.tags == ()


def test_pin_makes_the_match_a_route_and_taking_it_out_goes_back_to_listening(rig):
    _land(rig, "listen", BRIGHT, to="audio:bass", depth=0.3)
    assert _row(rig)["state"] == "matched" and _row(rig)["source"] == BASS
    assert _land(rig, "pin", BRIGHT).ok
    (b,) = rig.table.routes()
    assert (b.source, b.op, b.value, b.motion) == (BASS, "push", 0.3, DEFAULT_ROUTE_FEEL)
    assert _row(rig)["state"] == "held" and rig.table.heard() == []
    assert _land(rig, "pin", BRIGHT).refusal.code == "refused"
    assert _land(rig, "unroute", BRIGHT, source=BASS).ok
    assert _row(rig)["state"] == "matched"


def test_a_tag_with_nothing_to_hear_waits_and_cannot_be_pinned(rig):
    rig.table.meta_table.inputs.controls = lambda: None
    rig.table.rematch()
    _land(rig, "listen", BRIGHT, to="audio:bass")
    assert _row(rig)["state"] == "waiting" and _row(rig)["source_words"] == "nothing yet"
    assert _land(rig, "pin", BRIGHT).refusal.code == "refused"


def test_unlisten_takes_the_tag_off_a_param_the_deck_has_lost_too(rig):
    rig.table.set_tags([Tag("gone.1.y", "audio")])
    assert _row(rig)["exists"] is False
    assert _land(rig, "unlisten", "gone.1.y").ok and rig.table.tags == ()
    assert _land(rig, "unlisten", BRIGHT).refusal.code == "refused"


def test_point_input_is_the_meta_controllers_step_and_no_step_of_the_deck(rig):
    _land(rig, "listen", BRIGHT, to="audio:bass")
    _frame(rig, SETTLE)
    deck, meta = len(labels(rig)), len(rig.meta_undo.stack)
    assert _land(rig, "point_input", "bass", source="hand:right.y").ok
    _frame(rig, SETTLE)
    assert (len(labels(rig)), len(rig.meta_undo.stack)) == (deck, meta + 1)
    got = {i["id"]: i for i in rig.api.routing(rig.panel)["inputs"]}
    assert got["bass"]["pointed"] and got["bass"]["source"] == "hand:right.y"
    assert _row(rig)["source"] == "hand:right.y"
    rig.meta_undo.undo()
    assert rig.lib.meta_state.inputs.pointed == {} and _row(rig)["source"] == BASS


def test_an_input_reads_no_source_that_belongs_to_a_patch(rig):
    for source in ("lfo:1", "env:2", "mod:1", "seq:0", "cc:7", "pair:N/S", "bass", "", None, 3):
        assert not pointable(source)
    for source in (BASS, "tempo.clock:beat", "hand:right.y", "control:daw.kick"):
        assert pointable(source)
    assert _land(rig, "point_input", "bass", source="lfo:1").refusal.code == "bad-value"
    assert _land(rig, "point_input", "smell", source=BASS).refusal.code == "bad-value"


def test_rematch_fills_again_and_is_no_step(rig):
    _frame(rig, SETTLE)
    before = len(labels(rig))
    held = rig.table.input_sources()
    assert _land(rig, "rematch").ok
    _frame(rig, SETTLE)
    assert rig.table.input_sources() is not held and len(labels(rig)) == before


def test_the_reads_say_what_drives_a_listening_param(rig):
    _land(rig, "listen", BRIGHT, to="audio:bass")
    rig.api.routing(rig.panel)
    got = rig.api.rows(rig.panel, [BRIGHT, "shape.1.size"])
    assert got[BRIGHT]["listens"] == {"to": "audio:bass", "words": "audio: bass", "source": BASS,
                                      "state": "matched"}
    assert got["shape.1.size"]["listens"] is None
    assert surface.read.owners(rig.table)[BRIGHT].source == BASS


def test_a_performer_and_a_plugin_send_none_of_the_listening_verbs(rig):
    for role in (surface.PERFORMER, surface.PLUGIN):
        c = rig.api.hello(role, role=role)
        for verb in ("listen", "drive", "unlisten", "pin", "rematch", "point_input"):
            assert c.may(verb).code == "role"


def test_graph_draws_the_match_and_its_delete_takes_the_tag_off(rig):
    _land(rig, "listen", BRIGHT, to="audio:bass")
    view = rig.api.graph(rig.panel)
    (c,) = [c for c in view.cables if c.kind == "listen"]
    assert (c.ref.source, c.dst_port, c.depth) == (BASS, f"mod:{BRIGHT}", pytest.approx(0.12))
    batch = Batch(rig.panel.id, (Command("disconnect", c.id),), "cut", epoch=view.epoch)
    assert rig.api.land(batch, rig.panel).ok
    assert rig.table.tags == ()


def test_graph_moves_the_cable_when_the_match_does_and_hides_it_under_a_route(rig):
    _land(rig, "listen", BRIGHT, to="tempo:bar")
    kinds = lambda: [(c.kind, c.ref.source) for c in rig.api.graph(rig.panel).cables
                     if c.dst_port == f"mod:{BRIGHT}"]
    assert kinds() == [("listen", "tempo.clock:bar")]
    _land(rig, "point_input", "bar", source=BASS)
    assert kinds() == [("listen", BASS)]
    rig.table.add(Binding("lfo:1", BRIGHT, "push", 0.1))
    assert kinds() == [("route", "lfo:1")]


# ---- drive, and what the ribbon lists ----

def _kick(rig):
    """A second analyzer, named Kick, beside the one the desk controls."""
    lst = rig.audio.add_analyzer("zkick", "audio")
    lst.name = "Kick"
    return lst


def test_drive_takes_the_place_of_a_route_in_one_step_and_undo_puts_it_back(rig):
    rig.table.set_routes([Binding("lfo:0", BRIGHT, "push", 0.5)])
    _frame(rig, SETTLE)
    before = len(labels(rig))
    got = _land(rig, "drive", BRIGHT, to="audio:bass")
    assert got.ok and got.results[0]["said"].startswith("in place of ")
    assert rig.table.routes() == [] and [t.to for t in rig.table.tags] == ["audio:bass"]
    assert [b.source for b in rig.table.heard()] == [BASS]
    _frame(rig, SETTLE)
    assert len(labels(rig)) == before + 1
    assert _land(rig, "undo").ok
    assert [b.source for b in rig.table.routes()] == ["lfo:0"] and rig.table.tags == ()


def test_drive_by_a_source_makes_the_learns_row_in_place_of_the_tag(rig):
    _land(rig, "listen", BRIGHT, to="audio:bass")
    got = _land(rig, "drive", BRIGHT, source="lfo:0")
    assert got.ok and got.results[0]["said"] == "in place of audio: bass"
    (b,) = rig.table.routes()
    assert (b.source, b.op, b.motion) == ("lfo:0", "push", DEFAULT_ROUTE_FEEL)
    assert rig.table.tags == ()


def test_drive_clears_a_sleeping_route_so_the_tag_is_heard(rig):
    rig.table.set_routes([Binding("lfo:0", BRIGHT, "push", 0.5, enabled=False)])
    got = _land(rig, "drive", BRIGHT, to="tempo:beat")
    assert got.ok and got.results[0]["said"] == ""
    assert [b.source for b in rig.table.heard()] == ["tempo.clock:beat"]


@pytest.mark.parametrize(("ident", "args", "code"), [
    (BRIGHT, {}, "bad-value"), (BRIGHT, {"to": "audio:bass", "source": "lfo:0"}, "bad-value"),
    (BRIGHT, {"to": "audio:smell@Kick"}, "bad-value"), (BRIGHT, {"source": "cc:0:16"}, "bad-value"),
    ("gone.1.y", {"to": "audio"}, "no-param"), ("output.dim", {"source": "lfo:0"}, "refused")])
def test_drive_refuses_and_leaves_what_was_there(rig, ident, args, code):
    rig.table.set_routes([Binding("lfo:0", BRIGHT, "push", 0.5)])
    assert _land(rig, "drive", ident, **args).refusal.code == code
    assert [b.source for b in rig.table.routes()] == ["lfo:0"] and rig.table.tags == ()


def test_the_automators_are_each_analyzers_inputs_the_clock_and_the_lfos(rig):
    _kick(rig)
    got = rig.api.automators(rig.panel)
    assert [a["label"] for a in got["analyzers"]] == [rig.audio.controls().label, "Kick"]
    main, kick = ({c["input"]: c for c in a["cells"]} for a in got["analyzers"])
    assert (main["bass"]["to"], main["bass"]["lane"]) == ("audio:bass", BASS)
    assert (kick["bass"]["to"], kick["bass"]["lane"]) == ("audio:bass@Kick", "lane@zkick:1")
    assert [c["to"] for c in got["tempo"]] == ["tempo:beat", "tempo:bar"]
    assert all(len(v["wave"]) == surface.engine.RIBBON_WAVE + 1 for v in got["lfos"])


def test_a_cell_links_to_its_own_analyzer_even_where_the_input_is_pointed_away(rig):
    _land(rig, "point_input", "bass", source="lane@analyzer:4")
    (main,) = rig.api.automators(rig.panel)["analyzers"]
    to = next(c["to"] for c in main["cells"] if c["input"] == "bass")
    assert _land(rig, "drive", BRIGHT, to=to).ok
    assert [b.source for b in rig.table.heard()] == [BASS]


def test_driven_says_which_input_moves_a_param_by_a_tag_or_by_a_route(rig):
    def kind(pid=BRIGHT):
        return rig.api.automators(rig.panel)["driven"].get(pid)
    assert kind() is None
    _land(rig, "drive", BRIGHT, to="audio:air")
    assert kind() == "air"
    _land(rig, "drive", BRIGHT, source=BASS)
    assert kind() == "bass"
    _land(rig, "drive", BRIGHT, source="lfo:0")
    assert kind() == "mod"
    _land(rig, "drive", BRIGHT, source="hand:right.y")
    assert kind() == "you"


def test_only_the_panel_reads_the_automators(rig):
    other = rig.api.hello("perf", role=surface.PERFORMER)
    assert rig.api.automators(other).code == "role"


def test_a_band_retuned_moves_the_cells_that_read_it(rig):
    def lanes():
        return [c["lane"] for c in rig.api.automators(rig.panel)["analyzers"][0]["cells"]]
    before = lanes()
    spec = rig.audio.controls().chain.spec
    spec[0].f, spec[-1].f = spec[-1].f, spec[0].f
    assert lanes() != before
