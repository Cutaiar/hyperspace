"""The Replace / Keep question and a pair's keep both / take over / cancel: asked before anything
moves, drawn in the panel's modal on every frame, answered through the table, and withdrawn when
what it asked about has changed."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from support.paired_axes import ScriptedPad, clear_pad_rows
from support.paired_axes import rig as axes_rig  # noqa: F401
from support.routing import legacy6_routes
from support.ui_shell import SHAPE_BODY, answered, deck_of, frame
from support.ui_shell import rig as shell_rig  # noqa: F401
from support.wire import heard

from hyperspace import devices, graphmodel, graphview, routing, ui_client, ui_graph, ui_routing
from hyperspace.learn import (
    CANCEL,
    KEEP_BOTH,
    PAIR_SPRING_WANT,
    PAIR_WANT,
    TAKE_OVER,
    Learn,
    PairAsk,
    pair_lines,
    settle_pair,
)
from hyperspace.routing import Binding, Bindings, Router

UP_DOWN = "pair:hat.N/hat.S"
TARGET = "shape.1.speed"


@pytest.fixture()
def rig(axes_rig):  # noqa: F811
    return axes_rig


@pytest.fixture()
def shell(shell_rig, tmp_path):  # noqa: F811
    table = Bindings.factory(path=routing.bindings_path(tmp_path))
    shell_rig.router = shell_rig.deck.router = Router(shell_rig.reg, table)
    shell_rig.deck.learn = Learn(shell_rig.reg, table)
    return NS(panel=shell_rig.panel, reg=shell_rig.reg, table=table,
              learn=shell_rig.deck.learn)


def _with_router(rig, tmp_path):
    table = Bindings.factory(path=routing.bindings_path(tmp_path))
    table.set_routes(legacy6_routes())     # a house preset's performer rows
    rig.router = rig.deck.router = Router(rig.reg, table)
    return rig.router


# ---- the roads to a pair ----


def edit(rig) -> graphview.Edit:
    devs = devices.DeviceRegistry(devices=[devices.PadDevice("pad", io=ScriptedPad())])
    view = graphview.build(rig.table, rig.reg, rig.router, devs, None, None)
    return graphview.Edit(rig.table, rig.reg, rig.router, view)


def stepped(rig) -> str:
    return next(q.id for q in rig.reg
                if q.modulatable and q.integer and q.kind.name == "CONTINUOUS")


def two_presses(rig, want, pid=TARGET) -> PairAsk | None:
    rig.learn.arm(pid, want)
    rig.learn.learn_pad_button("hat:N")
    rig.learn.learn_pad_button("hat:S")
    return rig.learn.pair_ask


def by_learn_pair(rig):
    return two_presses(rig, PAIR_WANT)


def by_learn_spring(rig):
    return two_presses(rig, PAIR_SPRING_WANT)


def by_learn_source(rig):                    # any adapter's road (`want` None: a Learn pad)
    rig.learn.arm(TARGET, "pad")
    rig.learn.learn_source(UP_DOWN, centred=True)
    return rig.learn.pair_ask


def by_cable(rig):
    return edit(rig).connect(f"out:{UP_DOWN}", f"mod:{TARGET}")


def by_cable_stepped(rig):
    return edit(rig).connect(f"out:{UP_DOWN}", f"mod:{stepped(rig)}")


ROADS = [by_learn_pair, by_learn_spring, by_learn_source, by_cable, by_cable_stepped]


def _the_referees_refusals(rig, tmp_path, monkeypatch):
    """One performer per target: a loadable patch's second owner is listed as dropped until the
    next edit; adding a route on an owned target raises the prompt and leaves the table alone
    until it is answered; a new push row has no rest of its own (it rests where its source
    does); one that has shows an "auto" chip."""
    panel = rig.panel
    router = _with_router(rig, tmp_path)
    router.table.set_routes([Binding("hand:7", "shape.1.bright", "position"),
                             Binding("hand:1", "shape.1.bright", "push", 0.5)])
    router.feed("hand", [0.5] * 20)
    router.labels["hand"] = [f"ax{i}" for i in range(12)]
    router.rests["hand"] = [0.5, 0.0] * 6 + [0.0] * 8
    router.gates["hand"] = [(14, "L ind")]
    frame(panel, "routing")
    assert [b.source for b, _ in router.table.dropped] == ["hand:1"]
    assert ui_routing.asked(answered(panel, ui_routing.add_route(panel, "shape.1.bright")))  # owned: the question
    q = ui_routing.route_asked(panel)
    assert (q["detail"]["performer"], q["detail"]["target"]) == ("ax7 positions", "shape.1.bright")
    assert q["detail"]["asks"].startswith("lane 0 ")
    assert ui_routing._state(panel)["error"] == ""
    assert [b.source for b in router.table.routes_to("shape.1.bright")] == ["hand:7"]
    frame(panel)                                                           # the notice, the modal
    answered(panel, ui_routing.answer(panel, False))                                        # Keep
    assert ui_routing.route_asked(panel) is None
    assert [b.source for b in router.table.routes_to("shape.1.bright")] == ["hand:7"]
    answered(panel, ui_routing.add_route(panel, "shape.1.speed", source="hand:2"))           # free: added
    b = router.table.owner("shape.1.speed")
    assert (b.op, b.rest) == ("push", None) and router.table.dropped == []  # an edit clears
    assert router.rest_of(b.source) == 0.5                                 # what the row uses
    answered(panel, ui_routing.add_route(panel, "shape.1.depth4", source="hand:1"))
    assert router.table.owner("shape.1.depth4").rest is None
    b.rest = 0.1                                                           # the row's own: "auto" shows
    frame(panel)
    frame(panel)
    assert [x.target for x in router.table.routes()] == [
        "shape.1.bright", "shape.1.speed", "shape.1.depth4"]
    assert not routing.bindings_path(tmp_path).exists()                   # the loadable patch's, no file
    # the row's checkbox goes through the referee too: waking a row onto
    # a taken target leaves it off and says why
    off = router.table.add(Binding("hand:3", "shape.1.speed", "push", 0.2, enabled=False))
    with pytest.raises(routing.Owned):
        router.table.enable(off)
    assert not off.enabled
    frame(panel)


def _the_replace_prompt(rig, tmp_path, monkeypatch):
    """A second performer on a target is a question, not an error. *Replace* swaps the owner (in
    the loaded patch, no file is written); *Keep* leaves the table untouched. The same modal
    serves the page's own edits (add, a retarget, a row waking up) and a hand learn the shared
    `Learn` is holding in `pending`, and it draws on whatever page is open. The owner is named
    as its adapter names it."""
    from hyperspace.learn import Learn

    panel, reg = rig.panel, rig.reg
    router = _with_router(rig, tmp_path)
    table = router.table
    table.set_routes([Binding("hand:7", "shape.1.bright", "position", when="hand:18")])
    router.labels["hand"] = ["L x", "L height"] + ["?"] * 5 + ["R height"] + ["?"] * 11
    router.gates["hand"] = [(18, "R ind")]
    router.labels["lfo"] = ["LFO 1", "LFO 2", "LFO 3", "LFO 4"]
    owner = table.owner("shape.1.bright")
    assert router.describe(owner) == "R height positions while R ind"
    assert owner.describe() == "hand 7 positions while hand:18"       # the row's own words
    frame(panel, SHAPE_BODY)                                               # nothing asked: no modal
    assert not ui_routing._state(panel)["modal"] and ui_routing.prompt(panel) is None
    # add: Replace swaps
    assert ui_routing.asked(answered(panel, ui_routing.add_route(panel, "shape.1.bright", source="lfo:0", depth=0.5)))
    q = ui_routing.route_asked(panel)
    assert q["detail"]["performer"] == router.describe(owner) and q["detail"]["asks"] == \
        "LFO 1 pushes +0.5"
    frame(panel)                                                       # the view page: the modal is up
    assert ui_routing._state(panel)["modal"]
    assert table.owner("shape.1.bright") is owner                         # untouched while it asks
    answered(panel, ui_routing.answer(panel, True))
    assert table.owner("shape.1.bright").source == "lfo:0" and owner not in table.bindings
    assert not routing.bindings_path(tmp_path).exists()                # no file
    frame(panel)
    assert ui_routing.prompt(panel) is None and ui_routing.route_asked(panel) is None
    # a cable's end moved onto an owned target asks; Keep leaves both rows where they were
    speed = table.add(Binding("hand:1", "shape.1.speed", "position"))
    cur = table.owner("shape.1.bright")
    frame(panel, "graph")
    assert "question" in answered(panel, ui_graph.connect(panel, "mod:shape.1.speed", "mod:shape.1.bright"))
    frame(panel, "routing")
    assert ui_routing._state(panel)["modal"]
    answered(panel, ui_routing.answer(panel, False))
    assert speed.target == "shape.1.speed" and table.owner("shape.1.bright") is cur
    # a hand learn the Learn object holds is the same question, answered through it
    lrn = deck_of(panel).learn = Learn(reg, table)
    lrn.arm("shape.1.bright")
    lrn.learn_source("hand:1", when="hand:18")
    assert lrn.pending is not None
    frame(panel)
    frame(panel)                                        # the page reads the question a frame later in a panel process
    q = ui_routing.prompt(panel)
    assert q["asker"] is None and q["detail"]["performer"] == router.describe(cur)
    assert q["detail"]["asks"] == "L height positions while R ind"
    assert ui_routing._state(panel)["modal"]
    answered(panel, ui_routing.answer(panel, False))                                    # Keep
    assert lrn.pending is None and table.owner("shape.1.bright") is cur and "kept" in lrn.last
    lrn.arm("shape.1.bright")
    lrn.learn_source("hand:1")
    frame(panel)                                                       # the engine reads it off the Learn
    frame(panel)                                                       # …and the page the question
    writes, real_write = [], table.write
    monkeypatch.setattr(table, "write", lambda: (writes.append(1), real_write()))
    answered(panel, ui_routing.answer(panel, True))                                     # Replace: the axis moves
    assert writes == []                                                # the loadable patch's: no file
    got = table.owner("shape.1.bright")
    assert got.source == "hand:1" and cur not in table.bindings
    assert not table.routes_to("shape.1.speed")                           # one axis, one param
    frame(panel)
    assert ui_routing.prompt(panel) is None and not ui_routing._state(panel)["modal"]
    # the tooltip names the performer the same way
    reg["shape.1.bright"].modulate(0.1)
    reg.apply()
    panel._performer(panel._view("shape.1.bright"))   # hovered: asked on this frame and the next
    frame(panel)
    assert heard(ui_client.of(panel), lambda: panel._performer(panel._view("shape.1.bright"))) == (
        "performed by L height positions")
    # nothing pending: answering is a no-op
    answered(panel, ui_routing.answer(panel, True))
    assert table.owner("shape.1.bright") is got
    # a cable's end moved onto the owned target, answered Replace: the row
    # moves there and the owner goes
    frame(panel, "graph")
    mover = table.add(Binding("hand:2", "shape.1.speed", "position"))
    assert "question" in answered(panel, ui_graph.connect(panel, "mod:shape.1.speed", "mod:shape.1.bright"))
    answered(panel, ui_routing.answer(panel, True))
    assert mover.target == "shape.1.bright" and table.owner("shape.1.bright") is mover
    assert got not in table.bindings
    # the held learn's Replace goes through the same door: the row that
    # took the target meanwhile goes, not the one the question named
    lrn.arm("shape.1.bright")
    lrn.learn_source("hand:3")
    assert lrn.pending[1] is mover
    frame(panel)                                                       # the engine reads it off the Learn
    frame(panel)                                                       # …and the page the question
    table.remove(mover)
    meanwhile = table.add(Binding("lane@analyzer:4", "shape.1.bright", "push", 0.3))
    answered(panel, ui_routing.answer(panel, True))
    assert table.owner("shape.1.bright").source == "hand:3" and meanwhile not in table.bindings
    assert len(table.routes_to("shape.1.bright")) == 1
    # the modal shows with the panel hidden, and a question withdrawn
    # while it was up (a new learn armed) takes the popup down with it
    lrn.arm("shape.1.bright")
    lrn.learn_source("hand:5")
    assert lrn.pending is not None
    panel.open = False
    frame(panel)                                                       # the engine reads it off the Learn
    frame(panel)                                                       # …and the page the question
    assert ui_routing._state(panel)["modal"]
    lrn.arm("shape.1.speed")                                           # forgets the held learn
    assert lrn.pending is None
    frame(panel)
    frame(panel)
    assert not ui_routing._state(panel)["modal"]
    lrn.arm("shape.1.bright")                                          # and a new question opens again
    lrn.learn_source("hand:5")
    frame(panel)
    assert ui_routing._state(panel)["modal"]
    answered(panel, ui_routing.answer(panel, False))
    panel.open = True


OWNER = {"referees_refusals": _the_referees_refusals, "replace_prompt": _the_replace_prompt}


@pytest.mark.parametrize("case", OWNER)
def test_replace_swaps_the_owner_through_the_table_and_keep_leaves_it(
        case, shell_rig, tmp_path, monkeypatch):  # noqa: F811
    OWNER[case](shell_rig, tmp_path, monkeypatch)


# ---- a pair onto a mapped pole ----


@pytest.mark.parametrize("poles", ["mapped", "free"])
@pytest.mark.parametrize("road", ROADS, ids=lambda f: f.__name__)
def test_a_pair_onto_a_mapped_pole_asks_on_every_road_and_moves_nothing_until_answered(
        rig, road, poles):
    if poles == "free":
        clear_pad_rows(rig.table)
        got = road(rig)
        assert not isinstance(got, PairAsk)
        assert rig.learn.pair_ask is None
        assert any(b.source == UP_DOWN for b in rig.table.bindings)
        return
    before = [(b.source, b.target, b.op) for b in rig.table.bindings]
    file = rig.path.read_text() if rig.path.exists() else None
    asked = road(rig)
    assert isinstance(asked, PairAsk) and asked.new.source == UP_DOWN
    assert [(b.source, b.target, b.op) for b in rig.table.bindings] == before
    assert (rig.path.read_text() if rig.path.exists() else None) == file
    lines = pair_lines(asked, rig.reg)
    assert any("d-pad up" in line and rig.reg["shape.1.bright"].label in line for line in lines)
    assert any("d-pad down" in line and "meta controller" in line for line in lines)


# ---- the answers ----


def _keep_both(road):
    def case(rig, shell):
        asked = road(rig)
        said = settle_pair(asked, KEEP_BOTH, rig.reg)
        assert "both act" in said
        assert any(b.source == UP_DOWN for b in rig.table.bindings)
        assert {b.source for b in rig.table.of("hat")} >= {"hat:N", "hat:S"}
    return case


def _cancel(road):
    def case(rig, shell):
        before = [(b.source, b.target, b.op) for b in rig.table.bindings]
        asked = road(rig)
        assert "nothing landed" in settle_pair(asked, CANCEL, rig.reg)
        assert [(b.source, b.target, b.op) for b in rig.table.bindings] == before
    return case


def _take_over_leaves_the_same_pair_elsewhere(rig, shell):
    rig.table.add(Binding(UP_DOWN, "shape.1.scale", "push", 0.5))
    settle_pair(by_cable(rig), TAKE_OVER, rig.reg)
    assert rig.table.owner("shape.1.scale").source == UP_DOWN
    assert not {"hat:N", "hat:S"} & {b.source for b in rig.table.of("hat")}


def _an_unknown_answer_is_no_keep_both(rig, shell):
    asked = by_cable(rig)
    with pytest.raises(ValueError):
        settle_pair(asked, "maybe", rig.reg)
    assert rig.table.owner(TARGET) is None or rig.table.owner(TARGET).source != UP_DOWN


def _enter_answers_nothing(rig, shell):
    panel = shell.panel
    answered(panel, ui_routing.add_route(panel, TARGET, source=UP_DOWN, depth=0.5))
    frame(panel)
    io = imgui.get_io()
    assert not io.config_flags & imgui.ConfigFlags_.nav_enable_keyboard
    for down in (True, False):
        io.add_key_event(imgui.Key.enter, down)
        frame(panel)
    assert ui_routing.route_asked(panel) is not None
    assert shell.table.owner(TARGET) is None


def _a_taken_target_is_one_question_and_one_answer(rig, shell):
    """The referee's Replace / Keep does not stack on top: the answer that lands replaces the
    performer, read at that moment, and the words said so."""
    rig.table.add(Binding("lfo:0", TARGET, "push", 0.5))
    asked = by_cable(rig)
    assert isinstance(asked, PairAsk)
    settle_pair(asked, KEEP_BOTH, rig.reg)
    assert rig.table.owner(TARGET).source == UP_DOWN


ANSWERS = {
    **{f"keep_both-{r.__name__}": (_keep_both(r), "rig") for r in ROADS},
    **{f"cancel-{r.__name__}": (_cancel(r), "rig") for r in ROADS},
    "take_over_leaves_the_same_pair_elsewhere": (_take_over_leaves_the_same_pair_elsewhere, "rig"),
    "unknown_answer": (_an_unknown_answer_is_no_keep_both, "rig"),
    "enter_answers_nothing": (_enter_answers_nothing, "shell"),
    "taken_target_one_answer": (_a_taken_target_is_one_question_and_one_answer, "rig"),
}


@pytest.mark.parametrize("case", ANSWERS)
def test_each_answer_to_the_pair_question_does_what_it_says(case, request):
    body, kind = ANSWERS[case]
    rig_ = request.getfixturevalue("rig") if kind == "rig" else None
    shell_ = request.getfixturevalue("shell") if kind == "shell" else None
    body(rig_, shell_)


# ---- when it is not asked ----


def _a_switched_off_route(rig, shell):
    panel, table = shell.panel, shell.table
    b = table.add(Binding("lfo:0", TARGET, "push", 0.5, enabled=False))
    r = heard(ui_client.of(panel), lambda: ui_routing._route_of(panel, graphmodel.row_key(b)))
    assert not ui_routing.asked(answered(panel, ui_routing._move_source(panel, r, UP_DOWN)))
    assert heard(ui_client.of(panel), lambda: ui_routing.route_asked(panel)) is None
    assert b.source == UP_DOWN and not b.enabled
    assert any(x.source == "hat:N" for x in table.bindings)


def _the_same_pair_on_another_param(rig, shell):
    clear_pad_rows(rig.table)
    rig.table.add(Binding(UP_DOWN, "shape.1.scale", "push", 0.5))
    got = by_cable(rig)                                # a cable fans it out
    assert isinstance(got, Binding)
    assert rig.table.owner("shape.1.scale") is not None and rig.table.owner(TARGET) is got


UNASKED = {
    "switched_off_route": (_a_switched_off_route, "shell"),
    "same_pair_on_another_param": (_the_same_pair_on_another_param, "rig"),
}


@pytest.mark.parametrize("case", UNASKED)
def test_a_pair_question_is_asked_only_when_a_pole_is_taken(case, request):
    body, kind = UNASKED[case]
    rig_ = request.getfixturevalue("rig") if kind == "rig" else None
    shell_ = request.getfixturevalue("shell") if kind == "shell" else None
    body(rig_, shell_)


# ---- a question made stale ----


def _make_stale(how, table) -> None:
    if how == "poles_emptied":
        clear_pad_rows(table)                          # as a meta undo's `set_rows` does
    else:
        table.set_routes([])                           # a load, or an undo


def _answers_land_nothing(asked, reg, table) -> None:
    for choice in (KEEP_BOTH, TAKE_OVER):
        said = settle_pair(asked, choice, reg)
        assert "nothing landed" in said and "as it was" not in said
        assert not any(b.source == UP_DOWN for b in table.bindings)
    assert table.owner(TARGET) is None


def _stale_on_graph(how, request):
    """GRAPH's cable road: the question is stale and an answer lands nothing."""
    rig = request.getfixturevalue("rig")
    asked = by_cable(rig)
    assert isinstance(asked, PairAsk) and not asked.stale
    _make_stale(how, rig.table)
    assert asked.stale
    _answers_land_nothing(asked, rig.reg, rig.table)


