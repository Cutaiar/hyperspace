"""The panel as a client of the control API: its mirror watches only what a
frame read and holds what the feed sent, its commands land in the slot after
its frame, and a drag is one gesture, one undo step, ended when let go."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from support import wire
from support.undo import DT, SETTLE, boot, labels

from hyperspace import routing, surface, ui_client, undo
from hyperspace.geometry import shape_index
from hyperspace.surface import Command, Refusal


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = surface.ClientsDevice(r.api)
    r.down = False
    r.pc = ui_client.PanelClient(r.api, r.cd, held=lambda: r.down)
    yield r
    undo.install(None)


def _frame(r, n: int = 1, *, read=()) -> None:
    """`n` frames in the app's order: the slot (step 2), undo, the apply, then
    the panel's frame (step 15) reading `read`."""
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()
        r.pc.frame()
        for pid in read:
            r.pc.entry(pid)


def test_the_panel_is_a_client_in_the_panels_role(rig):
    assert rig.pc.me.role == surface.PANEL and rig.api.clients["panel"] is rig.pc.me


def test_a_first_read_is_at_once_and_later_ones_come_by_the_feed(rig):
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.25)
    assert rig.pc.base("shape.1.bright") == pytest.approx(p.base)
    _frame(rig, 2, read=["shape.1.bright"])
    assert rig.pc.watching == ("shape.1.bright",)
    p.set_norm(0.75)
    _frame(rig, 1, read=["shape.1.bright"])
    assert rig.pc.entry("shape.1.bright")["norm"] == pytest.approx(0.75)


def test_the_mirror_lets_go_of_what_no_frame_reads(rig):
    _frame(rig, 2, read=["shape.1.bright", "shape.1.speed"])
    _frame(rig, 2, read=["shape.1.speed"])
    assert rig.pc.watching == ("shape.1.speed",) and "shape.1.bright" not in rig.pc.mirror


def test_a_command_lands_in_the_slot_after_the_panels_frame(rig):
    rig.pc.send(Command("set", "shape.1.bright", {"norm": 0.4}), label="dim it")
    assert rig.reg["shape.1.bright"].norm != pytest.approx(0.4)
    _frame(rig)
    assert rig.reg["shape.1.bright"].norm == pytest.approx(0.4)


def test_a_drag_is_one_gesture_and_one_undo_step_ended_when_let_go(rig):
    _frame(rig, SETTLE)
    p = rig.reg["shape.1.bright"]
    was = p.norm
    rig.down = True
    for i in range(30):
        rig.pc.drag("knob", Command("set", "shape.1.bright", {"norm": i / 40}), label="bright")
        _frame(rig)
    _frame(rig, 5)                                  # held still: the gesture stays
    assert rig.pc.drags and rig.undo.keeping
    rig.down = False
    _frame(rig, 2)
    assert not rig.pc.drags and not rig.undo.keeping
    _frame(rig, SETTLE)
    assert labels(rig).count("panel: bright") == 1
    rig.undo.undo()
    assert p.norm == pytest.approx(was)


def test_a_refusal_is_kept_for_the_panel_to_say(rig):
    rig.pc.send(Command("set", "nope.1.x", {"norm": 0.4}))
    _frame(rig)
    assert rig.pc.said == "there is no param nope.1.x on the deck"


def test_what_a_frame_wrote_is_read_back_until_it_lands(rig):
    rig.pc.drag("knob", Command("set", "shape.1.speed", {"value": 0.5}))
    assert rig.pc.base("shape.1.speed") == 0.5
    _frame(rig, read=["shape.1.speed"])
    got = rig.pc.base("shape.1.speed")
    assert rig.pc.pending == {} and got == pytest.approx(rig.reg["shape.1.speed"].base)


def test_a_drag_that_lingers_rides_over_gaps_shorter_than_its_linger(rig):
    now = [0.0]
    rig.pc.seconds = lambda: now[0]
    for t in (0.0, 0.1, 0.3, 0.45):                 # a swipe: writes with gaps, no button
        now[0] = t
        rig.pc.drag("swipe", Command("set", "shape.1.speed", {"value": t + 0.2}), linger=0.25)
        _frame(rig)
    assert rig.pc.drags
    now[0] = 0.8
    _frame(rig)
    assert not rig.pc.drags


