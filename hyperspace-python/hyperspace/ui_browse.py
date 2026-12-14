"""Choosing a patch to load — a meta controller verb, so it lives on GRAPH's
deck row (ui_graph._deck_row: **open** · new · duplicate ▾ · playlist, then the
crossfade line), not in the side pane.

**open** brings up the Mac's own file dialog (portable_file_dialogs, as MEDIA's
and AUDIO's) on the folder the off-air deck's patch sits in. A pick loads that
patch onto the deck **off air**, by the pads' road (the library's ``load`` with
``off_air``, `DeckInstall.load_named`: refused while the crossfader is between
its ends); the fade takes it on air. With no meta controller (a test's panel)
it loads onto the panel's deck.

What the page knows of the library is the panel's client's: the folders, the
name a file is listed by and the name a save would take (`PanelClient.files`,
read when a dialog opens or answers), and whether a learned row takes the
chord (`PanelClient.key_fires`); what it does is the library's verbs
(``load``, ``save_as``), sent through the client. A refusal, and the page's own
words (no dialog, a file that is no patch here, a place outside the library),
go on the footer through the client (`PanelClient.warn`). The dialog itself is
the panel's.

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
name that is free is `Install.save_named`'s new patch (`ui_loadable.save_named`);
a file already there is the one the dialog asked to replace, so the deck is
written over that patch and its old text goes to the trash (``save_as``,
`Library.save_as`).

⌘O (or Ctrl+O, as undo is on both) opens the load dialog from anywhere in
the panel — the same ask as the chip, which stays the verb you can see.

The pane's **patches** section holds a browser of the same patches as
pictures (`ui_patch_browser`): a click on a tile sends the load a pick here
sends (`load_named`).

`draw` runs every frame from `Panel._draw`: the dialog answers on a later
frame, and its answer must be taken whatever GRAPH shows.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from imgui_bundle import imgui

from . import ui_client, ui_nav
from .libraryspec import LOADABLE
from .surface import Command
from .surface.refusal import FAILED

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


def _warn(panel, words: str) -> None:
    client = ui_client.of(panel)
    if client is not None:
        client.warn(words)


def _files(panel, *, off_air: bool = False, at: Path | None = None) -> dict | None:
    """The loadable patches' files as the client reads them (`PanelClient.files`):
    the deck off air's with `off_air`; None with no client or no library."""
    client = ui_client.of(panel)
    if client is None:
        return None
    return client.files(LOADABLE, off_air=off_air, at=None if at is None else str(at))


def _send(panel, cmd: Command, label: str) -> None:
    """A library verb through the panel's client: once it has landed, the
    patches' list is read again; a refusal goes on the footer. What the
    library refuses as it lands (a full disk, a bad file) it says on its own
    lines."""
    from . import ui_loadable

    client = ui_client.of(panel)
    if client is None:
        return

    def heard(reply) -> None:
        ui_loadable.invalidate(panel, LOADABLE)
        why = reply.refusal
        if not reply.ok and why is not None and why.code != FAILED:
            _warn(panel, why.words)
    client.send(cmd, label=label, heard=heard)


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
    """Open the dialog on the folder the off-air deck's patch file is in, else
    the patches' folder (one at a time: a second ask while one is up does
    nothing)."""
    st = _state(panel)
    if is_open(panel):
        return
    said = _files(panel, off_air=True)
    if said is None:
        return
    st["saving"] = False
    try:
        from imgui_bundle import portable_file_dialogs as pfd

        st["native"] = pfd.open_file(TITLE, said["folder"], FILTER)
    except Exception as e:  # noqa: BLE001 — a dialog is best effort
        _warn(panel, f"browse: no file dialog ({e})")


OPENERS = {"darwin": "open", "win32": "explorer"}     # what shows a folder; else xdg-open


def reveal(panel, folder: str = "") -> None:
    """Show the loadable patches' folder `folder` (``party/deep``; "": the
    top) in the Mac's Finder, or the system's own file browser elsewhere.
    A folder that is not under the library's own home (one of a shared
    library's) shows the top. Nothing with no library; a failure is the
    panel's warning."""
    said = _files(panel)
    if said is None:
        return
    home = Path(said["home"])
    path = home / folder if folder else home
    if not path.is_dir():
        path = home
    try:
        subprocess.Popen([OPENERS.get(sys.platform, "xdg-open"), str(path)])
    except OSError as e:
        _warn(panel, f"could not show {path}: {e}")


