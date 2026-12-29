"""Two panels and a language client on one engine never crash or break each
other: many frames of interleaved, random commands from all three, on both
decks, with drags, ramps, graph edits, undos, selections and stale reads,
leave no exception, a refusal in words for every command not taken, and each
mirror and each snapshot equal to the engine at the end."""

from __future__ import annotations

import random

import pytest
from support.undo import DT, SETTLE, boot

from hyperspace import lfo, surface, ui_client, undo
from hyperspace.deck import Deck, MetaController
from hyperspace.params import Kind
from hyperspace.surface import Batch, Command
from hyperspace.surface import read as reading

# one seed in the fast tier, more in the sweeps
SEEDS = (1, pytest.param(2, marks=pytest.mark.slow), pytest.param(3, marks=pytest.mark.slow))
FRAMES = 240


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    r.meta = MetaController(r.deck, r.two, mix=r.mix)
    r.api = surface.Surface(meta=r.meta)
    r.cd = surface.ClientsDevice(r.api)
    yield r
    undo.install(None)


def _params(deck) -> list[str]:
    """A spread of the performance part both decks have: continuous, choices, toggles."""
    out = {Kind.CONTINUOUS: [], Kind.ENUM: [], Kind.TOGGLE: []}
    for p in deck.reg:
        if p.kind in out and p.id.startswith("shape.1.") and surface.clients.Client(
                "x", surface.PERFORMER).may_write(p) is None:
            out[p.kind].append(p.id)
    return sorted(out[Kind.CONTINUOUS])[:10] + sorted(out[Kind.ENUM])[:2] + sorted(out[Kind.TOGGLE])[:3]


class _Stub:
    """A language client's side: one batch now and then, its replies kept, the
    event feed followed, a snapshot read on a gap."""

    def __init__(self, r, rng):
        self.r, self.rng = r, rng
        self.me = r.api.hello("telephone")
        self.replies: list = []
        self.seq = 0
        self.gaps = 0

    def send(self, *cmds, **kw) -> None:
        self.r.cd.send(self.me, Batch(self.me.id, tuple(cmds), **kw), self.replies.append)

    def follow(self) -> None:
        got = self.r.api.events(self.seq)
        if any(e["kind"] == "gap" for e in got["events"]):
            self.gaps += 1
            snap = self.r.api.snapshot(self.me)
            if isinstance(snap, dict):
                self.seq = snap["seq"]
            return
        self.seq = got["seq"]


def _frame(r, clients) -> None:
    r.t += DT
    r.clock.tick(r.t)
    r.cd.poll(DT, r.t)
    for deck in r.meta.decks:
        deck.undo.tick(r.t)
    r.meta.undo.tick(r.t)
    for deck in r.meta.decks:
        deck.reg.apply()
    for c in clients:
        c.frame()


def _act(rng, ids, panel: bool):
    """One random action, as a panel (`panel`) or a language client would send it."""
    pid = rng.choice(ids)
    roll = rng.random()
    if roll < 0.25:
        return ("send", Command("set", pid, {"norm": rng.random()}))
    if roll < 0.35:
        return ("send", Command("nudge", pid, {"norm": rng.uniform(-0.2, 0.2)}))
    if roll < 0.45:
        return ("send", Command("ramp", pid, {"norm": rng.random(), "over": rng.choice((0.1, 0.5, 2)),
                                              "unit": rng.choice(("s", "beats"))}))
    if roll < 0.55:
        return ("drag", Command("set", pid, {"norm": rng.random()}))
    if roll < 0.62:
        return ("send", Command("select", rng.choice(("camera.1", "render:camera.1", "", "acid.9"))))
    if roll < 0.68:
        return ("alone", Command(rng.choice(("undo", "redo")), "", {}))
    if roll < 0.74 and panel:
        return ("alone", rng.choice((Command("wire", "output.1.image", {"from": "scene"}),
                                     Command("unwire", "output.1.image"),
                                     Command("wire", "output.2.image", {"from": "scene"}))))
    if roll < 0.80:
        return ("stale", Command("set", pid, {"norm": rng.random()}))
    if roll < 0.85:
        return ("send", Command("set", pid, {"norm": rng.random(), "if": rng.random()}))
    if roll < 0.88:
        return ("send", Command("set", "output.dim", {"norm": rng.random()}))
    return None