def test_a_panel_its_host_gave_no_client_makes_one_over_its_registry(rig):
    from types import SimpleNamespace
    panel = SimpleNamespace(reg=rig.reg)
    c = ui_client.of(panel)
    assert c is not None and ui_client.of(panel) is c and c.lands
    c.send(Command("set", "shape.1.bright", {"norm": 0.35}))
    ui_client.frame(panel)
    assert rig.reg["shape.1.bright"].norm == pytest.approx(0.35)


def test_a_reply_that_lands_clears_the_last_refusal_and_a_read_is_a_list(rig):
    rig.pc.send(Command("set", "nope.1.x", {"norm": 0.4}))
    _frame(rig)
    assert rig.pc.said
    rig.pc.send(Command("set", "shape.1.bright", {"norm": 0.4}))
    _frame(rig)
    assert rig.pc.said == ""
    assert rig.api.values(rig.pc.me, "shape.1.bright").code == "bad-command"


def test_a_drag_on_a_latched_stack_opens_it_so_the_undo_key_takes_the_drag_back(rig):
    _frame(rig, SETTLE)
    p = rig.reg["shape.1.bright"]
    was = p.norm
    rig.undo.latched = True
    undo.by_hand(True)
    try:
        rig.down = True
        for i in range(10):
            rig.pc.drag("knob", Command("set", "shape.1.bright", {"norm": i / 20}), label="bright")
            _frame(rig)
        rig.down = False
        _frame(rig, 2 + SETTLE)
        assert not rig.undo.latched
        undo.undo()
        assert p.norm == pytest.approx(was)
    finally:
        undo.by_hand(False)


# ---- a param as a control reads it

def test_a_view_reads_every_param_as_the_param_itself_does(rig):
    """Its position, norm, readout, steps and choices, and the maps between
    norm and value both ways: taper, log, integer, wrap, enum and toggle."""
    import math

    from hyperspace.params import Kind
    checked = 0
    for p in rig.reg:
        v = rig.pc.view(p.id)
        if v is None or p.kind in (Kind.TRIGGER, Kind.TEXT) or p.id.startswith("ui."):
            continue
        checked += 1
        assert (v.kind, v.text(), v.steps, v.names) == (p.kind, p.text(), p.steps, p.names), p.id
        assert v.norm == pytest.approx(p.norm, abs=1e-6), p.id
        if p.kind is not Kind.CONTINUOUS:
            continue
        assert v.position() == p.position(), p.id
        for u in (0.0, 0.3, 1.0):
            want, got = p._value_of_norm(u), v._value_of_norm(u)
            assert got == want or math.isclose(got, want, rel_tol=1e-2, abs_tol=1e-6), (p.id, u)
        if math.isfinite(p.base):
            assert v._norm_of(p.base) == pytest.approx(p._norm_of(p.base), abs=1e-3), p.id
    assert checked > 500


def test_a_description_is_kept_until_a_param_comes_or_goes(rig, monkeypatch):
    asked = []
    real = rig.api.describe
    monkeypatch.setattr(rig.api, "describe", lambda by, ids=None: (asked.append(ids), real(by, ids))[1])
    rig.pc.describe("shape.1.bright")
    _frame(rig, 2)
    rig.pc.describe("shape.1.bright")
    assert asked == [["shape.1.bright"]]
    rig.reg.remove("shape.1.speed")
    _frame(rig, 2)
    rig.pc.describe("shape.1.bright")
    assert asked == [["shape.1.bright"], ["shape.1.bright"]]


def test_a_write_to_an_alias_lands_on_the_param_it_stands_for_and_undo_keeps_it(rig):
    from hyperspace.surface import engine
    real = rig.reg["band.analyzer.gain"]
    rig.pc.send(Command("set", "band.ctl.gain", {"norm": 0.9}), label="gain")
    _frame(rig)
    assert real.norm == pytest.approx(0.9)
    assert not undo.watched(rig.reg["band.ctl.gain"]) and engine._watched(rig.deck, "band.ctl.gain")


