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

- ``pick`` (`pickpics.CELL_W` × `pickpics.CELL_H`): ``<effect file>.<key>:<choice>``, what
  a choice of an effect's param looks like (the Mandelbrot's dive points), a cell of an
  image shipped with the app (`pickpics`), the same on every deck, decoded off the
  render thread after the first ask.

`render_error(surface, by, part)` is why a part of the client's deck's
renderer draws its last good version: ``pattern``, the patterns' shader
that does not compile, in its words; "" while it does. ``ghost:<node>``,
why hands node `node`'s ghost could not build or draw, as the ghost says
it (`ghost.Ghost.error`); "" while it draws or is not made.
- ``wire``: shape node `id`'s wireframe, its edges alone, drawn by the
  client's deck's renderer at the end of each frame while asked for
  (`Renderer.want_wire`), into a square of ``<node>:<px>``'s framebuffer
  pixels; once no client has asked for a while its texture is freed. GL's
  way up, as a swatch is.
- ``channel``: media channel `id`'s picture as the client's deck's renderer
  read it this frame, with its size; asked for each frame it is shown,
  by the ``panel`` role alone.
- ``thumb``: source `id`'s thumbnail from the media folder, with its size;
  each asked for is made and handed to the renderer, inside a budget
  (`media`); the ``panel`` role's alone, as the folder is.
- ``node``: GRAPH's thumbnail of render node `id` (a canvas node's picture,
  `graph.picture_of`) as the client's deck's renderer last copied it
  (`outputs.PreviewTextures`): its texture's handle (0 while it has none),
  its ``size``, the size of the picture it was copied from (``made_from``)
  and its ``shade`` (1 fresh, dimmed while late, 0 black: what the client
  multiplies it by); None while the renderer knows nothing of it. Asked
  with a mapping of names to how each picture is found (`graphview.THUMBS`),
  or names (each ``picture``); one not asked for a second is let go.
- ``hue``: the dominant ``hue`` of node picture `id` ((hue, strength),
  `outputs.dominant_hue`) as last read; asked with any names, the renderer
  reads the hues, one a frame, and asked with none it stops.
