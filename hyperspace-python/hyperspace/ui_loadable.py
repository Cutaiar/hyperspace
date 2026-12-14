"""Preset strips and the PRESETS page — the library's face on the panel.

Every section of the panel that sits on a registry group the library
knows (library.groups()) carries a strip under its title:

  ◀  name ●  ▶      save   as   reset

prev / next step through ``library.list(group)``; on a module group the
name opens the group's list (× on each, to the trash); the dot is
``is_dirty(group)``, a 12 px red disc (``ui.dirty_dot``),
and while it shows the save chip is lit solid red; save writes over the
current loadable patch (its old text kept in the trash) and is disabled only when
none is loaded; as turns the strip into a name field until Enter (or
Esc); reset (module strips only) lands the group on its default loadable patch
or its fresh values.

The PRESETS page (one tier — nothing is factory, nothing is
hidden, every loadable patch is yours to load, rename and delete) reads top to
bottom (``page``):

  PRESET      the preset strip over the ``presets`` document kind
              (loadable.py): loaded patch ● · new · save · as — the
              name is a readout. No list and no arrows: which patch a deck
              holds is the meta controller's to choose — open on GRAPH's
              deck row (ui_browse.py), a pad, the walk, the browser below
              A name typed here (as, or save on a patch with no
              file) saves in the folder the browser is in, and at the
              library's top beside the loaded patch (`save_place`); the
              field says where
  notes       the library's warning and error, only while it has one, so
              a refusal like a rename's is seen
  browse      the loadable patches as a grid of thumbnails, by folder; a
              click loads one on the deck off air (ui_patch_browser.py).
              Last, so it has all the height the page has left. At the
              right of its line, only while one is saved, the spawnable
              patches: a boxes icon that opens their list, rename and ×
              on each — one is spawned on GRAPH, never loaded here. After
              it, only while the trash holds something,
              the trash: an archive icon that opens its own popup —
              restore per file, "empty trash…" asked twice in place

The install's line (`show_line`: what an install is, then its name ●,
open ▾, save, as, new) is drawn by the SYSTEM section, since an install is
the rig's and no patch's. The ROUTING page's head is the loadable patch
strip's save / as over the same ``presets`` group (ui_routing.head).

Everything here reaches the library through the panel's client
(`ui_client`): what a strip, a list, the trash and the show line show is
the engine's library reads (`library`, `listing`, `trash`, `lines`), and
what they do is the library's verbs (`step`, `save`, `save_as`, `reset`,
`new`, `load`, `rename_patch`, `trash`, `restore`, `empty_trash`,
`save_new`, the install's). A verb lands in the next frame; once it has,
the listings it changed are read again, and what the library refuses as it
lands shows on its lines.

These are functions over the Panel rather than widget classes: the
state they need (the name field, the cached listings) lives on the
panel, and ui.py's imports rebind to fresh code on a hot reload. A
listing stats every file in the group's folder, so it is refreshed on
a poll cadence (LIST_POLL), never per frame; dirty state is a snapshot
compare and is cheap enough to ask each frame for the page on screen.
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import ui, ui_client, ui_kit
from .libraryspec import INSTALLS, LOADABLE, NO_PRESETS, PATCHES, LibraryError
from .surface import Command
from .surface.refusal import FAILED

LIST_POLL = 1.0      # seconds between re-listings of a group's loadable patches
NAME_MAX = 14        # chars of a loadable patch name the strip shows before eliding
PROJECT = "show"     # the listing / name-field key for the show line
SHOW_W = 96          # the open ▾ menu
# a module strip's list and the trash's view
LIST_ROWS = 12       # rows of a module strip's list, and of the trash, before each scrolls
EMPTY_S = 4.0        # how long "empty trash…" stays armed for its second click
TRASH_KEY = "\0trash"     # the listings cache: the trash
# what a show is, in one line under the show label and in its hover
SHOW_LINE = "install: pads, meta controller"
SHOW_TIP = ("An install is the room the patches play in: which patch each of the desk's "
            "twenty-four pads loads, off air (set on the desk — hold a pad, or SAVE + a pad), the "
            "meta controller (tempo, hands, the analyzer, the outputs) and the analyzer's scene. "
            "A patch is the look, with the bus cables it cuts on graph; the install is everything "
            "around it. Open another, save this one, or start a new one here.")


def trash_tag(item: dict) -> str:
    """A trash row's dim first column: its group's word, as the trash read says it."""
    return item["tag"]


# ---- state on the panel, created on first use ----

def _state(panel) -> dict:
    st = getattr(panel, "_lib_state", None)
    if st is None:
        st = panel._lib_state = {"lists": {}, "naming": None, "buf": "", "dirty": {}}
    # what the PRESETS page drew last frame: each widget's screen rect by
    # key, and the list's rows — for the layout tests
    st.setdefault("rects", {})
    st.setdefault("save", {})          # group → (the save chip's words, lit), last drawn
    return st


def _rect(panel, key: str) -> None:
    """Record the last item's screen rect under `key` (_state's `rects`)."""
    a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    _state(panel)["rects"][key] = (a.x, a.y, b.x, b.y)


def _read(panel, group: str, *, dirty: bool = True, fresh: bool = False) -> dict | None:
    """Group `group` as a strip shows it (`PanelClient.library`), read once a
    frame (`fresh`: now); whether it has moved off its patch only with `dirty`,
    which compares every value. None with no client or no library."""
    client = ui_client.of(panel)
    if client is None:
        return None
    st, now = _state(panel), imgui.get_frame_count()
    if st.get("reads_at") != now:
        st["reads_at"], st["reads"] = now, {}
    key = (group, dirty)
    if fresh or key not in st["reads"]:
        st["reads"][key] = client.library(group, dirty=dirty)
    return st["reads"][key]


def _loaded(panel, *, dirty: bool = False, fresh: bool = False) -> dict | None:
    """The loadable patches' group as a strip shows it (`_read`), by default
    without whether it has moved off its patch."""
    return _read(panel, LOADABLE, dirty=dirty, fresh=fresh)


def _listing(panel, key: str) -> list[str] | None:
    """`key`'s patches by name, or the installs for `PROJECT` (`PanelClient.listing`)."""
    client = ui_client.of(panel)
    return client.listing(INSTALLS if key == PROJECT else key) if client is not None else None


def _send(panel, cmd: Command, label: str, keys: tuple[str, ...] = (), heard=None) -> bool:
    """A library verb through the panel's client; once it has landed, the
    listings `keys` are read again and `heard` is handed the reply. A refusal
    goes on the footer (`PanelClient.warn`); what the library refuses as it
    lands it says on its own lines. False with no client, or when it was not
    queued."""
    client = ui_client.of(panel)
    if client is None:
        return False

    def landed(reply) -> None:
        for key in keys:
            invalidate(panel, key)
        why = reply.refusal
        if not reply.ok and why is not None and why.code != FAILED:
            client.warn(why.words)
        if heard is not None:
            heard(reply)
    return client.send(cmd, label=label, heard=landed)


