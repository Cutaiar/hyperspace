"""An audio interface's body in GRAPH's side pane (its node selected): its
channels, whether it is there, and the analyzers listening to it as rows, each
with its name, the channels it taps, its band preset and a delete, and an
add-analyzer action.

An analyzer is an entry of the shared device list (`interface_map`), so every
edit here is `DeviceList.update` or `adopt` and then `DeviceRegistry.relist`: the
device reopens, the engine's `Listener` keeps its layout and knobs, and the
other Mac follows. A delete is GRAPH's own removal question
(`ui_graph.remove_devices`). The name, the taps and the source are the entry's
and outlast a relaunch; which band preset an analyzer is on is the panel's
`Control`'s, for the run only.

The functions that edit take the panel and say what they refused in words;
`body` draws. `name_field` is the one name field: an analyzer whose source is not an
interface (``audio``, ``mic``) has it on its own pane (`ui_analyzers.body`). A row
scrolled out of the pane is a gap of its last height, so a long list costs what it shows. Control ids (the text after ``##``): ``interface.<role>.name``,
``interface.<role>.ch.<n>``, ``interface.<role>.preset``,
``interface.<role>.remove``, and on the interface's own role
``interface.<role>.add``, ``interface.<role>.newpreset`` and ``interface.<role>.here``
(which hardware it opens on this Mac: `DeviceList.set_device_here`, never the shared
list).
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import interface_map, ui, ui_analyzers

NO_LIST = "no device list on this Mac: analyzers can't be edited here"
NO_CHANNELS = "its channels are listed once the interface is connected"
NO_ANALYZERS = "no analyzer listens to this interface yet"
NEW_PRESET = "new patch"
ADD = "add"
ADD_TIP = ("Add an analyzer on this interface: its channel and its band patch, set here "
           "and changed any time. It is listed with the interface on every Mac.")
NAME_HINT = "name"
NAME_TIP = "What this analyzer is called, on the canvas and in the route picker. Enter keeps it."
REMOVE = "×"
REMOVE_TIP = "Remove this analyzer from the device list (asks first: its routes rest)"
CHANNELS_TIP = ("The channels this analyzer listens to, summed to one. An even share stays "
                "even as you pick; gains set by hand stay as they are. One channel stays.")
GONE_TIP = "The interface has no channel {c}: click to drop it."
CUT = "the name was cut to {n} characters"
DROPPED = "{name} was not opened on {role}"
NOT_RUNNING = "{role} is not running"
PRESET_TIP = "Its band patch: opens on this analyzer. Which patch it is on is kept for this run."
NEW_PRESET_TIP = "The band patch a new analyzer opens on; none leaves the default bands."
SHARED = "shares channels with {others}"
HERE_SHARED = "on this Mac: {d} (as listed)"
HERE_MINE = "on this Mac: {d}"
AS_LISTED = "as listed: {d}"
HERE_TIP = ("Which hardware this interface opens on this Mac only. Its analyzers and their "
            "names stay shared, so a patch reads the same lanes on both Macs; the other Mac "
            "keeps its own pick.")


def state(panel) -> dict:
    """The pane's own state: each analyzer's name as typed and not yet kept, the band
    patch a new analyzer opens on, per interface, the last refusal's words, and each row's
    last drawn height (`heights`) at the width it was drawn (`width`)."""
    return panel.__dict__.setdefault(
        "_interface_state", {"draft": {}, "preset": {}, "said": "", "heights": {}, "width": 0.0})


def is_interface_node(n) -> bool:
    """Is GRAPH node `n` an interface's (an `audio-in` device's)?"""
    return n.kind == "device" and getattr(n.ref, "kind", "") == "audio-in"


def _registry(panel):
    return getattr(panel, "devices", None)


def store_of(panel):
    """The shared device list this panel edits, or None with none."""
    return getattr(_registry(panel), "store", None)


def entries_of(panel) -> list[dict]:
    """The device list as the registry runs it."""
    return list(getattr(_registry(panel), "entries", None) or ())


def _relist(panel) -> None:
    """Apply the device list as the store has it."""
    regs = _registry(panel)
    if regs is not None:
        regs.relist()


def _said(panel, words: str) -> str:
    state(panel)["said"] = words
    return words


def _entry(panel, role: str) -> dict | None:
    return next((e for e in entries_of(panel) if e.get("role") == role), None)


def shared_device(panel, role: str) -> str:
    """The hardware the shared list names for interface `role` (what a Mac with no word of
    its own opens); "" when the list holds no such role."""
    store = store_of(panel)
    entry = next((e for e in getattr(store, "raw", None) or () if e.get("role") == role), None)
    return str((entry or {}).get("device") or "")


def set_here_device(panel, role: str, device: str | None) -> None:
    """Interface `role` opens `device` on this Mac only (`DeviceList.set_device_here`); None,
    or the shared list's own, goes back to what the list names. The registry relisted."""
    store = store_of(panel)
    if store is None or not hasattr(store, "set_device_here"):
        _said(panel, NO_LIST)
        return
    store.set_device_here(role, None if device in (None, shared_device(panel, role)) else device)
    _relist(panel)
    _said(panel, "")


