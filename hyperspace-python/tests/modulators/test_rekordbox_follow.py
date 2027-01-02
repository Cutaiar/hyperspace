"""Following Rekordbox off its window: the layout, the grid, the followed deck
and what the clock takes from it."""

import io
import struct
import threading
import time

import pytest

from hyperspace import rbgrid, rbscreen, rekordboxfollow, rekordboxsource, sourcewatch, tempo
from hyperspace.rekordboxfollow import Deck, Follower, Unreadable


class Time:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class Screen:
    """Two decks whose elapsed time runs as a 0.1 s display would show it."""

    def __init__(self, now):
        self.now = now
        self.decks_ = {0: {"title": "one", "bpm": 120.0, "since": None, "from": 0.0}}

    def play(self, d, title="one", bpm=120.0, at=0.0):
        self.decks_[d] = {"title": title, "bpm": bpm, "since": self.now(), "from": at}

    def stop(self, d):
        deck = self.decks_[d]
        deck["from"], deck["since"] = self.elapsed(d), None

    def elapsed(self, d):
        deck = self.decks_[d]
        run = 0.0 if deck["since"] is None else self.now() - deck["since"]
        return int((deck["from"] + run) * 10 + 1e-6) / 10

    def decks(self):
        return {d: Deck(v["title"], v["bpm"], self.elapsed(d), 300.0)
                for d, v in self.decks_.items()}


class Track:
    anlz = "grid"


class Library:
    def find(self, title, length_s=None):
        return [] if title == "unknown" else [Track()]

    def close(self):
        pass


# a beat every half second from 0.25 s: 120 BPM
GRID = rbgrid.Grid([0.25 + 0.5 * i for i in range(600)], [1 + i % 4 for i in range(600)],
                   [120.0] * 600)


@pytest.fixture
def rig(monkeypatch):
    monkeypatch.setattr(rbgrid, "parse_anlz", lambda path: (GRID, None))
    now = Time()
    screen = Screen(now)
    follower = Follower(screen=lambda: screen, library=Library, now=now, start=False)

    def run(seconds):
        for _ in range(int(seconds * 71)):
            now.t += 1 / 71
            follower.step()

    return now, screen, follower, run


def test_a_playing_deck_gives_its_tempo_and_the_beat_under_its_playhead(rig):
    now, screen, follower, run = rig
    screen.play(0, at=10.0)
    run(5)
    bpm, beat = follower.poll(now.t)
    assert bpm == 120.0
    truth = (10.0 + (now.t - screen.decks_[0]["since"]) - 0.25) / 0.5
    assert abs((beat - truth + 0.5) % 1.0 - 0.5) < 0.1
    assert follower.words() == "Deck 1 · 120.00"


def test_a_track_with_no_grid_gives_its_tempo_alone(rig):
    now, screen, follower, run = rig
    screen.play(0, title="unknown", bpm=128.0)
    run(3)
    assert follower.poll(now.t) == (128.0, None)
    assert follower.words() == "Deck 1 · 128.00 · tempo only"


def test_the_followed_deck_is_kept_until_it_stops(rig):
    now, screen, follower, run = rig
    screen.play(0)
    run(2)
    screen.play(1, title="two", bpm=130.0)
    run(2)
    assert follower.poll(now.t)[0] == 120.0
    screen.stop(0)
    run(2)
    assert follower.poll(now.t)[0] == 130.0 and follower.words().startswith("Deck 2")


def test_nothing_playing_is_nothing_to_follow(rig):
    now, screen, follower, run = rig
    screen.play(0)
    run(2)
    screen.stop(0)
    run(2)
    assert follower.poll(now.t) is None and not follower.linked
    assert follower.words() == "Play a deck"


def test_an_unreadable_rekordbox_is_said_and_tried_again():
    now, tries = Time(), []

    def screen():
        tries.append(now.t)
        raise Unreadable(rekordboxfollow.NOT_ALLOWED)

    follower = Follower(screen=screen, now=now, start=False)
    follower.step()
    follower.step()
    assert follower.words() == "Allow Accessibility access" and len(tries) == 1
    now.t += rekordboxfollow.RETRY_S
    follower.step()
    assert len(tries) == 2 and follower.poll(now.t) is None


def test_the_library_is_closed_on_the_thread_that_opened_it():
    threads, closed = {}, threading.Event()

    class Closing(Library):
        def __init__(self):
            threads["opened"] = threading.current_thread()

        def close(self):
            threads["closed"] = threading.current_thread()
            closed.set()

    screen = Screen(time.perf_counter)
    follower = Follower(screen=lambda: screen, library=Closing)
    screen.play(0)
    deadline = time.monotonic() + 5
    while "opened" not in threads and time.monotonic() < deadline:
        screen.play(0, at=time.monotonic() % 100)
        time.sleep(0.05)
    follower.close()
    assert closed.is_set() and threads["closed"] is threads["opened"]