def test_a_trigger_reads_an_armed_learn_though_no_feed_watches_it(rig):
    assert not rig.pc.view("band.add").learning
    rig.deck.learn.arm("band.add")
    _frame(rig)
    assert rig.pc.view("band.add").learning and not rig.pc.view("band.remove").learning


def test_an_id_the_deck_lacks_is_asked_once_until_a_param_comes_or_goes(rig, monkeypatch):
    asked = []
    real = rig.api.describe
    monkeypatch.setattr(rig.api, "describe", lambda by, ids=None: (asked.append(ids), real(by, ids))[1])
    for _ in range(3):
        assert rig.pc.view("planes.cell") is None
        _frame(rig)
    assert asked == [["planes.cell"]]
    rig.reg.remove("shape.1.speed")
    _frame(rig)
    rig.pc.view("planes.cell")
    assert asked == [["planes.cell"], ["planes.cell"]]


def test_a_panel_of_its_own_reads_the_learn_it_holds_and_a_held_drag_is_one_gesture(rig):
    from types import SimpleNamespace
    panel = SimpleNamespace(reg=rig.reg, learn=rig.deck.learn)
    c = ui_client.of(panel)
    rig.deck.learn.arm("shape.1.bright")
    assert c.view("shape.1.bright").learning
    down = [True]
    c.held = lambda: down[0]
    for i in range(3):
        c.drag("knob", Command("set", "shape.1.bright", {"norm": i / 10}))
        ui_client.frame(panel)
    assert len(c.drags) == 1
    down[0] = False
    ui_client.frame(panel)
    assert not c.drags


def test_a_view_reads_the_effective_value_a_source_rides_on_top_of_the_base(rig):
    p = rig.reg["shape.1.scale"]
    p.set_norm(0.4)
    _frame(rig, 2, read=["shape.1.scale"])
    v = rig.pc.view("shape.1.scale")
    assert v.value == v.base == pytest.approx(p.base)
    for _ in range(2):                      # a source rides it every frame
        p.modulate(0.3)
        _frame(rig, 1, read=["shape.1.scale"])
    v = rig.pc.view("shape.1.scale")
    assert v.modulated and v.base == pytest.approx(p.base)
    assert v.value == pytest.approx(p.value, abs=1e-4) and v.value != pytest.approx(v.base)


def test_the_panel_reads_what_the_catalog_says_of_a_shape(rig):
    i = shape_index("Menger sponge")
    got = rig.pc.shape(i)
    assert got["name"] == "Menger sponge" and got["fractal"] is True and got["dims"] == 3
    assert rig.pc.shape(shape_index("Tesseract"))["fractal"] is False
    assert rig.pc.shape(-1) is None


def test_the_clock_is_read_once_a_frame(rig, monkeypatch):
    asked: list[object] = []
    real = rig.api.tempo
    monkeypatch.setattr(rig.api, "tempo", lambda by: asked.append(by) or real(by))
    _frame(rig)
    first = rig.pc.tempo()
    assert first is not None and rig.pc.tempo() is first and len(asked) == 1
    rig.clock.tap()
    _frame(rig)
    got = rig.pc.tempo()
    assert got is not None and got["taps"] == 1 and len(asked) == 2


def test_a_panel_of_its_own_reads_the_clock_it_holds_and_links_it(rig, monkeypatch):
    from types import SimpleNamespace

    from hyperspace import idle_lights, linkfollow
    real = linkfollow.Follower
    monkeypatch.setattr(linkfollow, "Follower", lambda *_a, **_k: real(sockets=(None, None)))
    monkeypatch.setattr(idle_lights, "AppWatch", lambda names: None)
    assert ui_client.of(SimpleNamespace(reg=rig.reg)).tempo() is None
    clock = rig.clock
    panel = SimpleNamespace(reg=rig.reg, clock=clock)
    c = ui_client.of(panel)
    got = c.tempo()
    assert got is not None and got["bpm"] == clock.bpm
    c.send(Command("link", args={"on": True}))
    ui_client.frame(panel)
    assert isinstance(clock.link, real)
    linkfollow.disconnect(clock)