def open_save(panel) -> None:
    """Open the dialog in save mode (see the module docstring): on the folder
    of the patch the panel's deck holds, else the patches' folder; the name the
    one-press save would give is typed in for you. One at a time, as `open_patches`."""
    st = _state(panel)
    if is_open(panel):
        return
    said = _files(panel)
    if said is None:
        return
    st["saving"] = True
    leaf = said["save_name"].rsplit("/", 1)[-1]
    try:
        from imgui_bundle import portable_file_dialogs as pfd

        st["native"] = pfd.save_file(SAVE_TITLE, str(Path(said["folder"]) / f"{leaf}.json"),
                                     FILTER)
    except Exception as e:  # noqa: BLE001 — a dialog is best effort
        st["saving"] = False
        _warn(panel, f"save: no file dialog ({e})")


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


def _row_on_key(panel, name: str = KEY) -> bool:
    """Would the live table fire on this press of the key called `name` — by
    its own rule, so a row on ⌘O takes ⌘O and leaves Ctrl+O, and a row on
    bare O takes both (`PanelClient.key_fires`)? Asked only when the chord
    is pressed: a row the owner learns onto the key is the owner's, and the
    panel stands down for it, as GRAPH's keys do — and for a row of the
    panel's own (`ui_nav.fires`), the chord settled over both."""
    client = ui_client.of(panel)
    if client is None:
        return False
    held = held_now()
    mine = [m for n, m in ui_nav.key_chords(panel) if n == name]
    return (client.key_fires(name, held, frozenset().union(*mine))
            or ui_nav.fires(panel, name, held, client.key_chords()))


def chord(panel, key, name: str, shift: bool = False) -> bool:
    """⌘ or Ctrl with `key` (the key called `name`; with SHIFT too when
    `shift`) pressed this frame, and nothing else wants it: what
    `key_pressed` asks of ⌘O."""
    io = imgui.get_io()
    return (imgui.is_key_pressed(key, False)
            and (io.key_super or io.key_ctrl)
            and not io.key_alt and bool(io.key_shift) == shift
            and not io.want_text_input
            and not imgui.is_any_item_active()
            and not imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id)
            and not _row_on_key(panel, name))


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
    """Send the load of the patch whose file is `path` onto the deck off air
    (``load`` with ``off_air``, landed or refused in the next frame, a refusal
    said on the footer) and return the name sent; None for a file that is no
    patch of this library, refused on the footer."""
    said = _files(panel, off_air=True, at=path)
    if said is None:
        return None
    name = said["at"]
    if name is None:
        _warn(panel, f"{path.name}: not a patch in this library — "
                     f"its patches are under {said['home']}")
        return None
    load_named(panel, name)
    return name


def load_named(panel, name: str) -> None:
    """Send the load of the patch listed as `name` onto the deck off air
    (``load`` with ``off_air``, landed or refused in the next frame, a refusal
    said on the footer): what a pick in the dialog sends, and a click on a
    tile of the pane's browser (`ui_patch_browser`)."""
    _send(panel, Command("load", LOADABLE, {"name": name, "off_air": True}), f"load {name}")


def save_name(home: Path, path: Path) -> str | None:
    """The patch name a file picked in the save dialog stands for: its folder under
    the patches' folder `home` and its file name less ``.json`` (``party/moo final``);
    None for a place outside that folder."""
    path = Path(path)
    stem = path.name[:-5] if path.name.lower().endswith(".json") else path.name
    try:
        rel = path.parent.resolve().relative_to(Path(home).resolve())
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
    goes to the trash (``save_as``, landed in the next frame). The name sent,
    or None with why on the footer; what the library refuses as the save
    lands (a name taken since) it says on its warning line.

    A file already there is mapped back to the name it is **listed** by
    (`Library.name_at`), as a pick to load is, never to its file stem: a stem
    is no name, and `Library.path_of` answers a name inside a file before a
    file stem, so the stem could name another patch — the one written then
    would not be the file the dialog asked about, and this one's name would
    change under every pad and startup entry holding it."""
    from . import ui_loadable

    there = Path(path).exists()
    said = _files(panel, at=path if there else None)
    if said is None:
        return None
    name = save_name(Path(said["home"]), path)
    if name is None:
        _warn(panel, f"{path}: not saved — a patch saves under the library's "
                     f"patches folder, {said['home']}, where open and "
                     "the pads can find it")
        return None
    if not there:
        return ui_loadable.save_named(panel, name)
    over = said["at"]
    if over is None:
        _warn(panel, f"{Path(path).name}: not saved — this library lists no patch at "
                     "that file, so a save over it could not be found again")
        return None
    _send(panel, Command("save_as", LOADABLE, {"name": over}), f"save over {over}")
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
