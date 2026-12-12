"""Choosing a patch to load — a meta controller verb, so it lives on GRAPH's
deck row (ui_graph._deck_row: **open** · new · duplicate ▾ · playlist, then the
crossfade line), not in the side pane.

**open** brings up the Mac's own file dialog (portable_file_dialogs, as MEDIA's
and AUDIO's) on the folder the off-air deck's patch sits in. A pick loads that
patch onto the deck **off air**, by the pads' road (`DeckInstall.load_named`:
refused while the crossfader is between its ends); the fade takes it on air.
With no meta controller (a test's panel) it loads onto the panel's deck.

The dialog lists **files**, by file name (``party-tumble.json``), not patches
by the name inside (``TUMBLE``): the pick is mapped back to the listed name
(`Library.name_at`), and a file that is no patch of this library is refused in
words. A file moved or a folder renamed in the dialog (or in Finder) is
followed by the library (`Library._hand_moves`).

The same dialog saves too: **save to** under **duplicate**'s ▾ opens
it in save mode (`open_save`) on the folder of the patch the panel's deck
holds, else the patches' folder (on the owner's Mac, the library is in Google
Drive, so that is ``My Drive/Hyperspace/loadable``). The folder picked is the
patch's folder (a new one made in the dialog too) and the file name typed its
name (`save_name`); a place outside the library's patches folder is refused in
words, as a pick is, since no load, pad or list would find a patch there. A
name that is free is `Install.save_named`'s new patch; a file already there is
the one the dialog asked to replace, so the deck is written over that patch and
its old text goes to the trash (`Library.save_as`).

⌘O (or Ctrl+O, as undo is on both) opens the load dialog from anywhere in
the panel — the same ask as the chip, which stays the verb you can see.

`draw` runs every frame from `Panel._draw`: the dialog answers on a later
frame, and its answer must be taken whatever GRAPH shows.
"""

from __future__ import annotations

from pathlib import Path

from imgui_bundle import imgui

from . import routing, ui_nav
from .library import LOADABLE, LibraryError

TITLE = "Load a patch off air"
LABEL = "open"
SAVE_TITLE = "Save the deck as a new patch"
FILTER = ["Patches", "*.json"]
KEY = "O"                  # ⌘O / Ctrl+O, from anywhere in the panel (`key_pressed`)
TIP = ("Pick a patch from the library's folders: it loads on the deck off air, and the "
       "fade takes it on air. Files are listed by file name (⌘O or Ctrl+O)")


def _state(panel) -> dict:
    st = getattr(panel, "_browse", None)
    if st is None:
        st = panel._browse = {"native": None, "saving": False}
    return st


def _target(panel):
    """The library view of the deck a pick lands on: the deck off air's
    (the meta controller's), else the panel's own."""
    meta = getattr(panel, "meta", None)
    where = meta.off_air_project() if meta is not None else None
    return where.lib if where is not None else panel.library


def start_dir(lib) -> Path:
    """Where the dialog opens: the folder the deck's patch file is in,
    else the patches' folder."""
    base = lib.home / LOADABLE
    cur = lib.current(LOADABLE)
    try:
        path = lib.path_of(LOADABLE, cur) if cur else None
    except (LibraryError, OSError):
        path = None
    return path.parent if path is not None and path.parent.is_dir() else base


def is_open(panel) -> bool:
    """A dialog is up, to load or to save."""
    return _state(panel)["native"] is not None


def is_loading(panel) -> bool:
    """The dialog that is up is **open**'s (its chip is lit for it)."""
    return is_open(panel) and not _state(panel).get("saving", False)


def is_saving(panel) -> bool:
    """The dialog that is up is **save to**'s."""
    return is_open(panel) and _state(panel).get("saving", False)


def open_patches(panel) -> None:
    """Open the dialog on the patches (one at a time: a second ask while
    one is up does nothing)."""
    lib, st = panel.library, _state(panel)
    if lib is None or is_open(panel):
        return
    st["saving"] = False
    where = start_dir(_target(panel))
    try:
        from imgui_bundle import portable_file_dialogs as pfd

        st["native"] = pfd.open_file(TITLE, str(where), FILTER)
    except Exception as e:  # noqa: BLE001 — a dialog is best effort
        lib.say(warning=f"browse: no file dialog ({e})")


def open_save(panel) -> None:
    """Open the dialog in save mode (see the module docstring): on the folder
    of the patch the panel's deck holds, else the patches' folder; the name the
    one-press save would give is typed in for you. One at a time, as `open_patches`."""
    lib, st = panel.library, _state(panel)
    if lib is None or is_open(panel):
        return
    st["saving"] = True
    where = start_dir(lib)
    leaf = lib.install.next_save_name().rsplit("/", 1)[-1]
    try:
        from imgui_bundle import portable_file_dialogs as pfd

        st["native"] = pfd.save_file(SAVE_TITLE, str(where / f"{leaf}.json"), FILTER)
    except Exception as e:  # noqa: BLE001 — a dialog is best effort
        st["saving"] = False
        lib.say(warning=f"save: no file dialog ({e})")


def held_now() -> frozenset[str]:
    """The modifiers held, named as a key row names them (`routing.MODIFIERS`,
    GLFW's: SUPER is ⌘). imgui swaps Ctrl and ⌘ at the queue where it is set
    to a Mac's behaviours (`config_mac_osx_behaviors`), so they are swapped
    back here — else a row on ⌘O would be read as one on Ctrl+O."""
    io = imgui.get_io()
    ctrl, sup = io.key_ctrl, io.key_super
    if io.config_mac_osx_behaviors:
        ctrl, sup = sup, ctrl
    return frozenset(m for m, on in (("SHIFT", io.key_shift), ("SUPER", sup),
                                     ("CONTROL", ctrl)) if on)