def _stale_in_the_modal(how, request):
    """ROUTING's add, in the panel's modal: the modal closes, no question stays up, and an
    answer lands nothing."""
    shell = request.getfixturevalue("shell")
    panel, table, learn = shell.panel, shell.table, shell.learn
    answered(panel, ui_routing.add_route(panel, TARGET, source=UP_DOWN, depth=0.5))
    frame(panel)
    assert ui_routing._state(panel)["modal"]
    asked = ui_routing.route_asked(panel)
    assert asked is not None and asked["type"] == "pair"
    _make_stale(how, table)
    frame(panel)
    assert ui_routing.route_asked(panel) is None
    assert not ui_routing._state(panel)["modal"] and not learn.held
    said = ui_client.of(panel).noted                                   # the status line's news
    assert "nothing landed" in said and UP_DOWN not in said             # said in words, not by id
    for choice in (KEEP_BOTH, TAKE_OVER):
        reply = answered(panel, ui_routing.answer_question(panel, asked, choice))
        assert not reply.ok and "withdrawn" in reply.refusal.words
    assert not any(b.source == UP_DOWN for b in table.bindings)
    assert table.owner(TARGET) is None


def _stale_learned(how, request):
    """A learned pair's question, its poles moved: withdrawn off the Learn and the modal, in
    words, and the Learn no longer held."""
    shell = request.getfixturevalue("shell")
    panel, table, learn = shell.panel, shell.table, shell.learn
    learn.arm(TARGET, PAIR_WANT)
    learn.learn_pad_button("hat:N")
    learn.learn_pad_button("hat:S")
    frame(panel)
    assert ui_routing._state(panel)["modal"] and ui_routing.asked_question(panel) is not None
    _make_stale(how, table)
    frame(panel)
    frame(panel)
    assert ui_routing.asked_question(panel) is None and learn.pair_ask is None
    assert not ui_routing._state(panel)["modal"] and not learn.held
    assert "nothing landed" in learn.last


