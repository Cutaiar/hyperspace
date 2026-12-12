"""The one clock through the control API: the reading a client draws the
tempo block from (directly and in the snapshot), and ``link``, which has the
clock follow Rekordbox's Link or run free, through `linkfollow`'s own calls,
in the panel's role alone, with no undo step."""

from __future__ import annotations

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import idle_lights, linkfollow, surface, undo
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface.tempo import reading
from hyperspace.tempo import GAP, METERS, Clock


@pytest.fixture()
def rig(tmp_path, monkeypatch):
    made: list[linkfollow.Follower] = []
    real = linkfollow.Follower

    def follower(*_a, **_k):
        made.append(real(sockets=(None, None)))
        return made[-1]

    monkeypatch.setattr(linkfollow, "Follower", follower)
    monkeypatch.setattr(idle_lights, "AppWatch", lambda names: None)
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    r.made = made
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    yield r
    linkfollow.disconnect(r.clock)
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()


def _land(r, *commands, by=None, dry=False):
    by = by or r.panel
    return r.api.land(Batch(by.id, tuple(commands), "tempo", dry=dry), by)


def test_the_reading_is_the_clock_at_the_frames_time():
    c = Clock(bpm=120.0, now=lambda: 0.0)
    c.set_meter(METERS.index("6/8"))
    c.tick(0.25)                                # half a beat in at 120
    got = reading(c)
    assert got is not None
    assert got["bpm"] == 120.0 and got["bar"] == pytest.approx(0.5)
    assert (got["beats_per_bar"], got["accents"]) == (6, [0, 3])
    assert not got["on_beat"] and got["link"] is None
    assert (got["taps"], got["since_tap"]) == (0, None)
    assert reading(None) is None


def test_the_reading_counts_the_running_burst_and_lets_it_go_after_the_gap():
    c = Clock(bpm=120.0, now=lambda: 0.0)
    c.tick(1.0)
    c.tap()
    c.tick(1.4)
    c.tap()
    c.tick(1.5)
    got = reading(c)
    assert got is not None and got["taps"] == 2 and got["since_tap"] == pytest.approx(0.1)
    c.tick(1.4 + GAP + 0.01)
    got = reading(c)
    assert got is not None and got["taps"] == 0 and got["since_tap"] > GAP


def test_a_client_reads_its_decks_clock_and_the_snapshot_carries_it(rig):
    got = rig.api.tempo(rig.panel)
    assert got == reading(rig.deck.clock)
    assert rig.api.snapshot(rig.panel)["tempo"] == got


def test_link_follows_rekordbox_and_lets_it_go_through_linkfollow(rig):
    reply = _land(rig, Command("link", args={"on": True}))
    assert reply.ok and reply.results == [{"verb": "link", "on": True}]
    assert rig.deck.clock.link is rig.made[0]
    assert rig.api.tempo(rig.panel)["link"] == {"words": "Listening for Link…", "linked": False}
    assert _land(rig, Command("link", args={"on": True})).ok     # what already is: nothing new
    assert len(rig.made) == 1
    assert _land(rig, Command("link", args={"on": False})).ok
    assert rig.deck.clock.link is None and rig.made[0].mcast is None


def test_link_is_no_undo_step_and_a_dry_one_links_nothing(rig):
    before = labels(rig)
    assert _land(rig, Command("link", args={"on": True}), dry=True).ok
    assert rig.deck.clock.link is None
    assert _land(rig, Command("link", args={"on": True})).ok
    assert labels(rig) == before


def test_link_is_refused_in_words(rig, monkeypatch):
    got = _land(rig, Command("link", args={"on": "yes"}))
    assert got.refusal.code == "bad-value" and "true or false" in got.refusal.words
    performer = rig.api.hello("telephone", role=surface.PERFORMER)
    got = _land(rig, Command("link", args={"on": True}), by=performer)
    assert got.refusal.code == "role" and rig.deck.clock.link is None
    monkeypatch.setattr(rig.deck, "clock", None)
    got = _land(rig, Command("link", args={"on": True}))
    assert got.refusal.code == "no-clock" and "no clock" in got.refusal.words
    assert rig.api.tempo(rig.panel) is None


def test_link_names_no_id_and_is_a_batch_of_its_own(rig):
    doc = Command.from_json({"verb": "link", "on": True})
    assert doc == Command("link", "", {"on": True})
    assert Command.from_json({"verb": "link"}).code == "bad-command"
    got = _land(rig, Command("link", args={"on": True}), Command("press", "tempo.tap"))
    assert got.refusal.code == "bad-command" and rig.deck.clock.link is None


def test_a_followed_clock_with_no_words_of_its_own_reads_by_its_type():
    c = Clock(bpm=120.0, now=lambda: 0.0)

    class Session:
        def poll(self, t):
            return None

    c.link = Session()
    got = reading(c)
    assert got is not None and got["link"] == {"words": "Session", "linked": False}