def test_a_source_says_what_the_follower_reads():
    said, stop = [], threading.Event()

    class Engine:
        def tempo(self, reading):
            said.append(reading)

        def poll(self):
            stop.set()

    class Reading:
        def poll(self, t):
            return 128.0, 4.5

        def words(self):
            return "Deck 1 · 128.00"

    rekordboxsource.run(Engine(), Reading(), stop)
    assert [(r["bpm"], r["beat"], r["words"]) for r in said] == [(128.0, 4.5, "Deck 1 · 128.00")]


def test_a_linked_clock_follows_what_the_source_says_until_it_goes_quiet():
    now = Time()
    clock = tempo.Clock(120.0, now=now)
    link = clock.link = tempo.Linked("Rekordbox")
    assert link.words() == "Reading Rekordbox…" and link.poll(now.t) is None
    link.said = said = tempo.Said(now=now)
    assert said.hear({"bpm": 128.0, "beat": 4.25, "at": now.t, "words": "Deck 2 · 128.00"}, b"a")
    now.t += 0.5
    assert link.poll(now.t) == (128.0, pytest.approx(4.25 + 0.5 * 128 / 60))
    assert link.linked and link.words() == "Deck 2 · 128.00"
    now.t += tempo.Said.STALE
    assert link.poll(now.t) is None and not link.linked


@pytest.mark.parametrize("reading", [None, {}, {"bpm": 0.0, "beat": None, "at": 1.0},
                                     {"bpm": "fast", "beat": None, "at": 1.0},
                                     {"bpm": 120.0, "beat": float("nan"), "at": 1.0}])
def test_a_reading_that_is_not_one_is_refused(reading):
    assert not tempo.Said().hear(reading)


def test_a_reading_with_nothing_to_follow_still_says_why():
    said = tempo.Said()
    link = tempo.Linked("Rekordbox")
    link.said = said
    assert said.hear({"bpm": None, "beat": None, "at": time.perf_counter(), "words": "Play a deck"})
    assert link.words() == "Play a deck" and not link.linked and link.poll(0.0) is None


class Proc:
    def __init__(self, *a, **kw):
        self.stdin, self.code, self.waited = io.BytesIO(), None, False

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        self.waited = True

    def kill(self):
        pass


def test_a_source_runs_while_it_is_wanted_and_is_started_again_if_it_ends():
    now, made = Time(), []
    source = sourcewatch.Source("m", "/d", popen=lambda *a, **kw: made.append(Proc()) or made[-1], now=now)
    source.tick(False)
    assert not made
    source.tick(True)
    source.tick(True)
    assert len(made) == 1
    made[0].code = 1
    source.tick(True)
    assert len(made) == 1
    now.t += sourcewatch.RETRY_S
    source.tick(True)
    assert len(made) == 2
    source.tick(False)
    assert made[1].stdin.closed and not made[1].waited
    source.tick(True)
    source.close()
    assert made[2].stdin.closed and made[2].waited


def test_the_clock_takes_a_tempo_with_no_beat_and_keeps_its_phase():
    now = Time()
    clock = tempo.Clock(120.0, now=now)
    now.t += 1.3
    before = clock.beat(now.t)
    clock.follow(128.0, None, now.t)
    assert clock.bpm == 128.0 and clock.beat(now.t) == pytest.approx(before)


def test_a_grid_is_read_from_an_anlz_file(tmp_path):
    beats = [(1 + i % 4, 12800, 100 + 469 * i) for i in range(8)]
    body = struct.pack(">III", 0, 0x00080000, len(beats))
    body += b"".join(struct.pack(">HHI", *b) for b in beats)
    tag = b"PQTZ" + struct.pack(">II", 24, 12 + len(body)) + body
    path = tmp_path / "ANLZ0000.DAT"
    path.write_bytes(b"PMAI" + struct.pack(">II", 12, 12 + len(tag)) + tag)
    grid, _ = rbgrid.parse_anlz(path)
    assert grid.times_s[:2] == [0.1, 0.569] and grid.bpms[0] == 128.0
    assert grid.beat_in_bar[:5] == [1, 2, 3, 4, 1]