def names(panel, key: str) -> list[str]:
    """A group's patches by name (or the installs, for `PROJECT`), as the
    client reads them (`PanelClient.listing`), refreshed on the poll
    cadence. A listing refused keeps the last one."""
    st = _state(panel)
    now = imgui.get_time()
    hit = st["lists"].get(key)
    if hit is None or now - hit[0] >= LIST_POLL:
        got = _listing(panel, key)
        st["lists"][key] = hit = (now, got if got is not None else (hit[1] if hit else []))
    return hit[1]


def invalidate(panel, key: str) -> None:
    """Our own write: the next frame re-lists rather than waiting out the
    poll — the listing and the trash."""
    lists = _state(panel)["lists"]
    for slot in (key, TRASH_KEY):
        lists.pop(slot, None)


def trashed(panel) -> list[dict]:
    """The trash as the client reads it (`PanelClient.trash`), refreshed on
    the poll cadence (it lists a folder)."""
    st = _state(panel)
    now = imgui.get_time()
    hit = st["lists"].get(TRASH_KEY)
    if hit is None or now - hit[0] >= LIST_POLL:
        client = ui_client.of(panel)
        got = client.trash() if client is not None else None
        st["lists"][TRASH_KEY] = hit = (now, got if got is not None else (hit[1] if hit else []))
    return hit[1]


def _dirty(panel, group: str) -> bool:
    said = _read(panel, group, fresh=True)
    return bool(said is not None and said["dirty"])


def dirty(panel, group: str, *, polled: bool = False) -> bool:
    """Has `group` moved off its patch (the library read's ``dirty``)? Live,
    or on the poll cadence for the section headers' dots."""
    if not polled:
        return _dirty(panel, group)
    st, now = _state(panel), imgui.get_time()
    hit = st["dirty"].get(group)
    if hit is None or now - hit[0] >= LIST_POLL:
        st["dirty"][group] = hit = (now, _dirty(panel, group))
    return hit[1]


def elide(name: str) -> str:
    return name if len(name) <= NAME_MAX else name[: NAME_MAX - 1] + "…"


def name_w() -> float:
    """The strip's name button: NAME_MAX average characters and its padding."""
    return imgui.calc_text_size("n" * NAME_MAX).x + 2 * imgui.get_style().frame_padding.x


NAME_MIN = 48.0     # px: the narrowest the strip's name button is squeezed to


def strip_name_w(avail: float, chips: tuple[str, ...], dirty_: bool) -> float:
    """The name button's width on a strip `avail` px wide: `name_w`
    where it fits — every page — else what is left beside the arrows, the
    dot and the right-hand chips (GRAPH's side pane, a few hundred px),
    never under `NAME_MIN`."""
    return max(NAME_MIN, min(name_w(), avail - _strip_beside(chips, dirty_)))


def _strip_beside(chips: tuple[str, ...], dirty_: bool) -> float:
    """What a strip's row holds besides its name button."""
    return (2 * imgui.get_frame_height() + 4 + ui.chip_w(*chips) + imgui.get_style().item_spacing.x
            + (2 * ui.DOT_R + 2 if dirty_ else 0.0))


def _guard(panel, fn, *args):
    """Run `fn`, a library call its caller makes; a bad file or a full disk
    goes on the footer as the page's warning (`PanelClient.warn`), never
    raises."""
    try:
        return fn(*args)
    except (LibraryError, OSError) as e:
        client = ui_client.of(panel)
        if client is not None:
            client.warn(f"library: {e}")
        return None


# ---- the name field: the strip while a save-as is being typed ----

def _name_field(panel, key: str, commit, hint: str = "patch name",
                width: float | None = None) -> bool:
    """Draw the inline name field for `key`; returns True while it is open. A
    `commit` that returns False keeps it open (a refused name, to type another).
    `width` is the field's own; None fills the row up to its **ok** and **×**."""
    st = _state(panel)
    if st["naming"] != key:
        return False
    imgui.set_next_item_width(width if width is not None else
                              -(ui.chip_w("ok", "×") + imgui.get_style().item_spacing.x))
    if st.pop("focus", False):          # the field takes the keyboard once, on open
        imgui.set_keyboard_focus_here()
    entered, st["buf"] = ui.input_text_with_hint(
        f"##name.{key}", hint, st["buf"],
        imgui.InputTextFlags_.enter_returns_true | imgui.InputTextFlags_.auto_select_all,
    )
    imgui.same_line()
    ok = ui.chip(f"ok##{key}") or entered
    imgui.same_line()
    if ui.chip(f"×##{key}") or imgui.is_key_pressed(imgui.Key.escape):
        st["naming"] = None
    if ok:
        name = st["buf"].strip()
        if name and commit(name) is not False:
            st["naming"] = None
    return True


def cancel_naming(panel) -> None:
    """Shut whatever name field is open, writing nothing. What a field commits to
    is read when it is answered, not when it was begun, so a name half typed for
    one deck must not be left standing over another (`ui_graph._arrive`)."""
    _state(panel)["naming"] = None


def _begin_naming(panel, key: str, seed: str) -> None:
    st = _state(panel)
    st["naming"], st["buf"], st["focus"] = key, seed, True


# ---- the strip ----

SAVE_WORD = "save"      # the save chip's words


def save_place(panel, group: str, said: dict) -> str | None:
    """The folder a name typed on `group`'s strip is saved in. The loadable
    patches': the folder the browser is in (`ui_patch_browser`), and at the
    library's top the loaded patch's own, the top for one with no file.
    None for a module's group, whose patches have no folders."""
    if group != LOADABLE:
        return None
    from . import ui_patch_browser  # (late: it imports this module)

    place = ui_patch_browser._state(panel)["folder"]
    cur = said["current"]
    if place or cur is None or said["unsaved"]:
        return place
    return ui_patch_browser.folder_of(cur)


def placed(name: str, place: str | None) -> str:
    """The patch name a typed `name` saves under: in `place` (`save_place`),
    unless it says its own folder (``party/moo``)."""
    return name if not place or "/" in name else f"{place}/{name}"


def _begin_save_as(panel, group: str, said: dict) -> None:
    """Open the strip's name field: on the loaded patch's name, without its
    folder (the field's line says where it saves), empty for one with no file."""
    cur = said["current"]
    seed = "" if said["unsaved"] or cur is None else cur
    if group == LOADABLE:
        seed = seed.rpartition("/")[2]
    _begin_naming(panel, group, seed)


def strip_name_field(panel, group: str, said: dict, commit) -> bool:
    """The strip's name field while a name is typed (True: it is open), and
    for the loadable patches a line under it saying the folder it saves in.
    `commit` takes the name as it is saved (`placed`)."""
    place = save_place(panel, group, said)
    if not _name_field(panel, group, lambda n: commit(placed(n, place))):
        return False
    if place is not None:
        ui._micro("saves in " + " › ".join(["library", *(place.split("/") if place else [])]))
    return True