STALE = {
    "poles_emptied-learned": ("poles_emptied", _stale_learned),
    "patch_loaded-graph": ("patch_loaded", _stale_on_graph),
    "poles_emptied-graph": ("poles_emptied", _stale_on_graph),
    "patch_loaded-modal": ("patch_loaded", _stale_in_the_modal),
    "poles_emptied-modal": ("poles_emptied", _stale_in_the_modal),
    "routes_replaced-modal": ("routes_replaced", _stale_in_the_modal),
}


@pytest.mark.parametrize("case", STALE)
def test_a_question_made_stale_closes_the_modal_and_lands_nothing(case, request):
    """Whatever the question asked about gone from under it (a patch loaded, the poles emptied,
    the routes replaced), it is withdrawn and an answer lands nothing."""
    how, body = STALE[case]
    body(how, request)


# ---- every road puts its question in the modal ----


def _routings_add(shell):
    panel, table = shell.panel, shell.table
    assert ui_routing.asked(answered(panel, ui_routing.add_route(panel, TARGET, source=UP_DOWN, depth=0.5)))
    assert table.owner(TARGET) is None
    frame(panel)
    assert ui_routing._state(panel)["modal"]
    assert ui_routing.route_asked(panel) is not None
    assert shell.learn.held                                   # no source completes a learn
    frame(panel)
    q = ui_routing.route_asked(panel)                         # no timer: still up
    assert q is not None
    assert answered(panel, ui_routing.answer_route(panel, q, KEEP_BOTH)).ok
    assert table.owner(TARGET).source == UP_DOWN
    assert any(b.source == "hat:N" for b in table.bindings)
    frame(panel)
    assert not ui_routing._state(panel)["modal"] and not shell.learn.held
    assert "both act" in ui_client.of(panel).noted