def _nodes():
    """A one-deck window, flat, as Rekordbox draws a loaded deck."""
    rows = [("AXStaticText", "My Track", None, (400, 18)),
            ("AXStaticText", "8A", "Key:", (30, 12)),
            ("AXButton", None, "Key Sync:", None),
            ("AXStaticText", "-03:00", None, None), ("AXStaticText", ".4", None, None),
            ("AXStaticText", "01:02", None, None), ("AXStaticText", ".5", None, None),
            ("AXButton", None, "Sync Master:", None),
            ("AXTextArea", "124.00", "Deck BPM display:", (90, 24)),
            ("AXStaticText", "+", None, None), ("AXStaticText", "1.5", None, None),
            ("AXStaticText", "%", None, None), ("AXStaticText", "± 6", None, None)]
    return [rbscreen.Node(i, (i,), role, None, value, hlp, size)
            for i, (role, value, hlp, size) in enumerate(rows)]


def test_a_decks_fields_are_found_and_parsed():
    layout = rbscreen.build_layout(_nodes())
    vals = {(d, name): n.value for d, name, n in layout.poll_set()}
    s = rbscreen.deck_state(vals, 0)
    assert (s["title"], s["bpm"], s["tempo_pct"]) == ("My Track", 124.0, 1.5)
    assert s["elapsed_s"] == pytest.approx(62.5) and s["remaining_s"] == pytest.approx(180.4)


def _screen(monkeypatch, *walks):
    """A `rekordboxfollow.Screen` whose successive walks of the window give `walks`."""
    layouts = iter(rbscreen.build_layout(nodes) for nodes in walks)

    class AX:
        trusted = True

        def __init__(self, pid):
            pass

        def value(self, ref):
            return 0, ref

    monkeypatch.setattr(rbscreen, "rekordbox_pid", lambda: 1)
    monkeypatch.setattr(rbscreen, "AX", AX)
    monkeypatch.setattr(rbscreen, "discover_layout", lambda ax: (next(layouts), 0.0))
    return rekordboxfollow.Screen()


def test_a_window_with_no_decks_in_it_is_unreadable_and_not_an_empty_one(monkeypatch):
    bare = [rbscreen.Node(0, (0,), "AXStaticText", None, "rekordbox", None, None)]
    with pytest.raises(Unreadable, match=rekordboxfollow.UNREADABLE):
        _screen(monkeypatch, bare).decks()


def test_a_layout_that_cannot_pair_its_tempos_with_its_decks_is_refused(monkeypatch):
    """A second deck's header with no tempo block of its own: pairing in order
    would give one deck another's tempo."""
    nodes = _nodes()
    extra = [rbscreen.Node(len(nodes) + i, (len(nodes) + i,), role, None, value, hlp, size)
             for i, (role, value, hlp, size) in enumerate(
                 [("AXStaticText", "Other", None, (400, 18)), ("AXStaticText", "9A", "Key:", (30, 12))])]
    assert not rbscreen.build_layout(nodes + extra).paired
    with pytest.raises(Unreadable, match=rekordboxfollow.OTHER_LAYOUT):
        _screen(monkeypatch, nodes + extra).decks()


def test_a_synced_decks_tempo_is_found_and_stays_its_own():
    """A synced deck shows its track's BPM where the others show a percentage."""
    synced = _nodes()[:9] + [rbscreen.Node(i, (i,), "AXStaticText", None, value, None, None)
                             for i, value in ((9, "128.01"), (10, "±10"))]
    other = [rbscreen.Node(11 + n.index, (11 + n.index,), n.role, n.title, n.value, n.help, n.size)
             for n in _nodes()]
    layout = rbscreen.build_layout(synced + other)
    vals = {(d, name): n.value for d, name, n in layout.poll_set()}
    one, two = rbscreen.deck_state(vals, 0), rbscreen.deck_state(vals, 1)
    assert layout.paired and len(layout.decks) == 2
    assert (one["bpm"], one["tempo_pct"]) == (124.0, None)
    assert (two["bpm"], two["tempo_pct"]) == (124.0, 1.5)


@pytest.mark.parametrize("artist", ["Artist ± Guest", "±6", "WIDE"])
def test_track_info_that_reads_like_a_tempo_range_is_no_tempo_block(artist):
    """Two decks, each crediting an artist spelled like a range."""
    def deck(at):
        rows = [(n.role, n.value, n.help, n.size) for n in _nodes()]
        rows.insert(1, ("AXStaticText", artist, None, (200, 12)))
        return [rbscreen.Node(at + i, (at + i,), role, None, value, hlp, size)
                for i, (role, value, hlp, size) in enumerate(rows)]

    layout = rbscreen.build_layout(deck(0) + deck(20))
    assert layout.paired and len(layout.decks) == 2
    assert [d["bpm"].value for d in layout.decks] == ["124.00", "124.00"]