def save_label(lib, group: str) -> str:
    """The save chip's words — "save" (one tier: every save writes the
    loaded patch's own file; kept as a function for ROUTING's head)."""
    return SAVE_WORD


def save_tip(said: dict) -> str:
    """The save chip's hover for a group as the library read says it."""
    return save_words(said["current"], said["unsaved"])


STRIP_NEW_TIP = ("New patch (⌘N): default values, shape → scene → All outputs — a shape on "
                 "every window. Its first save goes in the folder the browser is in.")
AS_TIP = "Save the settings as a new patch"
AS_HERE_TIP = ("Save as (⌘⇧S): a new patch under a name you type, in the folder the browser "
               "is in; at the library's top, beside the loaded one.")
STRIP_ICONS = {"new": "file_plus", "save": "save", "as": "copy_plus"}   # the patches' strip's


def as_tip(group: str) -> str:
    """The **as** chip's hover on `group`'s strip."""
    return AS_HERE_TIP if group == LOADABLE else AS_TIP


def save_words(cur: str | None, unsaved: bool) -> str:
    """The save chip's hover for current patch `cur` (None: none loaded),
    `unsaved` when it was never opened from a file."""
    if cur is None:
        return "No patch loaded: as saves the settings as a new one"
    if unsaved:
        return "Save (⌘S): as a new patch, under a name you type (this one has no file yet)"
    return f"Save (⌘S): write the settings over {cur} (the old file goes to the trash)"


def save_chip(panel, group: str, label: str, lit: bool, *, key: str | None = None) -> bool:
    """The save chip: solid red while there is something to save (the
    panel's lit key, readable from the floor), the quiet chip when clean.
    Disabled while nothing is loaded. Returns whether it was clicked; its
    rect (``<key>.save``) and its words and whether it was lit
    (``save[<key>]``) are kept in `_state` for the tests — `key` is
    ``strip.<group>`` for a strip, ``head`` for ROUTING's head."""
    said = _read(panel, group)          # (the strip's own read, this frame)
    cur = said["current"] if said is not None else None
    key = key or f"strip.{group}"
    imgui.begin_disabled(cur is None)
    hit = ui.lit_chip(f"{label}##save", True) if lit and cur is not None \
        else ui.chip(f"{label}##save")
    imgui.end_disabled()
    _rect(panel, f"{key}.save")
    _state(panel)["save"][key] = (label, bool(lit and cur is not None))
    if said is not None and imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip(save_tip(said))
    return hit


def _has_new(panel) -> bool:
    """Is there a loadable patch behind the panel's deck for **new** to start
    over (the read's ``new``)? False with no library (a panel from a test
    without one)."""
    said = _loaded(panel)
    return bool(said is not None and said["new"])


# ---- the patch's keys ----

def keys(panel) -> None:
    """Each frame, from anywhere on the panel: ⌘S saves the panel's deck over
    its patch's file, ⌘⇧S saves it as a new patch, ⌘N makes a new one (Ctrl
    for ⌘). A save that needs a name (⌘⇧S, and ⌘S on a patch with no file)
    shows the patches section and opens its strip's name field. They stand
    down as ⌘O does (`ui_browse.chord`)."""
    from . import ui_browse  # (late: it imports this module)

    if ui_browse.chord(panel, imgui.Key.n, "N"):
        if _has_new(panel):
            _new(panel)
        return
    named = ui_browse.chord(panel, imgui.Key.s, "S", shift=True)
    if not named and not ui_browse.chord(panel, imgui.Key.s, "S"):
        return
    said = _loaded(panel)
    if said is None or said["current"] is None:
        return
    if named or said["unsaved"]:
        panel.go_page(ui.PAGE_KEYS.index("loadable"))
        _begin_save_as(panel, LOADABLE, said)
    else:
        _send(panel, Command("save", LOADABLE), f"save {LOADABLE}", (LOADABLE,))


# ---- duplicate, on GRAPH's deck row: one press, a new patch ----

DUPLICATE = "duplicate"
DUPLICATE_ID = "graph.duplicate"  # the chip's id, for `tests/ui_driver.py`
SAVE_PARAM = "preset.save_new"   # the one action: START held on a pad, a learned button, this chip
SAVED_S = 4.0                    # how long the chip shows the new patch's name
DUPLICATE_TIP = ("Save this deck as a new patch, in one press. It gets a fresh name grown from "
                 "the loaded one (moo → moo 2), in the same folder, and takes the next empty "
                 "pad. It never writes over a patch. Right-click to learn it to a desk or pad "
                 "button. ▾ beside it: save over this patch, or save under a name you type "
                 "or in a folder you pick.")
MORE_ID = "graph.duplicate.more"  # the ▾ beside it
MORE_DOT = "graph.duplicate.more.dot"        # …its edited dot, in `_state`'s rects
MORE_TIP = ("Save over this patch, or as a new one under a name you type "
            "or in a folder you pick")
EDITED_TIP = "edited since the patch loaded — save writes it"
MORE = "▾"
SAVE_AS_ID = "graph.duplicate.save_as"       # …its two items
SAVE_AS = "save as"
SAVE_TO_ID = "graph.duplicate.save_to"
SAVE_TO = "save to"
NAMING = "graph.duplicate"       # `_state`'s naming key while the deck row's field is open
FIELD_W = 200.0                  # that field, on the deck row
SAVE_AS_TIP = ("Type a name: the deck is saved as a new patch of that name in the loaded "
               "patch's folder, and takes the next empty pad. A name already taken is "
               "refused: nothing is written over.")
SAVE_TO_TIP = ("Pick a folder and a name in the file dialog. It opens in the loaded patch's "
               "folder, else the library's patches folder; the patch must stay inside that "
               "folder (subfolders and new folders are fine) so open and the pads find it.")


def duplicate_label(panel, now: float | None = None) -> str:
    """The chip's words: "duplicate", or for `SAVED_S` after a save "saved <its name>",
    less its folder and elided."""
    said = _state(panel).get("saved")
    now = imgui.get_time() if now is None else now
    if said is None or now - said[1] >= SAVED_S:
        return DUPLICATE
    return f"saved {elide(said[0].rsplit('/', 1)[-1])}"


def _saved(panel, was: str | None):
    """A save's reply heard: the deck's loaded patch, read again, is kept for
    the chip when the save made a new one."""
    def heard(reply) -> None:
        said = _loaded(panel, fresh=True)
        now = said["current"] if said is not None else None
        if reply.ok and now is not None and now != was:
            _state(panel)["saved"] = (now, imgui.get_time())
    return heard