def _here_row(panel, device) -> None:
    """Which hardware this interface opens on this Mac: the shared list's, or one of this
    Mac's inputs. The inputs are asked for only while the combo is open."""
    store = store_of(panel)
    if store is None or not hasattr(store, "device_here"):
        return
    role = device.role
    shared = shared_device(panel, role)
    mine = store.device_here(role)
    imgui.set_next_item_width(-1)
    if imgui.begin_combo(f"##interface.{role}.here", HERE_MINE.format(d=mine) if mine
                         else HERE_SHARED.format(d=shared or "nothing")):
        if imgui.selectable(AS_LISTED.format(d=shared or "nothing"), mine is None)[0]:
            set_here_device(panel, role, None)
        for name in type(device).inputs() if hasattr(type(device), "inputs") else ():
            if imgui.selectable(f"{name}##interface.{role}.here.{name}", mine == name)[0]:
                set_here_device(panel, role, name)
        imgui.end_combo()
    if imgui.is_item_hovered():
        ui.tooltip(HERE_TIP)


def rename(panel, role: str, name: str) -> str | None:
    """Give analyzer `role` the name `name` (`interface_map.validate_name`): the entry's
    `name` through `DeviceList.update`, then the registry relisted. None when kept; else
    the words it was refused in."""
    store = store_of(panel)
    if store is None:
        return _said(panel, NO_LIST)
    try:
        text = interface_map.validate_name(name)
    except ValueError as e:
        return _said(panel, str(e))
    if not store.update(role, name=text):
        return _said(panel, f"{role} is no longer in the device list")
    _relist(panel)
    _said(panel, CUT.format(n=interface_map.NAME_MAX) if interface_map.name_is_cut(name) else "")
    return None


def retap(panel, role: str, channels, n_channels: int) -> str | None:
    """Point analyzer `role` at `channels` of its interface (`interface_map.retaps`: the
    gains of channels that stay are kept, a channel the interface lacks is dropped): the
    entry's `taps` through `DeviceList.update`, then the registry relisted. None when
    kept; else the words it was refused in."""
    store = store_of(panel)
    if store is None:
        return _said(panel, NO_LIST)
    held = _entry(panel, role)
    try:
        taps = interface_map.retaps((held or {}).get("taps"), sorted(channels), n_channels)
    except ValueError as e:
        return _said(panel, str(e))
    if not store.update(role, taps=taps):
        return _said(panel, f"{role} is no longer in the device list")
    _relist(panel)
    _said(panel, "")
    return None


def toggled(have, channel: int) -> list[int]:
    """`have` with `channel` picked if it was not, dropped if it was."""
    out = list(dict.fromkeys(have))
    if channel in out:
        out.remove(channel)
    else:
        out.append(channel)
    return out


def first_free_channel(rows: list[interface_map.Row], n_channels: int) -> int:
    """The lowest channel of 1..`n_channels` no analyzer taps, else 1."""
    taken = {c for r in rows for c in r.channels}
    return next((c for c in range(1, n_channels + 1) if c not in taken), 1)


def land_preset(panel, role: str, name: str) -> bool:
    """Open band preset `name` on analyzer `role` (`Control.load_preset`). False, said, when
    there is no control, the analyzer is not running, or the preset would not open."""
    control = getattr(panel, "control", None)
    find = getattr(getattr(panel, "audio", None), "analyzer", None)
    if control is None or not hasattr(control, "load_preset"):
        _said(panel, DROPPED.format(name=name, role=role))
        return False
    if find is None or find(role) is None:
        _said(panel, NOT_RUNNING.format(role=role) + f": {name} was not opened")
        return False
    if not control.load_preset(name, role):
        _said(panel, DROPPED.format(name=name, role=role))
        return False
    return True