@pytest.mark.parametrize("seed", SEEDS)
def test_two_panels_and_a_language_client_never_break_each_other(rig, seed):
    rng = random.Random(seed)
    a = ui_client.PanelClient(rig.api, rig.cd, rig.meta.panel_pointer, held=lambda: rng.random() < 0.7)
    b = ui_client.PanelClient(rig.api, rig.cd, held=lambda: rng.random() < 0.7)
    b.me.pointer.deck = rig.two                      # the second panel on the other deck
    t = _Stub(rig, rng)
    panels = [a, b]
    ids = _params(rig.deck)
    heard: list = []
    for c in panels:
        c._heard = lambda reply, c=c, f=c._heard: (heard.append(reply), f(reply))
    for frame in range(FRAMES):
        for c in panels:
            for pid in rng.sample(ids, 5):          # what each panel shows this frame
                c.entry(pid)
            got = _act(rng, ids, panel=True)
            if got is None:
                continue
            how, cmd = got
            if how == "drag":
                c.drag(f"knob.{cmd.id}", cmd, label="drag")
            elif how == "stale":
                c.send_batch(Batch(c.me.id, (cmd,), epoch=rig.api.epoch_of(rig.api.deck_of(c.me)) - 1))
            else:
                c.send(cmd)
        got = _act(rng, ids, panel=False)
        if got is not None:
            how, cmd = got
            if how == "stale":
                t.send(cmd, epoch=rig.api.epoch_of(rig.api.deck_of(t.me)) - 1)
            elif how != "drag":
                t.send(cmd)
        if frame % 60 == 30:
            t.seq = -1                              # the client fell behind the log
        if frame % 7 == 0:
            t.follow()
        if frame % 50 == 0:                         # a reader far behind: told gap, heals
            assert [e["kind"] for e in rig.api.events(-1)["events"]] == ["gap"]
        _frame(rig, panels)
        assert rig.cd.error == "", rig.cd.error
    for _ in range(SETTLE + 150):                   # every ramp and drag over, every reply in
        for c in panels:
            for pid in ids[:6]:
                c.entry(pid)
        _frame(rig, panels)
    replies = heard + t.replies
    assert replies, "nothing landed"
    for reply in replies:
        assert reply.ok or (reply.refusal is not None and reply.refusal.code in surface.CODES
                            and reply.refusal.words), reply
    stale = [r for r in replies if r.refusal is not None and r.refusal.code == "stale-epoch"]
    assert stale and all(r.refusal.words == surface.refusal.STALE_WORDS for r in stale)
    assert t.gaps >= 2                               # a gap told, and healed by a snapshot
    # each mirror is the engine, on its own deck
    for c in panels:
        deck = rig.api.deck_of(c.me)
        assert len(c.watching) == 6
        for pid in c.watching:
            assert c.mirror[pid]["norm"] == pytest.approx(deck.reg[pid].norm, abs=1e-6), (c.me.id, pid)
    # and each client's snapshot is its deck as it stands
    rig.api.now += 1.0
    for me in (a.me, b.me, t.me):
        snap = rig.api.snapshot(me)
        deck = rig.api.deck_of(me)
        rows = {row[0]: row for row in snap["values"]["rows"]}
        for pid in ids:
            assert rows[pid][2] == pytest.approx(reading.num(deck.reg[pid].norm)), (me.id, pid)
        assert snap["epoch"] == rig.api.epoch_of(deck)
    assert {c.id for c in rig.api.clients.values()} == {"panel", "panel.2", "telephone"}