def duplicate(panel) -> bool:
    """Press `preset.save_new` on the panel's deck (`Install.save_new`: the live state
    as a new loadable patch beside the loaded one, never over a file); once it has
    landed, the new name is kept for the chip. False with nothing to press (why a
    save made nothing is on the footer and under the bank)."""
    client = ui_client.of(panel)
    said = _loaded(panel)
    if client is None or said is None or client.describe(SAVE_PARAM) is None:
        return False
    return _send(panel, Command("press", SAVE_PARAM), DUPLICATE, (LOADABLE,),
                 _saved(panel, said["current"]))


def save_named(panel, name: str, folder: str | None = None, *,
               reopen: bool = False) -> str | None:
    """Save the panel's deck as a new patch called `name` (`save_new`:
    `Install.save_named`, never over a file); `name` is folder-qualified, or with
    `folder` one leaf in it. Once it has landed the chip shows it, as `duplicate`
    does; refused (why is on the footer), the deck row's field opens again on the
    name with `reopen`, to type another. The name sent, or None with nothing sent."""
    said = _loaded(panel)
    if said is None:
        return None
    args = {"name": name} if folder is None else {"name": name, "folder": folder}
    saved = _saved(panel, said["current"])

    def heard(reply) -> None:
        saved(reply)
        if not reply.ok and reopen:
            _begin_naming(panel, NAMING, name)
    if not _send(panel, Command("save_new", LOADABLE, args), f"save as {name}",
                 (LOADABLE,), heard):
        return None
    return name


def _name_in_folder(panel, typed: str) -> bool:
    """The deck row's field committed: `typed` in the loaded patch's folder (the
    read's ``folder``). A ``/`` typed is part of the name, never a folder."""
    said = _loaded(panel)
    folder = said["folder"] if said is not None else ""
    return save_named(panel, typed, folder, reopen=True) is not None


def begin_save_as(panel) -> None:
    """**save as**: the deck row's name field opens, holding the name one press
    would give (moo 2), selected, so typing replaces it."""
    files = _files(panel)
    if files is None:
        return
    _begin_naming(panel, NAMING, files["save_name"].rsplit("/", 1)[-1])


def _files(panel) -> dict | None:
    """The loadable patches' files as a dialog opens on them (`PanelClient.files`)."""
    client = ui_client.of(panel)
    return client.files(LOADABLE) if client is not None else None


def duplicate_w(panel) -> float:
    """The room **duplicate** takes on the deck row: the chip and its ▾, or, while a
    name is typed there, the field and its **ok** and **×**."""
    sp = imgui.get_style().item_spacing.x
    if _state(panel).get("naming") == NAMING:
        return FIELD_W + sp + ui.chip_w("ok", "×")
    return ui.chip_w(duplicate_label(panel)) + 1 + ui.chip_w(MORE)


def duplicate_chip(panel) -> bool:
    """**duplicate** on GRAPH's deck row, beside **open** (ui_browse): one press saves
    (`duplicate`), and the chip reads "saved <name>", lit, for `SAVED_S`. Its menu is
    `preset.save_new`'s, so Learn puts the same press on a desk or pad button. The ▾
    joined to its right opens **save as** (`begin_save_as`: a
    name field takes the chip's place) and **save to** (ui_browse's dialog
    in save mode). True when the chip itself was pressed."""
    if _name_field(panel, NAMING, lambda n: _name_in_folder(panel, n), width=FIELD_W):
        return False
    words = duplicate_label(panel)
    hit = ui.lit_chip(f"{words}##{DUPLICATE_ID}", words != DUPLICATE)
    client = ui_client.of(panel)
    p = client.view(SAVE_PARAM) if client is not None else None
    if p is not None:
        saved = _state(panel).get("saved")
        tip = (f"Saved {saved[0]}.\n\n{DUPLICATE_TIP}"
               if words != DUPLICATE and saved else DUPLICATE_TIP)
        panel._tip(p, tip)
        panel._ctx(p, ".duplicate")
        panel._learn_frame(p)
    if hit:
        duplicate(panel)
    _more(panel)
    return hit


# ---- new and save, on GRAPH's deck row ----

NEW = "new"
NEW_ID = "graph.new"
NEW_TIP = ("A new patch on this deck: default values, shape → scene → All outputs — a "
           "shape on every window. One undo step.")
SAVE_ID = "graph.save"     # the ▾'s save item, for `tests/ui_driver.py`


def new_w(panel) -> float:
    """The room **new** takes on the deck row; 0 where it is not drawn."""
    return ui.chip_w(NEW) if _has_new(panel) else 0.0


def _new(panel) -> None:
    """A blank patch on the deck the panel shows, on air or off (a person chose
    it), its chain laid out where the GRAPH page is looking."""
    from . import ui_graph  # (late: ui_graph imports ui_routing, which imports this)

    _send(panel, Command("new", LOADABLE, {"at": list(ui_graph.in_view(panel)), "air": True}),
          "new patch", (LOADABLE,))


def new_chip(panel) -> None:
    """**new** on GRAPH's deck row: a blank patch on the deck the panel shows, its
    chain laid out where the canvas is looking. One undo step. Nothing with no
    loaded patch (a panel from a test without a library)."""
    if not _has_new(panel):
        return
    if ui.chip(f"{NEW}##{NEW_ID}"):
        _new(panel)
    _rect(panel, NEW_ID)
    if imgui.is_item_hovered():
        ui.tooltip(NEW_TIP)


def _save_item(panel) -> None:
    """**save**, the ▾'s first item: the deck written over the patch it was loaded
    from, the old file to the trash. Disabled with nothing loaded; a patch **new**
    made and never written has no file to go over, so it opens the row's name field
    instead, as **save as** does. Nothing with no library (a panel from a
    test without one)."""
    said = _loaded(panel)
    if said is None:
        return
    cur = said["current"]
    imgui.begin_disabled(cur is None)
    picked = imgui.selectable(f"{SAVE_WORD}##{SAVE_ID}", False)[0]
    imgui.end_disabled()
    _rect(panel, SAVE_ID)
    if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip(save_tip(said))
    if not picked:
        return
    if said["unsaved"]:
        _begin_naming(panel, NAMING, "")
    else:
        _send(panel, Command("save", LOADABLE), f"save {LOADABLE}", (LOADABLE,))


def deck_edited(panel) -> bool:
    """Has the panel's deck moved off the patch it was loaded from? False with
    nothing loaded, or no library (a panel from a test without one). On the list's
    poll cadence, as the deck row is drawn every frame."""
    said = _loaded(panel)
    if said is None or said["current"] is None:
        return False
    return dirty(panel, LOADABLE, polled=True)


