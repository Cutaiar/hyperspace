"""GRAPH's picker and the library's patches on the canvas: what the picker
offers (`picker`), the patches the browser lists (`patches_of`), and a group
saved as a patch (`save`, the verb ``save_patch``).

`picker(surface, by)` is the right-click picker's render items on client
`by`'s deck (`graphview.picker`), each its ``kind``, ``file`` and ``label``
and the ``group`` it sits under (`graphview.PICKER_GROUP`), in the order of
the groups (`graphview.PICKER_GROUPS`) and, within one, the edit layer's.

`patches_of(surface, by)` is the library's patches as the browser lists them:
each its listed ``name``, ``slug`` (what ``spawn`` names), ``title`` and
``note`` (the file's own), ``words`` (its boundary, `graphview.patch_words`,
the desk's glyphs where the table is the APC40's) and ``ports`` (its open
pins, `patches.read`). A patch the library refuses is left out, its words
on the library's warning line. It lists a folder, and reads a file again
only when the listing or the file's time moved, so a client asks it on a
poll, never once a frame.

``save_patch`` (`save`): group `id` of the loaded patch cut out and written
as the library's patch ``name``, with ``note`` (`Edit.save_patch`). Its
``layout`` is the client's positions of the group's nodes (``{node id:
[x, y]}``, in whole layout units; null: a node it has no position for), which the file takes
(`library.carried`, `saving`): a save writes the saving client's layout,
while the loaded patch's map is the one its ``token`` and ``serial`` name
(`carrying`). The
group then names the patch, the batch's one undo step; an update of the patch
it already names changes nothing on the canvas and leaves no step. The
``panel`` role's alone.

``keep_layout`` (`keep_layout`): a panel's own positions over one of its
deck's layout maps, the map's ``token`` and ``serial`` as its graph read
gave them and ``layout`` as ``save_patch``'s, kept by the engine for the
saves no client asks for (`library.keep`): the desk's, a key's, a press of
a save trigger, the meta controller's own. A panel sends it each time its
layout over a map changes; no undo step, and no panel's drawing moves.

Imports `graphview`, `library`, `patches`, `undo` and the package's
`clients`, `library` and `refusal`."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .. import graphview, patches, undo
from ..library import PATCHES, LibraryError, keep, layout_map, layout_token
from .clients import PANEL
from .library import carried_arg, carrying, layout_arg, library_of
from .refusal import BAD_VALUE, BUSY, NO_NODE, REFUSED, ROLE, Refusal

KEPT = 8        # the patch lists kept, one per library


def picker(surface: Any, by: Any) -> list[dict[str, Any]] | Refusal:
    """The picker's render items on client `by`'s deck (the module's docstring)."""
    if by.role != PANEL:
        return Refusal(ROLE, f"a {by.role} client may not read the picker")
    lp = getattr(surface.deck_of(by), "loaded_patch", None)
    items = graphview.picker(graphview.Edit(graph=getattr(lp, "graph", None)))
    order = {g: i for i, g in enumerate(graphview.PICKER_GROUPS)}
    rows = [{"kind": kind, "file": file, "label": label,
             "group": graphview.PICKER_GROUP.get(kind, "")} for kind, file, label in items]
    return sorted(rows, key=lambda r: order.get(r["group"], len(order)))


def _names(deck: Any) -> Callable[[str], str | None] | None:
    """The desk's names for a MIDI row ("K1"), when the table is the APC40's."""
    table = getattr(deck, "table", None)
    if getattr(table, "profile", None) != "apc40":
        return None
    from .. import apc40
    return lambda src: apc40.glyph(src) if src.partition(":")[0] in ("cc", "note", "pitch") else None


def patches_of(surface: Any, by: Any) -> list[dict[str, Any]] | Refusal:
    """The library's patches as the browser lists them (the module's docstring)."""
    if by.role != PANEL:
        return Refusal(ROLE, f"a {by.role} client may not read the library's files")
    deck = surface.deck_of(by)
    lib = library_of(deck)
    if lib is None:
        return []
    try:
        listed = lib.list(PATCHES)
        paths = [lib.path_of(PATCHES, n) for n in listed]
        key = tuple((n, str(p), p.stat().st_mtime if p is not None and p.exists() else 0.0)
                    for n, p in zip(listed, paths))
    except (LibraryError, OSError) as e:
        lib.error = f"library: {e}"
        return Refusal(REFUSED, lib.error)
    names = _names(deck)
    kept = surface.__dict__.setdefault("patch_lists", {})
    held = kept.get(id(lib))
    if held is not None and held[0] is lib and held[1] == (key, names is None):
        return held[2]
    out = []
    for name, path in zip(listed, paths):
        if path is None:
            continue
        try:
            doc = lib.read_patch(path.name[:-5])
        except LibraryError as e:
            lib.say(warning=f"library: {e}")
            continue
        out.append({"name": name, "slug": path.name[:-5], "title": str(doc.get("name") or ""),
                    "note": str(doc.get("note") or ""),
                    "words": graphview.patch_words(doc, names),
                    "ports": [dict(p) for p in patches.read(doc).ports],
                    "sketch": sketch_of(doc)})
    kept.pop(id(lib), None)
    kept[id(lib)] = (lib, (key, names is None), out)
    while len(kept) > KEPT:
        del kept[next(iter(kept))]
    return out


def sketch_of(doc: Mapping) -> dict[str, Any]:
    """A patch's shape for a picture of it: ``{"nodes": [{"id", "kind", "x",
    "y"}], "wires": [[a, b]]}``, a node a ``layout`` entry (``render:mosh.1``
    is ``mosh.1``, kind ``mosh``) at its layout point, a wire between the
    two nodes its ends belong to (an end ``mosh.1.slot.1.field`` belongs to
    the longest node id it starts with). A patch with no layout has no nodes."""
    layout = doc.get("layout")
    if not isinstance(layout, Mapping):
        return {"nodes": [], "wires": []}
    nodes = []
    for key, pos in layout.items():
        if not isinstance(pos, (list, tuple)) or len(pos) != 2:
            continue
        nid = str(key).partition(":")[2] or str(key)
        nodes.append({"id": nid, "kind": nid.partition(".")[0], "x": float(pos[0]),
                      "y": float(pos[1])})
    ids = sorted((n["id"] for n in nodes), key=len, reverse=True)

    def owner(end: Any) -> str | None:
        text = str(end)
        return next((i for i in ids if text == i or text.startswith(i + ".")), None)

    wires = []
    for w in doc.get("wires") or ():
        if isinstance(w, Mapping):
            a, b = owner(w.get("from")), owner(w.get("to"))
            if a is not None and b is not None and a != b:
                wires.append([a, b])
    return {"nodes": nodes, "wires": wires}


def save(surface: Any, deck: Any, cmd: Any) -> Callable[[], dict[str, Any]] | Refusal:
    """``save_patch`` checked on `deck`, dry through the edit layer: its
    landing, or why not in the edit layer's words."""
    name, note = cmd.args.get("name"), cmd.args.get("note", "")
    if not isinstance(name, str):
        return Refusal(BAD_VALUE, f"save_patch {cmd.id} takes name as words, not {name!r}")
    if not isinstance(note, str):
        return Refusal(BAD_VALUE, f"save_patch {cmd.id} takes note as words, not {note!r}")
    laid = carried_arg("save_patch", cmd.args)
    if isinstance(laid, Refusal):
        return laid
    lp = getattr(deck, "loaded_patch", None)
    if getattr(lp, "graph", None) is None:
        return Refusal(REFUSED, "no patch is loaded")
    stack = getattr(deck, "undo", None) or undo.watching(deck.reg)
    if stack is not None and stack.keeping:
        return Refusal(BUSY, f"a change is held on {surface.words(deck)} (a drag, a ramp, a "
                             "chase); the graph's verbs wait until it is let go")

    def run(dry: bool) -> tuple[Any, str | None]:
        e = surface.spawn_edit(deck)
        e.dry = dry
        with carrying(lp, laid):
            return e, e.save_patch(cmd.id, name, note)

    _, why = run(True)
    if why:
        return Refusal(NO_NODE if why == graphview.NO_GROUP.format(gid=cmd.id) else REFUSED, why)

    def land() -> dict[str, Any]:
        e, why = run(False)
        if why:
            raise RuntimeError(why)
        return {"verb": "save_patch", "id": cmd.id, "said": e.said, "epoch": surface.epoch_of(deck)}
    return land


def keep_layout(surface: Any, deck: Any, cmd: Any) -> Callable[[], dict[str, Any]] | Refusal:
    """``keep_layout``: the client's own positions over the layout map
    ``token`` names at its ``serial`` (`library.keep`), its loaded patch's or
    the meta controller's; landed over a map another load has moved, or one
    the deck no longer shows, it keeps nothing (``kept`` false)."""
    token, serial = cmd.args.get("token"), cmd.args.get("serial")
    for name, v in (("token", token), ("serial", serial)):
        if not isinstance(v, int) or isinstance(v, bool):
            return Refusal(BAD_VALUE, f"keep_layout takes {name} as a whole number, not {v!r}")
    laid = layout_arg("keep_layout", cmd.args.get("layout"))
    if isinstance(laid, Refusal):
        return laid

    def land() -> dict[str, Any]:
        lp = getattr(deck, "loaded_patch", None)
        owners = (lp, getattr(getattr(lp, "lib", None), "meta_state", None))
        owner = next((o for o in owners if o is not None and layout_token(o) == token), None)
        m = layout_map(owner)
        kept = m is not None and m.serial == serial
        if kept:
            keep(owner, laid)
        return {"verb": "keep_layout", "id": "", "kept": kept}
    return land
