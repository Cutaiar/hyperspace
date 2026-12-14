"""The playlist's verbs and read: a client chooses, makes and edits the list
the meta controller plays through `playlist.Playing`'s own calls, sets the
list a launch starts, and reads what the panel shows; no verb is an undo
step, each is the panel's alone and a batch of its own, and every refusal is
in the engine's words with nothing written."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from support.undo import DT, SETTLE, boot

from hyperspace import playlist, surface, undo
from hyperspace.playlist import MAX_DWELL_S, Entry, Playing, Playlist
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface.playlists import PLAYLIST
from hyperspace.surface.refusal import BAD_COMMAND, BAD_VALUE, FAILED, NOTHING, REFUSED, ROLE


class _Meta:
    """Stand-in decks for `Playing`: nothing loads, nothing fades."""

    def __init__(self):
        self.on_air = self.off_air = NS(loaded_patch=NS(load=lambda name: None))
        self.mixing = False

    def crossfade(self, to=None, seconds=None):
        pass


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.playing = r.deck.playing = Playing(_Meta(), r.lib)
    playlist.save(r.lib, Playlist("cart", [Entry("a", 60.0), Entry("b", 30.0)]))
    r.api = surface.Surface(deck=r.deck)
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


def _send(r, *cmds, c=None, **kw):
    got = []
    who = c or r.panel
    r.cd.send(who, Batch(who.id, tuple(cmds), **kw), got.append)
    _frame(r)
    return got[0]


def _do(verb: str, **args) -> Command:
    return Command(verb, PLAYLIST, args)


def _file(r, name: str = "cart") -> list[tuple[str, float]]:
    return [(e.loadable, e.dwell_s) for e in playlist.read(r.lib, name).entries]


def test_the_read_says_the_list_as_the_panel_shows_it(rig):
    said = rig.api.playlist(rig.panel)
    assert said["name"] is None and said["entries"] == [] and not said["on"]
    assert _send(rig, _do("choose", name="cart")).ok
    said = rig.api.playlist(rig.panel)
    assert said["name"] == "cart" and said["key"] == "cart" and not said["at_launch"]
    assert said["entries"] == [{"loadable": "a", "dwell_s": 60.0}, {"loadable": "b", "dwell_s": 30.0}]


def test_append_remove_and_dwell_write_the_file_and_are_no_undo_step(rig):
    assert _send(rig, _do("choose", name="cart")).ok
    steps = len(rig.undo.stack)
    got = _send(rig, _do("append", name="c"))
    assert got.ok and got.results[0] == {"verb": "append", "id": PLAYLIST, "list": "cart", "name": "c"}
    assert _file(rig) == [("a", 60.0), ("b", 30.0), ("c", playlist.DEFAULT_DWELL_S)]
    assert _send(rig, _do("dwell", at=1, name="b", value=1e39)).ok       # brought into range
    assert _file(rig)[1] == ("b", MAX_DWELL_S)
    assert _send(rig, _do("remove", at=0, name="a")).ok
    assert [e for e, _ in _file(rig)] == ["b", "c"]
    assert [e.loadable for e in rig.playing.playlist.entries] == ["b", "c"]
    assert len(rig.undo.stack) == steps


def test_create_makes_and_opens_a_list_and_never_empties_another(rig):
    got = _send(rig, _do("create", name="CART!"))                         # its slug is cart's
    assert not got.ok and got.refusal.code == FAILED
    assert "already a list called CART!" in got.refusal.words
    assert "already a list called CART!" in rig.lib.warning
    assert _file(rig) == [("a", 60.0), ("b", 30.0)]
    assert _send(rig, _do("create", name="  second ")).ok
    assert rig.playing.key == "second" and _file(rig, "second") == []


def test_play_at_launch_writes_the_open_list_into_the_install(rig):
    rig.lib.install.save("Cart install")
    assert _send(rig, _do("choose", name="cart")).ok
    assert _send(rig, _do("play_at_launch", on=True)).ok
    assert rig.lib.install.plays == "cart" and rig.api.playlist(rig.panel)["at_launch"]
    assert _send(rig, _do("play_at_launch", on=False)).ok
    assert rig.lib.install.plays is None


def test_an_install_never_saved_is_said_and_refused_at_landing(rig):
    assert _send(rig, _do("choose", name="cart")).ok
    got = _send(rig, _do("play_at_launch", on=True))
    assert not got.ok and "save the install first" in got.refusal.words
    assert getattr(rig.lib.install, "plays", None) is None


@pytest.mark.parametrize("cmd, code", [
    (Command("append", "cart", {"name": "c"}), BAD_COMMAND),       # the id is the playlist's
    (_do("append", name="c"), NOTHING),                             # no list open
    (_do("play_at_launch", on=True), NOTHING),
    (_do("create", name="   "), BAD_VALUE),
])
def test_a_verb_with_no_list_open_or_a_bad_id_is_refused_in_the_engines_words(rig, cmd, code):
    got = _send(rig, cmd)
    assert not got.ok and got.refusal.code == code
    assert _file(rig) == [("a", 60.0), ("b", 30.0)]


@pytest.mark.parametrize("cmd", [
    _do("remove", at=-1, name="a"),
    _do("remove", at=True, name="a"),
    _do("dwell", at=0, name="a", value="long"),
    _do("play_at_launch", on="yes"),
])
def test_a_bad_value_is_refused_and_nothing_written(rig, cmd):
    assert _send(rig, _do("choose", name="cart")).ok
    got = _send(rig, cmd)
    assert not got.ok and got.refusal.code == BAD_VALUE
    assert _file(rig) == [("a", 60.0), ("b", 30.0)]


def test_dry_checks_and_writes_nothing(rig):
    assert _send(rig, _do("choose", name="cart")).ok
    got = _send(rig, _do("remove", at=0, name="a"), dry=True)
    assert got.ok and got.dry and _file(rig) == [("a", 60.0), ("b", 30.0)]


def test_a_playlist_verb_is_a_batch_of_its_own_and_the_panels_alone(rig):
    got = _send(rig, _do("choose", name="cart"), _do("append", name="c"))
    assert not got.ok and got.refusal.code == BAD_COMMAND
    perf = rig.api.hello("pad", role=surface.PERFORMER)
    got = _send(rig, _do("choose", name="cart"), c=perf)
    assert not got.ok and got.refusal.code == ROLE
    assert rig.playing.playlist is None


def test_no_playlist_here_is_refused_by_the_read_and_the_verbs(rig):
    rig.deck.playing = None
    assert rig.api.playlist(rig.panel).code == REFUSED
    got = _send(rig, _do("choose", name="cart"))
    assert not got.ok and got.refusal.code == REFUSED


def test_each_landed_playlist_verb_is_an_event(rig):
    seq = rig.api.watched.seq
    assert _send(rig, _do("choose", name="cart")).ok
    events = rig.api.events(seq)["events"]
    assert {"kind": "playlist", "by": rig.panel.id, "verb": "choose"} in [
        {k: e.get(k) for k in ("kind", "by", "verb")} for e in events]
    assert not [e for e in events if e.get("kind") == "written"]