def _more(panel) -> None:
    """The ▾ joined to **duplicate**: **save**, then its two save-as items. A red dot
    on its top-right corner while the deck has moved off its patch (`deck_edited`) —
    what the pane strip's dot says, for the row the hand is on, since **save** is
    inside the menu and cannot light up for it."""
    from . import ui_browse  # (late: ui_browse calls back into this module)

    imgui.same_line(0, 1)
    open_ = imgui.is_popup_open(MORE_ID)
    if ui.lit_chip(f"{MORE}##{MORE_ID}", open_ or ui_browse.is_saving(panel)):
        imgui.open_popup(MORE_ID)
    edited = deck_edited(panel)
    if imgui.is_item_hovered():
        ui.tooltip(MORE_TIP + (f"\n\n{EDITED_TIP}" if edited else ""))
    _state(panel)["rects"].pop(MORE_DOT, None)
    if edited:
        _state(panel)["rects"][MORE_DOT] = ui.corner_dot()
    if imgui.begin_popup(MORE_ID):
        _save_item(panel)
        if imgui.selectable(f"{SAVE_AS}##{SAVE_AS_ID}", False)[0]:
            begin_save_as(panel)
        if imgui.is_item_hovered():
            ui.tooltip(SAVE_AS_TIP)
        if imgui.selectable(f"{SAVE_TO}##{SAVE_TO_ID}", False)[0]:
            ui_browse.open_save(panel)
        if imgui.is_item_hovered():
            ui.tooltip(SAVE_TO_TIP)
        imgui.end_popup()


def _on_deck(said: dict) -> str:
    """ "· deck 2 · off air", for a hover; "" with no meta controller."""
    return f"  ·  {said['deck']}" if said["deck"] else ""


def strip(panel, group: str) -> None:
    """◀ name ● ▶ · save · as · reset — for one registry group. On the
    loadable patches' strip (a document kind) there is no reset (`Library.reset`
    on a kind loads a loadable patch called "default", and none ships) and `new`
    starts a blank loadable patch; its name is a readout — the
    PRESETS page's list is under it. A module strip's name opens the
    group's list."""
    if group in NO_PRESETS:
        return                  # (a group with no module presets has no strip)
    if ui_kit.ready():
        from . import ui_strip  # (late: it imports this module) — on the kit (hyperspace/dkit)
        ui_strip.strip(panel, group)
        return
    said = _read(panel, group)
    if said is None:
        return
    # the deck this name is on, for the hover (`page` says it over the strip)
    on_deck = _on_deck(said) if group == LOADABLE else ""
    imgui.push_id(f"strip.{group}")
    if strip_name_field(panel, group, said, lambda n: _save_as(panel, group, n)):
        imgui.pop_id()
        return
    st = _state(panel)
    cur = said["current"]
    listing = names(panel, group)
    is_dirty = said["dirty"]
    kind = said["kind"]
    new = said["new"]
    word = SAVE_WORD
    chips = (word, "as") if kind else (word, "as", "reset")
    if new:
        chips = ("new", *chips)
    avail = imgui.get_content_region_avail().x
    width = strip_name_w(avail, chips, is_dirty)
    # narrower still (a pane with its scrollbars), the chips
    # go on a row of their own under ◀ name ▶ and the name has that row's room
    roomy = avail - _strip_beside(chips, is_dirty) >= NAME_MIN
    if not roomy:
        width = strip_name_w(avail, (), is_dirty)

    # ◀ name ▶ — the arrows step by name order; a module strip's name opens its list.
    # The loadable patches' strip is the name alone: which patch a deck holds is the
    # meta controller's to choose (open on GRAPH's deck row, a pad, the walk)
    arrows = group != LOADABLE
    imgui.begin_disabled(not listing)
    if arrows:
        if imgui.arrow_button("prev", imgui.Dir.left):
            _send(panel, Command("step", group, {"by": -1}), f"previous {group}", (group,))
        imgui.same_line(0, 2)
    label = elide(cur) if cur else "—"
    if width < name_w():                # a narrow strip: the name cut to its button
        label = ui.fit_text(label, width - 2 * imgui.get_style().frame_padding.x)
    imgui.push_style_color(imgui.Col_.button, imgui.ImVec4(0, 0, 0, 0))
    imgui.push_style_color(imgui.Col_.text, ui.DIM if cur is None else
                           imgui.ImVec4(0.92, 0.92, 0.92, 1))
    if imgui.button(f"{label}##name", imgui.ImVec2(width, 0)) and group != LOADABLE:
        imgui.open_popup("list")
    imgui.pop_style_color(2)
    _rect(panel, f"strip.{group}.name")
    if imgui.is_item_hovered():
        if cur is None:
            ui.tooltip(f"no patch loaded{on_deck}")
        elif group == LOADABLE:
            ui.tooltip(f"{cur}{on_deck}  ·  the loaded patch — open on the graph's "
                       "deck row picks another")
        else:
            ui.tooltip(f"{cur}  ·  click for the list")
    st["rects"].pop(f"strip.{group}.dot", None)
    if is_dirty:
        imgui.same_line(0, 2)
        st["rects"][f"strip.{group}.dot"] = ui.dirty_dot(EDITED_TIP)
    if arrows:
        imgui.same_line(0, 2)
        if imgui.arrow_button("next", imgui.Dir.right):
            _send(panel, Command("step", group, {"by": 1}), f"next {group}", (group,))
        _rect(panel, f"strip.{group}.next")
    imgui.end_disabled()
    if group != LOADABLE:
        _list_popup(panel, group, listing, cur)

    # (new ·) save · as (· reset on a module strip), flush right
    if roomy:
        ui.flush_right(ui.chip_w(*chips))
    if new:
        if ui.chip("new##new"):
            _new(panel)
        _rect(panel, f"strip.{group}.new")
        if imgui.is_item_hovered():
            ui.tooltip(STRIP_NEW_TIP)
        imgui.same_line()
    unsaved = said["unsaved"]
    if save_chip(panel, group, word, is_dirty):
        if unsaved:
            _begin_save_as(panel, group, said)   # unnamed: save acts as the as chip
        else:
            _send(panel, Command("save", group), f"save {group}", (group,))
    imgui.same_line()
    if ui.chip("as"):
        _begin_save_as(panel, group, said)
    _rect(panel, f"strip.{group}.as")
    if imgui.is_item_hovered():
        ui.tooltip(as_tip(group))
    if not kind:
        imgui.same_line()
        if ui.chip("reset"):
            _send(panel, Command("reset", group), f"reset {group}", (group,))
        _rect(panel, f"strip.{group}.reset")
        if imgui.is_item_hovered():
            d = said["default"]
            ui.tooltip(f"Back to the default patch — {d}" if d
                       else "Back to the values the module started with")
    imgui.pop_id()


def _save_as(panel, group: str, name: str) -> None:
    _send(panel, Command("save_as", group, {"name": name}), f"save {group} as {name}", (group,))


def _rename(panel, old: str, new: str, group: str = LOADABLE) -> None:
    _send(panel, Command("rename_patch", group, {"name": old, "to": new}),
          f"rename {old} to {new}", (group, PROJECT))


