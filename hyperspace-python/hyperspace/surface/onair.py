"""The two decks as a client sees them, and the crossfader's verbs.

**Read** (`decks`), as data, None with no meta controller:

- ``decks``: deck 1 and deck 2, each its ``name`` as the panel says it
  ("deck 1"), whether it is ``on_air`` and whether it is the client's own
  (``yours``: the deck its pointer is on);
- ``fading``: a timed crossfade runs (`MetaController.timed`);
- ``copy``: why "copy on air to off air" may not run now, in the meta
  controller's words (`MetaController.bars_copy`), None while it may.

**Verbs**, each a batch of its own, the ``panel`` role's alone:

- ``crossfade``, named by no id: the fader runs to the end of the deck off
  air over ``output.xfade_s`` (`MetaController.crossfade`); asked again while
  one runs, nothing. No undo step.
- ``copy_on_air``, named by no id: the deck on air's look onto the deck off
  air (`MetaController.copy_on_air`), one step on the off-air deck's stack
  labelled ``<client>: copy <look> from on air`` (none onto an empty deck).
  Refused in the meta controller's words while the deck off air is in the
  picture, at the check and again as it lands. Its result says what it did
  (``said``) and the ids the look names that the deck lacks (``missing``); a
  copy barred as it lands, or that raises, is said there too (``copied``
  false), what a raising one landed before staying in its step.
- ``point``: the client's own deck pointer to deck `id` (``1`` or ``2``). The
  panel's pointer is the meta controller's (`MetaController.point_panel`:
  the library, Learn and the undo the panel reaches go with it); another
  client's is its own. No undo step.

`mine(surface, by)` is the deck a client sees and `off_air(surface, by)`
whether that deck is off air, for the other reads.

The meta controller is duck-typed; on a surface of one deck it is that
deck's own (`Surface._held`)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..pointer import deck_number
from .commands import Command
from .refusal import BAD_VALUE, NO_PLAYERS, REFUSED, Refusal

VERBS = ("crossfade", "copy_on_air", "point")
NO_META = "no decks here: this engine has no meta controller"

Landing = Callable[[], dict[str, Any]]


def meta_of(surface: Any, by: Any) -> Any:
    """The meta controller the app handed over, else the client's deck's own; None for none."""
    if surface.meta is not None:
        return surface.meta
    return getattr(surface.deck_of(by), "meta", None)


def mine(surface: Any, by: Any) -> Any:
    """The deck client `by` sees: its pointer's, else the panel's (a surface of one deck)."""
    meta = meta_of(surface, by)
    pointer = getattr(by, "pointer", None)
    if pointer is not None or meta is None:
        return surface.deck_of(by)
    return meta.panel


def off_air(surface: Any, by: Any) -> bool:
    """Is the deck client `by` sees off air? False with no meta controller."""
    meta = meta_of(surface, by)
    return meta is not None and mine(surface, by) is not meta.on_air


def decks(surface: Any, by: Any) -> dict[str, Any] | None:
    """The two decks as client `by` sees them (see the module)."""
    meta = meta_of(surface, by)
    if meta is None:
        return None
    on, yours = meta.on_air, mine(surface, by)
    return {"decks": [{"name": meta.deck_name(d), "on_air": d is on, "yours": d is yours}
                      for d in meta.decks],
            "fading": getattr(meta, "timed", None) is not None,
            "copy": meta.bars_copy()}


def check(surface: Any, c: Any, cmd: Command) -> Landing | Refusal:
    """`cmd`, one of `VERBS`, checked: its landing, or why not."""
    meta = meta_of(surface, c)
    if meta is None:
        return Refusal(NO_PLAYERS, NO_META)
    if cmd.verb == "crossfade":
        return lambda: (meta.crossfade(), {"fading": getattr(meta, "timed", None) is not None})[1]
    if cmd.verb == "copy_on_air":
        why = meta.bars_copy()
        if why is not None:
            return Refusal(REFUSED, why)
        return lambda: _copied(meta, c.id)
    try:
        n = int(cmd.id)
    except ValueError:
        n = 0
    if n not in (1, 2):
        return Refusal(BAD_VALUE, f"point: a deck is 1 or 2, not {cmd.id!r}")
    deck = meta.decks[n - 1]
    return lambda: _pointed(meta, c, deck)


def _copied(meta: Any, cid: str) -> dict[str, Any]:
    why = meta.bars_copy()        # (asked again: a fade may have reached the middle since the check)
    if why is not None:
        return {"copied": False, "said": why, "missing": []}
    src, dst = meta.on_air, meta.off_air
    name = src.loaded_patch.current
    look = name or "the look"
    try:
        missing = list(meta.copy_on_air(label=f"{cid}: copy {name or 'untitled'} from on air"))
    except Exception as e:  # noqa: BLE001 — a copy that raises is said, never the frame's end
        return {"copied": False, "said": f"not copied: {type(e).__name__}: {e}"[:160], "missing": []}
    words = f"copied {look} from {meta.words(src)} to {meta.words(dst)}"
    return {"copied": True, "said": words, "missing": missing}


def _pointed(meta: Any, c: Any, deck: Any) -> dict[str, Any]:
    pointer = getattr(c, "pointer", None)
    if pointer is None or pointer is getattr(meta, "panel_pointer", None):
        meta.point_panel(deck)
    else:
        pointer.deck = deck
    return {"deck": deck_number(meta.decks, deck)}
