"""The one clock as a client reads it, and the Link verb.

- **The reading** (`reading`): the clock as it stands at the frame's time
  (`tempo.Clock.t`): its tempo, where the beat is in the bar, whether the beat
  light is on, the meter's beats and the beats that start a group, the tap
  burst still running and the seconds since its last tap, and the Link it
  follows (`linkfollow.Follower.words`, and whether it is linked) or None, and
  whether it is following a DAW (`tempo.Daw`) instead.
  JSON as it stands; None where the deck has no clock.
- **``link``** (`check`): the clock follows Rekordbox (``on`` true: a
  `tempo.Linked`, for the source that reads its window, on macOS; else
  `linkfollow.connect`, its Link session, the follower watching Rekordbox's
  process) or runs free from where it is (``on`` false,
  `linkfollow.disconnect`). Named by no id, a batch of its own, no undo step:
  the link is no param and no patch holds it. Asking for what already is
  lands and changes nothing. A deck with no clock refuses it.

Imports `idle_lights`, `linkfollow`, `sourcewatch` and `tempo`'s `GAP` and
`Linked`; the clock is duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import idle_lights, linkfollow, sourcewatch
from ..tempo import GAP, Linked
from .commands import Command
from .refusal import BAD_VALUE, NO_CLOCK, Refusal

VERBS = ("link",)
REKORDBOX = "rekordbox"     # the process the follower watches, for its words


def reading(clock: Any) -> dict[str, Any] | None:
    """`clock` (a `tempo.Clock`) at the frame's time (see the module); None for none."""
    if clock is None:
        return None
    taps = clock.taps
    since = clock.t - taps[-1] if taps else None
    link = clock.link
    return {
        "bpm": float(clock.bpm),
        "bar": float(clock.bar()),
        "on_beat": bool(clock.on_beat()),
        "beats_per_bar": int(clock.beats_per_bar),
        "accents": list(clock.accents()),
        "taps": len(taps) if since is not None and since <= GAP else 0,
        "since_tap": since,
        "link": None if link is None else _link(link),
        "daw": link is None and clock.daw is not None and clock.daw.poll(clock.t) is not None,
    }


def _link(link: Any) -> dict[str, Any]:
    """What the clock follows, in words: a `linkfollow.Follower`'s own, or for
    another `tempo.Followed` (which promises only `poll`) its type's name."""
    words = getattr(link, "words", None)
    return {"words": words() if callable(words) else type(link).__name__,
            "linked": bool(getattr(link, "linked", False))}


def check(deck: Any, cmd: Command, words: str) -> Callable[[], dict[str, Any]] | Refusal:
    """``link`` checked: the landing, or why not (see the module)."""
    on = cmd.args["on"]
    if not isinstance(on, bool):
        return Refusal(BAD_VALUE, f"link takes on as true or false, not {on!r}")
    clock = getattr(deck, "clock", None)
    if clock is None:
        return Refusal(NO_CLOCK, f"{words} has no clock to link")

    def land() -> dict[str, Any]:
        if on and clock.link is None:
            if sourcewatch.rekordbox_readable():
                clock.link = Linked("Rekordbox")
            else:
                linkfollow.connect(clock, watch=idle_lights.AppWatch([REKORDBOX]))
        elif not on and clock.link is not None:
            linkfollow.disconnect(clock)
        return {"verb": "link", "on": clock.link is not None}
    return land