def _row_on_key(panel) -> bool:
    """Would the live table fire on this press of O — by its own rule, so
    a row on ⌘O takes ⌘O and leaves Ctrl+O, and a row on bare O takes both
    (`routing.keys_fire`)? Asked only when the chord is pressed: a row the
    owner learns onto the key is the owner's, and the panel stands down for
    it, as GRAPH's keys do — and for a row of the panel's own (`ui_nav.fires`),
    the chord settled over both."""
    table = getattr(getattr(panel, "router", None), "table", None)
    rows = table.of("key") if table is not None else ()
    held = held_now()
    mine = [m for n, m in ui_nav.key_chords(panel) if n == KEY]
    theirs = [(b.key_name.upper(), b.modifiers) for b in rows]
    return (routing.keys_fire(rows, KEY, held, frozenset().union(*mine))
            or ui_nav.fires(panel, KEY, held, theirs))


def key_pressed(panel) -> bool:
    """⌘O or Ctrl+O pressed this frame, and nothing else wants it: no text
    field being typed in, no control active, no popup open, no other
    modifier held, and nothing the live table fires on the press
    (`_row_on_key`)."""
    io = imgui.get_io()
    return (imgui.is_key_pressed(imgui.Key.o, False)
            and (io.key_super or io.key_ctrl)
            and not (io.key_alt or io.key_shift)
            and not io.want_text_input
            and not imgui.is_any_item_active()
            and not imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id)
            and not _row_on_key(panel))


def draw(panel) -> None:
    """Each frame: open on ⌘O, and take the dialog's answer once it has one."""
    if key_pressed(panel):
        open_patches(panel)
    st = _state(panel)
    native = st["native"]
    if native is not None and native.ready():
        st["native"] = None
        picked = native.result()        # a list from open_file, a str from save_file
        if isinstance(picked, str):
            picked = [picked] if picked else []
        if picked:
            _answer(panel, Path(picked[0]))


def _answer(panel, path: Path) -> None:
    if _state(panel).get("saving", False):
        save_at(panel, path)
    else:
        take(panel, path)


def take(panel, path: Path) -> str | None:
    """Load the patch whose file is `path` and return its name; a file that
    is no patch of this library is refused on the warning line."""
    from . import ui_loadable

    lib = panel.library
    name = lib.name_at(path)
    if name is None:
        lib.say(warning=f"{path.name}: not a patch in this library — "
                        f"its patches are under {lib.home / LOADABLE}")
        return None
    meta = getattr(panel, "meta", None)
    where = meta.off_air_project() if meta is not None else None
    if meta is not None:
        if where is None:
            lib.say(warning=f"{name}: not loaded — there is no deck off air to load")
            return None
        got = where.load_named(name)
    else:
        got = name if ui_loadable._guard(panel, lib.load, LOADABLE, name) is not None else None
    ui_loadable.invalidate(panel, LOADABLE)
    return got


def save_name(lib, path: Path) -> str | None:
    """The patch name a file picked in the save dialog stands for: its folder under
    the patches' folder and its file name less ``.json`` (``party/moo final``);
    None for a place outside that folder."""
    base = lib.home / LOADABLE
    path = Path(path)
    stem = path.name[:-5] if path.name.lower().endswith(".json") else path.name
    try:
        rel = path.parent.resolve().relative_to(base.resolve())
    except (ValueError, OSError):
        return None
    folder = rel.as_posix()
    if not stem.strip():
        return None
    return stem if folder in ("", ".") else f"{folder}/{stem}"


def save_at(panel, path: Path) -> str | None:
    """Save the panel's deck at `path`, picked in the save dialog: a new patch
    where the name is free (`Install.save_named`), and over that patch where a
    file is already there — the dialog asked to replace it, and its old text
    goes to the trash (`Library.save_as`). The name, or None with why on the
    warning line.

    A file already there is mapped back to the name it is **listed** by
    (`Library.name_at`), as a pick to load is, never to its file stem: a stem
    is no name, and `Library.path_of` answers a name inside a file before a
    file stem, so the stem could name another patch — the one written then
    would not be the file the dialog asked about, and this one's name would
    change under every pad and startup entry holding it."""
    from . import ui_loadable

    lib = panel.library
    name = save_name(lib, path)
    if name is None:
        lib.say(warning=f"{path}: not saved — a patch saves under the library's "
                        f"patches folder, {lib.home / LOADABLE}, where open and "
                        "the pads can find it")
        return None
    if not Path(path).exists():
        return ui_loadable.save_named(panel, name)
    over = lib.name_at(path)
    if over is None:
        lib.say(warning=f"{Path(path).name}: not saved — this library lists no patch at "
                        "that file, so a save over it could not be found again")
        return None
    if ui_loadable._said(panel, lib.save_as, LOADABLE, over) is None:
        return None
    ui_loadable.invalidate(panel, LOADABLE)
    return over


def chip(panel) -> bool:
    """The **open** chip on GRAPH's deck row; True when pressed (the dialog
    is then open). Lit while the dialog is up. ⌘O asks the same, from
    anywhere in the panel (`key_pressed`)."""
    from . import ui

    hit = ui.lit_chip(f"{LABEL}##graph.load", is_loading(panel))
    if imgui.is_item_hovered():
        ui.tooltip(TIP)
    if hit:
        open_patches(panel)
    return hit
