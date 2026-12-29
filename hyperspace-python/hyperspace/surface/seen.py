"""What a person reads off the screen, as data for the command line's probe
(`hyperspace probe`): the frame times and the GPU cost of each node as SYSTEM
shows them, and the state the owner reads by eye.

`read(surface, by, parts, undo_stacks)` answers the parts asked for, each
under its own key:

- ``frames``: the control loop's recent frame times (`status.frames`, the
  ring behind SYSTEM's frame-time card): ``ms`` oldest first, ``mean_ms``,
  ``sd_ms``, ``worst_ms``, ``span_s`` and ``fps``; None with no ring.
- ``passes``: one dict a deck (`status.gpu_rows`, the rows behind SYSTEM's GPU
  cards): ``deck``, ``on_air``, ``ms`` (each node's rolling median over the
  last 60 frames, GPU time), ``note``, ``draws`` and ``errors``; ``owner``,
  which node a pass timed under a name of its own belongs to
  (`costs.read`), for the deck `by` is on.
- ``state``: ``decks`` (each deck's name, whether it is on air, whether `by` is
  on it and the patch it last loaded or saved), ``devices`` (`status.device_rows`),
  ``desk`` (the desk's last presses, newest first, `status.desk_log_rows`, and
  ``wall``, the clock their ``when`` is read on), ``undo`` (the depth of each
  stack: its ``undo`` and ``redo`` steps), ``people`` (what each people
  tracker holds now: ``found`` the people kept, ``rate``, ``said``) and
  ``analyzers`` (each listed analyzer's ``id``, ``label``, ``source``, ``live``
  and its band ``levels`` 0 to 1 as the routes read them, ``peak`` the largest).
- ``stages``: the GPU layer's accounting of the engine's frames
  (`gpu.Stages.read`): each stage's p50, p99, worst and budget, the frames',
  the pressure, the newest hitches (`HITCH_ROWS`), the deferred work's counts;
  None with no layer.

Every part is a copy of what the app already keeps and is read only when asked:
nothing is measured, and nothing on the frame writes to it. A part nothing
backs is None (``frames``, no ring) or empty. Duck-typed."""

from __future__ import annotations

import time
from typing import Any

from .. import undo
from . import onair, status
from .media import handle

PARTS = ("frames", "passes", "state", "stages")
HITCH_ROWS = 20          # hitch rows a `stages` read gives, newest last
LEVEL_DIGITS = 3


def read(surface: Any, by: Any, parts: Any) -> dict[str, Any]:
    """The `parts` asked of client `by`'s deck (see the module); a name that is
    no part raises ValueError."""
    asked = list(parts)
    bad = [p for p in asked if p not in PARTS]
    if bad:
        raise ValueError(f"probe reads {', '.join(PARTS)}, not {bad[0]!r}")
    deck = surface.deck_of(by)
    out: dict[str, Any] = {}
    if "frames" in asked:
        out["frames"] = status.frames(handle(surface, deck, "frames"))
    if "passes" in asked:
        out["passes"] = _passes(surface, deck)
    if "state" in asked:
        out["state"] = _state(surface, by, deck)
    if "stages" in asked:
        out["stages"] = _stages(getattr(surface, "gpu", None))
    return out


def _stages(g: Any) -> dict[str, Any] | None:
    """The GPU layer's frame accounting (`gpu.Stages.read`) and its newest
    hitches, each its ms, its stages' ms and the stages over budget; None with
    no layer."""
    if g is None:
        return None
    st = g.stages
    out = st.read()
    out["hitch_rows"] = [{"at": round(r.at, 3), "ms": round(r.ms, 3),
                          "stages": {n: round(v, 3) for n, v in r.stages.items()},
                          "over": list(r.over)} for r in list(st.hitches)[-HITCH_ROWS:]]
    out["deferred"] = {"waiting": len(g.deferred), "ran": g.deferred.ran,
                       "put_off": g.deferred.put_off, "errors": g.deferred.errors}
    return out


def _passes(surface: Any, deck: Any) -> dict[str, Any]:  # DEBT: probe-no-cpu-per-pass
    rows = status.gpu_rows(handle(surface, deck, "fade"), getattr(deck, "renderer", None))
    stats = getattr(getattr(deck, "renderer", None), "stats", None) or {}
    return {"decks": rows, "owner": dict(stats.get("gpu_owner") or {})}


def _decks(surface: Any, by: Any) -> list[dict[str, Any]]:
    meta = onair.meta_of(surface, by)
    mine = onair.mine(surface, by)
    decks = list(getattr(meta, "decks", None) or ()) or [surface.deck_of(by)]
    out = []
    for d in decks:
        landing = getattr(getattr(d, "loaded_patch", None), "landing", None)
        out.append({"deck": surface.words(d), "on_air": meta is None or d is meta.on_air,
                    "yours": d is mine,
                    "patch": landing[0] if isinstance(landing, tuple) and landing else None})
    return out


def _depth(stack: Any) -> dict[str, int] | None:
    return None if stack is None else {"undo": len(stack.stack), "redo": len(stack.redos)}


def _people(registry: Any) -> list[dict[str, Any]]:
    return [{"role": str(d.role), "found": len(getattr(d.people_tracker, "people", ()) or ()),
             "rate": float(d.people_tracker.rate), "said": str(
                 d.people_tracker.error or d.people_tracker.said or "")}
            for d in getattr(registry, "devices", ()) if getattr(d, "people_tracker", None) is not None]


def _levels(audio: Any) -> list[dict[str, Any]]:
    out = []
    for lst in (audio.listed() if hasattr(audio, "listed") else ()):
        lanes = audio.lanes_of(f"lane@{lst.id}")
        levels = [] if lanes is None else [round(float(v), LEVEL_DIGITS) for v in lanes]
        out.append({"id": lst.id, "label": lst.label, "source": lst.source, "live": bool(lst.live),
                    "levels": levels, "peak": max(levels, default=0.0)})
    return out


def _state(surface: Any, by: Any, deck: Any) -> dict[str, Any]:
    registry = surface._held(deck)[1]
    if not hasattr(registry, "lines"):
        registry = None
    return {
        "decks": _decks(surface, by),
        "devices": [] if registry is None else status.device_rows(registry),
        "desk": {"rows": status.desk_log_rows(status.midi_of(deck, registry)),
                 "wall": time.strftime("%H:%M:%S")},
        "undo": {"deck": _depth(surface._stack(deck, "deck")),
                 "meta": _depth(undo.meta_stack())},
        "people": [] if registry is None else _people(registry),
        "analyzers": _levels(surface._audio(deck)),
    }
