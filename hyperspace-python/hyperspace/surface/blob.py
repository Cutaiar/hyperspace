"""The loaded patch as one blob, out and back in, and what a client shows
of it: what a DAW plugin keeps inside its host's project.

- ``patch_out``, named by no id: the client's deck's loaded patch as one
  blob. The reply's result carries ``patch``, the text a save of it would
  write (`loadable.dumps` of `LoadedPatch.document`), ``schema``, the
  version that text is in (`schema.SAVE_SCHEMA`), the patch's ``name``,
  whether it is ``dirty`` and ``unsaved``, and the ``deck``. It writes
  nothing and is no undo step.
- ``patch_in`` (``patch``, the text ``patch_out`` gave; ``air``): that
  patch loaded on the client's deck, **one undo step** labelled with the
  client, so its own ``undo`` takes it back. The text is read as a
  loadable patch's file is (`schema.refusal`): an older schema is refused
  naming the tool that lifts it, a newer one is refused saying to update
  this build, text that is no JSON object or names no patch is refused;
  each in words, before anything lands. Its step is named ``patch_in
  <name>`` after the client, unless its batch has a label. What the load itself refuses
  (`LoadedPatch.load_doc`: a graph it cannot read) puts back what was
  there and is said on the library's error line and in the reply. It loads
  **off air**: on a deck that is on air it is refused unless it says
  ``air`` (DECISIONS, "A client loads a loadable patch off air"). The patch
  lands under its own name, clean against what it loaded and ``unsaved``:
  a ``save`` is refused and ``save_as`` names a file, so a patch kept in a
  project never writes over the library's file of the same name.

Each is a batch of its own, in no gesture, and in the ``panel`` and
``plugin`` roles (`clients.VERBS_OF`).

`loaded(surface, deck)` is what a client shows of the loaded patch, read
with the snapshot: its ``name``, ``dirty`` (it compares the whole patch,
`LoadedPatch.is_dirty`), ``unsaved``, ``on_air``, and the library's
``status`` and ``warning`` lines and how many times each was said
(``said``).

Imports `library`, `loadable`'s `dumps`, `schema`, and the package's
`library`, `refusal`; the surface and the deck are duck-typed."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from .. import schema
from ..library import LOADABLE, UNTITLED_PATCH, LibraryError
from ..loadable import dumps
from .library import library_of, on_air
from .refusal import BAD_VALUE, NOTHING, REFUSED, Refusal

VERBS = ("patch_out", "patch_in")
WHERE = "the patch handed in"
NOT_TEXT = "patch_in takes patch as the text patch_out gave, not {got}"
NOT_JSON = "patch_in: the patch is not a loadable patch's text: {why}"
NO_NAME = "patch_in: the patch names no patch"
ON_AIR = "{words} is on air: a loadable patch loads off air; say air to load it on air"

Landing = Callable[[], dict[str, Any]]


def _loaded_patch(deck: Any) -> Any:
    return getattr(deck, "loaded_patch", None)


def loaded(surface: Any, deck: Any) -> dict[str, Any] | None:
    """The loaded patch on `deck` as a client shows it (see the module);
    None for a deck with no library."""
    lib, lp = library_of(deck), _loaded_patch(deck)
    if lib is None or lp is None:
        return None
    try:
        dirty: bool | None = bool(lp.is_dirty())
    except (LibraryError, OSError):
        dirty = None
    return {"name": lib.current(LOADABLE), "dirty": dirty, "unsaved": bool(lib.unsaved(LOADABLE)),
            "on_air": on_air(surface, deck), "status": str(lib.status or ""),
            "warning": str(lib.warning or ""),
            "said": {k: int(v) for k, v in (getattr(lib, "said", None) or {}).items()}}


def check(surface: Any, deck: Any, cmd: Any) -> Landing | Refusal:
    """``patch_out`` or ``patch_in`` checked on `deck`: its landing, or why not."""
    words = surface.words(deck)
    lib, lp = library_of(deck), _loaded_patch(deck)
    if lib is None or lp is None:
        return Refusal(NOTHING, f"{words} has no loaded patch")
    if cmd.verb == "patch_out":
        return lambda: _out(surface, deck, lib, lp)
    text = cmd.args["patch"]
    if not isinstance(text, str):
        return Refusal(BAD_VALUE, NOT_TEXT.format(got=type(text).__name__))
    air = cmd.args.get("air", False)
    if not isinstance(air, bool):
        return Refusal(BAD_VALUE, f"patch_in takes air as true or false, not {air!r}")
    try:
        doc = json.loads(text)
    except ValueError as e:
        return Refusal(BAD_VALUE, NOT_JSON.format(why=e))
    if not isinstance(doc, dict):
        return Refusal(BAD_VALUE, NOT_JSON.format(why=f"a {type(doc).__name__}, not an object"))
    if (why := schema.refusal(doc, where=WHERE)) is not None:
        return Refusal(REFUSED, why)
    name = doc.get("name")
    if not isinstance(name, str) or not name.strip():
        return Refusal(BAD_VALUE, NO_NAME)
    if not air and on_air(surface, deck):
        return Refusal(REFUSED, ON_AIR.format(words=words))

    def land() -> dict[str, Any]:
        try:
            missing = lib.land_doc(LOADABLE, name, doc)
        except (LibraryError, OSError) as e:
            lib.error = f"library: {e}"
            raise RuntimeError(lib.error) from e
        lp.unsaved = True               # (after the load hook cleared it)
        return {"verb": "patch_in", "id": "", "current": lib.current(LOADABLE), "name": name,
                "missing": list(missing), "deck": words}
    land.label = f"patch_in {name}"    # type: ignore[attr-defined]
    return land


def _out(surface: Any, deck: Any, lib: Any, lp: Any) -> dict[str, Any]:
    name = lib.current(LOADABLE) or UNTITLED_PATCH
    doc = lp.document(name)
    return {"verb": "patch_out", "id": "", "schema": doc.get("schema", schema.SAVE_SCHEMA),
            "name": name, "patch": dumps(doc), "dirty": bool(lp.is_dirty()),
            "unsaved": bool(lib.unsaved(LOADABLE)), "deck": surface.words(deck)}