def list_row_h() -> float:
    """A row of a preset list: a chip's height (the tallest item in it)
    and the spacing under it."""
    return (imgui.get_text_line_height() + 2 * ui.CHIP_PAD.y
            + imgui.get_style().item_spacing.y)


def _list_row(panel, group: str, name: str, cur: str | None, drawn: dict, rect) -> None:
    """One row of a preset list: the name (a pick loads it), then its
    chips — `rename` and × on a loadable patch or a patch (a patch's
    row has no pick — a patch is spawned on GRAPH, never loaded), × alone
    on a module preset. What was drawn joins `drawn["rows"]` as
    ``(name, chips)``."""
    st = _state(panel)
    patch = group == PATCHES
    renamable = group == LOADABLE or patch
    key = f"rename:{group}:{name}" if patch else f"rename:{name}"
    if renamable and st["naming"] == key:          # the row is the name field
        drawn["rows"].append((name, ("field",)))
        _name_field(panel, key, lambda n, old=name: _rename(panel, old, n, group))
        return
    leaf = name
    kit = _kit_row(panel, name) if ui_kit.ready() else None
    imgui.push_style_color(imgui.Col_.text, imgui.ImVec4(0.92, 0.92, 0.92, 1))
    picked, _ = imgui.selectable(f"{name}##pick", name == cur, imgui.SelectableFlags_.allow_overlap,
                                 imgui.ImVec2(0, kit["h"]) if kit else imgui.ImVec2(0, 0))
    rect(f"row.{name}")
    if kit:
        kit["hot"] = imgui.is_item_hovered()
    imgui.pop_style_color()
    if picked and not patch:
        _send(panel, Command("load", group, {"name": name}), f"load {name}", (group,))
    chips = ("rename", "×") if renamable else ("×",)
    drawn["rows"].append((name, chips))
    if kit:     # the row's actions: icons, at its end, shown while the row is hovered
        imgui.same_line(0, 0)
        ui.flush_right(len(chips) * kit["h"] + imgui.get_style().item_spacing.x * (len(chips) - 1))
    else:
        ui.flush_right(ui.chip_w(*chips))
    imgui.push_style_color(imgui.Col_.text, ui.DIM)
    for i, chip in enumerate(chips):
        if i:
            imgui.same_line()
        if kit:
            hit = ui.chip(f"{chip}##{chip}.{name}", imgui.ImVec2(kit["h"], kit["h"]),
                          icon=ROW_ICONS[chip], variant="ghost", pill=False, reveal=kit["reveal"],
                          color=ui.DIM)
            kit["hot"] = kit["hot"] or imgui.is_item_hovered()
        else:
            hit = ui.chip(f"{chip}##{chip}.{name}")
        rect(f"{chip}.{name}")
        if imgui.is_item_hovered():
            ui.tooltip("Give it another name: the file, and every install that names it"
                       if chip == "rename" else
                       "To the trash — restore it from there (the patches section's trash)")
        if not hit:
            continue
        if chip == "rename":
            _begin_naming(panel, key, leaf)
        else:
            _send(panel, Command("trash", group, {"name": name}), f"trash {name}", (group,))
    imgui.pop_style_color()
    if kit:
        _kit_row_end(panel, kit, name, name == cur)


# ---- a row on the kit (hyperspace/dkit) ----

ROW_ICONS = {"rename": "pencil", "×": "trash_2"}    # a row's actions, as Lucide draws them
ROW_INSET = 8.0          # px: a row's words in from its band (tokens.SPACE[2])


def _kit_row(panel, name: str) -> dict:
    """Begin a list row on the kit: the row's height (a chip's, so the list's
    pitch is `list_row_h` as before), the draw list split so the row's band
    goes UNDER what the selectable and its actions draw, imgui's own
    selectable highlight cleared — the kit draws the band — and how far
    the row's actions are shown (eased on last frame's hover of the row or
    of either action: an action takes the hover from the row it is on)."""
    k = ui_kit.begin(panel)
    p = imgui.get_cursor_screen_pos()
    h = imgui.get_text_line_height() + 2 * ui.CHIP_PAD.y
    dl = imgui.get_window_draw_list()
    dl.channels_split(2)
    dl.channels_set_current(1)
    clear = imgui.ImVec4(0, 0, 0, 0)
    for c in (imgui.Col_.header, imgui.Col_.header_hovered, imgui.Col_.header_active):
        imgui.push_style_color(c, clear)
    imgui.push_style_var(imgui.StyleVar_.selectable_text_align, imgui.ImVec2(0.0, 0.5))
    imgui.indent(ROW_INSET)             # the words clear of the band's red edge
    hot = _state(panel).setdefault("row_hot", {})
    return {"k": k, "x": p.x, "y": p.y, "w": imgui.get_content_region_avail().x, "h": h,
            "dl": dl, "hot": False,
            "reveal": k.anim.to(f"row:{name}:reveal", 1.0 if hot.get(name) else 0.0)}


def _kit_row_end(panel, kit: dict, name: str, loaded: bool) -> None:
    """End a list row on the kit: the band under it — the loaded patch an
    `accent` band with the one red at its left edge; a hovered row `muted`,
    half strength — and the draw list merged back."""
    k, dl = kit["k"], kit["dl"]
    imgui.unindent(ROW_INSET)
    imgui.pop_style_var()
    imgui.pop_style_color(3)
    _state(panel)["row_hot"][name] = kit["hot"]
    dl.channels_set_current(0)
    x, y, w, h = kit["x"], kit["y"], kit["w"], kit["h"]
    r = ui_kit.mod("tokens").RADII["md"]
    hot = k.anim.to(f"row:{name}:hot", 1.0 if kit["hot"] else 0.0)
    if loaded:
        dl.add_rect_filled(imgui.ImVec2(x, y), imgui.ImVec2(x + w, y + h),
                           imgui.color_convert_float4_to_u32(imgui.ImVec4(*k.col("accent"))), r)
        dl.add_rect_filled(imgui.ImVec2(x, y + 4), imgui.ImVec2(x + 2, y + h - 4), ui.u32(ui.RED), 1.0)
    elif hot > 0.01:
        dl.add_rect_filled(imgui.ImVec2(x, y), imgui.ImVec2(x + w, y + h),
                           imgui.color_convert_float4_to_u32(imgui.ImVec4(*k.col("muted", 0.5 * hot))), r)
    dl.channels_merge()


