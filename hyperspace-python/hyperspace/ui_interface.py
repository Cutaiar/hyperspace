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
`body` draws. Control ids (the text after ``##``): ``interface.<role>.name``,
``interface.<role>.ch.<n>``, ``interface.<role>.preset``,
``interface.<role>.remove``, and on the interface's own role
``interface.<role>.add`` and ``interface.<role>.newpreset``.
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
CHANNELS_TIP = ("The channels this analyzer listens to, summed to one at an even share. "
                "Pick as many as you like; one stays.")
PRESET_TIP = "Its band patch: opens on this analyzer. Which patch it is on is kept for this run."
NEW_PRESET_TIP = "The band patch a new analyzer opens on; none leaves the default bands."
SHARED = "shares channels with {others}"


def state(panel) -> dict:
    """The pane's own state: each analyzer's name as typed and not yet kept, the band
    patch a new analyzer opens on, per interface, and the last refusal's words."""
    return panel.__dict__.setdefault("_interface_state", {"draft": {}, "preset": {}, "said": ""})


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
    _said(panel, "")
    return None


def retap(panel, role: str, channels, n_channels: int) -> str | None:
    """Point analyzer `role` at `channels` of its interface (`interface_map.taps_for`
    against the interface's `n_channels`): the entry's `taps` through `DeviceList.update`,
    then the registry relisted. None when kept; else the words it was refused in."""
    store = store_of(panel)
    if store is None:
        return _said(panel, NO_LIST)
    try:
        taps = interface_map.taps_for(sorted(channels), n_channels)
    except ValueError as e:
        return _said(panel, str(e))
    if not store.update(role, taps=taps):
        return _said(panel, f"{role} is no longer in the device list")
    _relist(panel)
    _said(panel, "")
    return None


def toggled(have, channel: int) -> list[int]:
    """`have` with `channel` picked if it was not, dropped if it was."""
    out = list(have)
    if channel in out:
        out.remove(channel)
    else:
        out.append(channel)
    return out


def first_free_channel(rows: list[interface_map.Row], n_channels: int) -> int:
    """The lowest channel of 1..`n_channels` no analyzer taps, else 1."""
    taken = {c for r in rows for c in r.channels}
    return next((c for c in range(1, n_channels + 1) if c not in taken), 1)


def add_analyzer(panel, device, preset: str | None = None) -> str | None:
    """List a new analyzer on interface `device`: the next free role
    (`interface_map.next_role`), an entry on its first untapped channel
    (`interface_map.analyzer_entry`) adopted into the shared list, the registry relisted
    (which opens it and lists its `Listener`), and band preset `preset` landed on it.
    The new role, or None with the words said."""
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
    _relist(panel)
    control = getattr(panel, "control", None)
    if preset and control is not None and hasattr(control, "load_preset"):
        control.load_preset(preset, role)
    _said(panel, "")
    return role


def remove_analyzer(panel, role: str) -> None:
    """Ask GRAPH's removal question for analyzer `role`."""
    from . import ui_graph
    ui_graph.remove_devices(panel, f"device:{role}")


# ---- drawing ----

def _wrapped(items) -> list[bool]:
    """Chips `items` (``(label, lit, tip)``, the label ``<words>##<id>``) side by side,
    wrapping to a new line where the next would pass the pane's right edge. Which were
    clicked, in order."""
    right = imgui.get_cursor_screen_pos().x + imgui.get_content_region_avail().x
    gap = imgui.get_style().item_spacing.x
    hits = []
    for i, (label, lit, tip) in enumerate(items):
        if i and imgui.get_item_rect_max().x + gap + ui.chip_w(label) <= right:
            imgui.same_line()
        hits.append(ui.lit_chip(label, lit))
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


def _name_field(panel, row: interface_map.Row) -> None:
    """Analyzer `row`'s name: what is typed stays until Enter or leaving the field keeps it."""
    st = state(panel)
    draft = st["draft"].get(row.role, row.name)
    imgui.set_next_item_width(-(ui.button_w(REMOVE) + imgui.get_style().item_spacing.x))
    changed, text = ui.input_text_with_hint(
        f"##interface.{row.role}.name", row.role, draft,
        imgui.InputTextFlags_.enter_returns_true)
    if changed:
        st["draft"].pop(row.role, None)
        rename(panel, row.role, text)
    elif imgui.is_item_active():
        st["draft"][row.role] = text
    else:
        kept = st["draft"].pop(row.role, None)
        if imgui.is_item_deactivated() and kept is not None and kept != row.name:
            rename(panel, row.role, kept)
    if imgui.is_item_hovered():
        ui.tooltip(NAME_TIP)


def _preset_row(panel, role: str, width: float) -> None:
    """Analyzer `role`'s band preset: the combo; a pick opens it on the analyzer."""
    control = getattr(panel, "control", None)
    if control is None or not hasattr(control, "load_preset"):
        return
    cur = control.current.get(role)
    find = getattr(getattr(panel, "audio", None), "analyzer", None)
    live = find is not None and find(role) is not None
    shown = (cur + (" ●" if control.moved(role) else "")) if cur else ui_analyzers.NO_PRESET
    pick = ui_analyzers.preset_picker(panel, f"interface.{role}.preset", width, shown, cur)
    if imgui.is_item_hovered():
        ui.tooltip(PRESET_TIP)
    if pick is not None and live:
        control.load_preset(pick, role)


def _analyzer_row(panel, row: interface_map.Row, n: int, names: dict[str, str]) -> None:
    imgui.push_id(f"interface.{row.role}")
    try:
        _name_field(panel, row)
        imgui.same_line()
        if ui.button(f"{REMOVE}##interface.{row.role}.remove"):
            remove_analyzer(panel, row.role)
        if imgui.is_item_hovered():
            ui.tooltip(REMOVE_TIP)
        if n >= 1:
            picks = _wrapped([(f"{c}##interface.{row.role}.ch.{c}", c in row.channels, CHANNELS_TIP)
                              for c in range(1, n + 1)])
            for c, hit in enumerate(picks, 1):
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
    """The side pane's view of interface `device`."""
    st = state(panel)
    n = int(device.channels)
    last = str(device.last or "")
    if last:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_disabled(last)
        imgui.pop_text_wrap_pos()
    _channels_line(device, n)
    imgui.separator()
    rows = interface_map.rows(entries_of(panel), device.role)
    names = {r.role: r.name for r in rows}
    if not rows:
        imgui.text_disabled(NO_ANALYZERS)
    for row in rows:
        _analyzer_row(panel, row, n, names)
        imgui.spacing()
    if store_of(panel) is None:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_colored(ui.WARN, NO_LIST)
        imgui.pop_text_wrap_pos()
        return
    _add_row(panel, device)
    if st["said"]:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_colored(ui.WARN, st["said"])
        imgui.pop_text_wrap_pos()