def _graphs_cable(shell):
    panel, table = shell.panel, shell.table
    frame(panel, "graph")
    got = answered(panel, ui_graph.connect(panel, f"out:{UP_DOWN}", f"mod:{TARGET}"))
    q = ui_routing.route_asked(panel)
    assert q is not None and q["id"] == got["question"] and q["type"] == "pair"
    assert table.owner(TARGET) is None
    frame(panel)
    assert ui_routing._state(panel)["modal"] and shell.learn.held
    assert answered(panel, ui_routing.answer_route(panel, q, KEEP_BOTH)).ok
    assert table.owner(TARGET).source == UP_DOWN


def _learn_road(shell):
    shell.learn.arm(TARGET, PAIR_WANT)
    shell.learn.learn_pad_button("hat:N")
    shell.learn.learn_pad_button("hat:S")
    frame(shell.panel)
    assert ui_routing._state(shell.panel)["modal"]
    q = ui_routing.asked_question(shell.panel)
    assert q["type"] == "pair" and q["asker"] is None
    assert answered(shell.panel, ui_routing.answer_route(shell.panel, q, CANCEL)).ok
    assert shell.learn.pair_ask is None
    assert not shell.table.of("pair")


ROADS_TO_THE_MODAL = {"routings_add": _routings_add, "graphs_cable": _graphs_cable,
                      "learn_road": _learn_road}