def _list_popup(panel, group: str, listing: list[str], cur: str | None) -> None:
    """A module strip's list, the popup its name opens: every loadable patch of the
    group, the loaded one selected, × on each (to the trash). Past
    LIST_ROWS rows it scrolls in its own child. What was drawn is kept in
    `_state`'s ``list`` for the tests."""
    st = _state(panel)
    if not imgui.begin_popup("list"):
        return
    drawn: dict = {"group": group, "rows": [], "foot": [], "rects": {}}
    st["list"] = drawn

    def rect(key: str) -> None:
        a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        drawn["rects"][key] = (a.x, a.y, b.x, b.y)

    ui._micro(group)
    style = imgui.get_style()
    wide = (max([imgui.calc_text_size(n).x for n in listing] or [0.0])
            + 3 * style.item_spacing.x + ui.chip_w("×"))
    imgui.dummy(imgui.ImVec2(wide + style.scrollbar_size, 0))     # the list's width
    if not listing:
        imgui.text_disabled("no patches — save as makes one")
    else:
        size = imgui.ImVec2(wide + style.scrollbar_size,
                            list_row_h() * min(len(listing), LIST_ROWS))
        if imgui.begin_child("##rows", size):
            for name in listing:
                _list_row(panel, group, name, cur, drawn, rect)
        imgui.end_child()
        rect("rows")
    imgui.end_popup()


# ---- the PRESETS page ----

def page(panel) -> None:
    """The page, top to bottom (the module docstring): the preset strip,
    the library's warning and error, the browser (the spawnable patches'
    chip and the trash's on its line)."""
    from . import ui_patch_browser

    said = _loaded(panel, dirty=True)   # (the strip's read, this frame)
    if said is None or not said["kind"]:
        return
    client = ui_client.of(panel)
    lines = client.lines() if client is not None else None
    _state(panel)["page"] = {"rows": [], "foot": [], "rects": {}}   # the trash's count and rect
    ui._micro("patch")
    if said["deck"]:        # its own room, so no name is cut for it
        imgui.same_line()
        ui._micro(said["deck"], ui.DIM if said["on_air"] else ui.RED)
    strip(panel, LOADABLE)
    if lines is not None:
        notes(lines)
    imgui.separator()
    ui_patch_browser.draw(panel)


TRASH_ID = "trash##trash"       # the trash's chip: Lucide's archive (off the kit, the word)
TRASH_TIP = ("What × and rename sent to the trash, and every older version a "
             "save replaced: restore puts one back")


def trash_chip_w(panel) -> float:
    """The room `trash_chip` takes: none while the trash is empty."""
    return ui.icon_chip_w(TRASH_ID) if trashed(panel) else 0.0


def trash_chip(panel) -> None:
    """The trash, only while it holds something: Lucide's archive on a
    square chip, its hover saying how many files it holds, a click opening
    its popup (`_trash_popup`), which restores a file. What was drawn is
    kept in `_state`'s ``page`` for the tests: the count's line, the rect."""
    st = _state(panel)
    bin_ = trashed(panel)
    if not bin_:
        return
    drawn = st.setdefault("page", {"rows": [], "foot": [], "rects": {}})
    hit = ui.icon_chip(TRASH_ID, "archive")
    line = f"trash ({len(bin_)})"
    drawn["foot"].append(line)
    a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    drawn["rects"]["trash"] = (a.x, a.y, b.x, b.y)
    if hit:
        st["empty_armed"] = None
        imgui.open_popup("trash")
    if imgui.is_item_hovered():
        ui.tooltip(f"{line}\n{TRASH_TIP}")
    _trash_popup(panel, bin_)


def _trash_popup(panel, bin_: list) -> None:
    """The trash, a popup off its chip (`trash_chip`): every
    file it holds, newest first — every group and the shows a rename kept,
    for "empty" deletes what is listed and nothing else — each with
    `restore`, in a child that scrolls past LIST_ROWS rows; then "empty
    trash…", which asks once in place: it becomes "delete N files for
    good? — click again" in the warning ink for EMPTY_S; a second click in
    that time empties, anything else (the time running out, the popup
    closing, any other click) disarms it. No modal: the show runs on."""
    st = _state(panel)
    if not imgui.begin_popup("trash"):
        st["empty_armed"] = None                       # closed: disarmed
        return
    drawn: dict = {"rows": [], "rects": {}, "empty": None}
    st["trash_view"] = drawn

    def rect(key: str) -> None:
        a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        drawn["rects"][key] = (a.x, a.y, b.x, b.y)

    n = len(bin_)
    ui._micro(f"trash  ·  {n} file{'' if n == 1 else 's'}")
    style = imgui.get_style()
    gw = max([imgui.calc_text_size(trash_tag(t)).x for t in bin_] or [0.0])
    nw = max([imgui.calc_text_size(t["name"]).x for t in bin_] or [0.0])
    ww = imgui.calc_text_size("Oct 30 00:00").x
    sp = 2 * style.item_spacing.x
    wide = gw + nw + ww + 3 * sp + ui.chip_w("restore") + style.scrollbar_size
    row_h = imgui.get_frame_height_with_spacing()
    if bin_ and imgui.begin_child("##trash.rows",
                                  imgui.ImVec2(wide, row_h * min(n, LIST_ROWS))):
        for i, item in enumerate(bin_):
            x = imgui.get_cursor_pos_x()
            imgui.align_text_to_frame_padding()
            imgui.text_disabled(trash_tag(item))       # an old row says so in itself
            imgui.same_line(x + gw + sp)
            imgui.text(item["name"])
            imgui.same_line(x + gw + nw + 2 * sp)
            imgui.text_disabled(item["when"])
            imgui.same_line(x + gw + nw + ww + 3 * sp)
            hit = ui.chip(f"restore##restore.{i}")
            rect(f"restore.{i}")
            drawn["rows"].append((item["group"], item["name"], item["when"]))
            drawn.setdefault("tags", []).append(trash_tag(item))
            if imgui.is_item_hovered():
                ui.tooltip(f"{item['file']} — back into {item['group']}/, never over a "
                           "file: a name that is taken gets the next free one")
            if hit:
                _send(panel, Command("restore", item["path"]), f"restore {item['name']}",
                      (item["group"], PROJECT, LOADABLE))
        imgui.end_child()
        rect("rows")
    imgui.separator()
    if n == 0:
        # nothing to empty, so no chip to arm ("delete 0 files for good?")
        st["empty_armed"] = None
        drawn["empty"] = None
        imgui.end_popup()
        return
    now = imgui.get_time()
    armed = st.get("empty_armed")
    if armed is not None and now - armed > EMPTY_S:
        armed = st["empty_armed"] = None
    label = (f"delete {n} file{'' if n == 1 else 's'} for good? — click again"
             if armed is not None else "empty trash…")
    elsewhere = imgui.is_mouse_clicked(0) or imgui.is_mouse_clicked(1)
    if armed is not None:
        imgui.push_style_color(imgui.Col_.text, ui.WARN)
    hit = ui.chip(f"{label}##empty")
    if armed is not None:
        imgui.pop_style_color()
    rect("empty")
    drawn["empty"] = label
    hov = imgui.is_item_hovered()
    if hov:
        ui.tooltip("Delete every file listed here for good — the one delete in "
                   "the app that keeps no copy. Asks once: click again within "
                   f"{EMPTY_S:.0f} s")
    if hit:
        if armed is not None:
            st["empty_armed"] = None
            _send(panel, Command("empty_trash"), "empty the trash", (LOADABLE,))
            imgui.close_current_popup()
        else:
            st["empty_armed"] = now
    elif armed is not None and elsewhere and not hov:
        st["empty_armed"] = None                       # any other click: disarmed
    imgui.end_popup()


