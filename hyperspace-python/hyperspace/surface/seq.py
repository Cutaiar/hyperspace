"""The step sequencer and its envelopes as a client reads them, and the
envelope bank's verbs.

`reading(deck)` is the deck's sequencer and envelope bank as they stand,
JSON as it stands; None where the deck has either missing:

- ``run``; ``playhead``, the step playing (0-based; None while stopped);
  ``columns``, the steps the span holds in the clock's meter
  (`Sequencer.columns`), and ``pattern``, those that play (`Sequencer.pattern`);
  ``lanes``, each its ``steps`` (0 off, above 0 a velocity), ``mute`` and
  ``env``, the envelope it fires.
- ``envs``: the bank's ``ids``; ``max``, its cap; ``next``, the id an add
  takes (`Bank.next_id`); ``refusal``, why an add is refused in the bank's
  words (`Bank.refusal`), else None; and ``voices``, each envelope's ``id``,
  the knobs it runs on now (``mode``, ``attack``, ``hold``, ``decay``,
  ``release``, ``sustain``, ``curve``, ``amount``, ``attack_curve``,
  ``decay_curve``, ``release_curve``: a modulated knob's value as it rides) and where it is (``stage``, a place in `envelope.STAGES`;
  ``p``, how far through it; ``out``, its level; ``held``, its gate open).

The bank's verbs, the ``panel`` role's alone, each a batch of its own:

- ``add_voice`` on ``env``, the envelope bank: an extra envelope at the
  next id, its knobs declared (`Bank.add`). Refused in the bank's words
  (`Bank.refusal`: its cap, its ids used up).
- ``remove_voice`` on ``env.<n>``: extra envelope n and its knobs go
  (`Envelopes.remove`); a lane pointed at it fires nothing. A lane
  envelope, 1–5, is refused in the edit layer's words, as the canvas
  refuses it. Its undo step carries the library's marks (the envelope may
  be a group's member).

Each is one undo step of its own on the deck's stack, which keeps the bank's
ids, so each waits while a step is held there.
Imports `envelope`'s `LANE_ENVS`, `STAGES` and `GROUP`, and `graphview`'s
words for a lane envelope; the deck is duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..envelope import GROUP as ENV
from ..envelope import LANE_ENVS
from ..graphview import LANE_ENV_KEPT
from .commands import Command
from .refusal import BUSY, NO_NODE, REFUSED, Refusal

Landing = Callable[[], dict[str, Any]]
# a voice's knob in the reading → its attribute on the voice
KNOBS = {"mode": "mode", "attack": "attack", "hold": "hold", "decay": "decay",
         "release": "rel", "sustain": "sustain", "curve": "curve", "amount": "amount",
         "attack_curve": "attack_curve", "decay_curve": "decay_curve",
         "release_curve": "release_curve"}


def reading(deck: Any) -> dict[str, Any] | None:
    """`deck`'s sequencer and envelopes (see the module); None for either missing."""
    seq, envs = getattr(deck, "seq", None), getattr(deck, "envs", None)
    if seq is None or envs is None:
        return None
    clock = getattr(deck, "clock", None)
    return {
        "run": bool(seq.run),
        "playhead": None if seq.playhead is None else int(seq.playhead),
        "columns": int(seq.columns(clock)),
        "pattern": int(seq.pattern(clock)),
        "lanes": [{"steps": [float(v) for v in lane.steps], "mute": bool(lane.mute),
                   "env": int(lane.env)} for lane in seq.lanes],
        "envs": bank(envs),
    }


def bank(envs: Any) -> dict[str, Any]:
    """The envelope bank `envs` as the reading's ``envs`` holds it (see the module)."""
    return {
        "ids": list(envs.ids()),
        "max": int(envs.MAX),
        "next": int(envs.next_id()),
        "refusal": envs.refusal(),
        "voices": [_voice(n, envs.voice(n)) for n in envs.ids()],
    }


def _voice(n: int, env: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"id": n}
    out.update((k, float(getattr(env, a))) for k, a in KNOBS.items())
    out["mode"] = int(env.mode)
    out.update(stage=int(env.stage), p=float(env.p), out=float(env.out), held=bool(env.held))
    return out


def voice_of(pid: str) -> int | None:
    """``env.7`` → 7; None for any other id."""
    head, dot, n = pid.partition(".")
    canonical = n.isascii() and n.isdigit() and str(int(n)) == n
    return int(n) if head == ENV and dot and canonical and int(n) >= 1 else None


def check(deck: Any, cmd: Command, words: str, held: bool) -> Landing | Refusal:
    """`cmd`, one of the bank's verbs, checked on `deck` (`words` the deck as
    the panel says it; `held`: a step is held on its stack): its landing, or why not."""
    envs = getattr(deck, "envs", None)
    if envs is None:
        return Refusal(REFUSED, f"{words} has no envelope bank")
    if held:
        return Refusal(BUSY, f"a change is held on {words} (a drag, a chase); the envelope "
                             "bank's verbs wait until it is let go")
    if cmd.verb == "add_voice":
        if cmd.id != ENV:
            return Refusal(NO_NODE, f"add_voice adds to the envelope bank, {ENV}, not {cmd.id!r}")
        why = envs.refusal()
        if why is not None:
            return Refusal(REFUSED, why)

        def add() -> dict[str, Any]:
            return {"verb": cmd.verb, "id": f"{ENV}.{envs.add()}"}
        return add
    n = voice_of(cmd.id)
    if n is None or n not in envs:
        return Refusal(NO_NODE, f"there is no envelope {cmd.id} on {words}")
    if n in LANE_ENVS:
        return Refusal(REFUSED, LANE_ENV_KEPT.format(label=f"env {n}"))

    def remove() -> dict[str, Any]:
        if not envs.remove(n):
            raise RuntimeError(f"envelope {n} was not removed")
        return {"verb": cmd.verb, "id": cmd.id}
    return remove