def add_analyzer(panel, device, preset: str | None = None) -> str | None:
    """List a new analyzer on interface `device`: the next free role
    (`interface_map.next_role`), an entry on its first untapped channel
    (`interface_map.analyzer_entry`) adopted into the shared list, the registry relisted
    (which opens it and lists its `Listener`), and band preset `preset` landed on it. What
    an earlier analyzer of that role was on is forgotten (`Control.forget`), so it starts
    on no patch. The new role, or None with the words said."""
    store = store_of(panel)
    if store is None:
        _said(panel, NO_LIST)
        return None
    taken = [*store.raw]
    mine = interface_map.rows(taken, device.role)
    role = interface_map.next_role(taken, device.role)
    entry = interface_map.analyzer_entry(device.role, role, "",
                                         (first_free_channel(mine, device.channels),))
    role = store.adopt(entry)
    control = getattr(panel, "control", None)
    if control is not None and hasattr(control, "forget"):
        control.forget(role)
    _relist(panel)
    _said(panel, "")
    if preset:
        land_preset(panel, role, preset)
    return role


def remove_analyzer(panel, role: str) -> None:
    """Ask GRAPH's removal question for analyzer `role`."""
    from . import ui_graph
    ui_graph.remove_devices(panel, f"device:{role}")


# ---- drawing ----

def _wrapped(items) -> list[bool]:
    """Chips `items` (``(label, lit, tip, colour)``, the label ``<words>##<id>``) side by
    side, wrapping to a new line where the next would pass the pane's right edge. Which were
    clicked, in order."""
    right = imgui.get_cursor_screen_pos().x + imgui.get_content_region_avail().x
    gap = imgui.get_style().item_spacing.x
    hits = []
    for i, (label, lit, tip, colour) in enumerate(items):
        if i and imgui.get_item_rect_max().x + gap + ui.chip_w(label) <= right:
            imgui.same_line()
        hits.append(ui.lit_chip(label, lit, colour))
        if tip and imgui.is_item_hovered():
            ui.tooltip(tip)
    return hits


def _channels_line(device, n: int) -> None:
    """Every channel of the interface by the name it has (`interface_map.channel_labels`),
    wrapped within the pane."""
    if n < 1:
        imgui.text_disabled(NO_CHANNELS)
        return
    labels = interface_map.channel_labels(device.channel_names(), n)
    imgui.push_text_wrap_pos(0.0)
    imgui.text_disabled("  ".join(labels))
    imgui.pop_text_wrap_pos()


def prune_drafts(panel, keep) -> None:
    """Forget the names typed and not kept of every role but `keep`."""
    draft = state(panel)["draft"]
    for role in [r for r in draft if r not in keep]:
        del draft[role]


def name_field(panel, role: str, name: str, room: float = 0.0) -> None:
    """Analyzer `role`'s name field, `room` px short of the row's right edge: what is typed
    stays until Enter or leaving the field keeps it (`rename`). Control id
    ``interface.<role>.name``."""
    st = state(panel)
    draft = st["draft"].get(role, name)
    imgui.set_next_item_width(-room if room else -1)
    changed, text = ui.input_text_with_hint(
        f"##interface.{role}.name", role, draft, imgui.InputTextFlags_.enter_returns_true)
    if changed:
        st["draft"].pop(role, None)
        rename(panel, role, text)
    elif imgui.is_item_active():
        st["draft"][role] = text
    else:
        kept = st["draft"].pop(role, None)
        if imgui.is_item_deactivated() and kept is not None and kept != name:
            rename(panel, role, kept)
    if imgui.is_item_hovered():
        ui.tooltip(NAME_TIP)


def _preset_row(panel, role: str, width: float) -> None:
    """Analyzer `role`'s band preset: the combo; a pick opens it on the analyzer."""
    control = getattr(panel, "control", None)
    if control is None or not hasattr(control, "load_preset"):
        return
    cur = control.current.get(role)
    shown = (cur + (" ●" if control.moved(role) else "")) if cur else ui_analyzers.NO_PRESET
    pick = ui_analyzers.preset_picker(panel, f"interface.{role}.preset", width, shown, cur)
    if imgui.is_item_hovered():
        ui.tooltip(PRESET_TIP)
    if pick is not None:
        land_preset(panel, role, pick)