# ---- the spawnable patches ----

GROUPS_ID = "saved groups##presets.patches"     # their chip: Lucide's boxes (off the kit, the words)
GROUPS_TIP = ("Saved groups: node groups saved on GRAPH (a group's menu, save as patch…) "
              "and spawned there. Rename one here, or send it to the trash.")
GROUPS_W = 220.0        # px: the least their list is wide


def groups_chip_w(panel) -> float:
    """The room `groups_chip` takes: none while no spawnable patch is saved."""
    return ui.icon_chip_w(GROUPS_ID) if names(panel, PATCHES) else 0.0


def groups_chip(panel) -> None:
    """The spawnable patches (`Library.list(PATCHES)`), only while there is
    one: Lucide's boxes on a square chip, its hover saying what they are, a
    click opening their list as a popup — each a row of the list's own
    (`_list_row`): rename, and × to the trash. No spawn from here: that is
    GRAPH's (its head's **patches** chip, the canvas's **spawn ▸**). The
    chip's rect is kept in `_state`'s ``page``, what the popup drew in its
    ``patches``."""
    st = _state(panel)
    rows = names(panel, PATCHES)
    if not rows:
        return
    if ui.icon_chip(GROUPS_ID, "boxes"):
        imgui.open_popup("presets.patches")
    a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    st.setdefault("page", {"rows": [], "foot": [], "rects": {}})["rects"]["groups"] = (
        a.x, a.y, b.x, b.y)
    if imgui.is_item_hovered():
        ui.tooltip(GROUPS_TIP)
    if not imgui.begin_popup("presets.patches"):
        return
    drawn: dict = {"rows": [], "foot": [], "rects": {}, "group": PATCHES}
    st["patches"] = drawn

    def rect(key: str) -> None:
        a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        drawn["rects"][key] = (a.x, a.y, b.x, b.y)

    n = len(rows)
    ui._micro(f"saved groups  ·  {n}")
    style = imgui.get_style()
    wide = max(GROUPS_W, max(imgui.calc_text_size(r).x for r in rows)
               + 4 * style.item_spacing.x + 2 * imgui.get_frame_height())
    size = imgui.ImVec2(wide + style.scrollbar_size, list_row_h() * min(n, LIST_ROWS))
    if imgui.begin_child("##rows", size):
        for name in rows:
            _list_row(panel, PATCHES, name, None, drawn, rect)
    imgui.end_child()
    imgui.end_popup()


# ---- the show: one line ----

def show_line(panel, lines: dict) -> None:
    """What a show is, in one line (SHOW_LINE, SHOW_TIP on hover); then
    its name ● · open ▾ · save · as · new, the install as the library's
    `lines` read says it. It is the SYSTEM section's (`Panel._page_system`);
    its right edge is kept in `_state`'s ``show_right``. The pads are the desk's to set; the startup
    loadable patch stays whatever the file says."""
    proj = lines["install"]
    imgui.push_id("show")
    # the line's right edge: a chip that would pass it starts a new row
    # (GRAPH's side pane; every page has the room for one row)
    right = imgui.get_cursor_screen_pos().x + imgui.get_content_region_avail().x
    _state(panel)["show_right"] = right
    ui._micro(ui.fit_micro(SHOW_LINE, right - imgui.get_cursor_screen_pos().x))
    _rect(panel, "show.line")
    if imgui.is_item_hovered():
        ui.tooltip(SHOW_TIP)
    if _name_field(panel, PROJECT, lambda n: _project_save_as(panel, n)):
        imgui.pop_id()
        return
    ui._readout(proj["name"])
    _rect(panel, "show.name")
    if imgui.is_item_hovered():
        ui.tooltip(proj["path"] if proj["path"] else
                   "not saved yet — save writes it into the library")
    if proj["dirty"]:
        imgui.same_line(0, 4)
        imgui.text_colored(ui.RED, "●")
        _rect(panel, "show.dot")
        if imgui.is_item_hovered():
            ui.tooltip("the install differs from its file: the meta controller (tempo, hands, "
                       "the analyzer, output) or its pads")
    _beside(right, SHOW_W)
    imgui.set_next_item_width(SHOW_W)
    if imgui.begin_combo("##shows", "open"):
        listing = names(panel, PROJECT)
        if not listing:
            imgui.text_disabled("no saved installs")
        for name in listing:
            picked, _ = imgui.selectable(name, name == proj["stem"])
            if picked:
                _send(panel, Command("install_open", INSTALLS, {"name": name}),
                      f"open install {name}", (LOADABLE,))
        imgui.end_combo()
    _rect(panel, "show.menu")
    if imgui.is_item_hovered():
        ui.tooltip("Open another install from the library")
    _beside(right, ui.chip_w("save"))
    if ui.chip("save"):
        _send(panel, Command("install_save", INSTALLS), "save the install", (PROJECT,))
    _rect(panel, "show.save")
    if imgui.is_item_hovered():
        ui.tooltip("Save the install — the meta controller (tempo, hands, the analyzer, output) "
                   "and its pads")
    _beside(right, ui.chip_w("as"))
    if ui.chip("as"):
        _begin_naming(panel, PROJECT, proj["name"])
    _rect(panel, "show.save_as")
    if imgui.is_item_hovered():
        ui.tooltip("Save the install under another name")
    _beside(right, ui.chip_w("new"))
    if ui.chip("new"):
        _send(panel, Command("install_new", INSTALLS), "new install", (LOADABLE,))
    _rect(panel, "show.new")
    if imgui.is_item_hovered():
        ui.tooltip("A new install: fresh state, every pad empty")
    imgui.pop_id()


def _beside(right: float, w: float) -> None:
    """The next item, `w` wide, on the line of the one before when it ends
    by `right`; else (a narrow pane) on a row of its own."""
    if imgui.get_item_rect_max().x + imgui.get_style().item_spacing.x + w <= right:
        imgui.same_line()


def _project_save_as(panel, name: str) -> None:
    _send(panel, Command("install_save", INSTALLS, {"name": name}), f"save the install as {name}",
          (PROJECT,))


# ---- the library's lines ----

def notes(lines: dict) -> None:
    """The library's warning and error lines, as its `lines` read says them.
    Its status line is news from every part of the app (a device connected,
    a playlist stepping): the footer says that, this page does not."""
    imgui.push_style_color(imgui.Col_.text, ui.WARN)
    if lines["warning"]:
        imgui.text_wrapped(lines["warning"])
    if lines["error"]:
        imgui.text_wrapped(lines["error"])
    imgui.pop_style_color()