@pytest.mark.parametrize("case", ROADS_TO_THE_MODAL)
def test_every_road_puts_its_question_in_the_panel_modal_and_learn_holds(case, shell):
    ROADS_TO_THE_MODAL[case](shell)




# ---- a route a client sent: the engine's question, in the same modal ----


def _route(shell, source):
    from hyperspace import ui_client
    from hyperspace.surface import Command
    return answered(shell.panel, ui_client.of(shell.panel).ask(Command("route", TARGET, {"source": source})))


def _a_route_onto_a_taken_param(shell):
    shell.table.add(Binding("hand:0", TARGET, "push", 0.25))
    reply = _route(shell, "lfo:0")
    assert reply.ok and "question" in reply.results[0]
    frame(shell.panel)
    assert ui_routing._state(shell.panel)["modal"] and shell.learn.held
    q = ui_routing.route_asked(shell.panel)
    assert q["type"] == "replace" and q["words"][0].endswith("already performed by "
                                                             + q["detail"]["performer"] + ".")
    assert answered(shell.panel, ui_routing.answer_question(shell.panel, q, "replace")).ok
    assert shell.table.owner(TARGET).source == "lfo:0"


def _a_route_from_a_pair_whose_pole_is_mapped(shell):
    reply = _route(shell, UP_DOWN)
    assert reply.ok and "question" in reply.results[0]
    assert shell.table.owner(TARGET) is None
    frame(shell.panel)
    assert ui_routing._state(shell.panel)["modal"] and shell.learn.held
    q = ui_routing.route_asked(shell.panel)
    assert q["type"] == "pair" and q["choices"] == [KEEP_BOTH, TAKE_OVER, CANCEL]
    assert answered(shell.panel, ui_routing.answer_question(shell.panel, q, KEEP_BOTH)).ok
    assert shell.table.owner(TARGET).source == UP_DOWN
    assert any(b.source == "hat:N" for b in shell.table.bindings)


