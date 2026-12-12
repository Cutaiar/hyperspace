"""Pictures by name, and the effect files a client can add.

A client asks for a picture by its kind and its id, never for a renderer's
object. In process the answer is the texture's handle on the render context,
which the panel's context shares, so the panel draws it as it is; a transport
across processes would answer the same question with a surface or a stream.

- ``effect`` (`EFFECT_W` × `EFFECT_H`): effect file `id`'s tile in the
  picker, the test card through the effect at its defaults
  (`previews.EffectPreviews`): its still, or with `at` (seconds, any clock)
  its loop's frame at that time once the loop is whole. The previews are the
  same pictures on every deck, made by the first deck's renderer at its
  frame's end, only those asked for (`ask`) since its last frame.
- ``channel``: media channel `id`'s picture as the client's deck's renderer
  read it this frame, with its size; asked for each frame it is shown,
  by the ``panel`` role alone.
- ``thumb``: source `id`'s thumbnail from the media folder, with its size;
  each asked for is made and handed to the renderer, inside a budget
  (`media`); the ``panel`` role's alone, as the folder is.

`effects(surface, by, query)` is what the effect picker lists: every effect
file the client's deck's graph can add, each with the show's label, tip,
family and whether it reads an aux picture, grouped by family and answering
`query` (`previews.families`), and the one Enter takes.

Imports `previews` and the package's `media`; the surface is duck-typed."""

from __future__ import annotations

from collections.abc import Iterable
from types import SimpleNamespace
from typing import Any

from .. import previews
from . import media
from .clients import PANEL
from .refusal import BAD_COMMAND, REFUSED, ROLE, Refusal

EFFECT, CHANNEL, THUMB = "effect", "channel", "thumb"
KINDS = (EFFECT, CHANNEL, THUMB)
EFFECT_W, EFFECT_H = previews.PREVIEW_W, previews.PREVIEW_H


def _cache(surface: Any) -> Any:
    """The effect previews (`Renderer.effect_previews`), made on first ask; None headless."""
    for deck in ([surface.deck] if surface.meta is None else list(surface.meta.decks)):
        made = getattr(getattr(deck, "renderer", None), "effect_previews", None)
        if callable(made):
            return made()
    return None


def _kind(kind: Any) -> Refusal | None:
    if kind not in KINDS:
        return Refusal(BAD_COMMAND, f"no picture kind {kind!r}: the kinds are {', '.join(KINDS)}")
    return None


def _panel(by: Any, kind: str) -> Refusal | None:
    """A ``channel`` or ``thumb`` ask, and a thumbnail, are the ``panel`` role's."""
    if by.role != PANEL:
        return Refusal(ROLE, f"a {by.role} client may not ask for {kind} pictures")
    return None


def picture(surface: Any, by: Any, kind: str, pid: str,
            at: float | None = None) -> dict[str, Any] | None | Refusal:
    """Picture `pid` of `kind`: its texture's handle (``glo``) and the corners
    of its cell (``uv0``, ``uv1``), and for a channel or a thumbnail its
    ``size``; None while it is not made yet."""
    if (why := _kind(kind)) is not None:
        return why
    if kind == CHANNEL:
        return media.channel_picture(surface, by, pid)
    if kind == THUMB:
        return _panel(by, kind) or media.thumb_picture(surface, by, pid)
    cache = _cache(surface)
    got = cache.picture(pid, at) if cache is not None else None
    if got is None:
        return None
    tex, uv0, uv1 = got
    return {"glo": int(tex.glo), "uv0": tuple(uv0), "uv1": tuple(uv1)}


def ask(surface: Any, by: Any, kind: str, ids: Iterable[str], play: str | None = None) -> Refusal | None:
    """The client shows these pictures of `kind` this frame, and plays `play`'s
    loop: what the renderer makes next, inside its budget."""
    if (why := _kind(kind)) is not None:
        return why
    if kind in (CHANNEL, THUMB) and (why := _panel(by, kind)) is not None:
        return why
    if kind == CHANNEL:
        media.ask_channels(surface, by, ids)
        return None
    if kind == THUMB:
        media.ask_thumbs(surface, by, ids)
        return None
    cache = _cache(surface)
    if cache is not None:
        cache.want(list(ids), loop=play)
    return None


def _specs(deck: Any) -> list[Any]:
    """An effect spec per file the deck's graph can add: the show's own, or
    with none its name as its label."""
    gs = getattr(getattr(deck, "loaded_patch", None), "graph", None)
    files = sorted(gs.files()) if gs is not None and hasattr(gs, "files") else []
    known = getattr(getattr(gs, "fx", None), "files", None) or {}
    return [known.get(f) or SimpleNamespace(name=f, label=f, tip="", order=50, family="")
            for f in files]


def effects(surface: Any, by: Any, query: str = "") -> dict[str, Any] | Refusal:
    """The effect files `by`'s deck can add, by family, those answering `query`:
    ``families``, a list of (family, its files), each file its ``name``,
    ``label``, ``tip`` and ``aux``; and ``first``, the file Enter takes (the
    first whose label answers the search, else the first listed; None for none)."""
    if not isinstance(query, str):
        return Refusal(BAD_COMMAND, "an effects read's search is words")
    deck = surface.deck_of(by)
    if getattr(getattr(deck, "loaded_patch", None), "graph", None) is None:
        return Refusal(REFUSED, "no patch is loaded")
    groups = previews.families(_specs(deck), query)
    out = [(family, [{"name": s.name, "label": s.label, "tip": getattr(s, "tip", ""),
                      "aux": bool(getattr(s, "aux", False))} for s in group])
           for family, group in groups]
    tiles = [s for _, group in groups for s in group]
    named = [s for s in tiles if previews.matches(SimpleNamespace(label=s.label), query)]
    return {"families": out, "first": (named or tiles)[0].name if tiles else None}