def test_the_sequencer_is_read_once_a_frame(rig, monkeypatch):
    asked: list[object] = []
    real = rig.api.sequencer
    monkeypatch.setattr(rig.api, "sequencer", lambda by: asked.append(by) or real(by))
    _frame(rig)
    first = rig.pc.sequencer()
    assert first is not None and rig.pc.sequencer() is first and len(asked) == 1
    rig.deck.seq.lanes[0].steps[0] = 1.0
    _frame(rig)
    got = rig.pc.sequencer()
    assert got is not None and got["lanes"][0]["steps"][0] == 1.0 and len(asked) == 2


def test_a_panel_of_its_own_reads_the_sequencer_and_the_envelopes_it_holds(rig):
    from types import SimpleNamespace

    assert ui_client.of(SimpleNamespace(reg=rig.reg)).sequencer() is None
    panel = SimpleNamespace(reg=rig.reg, clock=rig.clock, seq=rig.deck.seq, envs=rig.deck.envs)
    c = ui_client.of(panel)
    assert c.sequencer()["envs"]["ids"] == rig.deck.envs.ids()
    c.send(Command("add_voice", "env"), label="add envelope")
    ui_client.frame(panel)
    assert c.sequencer()["envs"]["ids"] == [*range(1, 6), 6]


def test_a_text_params_view_reads_its_words_and_what_this_frame_set(rig):
    rig.reg["grip.target"].set("cloud.9")
    _frame(rig, read=("grip.target",))
    v = rig.pc.view("grip.target")
    assert (v.base, v.text()) == ("cloud.9", "cloud.9")
    rig.pc.send(Command("set", "grip.target", {"text": "shape.1"}), label="target")
    assert rig.pc.view("grip.target").base == "shape.1"          # what this frame wrote
    _frame(rig, 2, read=("grip.target",))
    assert rig.reg["grip.target"].base == "shape.1" and rig.pc.view("grip.target").base == "shape.1"


# ---- the client over the wire's JSON (`support.wire.Encoded`), as the panel
# suite runs on CI: every call and answer crosses as the server would send
# it, and what cannot cross fails the call by name ----