ROUTES_ASKED = {"taken": _a_route_onto_a_taken_param,
                "pair": _a_route_from_a_pair_whose_pole_is_mapped}


@pytest.mark.parametrize("case", ROUTES_ASKED)
def test_a_route_the_engine_asked_about_is_drawn_in_the_modal_and_answered_there(case, shell):
    ROUTES_ASKED[case](shell)
    frame(shell.panel)
    assert not ui_routing._state(shell.panel)["modal"] and not shell.learn.held
    assert ui_routing.route_asked(shell.panel) is None


def test_a_questions_sheet_stays_drawn_until_its_answer_lands_and_a_second_click_sends_nothing(shell):
    """The panel's answer is queued as every command is: the modal stays up,
    the question open, until the engine lands the answer and closes it; a
    second click while the first answer is on its way sends no second one."""
    client = ui_client.of(shell.panel)
    shell.table.add(Binding("hand:0", TARGET, "push", 0.25))
    assert "question" in _route(shell, "lfo:0").results[0]
    frame(shell.panel)                      # the page's reads of the question come in
    client.lands = False                    # the slot is polled when the test says
    frame(shell.panel)
    st = ui_routing._state(shell.panel)
    assert st["modal"]
    q = ui_routing.route_asked(shell.panel)
    first = ui_routing.answer_route(shell.panel, q, "replace")
    second = ui_routing.answer_route(shell.panel, q, "keep")
    for _ in range(3):
        frame(shell.panel)
        assert st["modal"] and ui_routing.route_asked(shell.panel) is not None
        assert not first.done and not second.done
        assert shell.table.owner(TARGET).source == "hand:0"
    client.device.poll(1 / 60, 1.0)
    frame(shell.panel)
    assert first.done and second.done and first.value.ok and second.value is first.value
    assert not st["modal"] and ui_routing.route_asked(shell.panel) is None
    assert shell.table.owner(TARGET).source == "lfo:0"
