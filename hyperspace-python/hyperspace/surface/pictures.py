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
- ``swatch`` (`SWATCH_W` square): ``<node>:<mode>``, what face 0 shows of
  pattern node `node` in mode `mode` on its inputs as they are now, drawn
  by the client's deck's renderer (`Renderer.want_swatches`), one mode a
  frame, while asked for in the last `render.SWATCH_HOLD` frames: of one
  node at a time, the last asked for. GL's way up, so its cell's corners
  are its rows flipped.

- ``glyph`` (`glyphs.CELL` square): shape `id`'s wireframe glyph (its
  catalog index, in digits), white on clear, for the shape map
  (`glyphs.ShapeGlyphs`): one atlas for the whole catalog, the same on
  every deck, drawn off the render thread after the first ask and uploaded
  by the first deck's renderer at a frame's end.

`render_error(surface, by, part)` is why a part of the client's deck's
renderer draws its last good version: ``pattern``, the patterns' shader
that does not compile, in its words; "" while it does. ``ghost:<node>``,
why hands node `node`'s ghost could not build or draw, as the ghost says
it (`ghost.Ghost.error`); "" while it draws or is not made.
- ``channel``: media channel `id`'s picture as the client's deck's renderer
  read it this frame, with its size; asked for each frame it is shown,
  by the ``panel`` role alone.
- ``thumb``: source `id`'s thumbnail from the media folder, with its size;
  each asked for is made and handed to the renderer, inside a budget
  (`media`); the ``panel`` role's alone, as the folder is.

- ``patch`` (`outputs.SHOT_PX` on its long side): loadable patch `id`'s
  thumbnail, the picture beside its file, by the name the library lists it
  by (`patchpics`); None for a patch with none, or one that will not
  decode. The ``panel`` role's alone, as the library's files are.

`effects(surface, by, query)` is what the effect picker lists: every effect
file the client's deck's graph can add, each with the show's label, tip,
family and whether it reads an aux picture, grouped by family and answering
`query` (`previews.families`), and the one Enter takes.

Imports `previews` and the package's `media` and `patchpics`; the surface is duck-typed
(the glyph cache too: `glyphs` is the renderer's to import)."""

from __future__ import annotations

from collections.abc import Iterable
from types import SimpleNamespace
from typing import Any

from .. import previews
from ..render import SWATCH
from . import media, patchpics
from .clients import PANEL
from .refusal import BAD_COMMAND, REFUSED, ROLE, Refusal

EFFECT, SWATCH_KIND, CHANNEL, THUMB, GLYPH = "effect", "swatch", "channel", "thumb", "glyph"
PATCH = "patch"
KINDS = (EFFECT, SWATCH_KIND, CHANNEL, THUMB, GLYPH, PATCH)
EFFECT_W, EFFECT_H = previews.PREVIEW_W, previews.PREVIEW_H
SWATCH_W = SWATCH
PARTS = ("pattern",)      # the renderer's parts `render_error` speaks for
GHOST = "ghost:"          # …and a hands node's ghost, by its node: ``ghost:hands.1``


def _cache(surface: Any, maker: str = "effect_previews") -> Any:
    """The first deck's renderer's picture cache `maker` (`Renderer.effect_previews`,
    `Renderer.shape_glyphs`), made on first ask; None headless."""
    for deck in ([surface.deck] if surface.meta is None else list(surface.meta.decks)):
        made = getattr(getattr(deck, "renderer", None), maker, None)
        if callable(made):
            return made()
    return None


def _glyph(surface: Any, pid: str) -> dict[str, Any] | None:
    cache = _cache(surface, "shape_glyphs")
    got = cache.picture(int(pid)) if cache is not None and pid.isdecimal() else None
    if got is None:
        return None
    tex, uv0, uv1 = got
    return {"glo": int(tex.glo), "uv0": tuple(uv0), "uv1": tuple(uv1)}


def _kind(kind: Any) -> Refusal | None:
    if kind not in KINDS:
        return Refusal(BAD_COMMAND, f"no picture kind {kind!r}: the kinds are {', '.join(KINDS)}")
    return None


def _panel(by: Any, kind: str) -> Refusal | None:
    """A ``channel``, ``thumb`` or ``patch`` ask, and its picture, are the ``panel`` role's."""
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
    if kind == SWATCH_KIND:
        return _swatch(surface, by, pid)
    if kind == CHANNEL:
        return media.channel_picture(surface, by, pid)
    if kind == THUMB:
        return _panel(by, kind) or media.thumb_picture(surface, by, pid)
    if kind == GLYPH:
        return _glyph(surface, pid)
    if kind == PATCH:
        return _panel(by, kind) or patchpics.picture(surface, by, pid)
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
    if kind in (CHANNEL, THUMB, PATCH) and (why := _panel(by, kind)) is not None:
        return why
    if kind == PATCH:
        patchpics.ask(surface, by, ids)
        return None
    if kind == CHANNEL:
        media.ask_channels(surface, by, ids)
        return None
    if kind == THUMB:
        media.ask_thumbs(surface, by, ids)
        return None
    if kind == GLYPH:
        cache = _cache(surface, "shape_glyphs")
        if cache is not None:
            cache.want()
        return None
    if kind == SWATCH_KIND:
        want = getattr(_renderer(surface, by), "want_swatches", None)
        for node in dict.fromkeys(_node_mode(pid)[0] for pid in ids):
            if want is not None and node:
                want(node)
        return None
    cache = _cache(surface)
    if cache is not None:
        cache.want(list(ids), loop=play)
    return None


def _renderer(surface: Any, by: Any) -> Any:
    return getattr(surface.deck_of(by), "renderer", None)


def _node_mode(pid: str) -> tuple[str, int]:
    """A swatch's id taken apart: (its node, its mode); mode −1 for none."""
    node, _, mode = pid.rpartition(":")
    return node, int(mode) if mode.isdecimal() else -1


def _swatch(surface: Any, by: Any, pid: str) -> dict[str, Any] | None:
    """Swatch `pid` (``<node>:<mode>``) while its node's swatches are the ones drawn."""
    node, mode = _node_mode(pid)
    rend = _renderer(surface, by)
    get = getattr(rend, "swatch", None)
    if get is None or mode < 0 or not node:
        return None
    tex = get(mode, node)
    if tex is None:
        return None
    return {"glo": int(tex.glo), "uv0": (0.0, 1.0), "uv1": (1.0, 0.0)}


def render_error(surface: Any, by: Any, part: str) -> str | Refusal:
    """Why `part` of client `by`'s deck's renderer draws its last good
    version, in the renderer's words on one line; "" while nothing is wrong
    or with no renderer. A ghost's (`GHOST`) is its own words, whole."""
    if isinstance(part, str) and part.startswith(GHOST):
        made = getattr(_renderer(surface, by), "made_ghosts", None)
        ghosts = made() if callable(made) else None
        gh = ghosts.get(part[len(GHOST):]) if isinstance(ghosts, dict) else None
        return str(getattr(gh, "error", "") or "")
    if part not in PARTS:
        return Refusal(BAD_COMMAND, f"no renderer part {part!r}: the parts are "
                                    f"{', '.join(PARTS)} and {GHOST}<node>")
    words = getattr(_renderer(surface, by), f"{part}_error", "") or ""
    return " ".join(str(words).split())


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