@pytest.fixture()
def over_json(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = surface.ClientsDevice(r.api)
    r.down = False
    r.traffic = wire.Traffic()
    r.pc = ui_client.PanelClient(wire.Encoded(r.api, r.traffic), wire.EncodedDevice(r.cd, r.traffic),
                                 held=lambda: r.down)
    yield r
    undo.install(None)


def test_reads_feeds_and_a_drag_cross_as_json_and_land_as_one_step(over_json):
    p = over_json.reg["shape.1.bright"]
    _frame(over_json, 2, read=["shape.1.bright"])
    over_json.down = True
    for i in range(5):
        over_json.pc.drag("knob", Command("set", "shape.1.bright", {"norm": 0.2 + i / 20}), label="bright")
        _frame(over_json, read=["shape.1.bright"])
    over_json.down = False
    _frame(over_json, SETTLE, read=["shape.1.bright"])
    assert p.norm == pytest.approx(0.4)
    assert over_json.pc.entry("shape.1.bright")["norm"] == pytest.approx(0.4)
    assert labels(over_json).count("panel: bright") == 1
    assert over_json.traffic.by["batch"] > 0 and over_json.traffic.by["take_feed"] > 0


def test_a_refused_batch_comes_back_as_a_refusal_the_client_says(over_json):
    over_json.pc.send(Command("set", "nope.1.x", {"norm": 0.4}))
    _frame(over_json)
    assert over_json.pc.said == "there is no param nope.1.x on the deck"
    asked = over_json.pc.ask(Command("set", "nope.1.x", {"norm": 0.4}))
    assert not asked.done                       # queued: it lands in the next slot
    _frame(over_json)
    reply = asked.value
    assert asked.done and not reply.ok and isinstance(reply.refusal, Refusal) and reply.refusal.code == "no-param"
    assert reply.refusal.at == 0


def test_a_read_of_what_is_no_call_fails_by_name(over_json):
    with pytest.raises(wire.Unfit, match="Surface.watched is no call"):
        over_json.pc.api.watched  # noqa: B018


def test_an_answer_json_cannot_carry_fails_naming_the_call(over_json, monkeypatch):
    monkeypatch.setattr(over_json.api, "key_chords", lambda by: [("O", frozenset({"SUPER"}))])
    with pytest.raises(wire.Unfit, match=r"Surface.key_chords's answer: JSON cannot carry \[0\]\[1\]: frozenset"):
        over_json.pc.key_chords()


def test_the_key_rows_cross_as_lists_and_the_client_reads_them_as_chords(over_json):
    over_json.table.add(routing.Binding("key:SUPER+O", "shape.1.points", "toggle"))
    assert ("O", frozenset({"SUPER"})) in over_json.pc.key_chords()


def test_descriptions_follow_the_deck_by_its_id_and_go_when_the_panel_moves_deck(over_json):
    assert over_json.pc.describe("shape.1.bright") is not None
    assert over_json.pc._seen[0] == over_json.api.deck_id(over_json.pc.me) == id(over_json.deck)
    _frame(over_json)
    assert "shape.1.bright" in over_json.pc.described
    over_json.pc.me.pointer = SimpleNamespace(deck=SimpleNamespace())     # no meta controller: deck 1 either way
    assert over_json.api.deck_number(over_json.pc.me) == 1
    _frame(over_json)
    assert over_json.pc.described == {}


def test_two_clients_answering_one_question_are_answered_once(rig):
    """Two panels answer the engine's one open question in the same frame:
    the first answer to land closes it, as one undo step; the second is
    refused in words, and nothing of it lands."""
    other = ui_client.PanelClient(rig.api, rig.cd)
    rig.table.add(routing.Binding("hand:0", "shape.1.speed", "push", 0.25))
    asked = rig.pc.ask(Command("route", "shape.1.speed", {"source": "lfo:0"}))
    _frame(rig)
    assert "question" in asked.value.results[0]
    other.frame()
    qid = asked.value.results[0]["question"]
    assert [q["id"] for q in other.questions()] == [qid]
    _frame(rig, 2)
    before = len(rig.undo.stack)
    mine = rig.pc.ask(Command("answer", qid, {"choice": "replace"}))
    theirs = other.ask(Command("answer", qid, {"choice": "keep"}))
    _frame(rig)
    other.frame()
    assert mine.done and theirs.done
    assert mine.value.ok and not theirs.value.ok and theirs.value.refusal.words
    assert rig.table.owner("shape.1.speed").source == "lfo:0"
    assert rig.pc.questions() == [] and other.questions() == []
    _frame(rig, SETTLE)
    assert len(rig.undo.stack) == before + 1


def test_a_dry_read_says_only_what_its_own_batch_was_answered(rig):
    """`would` asks dry and answers a batch with its own reply once that has
    come back: none before, never another batch's words, and none from an
    answer to a batch asked before the asking stopped."""
    bad = Command("set", "nope.1.x", {"norm": 0.4})
    good = Command("set", "shape.1.bright", {"norm": 0.4})
    assert rig.pc.would(bad) is None
    _frame(rig)
    assert rig.pc.would(bad) == "there is no param nope.1.x on the deck"
    assert rig.pc.would(good) is None
    _frame(rig)
    assert rig.pc.would(good) is None and rig.pc.would(bad) == "there is no param nope.1.x on the deck"
    rig.pc.frame()
    rig.pc.frame()                      # a frame that asked nothing: every answer let go
    assert rig.pc.would(bad) is None
    rig.pc.frame()
    rig.pc.frame()                      # …and again, before the batch asked has been answered
    _frame(rig)
    assert rig.pc.would(bad) is None    # that answer came to nothing: asked again
    _frame(rig)
    assert rig.pc.would(bad) == "there is no param nope.1.x on the deck"


def test_a_follow_up_that_raises_leaves_the_others_heard_and_is_raised_after(rig):
    def boom(reply):
        raise RuntimeError("a page's follow-up raised")
    first = rig.pc.ask(Command("set", "nope.1.x", {"norm": 0.4}), heard=boom)
    second = rig.pc.ask(Command("set", "nope.1.y", {"norm": 0.4}))
    with pytest.raises(RuntimeError, match="follow-up raised"):
        _frame(rig)
    assert not first.done and second.done and not second.value.ok