def _analyzer_row(panel, row: interface_map.Row, n: int, names: dict[str, str]) -> None:
    imgui.push_id(f"interface.{row.role}")
    try:
        name_field(panel, row.role, row.name,
                   ui.button_w(REMOVE) + imgui.get_style().item_spacing.x)
        imgui.same_line()
        if ui.button(f"{REMOVE}##interface.{row.role}.remove"):
            remove_analyzer(panel, row.role)
        if imgui.is_item_hovered():
            ui.tooltip(REMOVE_TIP)
        if n >= 1:
            shown = [*range(1, n + 1), *(c for c in sorted(row.channels) if c > n)]
            picks = _wrapped([
                (f"{c}##interface.{row.role}.ch.{c}", c in row.channels,
                 GONE_TIP.format(c=c) if c > n else CHANNELS_TIP, ui.WARN if c > n else None)
                for c in shown])
            for c, hit in zip(shown, picks):
                if hit:
                    retap(panel, row.role, toggled(row.channels, c), n)
        else:
            imgui.text_disabled(
                "listens to " + (", ".join(str(c) for c in row.channels) or "nothing"))
        _preset_row(panel, row.role, -1)
        if row.overlap:
            imgui.push_text_wrap_pos(0.0)
            imgui.text_colored(ui.FAINT, SHARED.format(
                others=", ".join(names.get(o) or o for o in row.overlap)))
            imgui.pop_text_wrap_pos()
    finally:
        imgui.pop_id()


def _rows(panel, rows: list[interface_map.Row], n: int) -> None:
    """The analyzer rows; one scrolled out of the pane is a gap as high as it was last drawn."""
    st = state(panel)
    width = imgui.get_content_region_avail().x
    if width != st["width"]:
        st["heights"].clear()
        st["width"] = width
    names = {r.role: r.name for r in rows}
    for row in rows:
        h = st["heights"].get(row.role)
        if h is not None and not imgui.is_rect_visible(imgui.ImVec2(1, h)):
            imgui.dummy(imgui.ImVec2(1, h))
            continue
        top = imgui.get_cursor_pos_y()
        _analyzer_row(panel, row, n, names)
        imgui.spacing()
        st["heights"][row.role] = imgui.get_cursor_pos_y() - top


def _add_row(panel, device) -> None:
    st = state(panel)
    control = getattr(panel, "control", None)
    can_preset = control is not None and hasattr(control, "load_preset")
    chosen = st["preset"].get(device.role)
    if can_preset:
        room = -(ui.chip_w(ADD) + imgui.get_style().item_spacing.x)
        pick = ui_analyzers.preset_picker(panel, f"interface.{device.role}.newpreset", room,
                                          chosen or NEW_PRESET, chosen)
        if imgui.is_item_hovered():
            ui.tooltip(NEW_PRESET_TIP)
        if pick is not None:
            st["preset"][device.role] = pick
        imgui.same_line()
    if ui.chip(f"{ADD}##interface.{device.role}.add"):
        add_analyzer(panel, device, st["preset"].get(device.role))
    if imgui.is_item_hovered():
        ui.tooltip(ADD_TIP)


def body(panel, device) -> None:
    """The side pane's view of interface `device`. With no device list on this Mac its rows
    are shown and disabled."""
    st = state(panel)
    n = int(device.channels)
    last = str(device.last or "")
    if last:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_disabled(last)
        imgui.pop_text_wrap_pos()
    _here_row(panel, device)
    _channels_line(device, n)
    imgui.separator()
    rows = interface_map.rows(entries_of(panel), device.role)
    prune_drafts(panel, {r.role for r in rows})
    editable = store_of(panel) is not None
    if not rows:
        imgui.text_disabled(NO_ANALYZERS)
    imgui.begin_disabled(not editable)
    _rows(panel, rows, n)
    if editable:
        _add_row(panel, device)
    imgui.end_disabled()
    if not editable:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_colored(ui.WARN, NO_LIST)
        imgui.pop_text_wrap_pos()
        return
    if st["said"]:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_colored(ui.WARN, st["said"])
        imgui.pop_text_wrap_pos()