- ``canvas``: the pictures the GRAPH canvas draws behind and over its nodes
  (`outputs.Preview`, the panel window's): ``backdrop``, what lies behind
  the canvas (the Canvas node's own picture, output 1's, or off air the
  client's deck's); ``output``, the client's deck's output 1 as the canvas's
  output 1 node shows it (None off air while the backdrop is the Canvas
  node's own); ``on_air``, what the room sees, the inset off air. Each with
  its ``size``; asked for each frame it is drawn.

``node``, ``hue`` and ``canvas`` are the ``panel`` role's alone: their
textures are the panel window's. `thumbnails(surface, by)` is what the
renderer's thumbnails cost the last frame: ``copied``, ``repainted`` (a
node painted again at the frame's size for its picture) and ``kept``;
None with no thumbnails.

- ``patch`` (`outputs.SHOT_PX` on its long side): loadable patch `id`'s
  thumbnail, the picture beside its file, by the name the library lists it
  by (`patchpics`); None for a patch with none, or one that will not
  decode. The ``panel`` role's alone, as the library's files are.

`share(surface, by, kind, pid, ids)` is a picture handed to a client in
another process, which cannot sample the render context's textures: the
name of the server it is published under, which the client reads from the
GPU (`media.shared`, Syphon on macOS), its ``size`` and its ``frame``, the
pictures published so far. The answer also gives ``transport``, ``hold``
(an ask keeps the picture published this many seconds: a client asks again
before that) and ``error`` while the server failed. Any role may ask:

- ``output`` ``1``: output 1's picture, what the room sees.
- ``node``, with ``ids`` the client's deck's render nodes (at most
  `media.shared.CELLS`): their thumbnails as one atlas, each node's place in
  it under ``cells`` (``rect``, ``uv0``, ``uv1``, ``shade``), at most
  `media.shared.NODES_HZ` a second. A node gets its cell once its thumbnail
  is first copied; a name with no picture (a text node, an id the graph
  lacks) gets none. ``ids`` may instead map each thumbnail's name (a
  ``node`` picture's id) to how it is found (`graphview.THUMBS`, the test
  card's `graphmodel.CARD_PIC`, `UNWIRED_PIC`), as a ``node`` ask does.
  More than `media.shared.CELLS` pictures are asked a page at a time:
  ``page`` (from 0, below `media.shared.PAGES`) is an atlas of its own.
- ``effect``, with ``ids`` effect files: their picker tiles as one atlas,
  as ``node``'s, each its still, and file `pid` (when given) its loop's
  frame at the time it is drawn once the loop is whole.
- ``thumb``, with ``ids`` media sources: their media folder thumbnails as
  one atlas, as ``node``'s. The ``panel`` role's alone.
- ``swatch``, with ``ids`` swatches (``<node>:<mode>``): one pattern node's
  swatches as one atlas, as ``node``'s, drawn while it is held.
- ``patch``, with ``ids`` loadable patches: their thumbnails as one atlas,
  as ``node``'s. The ``panel`` role's alone.
- ``wire`` ``<node>:<px>``: shape node `node`'s wireframe in a `px` square,
  drawn and published each frame while held, one a deck (the last asked,
  as the renderer draws one); ``uv0`` and ``uv1`` are its
  picture's corners in what is published, as for every whole picture.
- ``channel`` `id`: media channel `id`'s picture as the client's deck's
  renderer read it, published each frame while held. The ``panel`` role's
  alone.
- ``canvas`` ``backdrop``, ``output`` or ``on_air``: the GRAPH canvas's
  picture of that name as `picture`'s ``canvas`` resolves it. Where it is
  output 1's picture the answer is output 1's (``output`` ``1``); the
  Canvas node's own picture, or off air the deck's, is published from the
  panel window's `outputs.Preview` while held; with none (``output`` off
  air while the Canvas node's picture is the backdrop) ``server`` is None.
  The ``panel`` role's alone. A client asks again often, as which picture
  it is follows the decks.

A ``glyph`` or a ``pick`` is no shared picture: the client draws the catalog's glyphs
itself (`glyphs.ShapeGlyphs` in its own context) and reads the choices' images
itself (`pickpics.PickPictures`), by their ids.
- ``graph``: whether the engine reads ``panel:graph`` from this panel now
  (``wanted``) and the name it reads it under (``server``): a panel in
  another process publishes its GRAPH canvas there while it is wanted. One
  panel at a time is the canvas, the first to ask; the ``panel`` role's
  alone. An engine whose ``panel:graph`` is not read from another process
  (`Surface.panel_graph` has no ``remote``) answers ``wanted`` false.

An engine with no publisher for these (the app makes one on macOS) refuses.

`effects(surface, by, query)` is what the effect picker lists: every effect
file the client's deck's graph can add, each with its spec's label, tip,
family and whether it reads an aux picture, grouped by family and answering
`query` (`previews.families`), and the one Enter takes.

Imports `previews`, `graph`, `graphview`, `media.shared` and the package's `media`, `onair` and `patchpics`; the surface is duck-typed
(the glyph cache too: `glyphs` is the renderer's to import)."""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from types import SimpleNamespace
from typing import Any

from .. import graph as rgraph
from .. import graphview, previews
from ..media import shared as shared_pictures
from ..render import SWATCH
from . import media, onair, patchpics
from .clients import PANEL
from .refusal import BAD_COMMAND, REFUSED, ROLE, Refusal

EFFECT, SWATCH_KIND, CHANNEL, THUMB, GLYPH, WIRE = "effect", "swatch", "channel", "thumb", "glyph", "wire"
PICK = "pick"
NODE, HUE, CANVAS = "node", "hue", "canvas"
PATCH = "patch"
KINDS = (EFFECT, SWATCH_KIND, CHANNEL, THUMB, GLYPH, PICK, WIRE, NODE, HUE, CANVAS, PATCH)
PANEL_KINDS = (CHANNEL, THUMB, NODE, HUE, CANVAS, PATCH)       # the ``panel`` role's alone
BACKDROP, OUTPUT, ON_AIR = "backdrop", "output", "on_air"
CANVAS_IDS = (BACKDROP, OUTPUT, ON_AIR)
GL_UP = ([0.0, 1.0], [1.0, 0.0])        # a texture's cell, GL's rows bottom first
EFFECT_W, EFFECT_H = previews.PREVIEW_W, previews.PREVIEW_H
SWATCH_W = SWATCH
OUTPUT = "output"
GRAPH = "graph"
# the kinds `share` hands another process; a glyph is drawn by the client itself
SHARED = (OUTPUT, NODE, EFFECT, THUMB, SWATCH_KIND, PATCH, CANVAS, WIRE, CHANNEL, GRAPH)
SHARED_PANEL = (THUMB, PATCH, CANVAS, CHANNEL, GRAPH)            # the ``panel`` role's alone
ATLAS_OF = {NODE: shared_pictures.NODES, EFFECT: shared_pictures.EFFECTS, THUMB: shared_pictures.THUMBS,
            SWATCH_KIND: shared_pictures.SWATCHES, PATCH: shared_pictures.PATCHES}
NOUNS = {NODE: "node", EFFECT: "effect file", THUMB: "media source", SWATCH_KIND: "swatch",
         PATCH: "patch"}     # what an atlas's ids name
NO_SHARING = ("this engine shares no pictures with other processes: it has no publisher "
              "for them (Syphon, on macOS)")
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
    return _cell(cache.picture(int(pid)) if cache is not None and pid.isdecimal() else None)


def _cell(got: Any) -> dict[str, Any] | None:
    """A cache's (texture, uv0, uv1) as `picture` answers it."""
    if got is None:
        return None
    tex, uv0, uv1 = got
    return {"glo": int(tex.glo), "uv0": tuple(uv0), "uv1": tuple(uv1)}


def _kind(kind: Any) -> Refusal | None:
    if kind not in KINDS:
        return Refusal(BAD_COMMAND, f"no picture kind {kind!r}: the kinds are {', '.join(KINDS)}")
    return None


def _panel(by: Any, kind: str) -> Refusal | None:
    """A ``channel``, ``thumb``, ``patch``, ``node``, ``hue`` or ``canvas`` picture is the ``panel`` role's."""
    if by.role != PANEL:
        return Refusal(ROLE, f"a {by.role} client may not ask for {kind} pictures")
    return None


def picture(surface: Any, by: Any, kind: str, pid: str,
            at: float | None = None) -> dict[str, Any] | None | Refusal:
    """Picture `pid` of `kind`: its texture's handle (``glo``) and the corners
    of its cell (``uv0``, ``uv1``), and for a channel, a thumbnail, a node
    or a canvas picture its ``size`` (a node's more, and a hue its hue: see
    the module); None while it is not made yet."""
    if (why := _kind(kind)) is not None:
        return why
    if kind == SWATCH_KIND:
        return _swatch(surface, by, pid)
    if kind == WIRE:
        return _wire(surface, by, pid)
    if kind == CHANNEL:
        return media.channel_picture(surface, by, pid)
    if kind == THUMB:
        return _panel(by, kind) or media.thumb_picture(surface, by, pid)
    if kind == GLYPH:
        return _glyph(surface, pid)
    if kind == PICK:
        cache = _cache(surface, "pick_pictures")
        return None if cache is None else _cell(cache.picture(pid))
    if kind in (NODE, HUE, CANVAS) and (why := _panel(by, kind)) is not None:
        return why
    if kind == NODE:
        return _node(surface, by, pid)
    if kind == HUE:
        hue = getattr(_thumbs(surface, by), "hue", None)
        got = hue(pid) if hue is not None else None
        return None if got is None else {"hue": tuple(got)}
    if kind == CANVAS:
        return _canvas(surface, by, pid)
    if kind == PATCH:
        return _panel(by, kind) or patchpics.picture(surface, by, pid)
    cache = _cache(surface)
    return _cell(cache.picture(pid, at) if cache is not None else None)


def share(surface: Any, by: Any, kind: Any, pid: Any = "",
          ids: Any = None, page: Any = 0) -> dict[str, Any] | Refusal:
    """Picture `pid` of `kind`, or for an atlas the pictures `ids` on its
    page `page`, published for a client in another process while it asks
    (the module's ``share``)."""
    if kind not in SHARED:
        return Refusal(BAD_COMMAND, f"no shared picture kind {kind!r}: they are {', '.join(SHARED)}")
    pics = getattr(surface, "shared", None)
    if pics is None:
        return Refusal(REFUSED, NO_SHARING)
    if kind in SHARED_PANEL and (why := _panel(by, kind)) is not None:
        return why
    if not isinstance(pid, str):
        return Refusal(BAD_COMMAND, "a shared picture's id is words")
    if kind == OUTPUT:
        if pid != "1":
            return Refusal(BAD_COMMAND, f"output {pid!r} is not shared: output 1's is")
        return pics.ask_onair(by.id)
    if kind == GRAPH:
        reads = getattr(surface, "panel_graph", None)
        read = reads is not None and getattr(reads, "remote", None) is not None and reads.wanted()
        return pics.ask_graph(by.id, bool(read))
    if kind in (CANVAS, WIRE, CHANNEL):
        return _share_whole(surface, by, pics, kind, pid)
    if isinstance(ids, Mapping) and kind == NODE:
        if not all(isinstance(k, str) and isinstance(v, str) and v for k, v in ids.items()):
            return Refusal(BAD_COMMAND, "a node picture's mapping is of thumbnail names to words, "
                                        "how each is found")
        names = list(ids)
    elif isinstance(ids, (list, tuple)) and all(isinstance(i, str) for i in ids):
        names = list(ids)
    else:
        return Refusal(BAD_COMMAND, f"a {kind} picture's ids are a list of {NOUNS[kind]} names")
    if len(names) > shared_pictures.CELLS:
        return Refusal(BAD_COMMAND, f"a {kind} picture names at most {shared_pictures.CELLS} "
                                    f"{NOUNS[kind]}s a page, the atlas's cells")
    if isinstance(page, bool) or not isinstance(page, int) or not 0 <= page < shared_pictures.PAGES:
        return Refusal(BAD_COMMAND, f"an atlas's page is a whole number from 0 to "
                                    f"{shared_pictures.PAGES - 1}")
    key = shared_pictures.atlas_key(ATLAS_OF[kind], surface.deck_number(by), page)
    plain = {name: (name, "") for name in names}
    if kind == EFFECT:
        return pics.ask_atlas(by.id, key, _EffectCells(_cache(surface), pid or None), plain)
    if kind == THUMB:
        return pics.ask_atlas(by.id, key, _ThumbCells(surface, by), plain)
    if kind == SWATCH_KIND:
        return pics.ask_atlas(by.id, key, _SwatchCells(_renderer(surface, by)), plain)
    if kind == PATCH:
        return pics.ask_atlas(by.id, key, _PatchCells(surface, by), plain)
    wants = {}
    for name in names:
        how = ids[name] if isinstance(ids, Mapping) else graphview.thumb_of(name)
        if how is not None:
            wants[name] = (name, how) if isinstance(ids, Mapping) else (rgraph.picture_of(name), how)
    return pics.ask_nodes(by.id, key, surface.deck_of(by), wants)


def _share_whole(surface: Any, by: Any, pics: Any, kind: str, pid: str) -> dict[str, Any] | Refusal:
    """A ``canvas``, ``wire`` or ``channel`` picture shared (the module's ``share``)."""
    deck = surface.deck_number(by)
    if kind == WIRE:
        node, px = _node_mode(pid)
        if not node or px <= 0:
            return Refusal(BAD_COMMAND, f"a wire picture's id is <node>:<px>, not {pid!r}")
        # the renderer draws one wire, the last asked: one picture a deck, its source the last ask's
        return pics.ask_whole(by.id, shared_pictures.whole_key(shared_pictures.WIRE, deck),
                              _WirePicture(_renderer(surface, by), node, px))
    if kind == CHANNEL:
        if not pid:
            return Refusal(BAD_COMMAND, "a channel picture's id is its channel")
        return pics.ask_whole(by.id, shared_pictures.whole_key(shared_pictures.CHANNEL, deck, pid),
                              _ChannelPicture(surface, by, pid))
    if pid not in CANVAS_IDS:
        return Refusal(BAD_COMMAND, f"no canvas picture {pid!r}: they are {', '.join(CANVAS_IDS)}")
    pv = _held(surface, by, "preview")
    own, off = bool(getattr(pv, "own", False)), onair.off_air(surface, by)
    if pid == ON_AIR or not (own or off):
        return pics.ask_onair(by.id)
    if pid == OUTPUT and own:
        return pics.nothing() if off else pics.ask_onair(by.id)
    if pv is None:
        return pics.nothing()
    return pics.ask_whole(by.id, shared_pictures.whole_key(shared_pictures.BACKDROP, deck),
                          _PreviewPicture(pv))


class _WirePicture:
    """Shape node `node`'s wireframe as a whole picture's source (`media.shared`'s
    `Whole`), drawn into a `px` square while asked: a new picture every frame."""

    def __init__(self, renderer: Any, node: str, px: int):
        self.r, self.node, self.px = renderer, node, px

    def want(self) -> None:
        want = getattr(self.r, "want_wire", None)
        if want is not None:
            want(self.px, self.node)

    def get(self) -> Any:
        asked = getattr(self.r, "wire_asked", None)
        tex = self.r.wire_texture() if asked and asked[2] == self.node else None
        return None if tex is None or not getattr(tex, "glo", 0) else (tex, *GL_UP)

    def mark(self) -> Any:
        return None


class _ChannelPicture:
    """Media channel `c`'s picture as its deck's renderer read it, as a whole
    picture's source (`Whole`): read while asked, a new picture every frame."""

    def __init__(self, surface: Any, by: Any, c: str):
        self.surface, self.by, self.c = surface, by, c

    def want(self) -> None:
        media.ask_channels(self.surface, self.by, [self.c])

    def get(self) -> Any:
        r = _renderer(self.surface, self.by)
        shown = r.media_shown(self.c) if r is not None and hasattr(r, "media_shown") else None
        if shown is None:
            return None
        tex, flipped = shown
        return (tex, *media._uv(flipped))

    def mark(self) -> Any:
        return None


class _PreviewPicture:
    """The panel window's backdrop (`outputs.Preview`) as a whole picture's
    source (`Whole`): copied the frame after each it is asked in."""

    def __init__(self, preview: Any):
        self.pv = preview

    def want(self) -> None:
        self.pv.want()

    def get(self) -> Any:
        tex = getattr(self.pv, "tex", None)
        return None if tex is None or not getattr(tex, "glo", 0) else (tex, *GL_UP)

    def mark(self) -> Any:
        return None


class _SwatchCells:
    """A pattern node's swatches as an atlas's source (`media.shared`'s
    `Cells`), each named ``<node>:<mode>``: the node named first is drawn."""

    def __init__(self, renderer: Any):
        self.r = renderer

    def want(self, how: dict[str, str]) -> None:
        want = getattr(self.r, "want_swatches", None)
        node = next((n for n, _ in map(_node_mode, how) if n), None)
        if want is not None and node is not None:
            want(node)

    def get(self, name: str) -> Any:
        node, mode = _node_mode(name)
        get = getattr(self.r, "swatch", None)
        tex = get(mode, node) if get is not None and node and mode >= 0 else None
        return None if tex is None else (tex, *GL_UP)

    def mark(self, name: str) -> Any:
        node, mode = _node_mode(name)
        drawn = getattr(self.r, "swatch_drawn", None)
        return (node, mode, drawn(mode)) if drawn is not None else object()

    def shade(self, name: str) -> float:
        return 1.0


class _PatchCells:
    """The loadable patches' thumbnails as an atlas's source (`Cells`)."""

    def __init__(self, surface: Any, by: Any):
        self.surface, self.by = surface, by

    def want(self, how: dict[str, str]) -> None:
        if how:
            patchpics.ask(self.surface, self.by, list(how))

    def get(self, name: str) -> Any:
        return patchpics.texture(self.surface, self.by, name)

    def mark(self, name: str) -> Any:
        got = self.get(name)
        return None if got is None else int(got[0].glo)

    def shade(self, name: str) -> float:
        return 1.0


class _EffectCells:
    """The effect picker's tiles as an atlas's source (`media.shared`'s
    `Cells`): each file's still, and `play`'s loop frame at `clock`'s time."""

    def __init__(self, cache: Any, play: str | None, clock: Any = time.monotonic):
        self.cache, self.play, self.clock = cache, play, clock

    def want(self, how: dict[str, str]) -> None:
        if self.cache is not None and how:
            self.cache.want(list(how), loop=self.play if self.play in how else None)

    def get(self, name: str) -> Any:
        if self.cache is None:
            return None
        return self.cache.picture(name, self.clock() if name == self.play else None)

    def mark(self, name: str) -> Any:
        got = self.get(name)
        return None if got is None else (int(got[0].glo), tuple(got[1]), tuple(got[2]))

    def shade(self, name: str) -> float:
        return 1.0


class _ThumbCells:
    """The media folder's thumbnails as an atlas's source (`Cells`)."""

    def __init__(self, surface: Any, by: Any):
        self.surface, self.by = surface, by

    def want(self, how: dict[str, str]) -> None:
        if how:
            media.ask_thumbs(self.surface, self.by, list(how))

    def get(self, name: str) -> Any:
        return media.thumb_texture(self.surface, self.by, name)

    def mark(self, name: str) -> Any:
        got = self.get(name)
        return None if got is None else int(got[0].glo)

    def shade(self, name: str) -> float:
        return 1.0


def ask(surface: Any, by: Any, kind: str, ids: Iterable[str] | Mapping[str, str],
        play: str | None = None) -> Refusal | None:
    """The client shows these pictures of `kind` this frame, and plays `play`'s
    loop: what the renderer makes next, inside its budget. A ``node`` ask may
    be a mapping of names to how each is found."""
    if (why := _kind(kind)) is not None:
        return why
    if kind in PANEL_KINDS and (why := _panel(by, kind)) is not None:
        return why
    if kind in (NODE, HUE):
        th = _thumbs(surface, by)
        if th is None:
            return None
        if kind == NODE:
            th.want(dict(ids) if isinstance(ids, Mapping) else list(ids))
        elif any(True for _ in ids):
            th.want_hues()
        else:
            th.stop_hues()
        return None
    if kind == CANVAS:
        for pid in ids:
            pv = _preview(surface, by, pid)
            if pv is not None:
                pv.want()
        return None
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
    if kind == PICK:
        cache = _cache(surface, "pick_pictures")
        if cache is not None:
            cache.want(list(ids))
        return None
    if kind == WIRE:
        want = getattr(_renderer(surface, by), "want_wire", None)
        for node, px in (_node_mode(pid) for pid in ids):
            if want is not None and node and px > 0:
                want(px, node)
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


def _thumbs(surface: Any, by: Any) -> Any:
    """The client's deck's renderer's GRAPH thumbnails (`PreviewTextures`), or None."""
    return getattr(_renderer(surface, by), "thumbs", None)


def _node(surface: Any, by: Any, name: str) -> dict[str, Any] | None:
    """Node picture `name` as the renderer last copied it (the module's ``node``)."""
    th = _thumbs(surface, by)
    if th is None:
        return None
    tex, made_from = th.get(name), th.size_of(name)
    if tex is None and made_from is None:
        return None
    glo = int(getattr(tex, "glo", 0) or 0) if tex is not None else 0
    size = [int(v) for v in tex.size] if tex is not None and glo else None
    return {"glo": glo, "uv0": list(GL_UP[0]), "uv1": list(GL_UP[1]), "size": size,
            "made_from": list(made_from) if made_from is not None else None,
            "shade": float(th.shade(name))}


def _held(surface: Any, by: Any, name: str) -> Any:
    """The panel window's `Preview` `name` (``preview``, ``monitor``): the one
    the app handed over, else the client's deck's own."""
    return media.handle(surface, surface.deck_of(by), name)


def _preview(surface: Any, by: Any, pid: str) -> Any:
    """The `Preview` canvas picture `pid` is read from (the module's ``canvas``), or None."""
    if pid == BACKDROP:
        return _held(surface, by, "preview")
    if pid == ON_AIR:
        return _held(surface, by, "monitor")
    if pid != OUTPUT:
        return None
    pv = _held(surface, by, "preview")
    if getattr(pv, "own", False):
        # the backdrop is the Canvas node's own picture: output 1's is the
        # other `Preview`'s on air, and nothing's on the deck off air
        return None if onair.off_air(surface, by) else _held(surface, by, "monitor")
    return pv


def _canvas(surface: Any, by: Any, pid: str) -> dict[str, Any] | None | Refusal:
    if pid not in CANVAS_IDS:
        return Refusal(BAD_COMMAND, f"no canvas picture {pid!r}: they are {', '.join(CANVAS_IDS)}")
    tex = getattr(_preview(surface, by, pid), "tex", None)
    glo = int(getattr(tex, "glo", 0) or 0) if tex is not None else 0
    if tex is None or not glo:
        return None
    return {"glo": glo, "uv0": list(GL_UP[0]), "uv1": list(GL_UP[1]), "size": [int(v) for v in tex.size]}


def thumbnails(surface: Any, by: Any) -> dict[str, int] | None:
    """What the client's deck's thumbnails cost the last frame (the module's
    `thumbnails`); None with none."""
    th = _thumbs(surface, by)
    if th is None or not hasattr(th, "count"):
        return None
    return {"copied": int(th.count), "repainted": int(getattr(th, "repainted", 0)),
            "kept": int(th.kept)}


def _node_mode(pid: str) -> tuple[str, int]:
    """A swatch's or a wire's id taken apart: (its node, its mode or its
    pixels); −1 for none."""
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


def _wire(surface: Any, by: Any, name: str) -> dict[str, Any] | None:
    """Shape node `name`'s wireframe while it is the one asked for and drawn."""
    rend = _renderer(surface, by)
    asked = getattr(rend, "wire_asked", None)
    get = getattr(rend, "wire_texture", None)
    if get is None or not asked or asked[2] != name:
        return None
    tex = get()
    if tex is None or not getattr(tex, "glo", 0):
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
    """An effect spec per file the deck's graph can add: the loaded graph's own, or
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
