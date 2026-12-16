"""The playlist's verbs and its read: the meta controller's `playlist.Playing`,
through its own calls.

Every verb names ``playlist`` (`PLAYLIST`) as its id: the one list the meta
controller plays.

- ``choose``: open the list ``name`` at its top (`Playing.select`);
- ``create``: a new, empty list ``name``, written and opened (`Playing.new`);
  a name that resolves to a list there is refused at landing, since writing it
  would empty that list;
- ``append``: the loadable patch ``name`` as a new last entry (`Playing.add`);
- ``remove``: the entry at ``at`` that the client showed as ``name``
  (`Playing.remove`, which finds it again by name if the file moved);
- ``dwell``: that entry's dwell set to ``value`` seconds, brought into range
  (`Playing.set_dwell`);
- ``play_at_launch``: ``on``, the open list starts by itself at launch;
  off, none does (`Install.play_at_launch`).

Playing, stopping and stepping are the list's params (`playlist.register`:
``set playlist.play``, ``press playlist.next`` and ``playlist.prev``), so they
are no verbs of their own.

Each is a batch of its own, in no gesture, and the ``panel`` role's only
(`clients.VERBS_OF`). None is an undo step: a list's edits are files, on no
stack. What the playlist or the library refuses at landing (a name taken, a
file gone, a full disk) is said on the library's warning line, as the
playlist says it, and the reply carries the same words.

`state(playing)` is what the panel shows of the list: its name, whether it
plays, where it has got to, its entries, and whether it starts at launch.

Imports `playlist` and the package's `refusal`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..playlist import Playing
from .refusal import BAD_COMMAND, BAD_VALUE, NOTHING, REFUSED, Refusal

PLAYLIST = "playlist"       # the id every playlist verb names

Landing = Callable[[], dict[str, Any]]


def playing_of(surface: Any) -> Playing | None:
    """The list the meta controller plays (`MetaController.playing`); with no
    meta controller, the one deck's; None: there is none here."""
    meta = surface.meta
    got = getattr(meta, "playing", None) if meta is not None else None
    return got if got is not None else getattr(surface.deck, "playing", None)


def state(p: Playing) -> dict[str, Any]:
    """What the panel shows of `p`: the list's name (None while none is open), the
    name it was chosen by, whether it plays, the entry last on air, whether a whole
    pass would not play, the seconds to the next fade, its entries, and whether it
    starts at launch."""
    pl = p.playlist
    install = getattr(p.lib, "install", None)
    return {
        "name": pl.name if pl is not None else None,
        "key": p.key,
        "on": bool(p.on),
        "at": p.at,
        "lost": bool(p.lost),
        "left": p.left(),
        "entries": [{"loadable": e.loadable, "dwell_s": e.dwell_s} for e in pl.entries]
                   if pl is not None else [],
        "at_launch": bool(p.key) and getattr(install, "plays", None) == p.key,
    }


def read(surface: Any) -> dict[str, Any] | Refusal:
    """The list as the panel shows it (`state`), or refused: none here."""
    p = playing_of(surface)
    if p is None:
        return Refusal(REFUSED, "there is no playlist here")
    return state(p)


def check(surface: Any, cmd: Any) -> Landing | Refusal:
    """Playlist verb `cmd`: its landing, or why not."""
    if cmd.id != PLAYLIST:
        return Refusal(BAD_COMMAND, f"{cmd.verb} names {PLAYLIST!r} as its id, not {cmd.id!r}")
    p = playing_of(surface)
    if p is None:
        return Refusal(REFUSED, "there is no playlist here")
    verb, args = cmd.verb, cmd.args
    if verb == "play_at_launch":
        on = args["on"]
        if not isinstance(on, bool):
            return Refusal(BAD_VALUE, f"play_at_launch takes on as true or false, not {on!r}")
        install = getattr(p.lib, "install", None)
        if install is None:
            return Refusal(REFUSED, "the library has no meta controller to start a list at launch")
        if on and not p.key:
            return Refusal(NOTHING, "no list is open to start at launch: choose one first")
        key = p.key if on else None

        def launch() -> bool:
            install.play_at_launch(key)
            return getattr(install, "plays", None) == key
        return _landing(p, verb, launch)
    name = args["name"]
    if verb == "choose":
        return _landing(p, verb, lambda: p.select(name), name)
    if verb == "create":
        if not name.strip():
            return Refusal(BAD_VALUE, "a list needs a name")
        return _landing(p, verb, lambda: p.new(name), name.strip())
    if p.playlist is None or not p.key:
        return Refusal(NOTHING, f"no list is open to {verb} in: choose one first")
    if verb == "append":
        return _landing(p, verb, lambda: p.add(name), name)
    at = args["at"]
    if isinstance(at, bool) or not isinstance(at, int) or at < 0:
        return Refusal(BAD_VALUE, f"{verb} takes at as an entry's place from 0, not {at!r}")
    if verb == "remove":
        return _landing(p, verb, lambda: p.remove(at, name), name)
    value = args["value"]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return Refusal(BAD_VALUE, f"dwell takes value as seconds, not {value!r}")
    return _landing(p, verb, lambda: p.set_dwell(at, name, value), name)


def _landing(p: Playing, verb: str, call: Callable[[], bool], name: str | None = None) -> Landing:
    """Landing `call`, which says on the library's warning line why it did not
    land and returns False: that refusal is raised on, so the reply says it."""
    def land() -> dict[str, Any]:
        if not call():
            raise RuntimeError(getattr(p.lib, "warning", "") or f"{verb} did not land")
        out: dict[str, Any] = {"verb": verb, "id": PLAYLIST, "list": p.key}
        if name is not None:
            out["name"] = name
        return out
    return land
