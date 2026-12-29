"""An audio interface's body in GRAPH's side pane (its node selected): its
channels, whether it is there, and the analyzers listening to it as rows, each
with its name, the channels it taps, its band preset and a delete, and an
add-analyzer action.

An analyzer is the meta controller's, so the pane reads it and edits
it through the panel's client alone (`ui_client.PanelClient`): the rows are
`PanelClient.interface`'s and each row's band preset `PanelClient.band_patch`'s, and
every edit is a device verb sent as a command (`surface.analyzers`: ``rename``,
``retap``, ``add_analyzer``, ``band_patch``), which lands through the device set's
own calls in the next scene-setter slot: the device reopens, and the engine's
`Listener` keeps its layout and knobs. A delete asks the engine's
removal question (a ``drop`` of the analyzer's node, `PanelClient.ask`). The name, the taps and the source are
the meta controller's and outlast a relaunch; which band preset an analyzer is on is the
engine's `Control`'s, for the run only.

The functions that edit take the panel and send; what the engine refused, or said
of what landed, is the pane's `said` once the reply comes. `body` draws. `name_field`
is the one name field: an analyzer whose source is not an interface (``audio``,
``mic``) has it on its own pane (`ui_analyzers.body`). A row
scrolled out of the pane is a gap of its last height, so a long list costs what it shows. Control ids (the text after ``##``): ``interface.<role>.name``,
``interface.<role>.ch.<n>``, ``interface.<role>.preset``,
``interface.<role>.remove``, and on the interface's own role
``interface.<role>.add`` and ``interface.<role>.newpreset``.
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import ui, ui_analyzers, ui_client
from .surface import Command
from .surface.analyzers import NO_LIST

NO_CHANNELS = "its channels are listed once the interface is connected"
NO_ANALYZERS = "no analyzer listens to this interface yet"
NEW_PRESET = "new patch"
ADD = "add"
ADD_TIP = ("Add an analyzer on this interface: its channel and its band patch, set here "
           "and changed any time. It is this Mac's; a group carries it to another.")
NAME_HINT = "name"
NAME_TIP = "What this analyzer is called, on the canvas and in the route picker. Enter keeps it."
REMOVE = "×"
REMOVE_TIP = "Remove this analyzer from the meta controller (asks first: its routes rest)"
CHANNELS_TIP = ("The channels this analyzer listens to, summed to one. An even share stays "
                "even as you pick; gains set by hand stay as they are. One channel stays.")
GONE_TIP = "The interface has no channel {c}: click to drop it."
PRESET_TIP = "Its band patch: opens on this analyzer. Which patch it is on is kept for this run."
NEW_PRESET_TIP = "The band patch a new analyzer opens on; none leaves the default bands."
SHARED = "shares channels with {others}"


def state(panel) -> dict:
    """The pane's own state: each analyzer's name as typed and not yet kept, the band
    patch a new analyzer opens on, per interface, the last refusal's words, and each row's
    last drawn height (`heights`) at the width it was drawn (`width`)."""
    return panel.__dict__.setdefault(
        "_interface_state", {"draft": {}, "preset": {}, "said": "", "heights": {}, "width": 0.0})


def is_interface_node(n) -> bool:
    """Is GRAPH node `n` an interface's (an `audio-in` device's)?"""
    return n.kind == "device" and getattr(n.ref, "kind", "") == "audio-in"


EMPTY = {"editable": False, "patches": False, "channels": 0, "last": "", "labels": [], "rows": []}


def read(panel, role: str) -> dict:
    """Interface `role` and its analyzers as the engine lists them
    (`PanelClient.interface`): ``editable``, ``patches``, ``channels``, ``last``,
    ``labels`` and ``rows``; nothing listed and nothing editable with no client."""
    client = ui_client.of(panel)
    got = client.interface(role) if client is not None else None
    return got if got is not None else EMPTY


def editable(panel) -> bool:
    """Has this Mac analyzers to edit (`PanelClient.editable`)?"""
    client = ui_client.of(panel)
    return client is not None and client.editable()


def _said(panel, words: str) -> str:
    state(panel)["said"] = words
    return words


def _heard(panel):
    """What a reply said, as the pane's words: its refusal's, else its result's."""
    def heard(reply) -> None:
        if not reply.ok:
            _said(panel, reply.refusal.words if reply.refusal is not None else "")
            return
        _said(panel, next((r.get("said", "") for r in reply.results), ""))
    return heard


def _send(panel, cmd: Command, label: str) -> None:
    client = ui_client.of(panel)
    if client is None:
        _said(panel, NO_LIST)
        return
    if not client.send(cmd, label=label, heard=_heard(panel)):
        _said(panel, client.said)


def rename(panel, role: str, name: str) -> None:
    """Give analyzer `role` the name `name` (the ``rename`` verb): its name in
    the meta controller. What it was refused in, or that it was cut, is said."""
    _send(panel, Command("rename", role, {"name": name}), f"rename {role}")


def retap(panel, role: str, channels) -> None:
    """Point analyzer `role` at `channels` of its interface (the ``retap`` verb). What
    it was refused in is said."""
    _send(panel, Command("retap", role, {"channels": sorted(int(c) for c in channels)}),
          f"retap {role}")


def toggled(have, channel: int) -> list[int]:
    """`have` with `channel` picked if it was not, dropped if it was."""
    out = list(dict.fromkeys(have))
    if channel in out:
        out.remove(channel)
    else:
        out.append(channel)
    return out


def land_preset(panel, role: str, name: str) -> None:
    """Open band preset `name` on analyzer `role` (the ``band_patch`` verb). Said when
    the analyzer is not running or the preset would not open."""
    _send(panel, Command("band_patch", role, {"patch": name}), f"{name} on {role}")


def add_analyzer(panel, device, preset: str | None = None) -> None:
    """List a new analyzer on interface `device` (the ``add_analyzer`` verb): the next
    free role on its first untapped channel, on no band patch, then on `preset`."""
    args = {"patch": preset} if preset else {}
    _send(panel, Command("add_analyzer", device.role, args), f"add an analyzer on {device.role}")


def remove_analyzer(panel, role: str) -> ui_client.Asked:
    """Ask the engine's removal question for analyzer `role` (a ``drop`` of its node,
    which the panel's modal draws), queued: what it was refused in is said
    when its reply is heard."""
    client = ui_client.of(panel)
    if client is None:
        _said(panel, NO_LIST)
        return ui_client.Asked.now(None)
    return client.ask(Command("drop", f"device:{role}"), label=f"remove {role}",
               heard=lambda r: _said(panel, "" if r.ok or r.refusal is None else r.refusal.words))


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


def _channels_line(labels: list[str]) -> None:
    """Every channel of the interface by the name it has, wrapped within the pane."""
    if not labels:
        imgui.text_disabled(NO_CHANNELS)
        return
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
    client = ui_client.of(panel)
    on = client.band_patch(role) if client is not None else None
    if on is None:
        return
    cur = on["patch"]
    shown = (cur + (" ●" if on["moved"] else "")) if cur else ui_analyzers.NO_PRESET
    pick = ui_analyzers.preset_picker(panel, f"interface.{role}.preset", width, shown, cur)
    if imgui.is_item_hovered():
        ui.tooltip(PRESET_TIP)
    if pick is not None:
        land_preset(panel, role, pick)


def _analyzer_row(panel, row: dict, n: int, names: dict[str, str]) -> None:
    """One analyzer's row (`PanelClient.interface`'s ``rows``) on an interface of `n`
    channels."""
    role, have = row["role"], row["channels"]
    imgui.push_id(f"interface.{role}")
    try:
        name_field(panel, role, row["name"],
                   ui.button_w(REMOVE) + imgui.get_style().item_spacing.x)
        imgui.same_line()
        if ui.button(f"{REMOVE}##interface.{role}.remove"):
            remove_analyzer(panel, role)
        if imgui.is_item_hovered():
            ui.tooltip(REMOVE_TIP)
        if n >= 1:
            shown = [*range(1, n + 1), *(c for c in sorted(have) if c > n)]
            picks = _wrapped([
                (f"{c}##interface.{role}.ch.{c}", c in have,
                 GONE_TIP.format(c=c) if c > n else CHANNELS_TIP, ui.WARN if c > n else None)
                for c in shown])
            for c, hit in zip(shown, picks):
                if hit:
                    retap(panel, role, toggled(have, c))
        else:
            imgui.text_disabled(
                "listens to " + (", ".join(str(c) for c in have) or "nothing"))
        _preset_row(panel, role, -1)
        if row["overlap"]:
            imgui.push_text_wrap_pos(0.0)
            imgui.text_colored(ui.FAINT, SHARED.format(
                others=", ".join(names.get(o) or o for o in row["overlap"])))
            imgui.pop_text_wrap_pos()
    finally:
        imgui.pop_id()


def _rows(panel, rows: list[dict], n: int) -> None:
    """The analyzer rows; one scrolled out of the pane is a gap as high as it was last drawn."""
    st = state(panel)
    width = imgui.get_content_region_avail().x
    if width != st["width"]:
        st["heights"].clear()
        st["width"] = width
    names = {r["role"]: r["name"] for r in rows}
    for row in rows:
        h = st["heights"].get(row["role"])
        if h is not None and not imgui.is_rect_visible(imgui.ImVec2(1, h)):
            imgui.dummy(imgui.ImVec2(1, h))
            continue
        top = imgui.get_cursor_pos_y()
        _analyzer_row(panel, row, n, names)
        imgui.spacing()
        st["heights"][row["role"]] = imgui.get_cursor_pos_y() - top


def _add_row(panel, device, can_preset: bool) -> None:
    st = state(panel)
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
    """The side pane's view of interface `device` (its node's ref, read for its role
    alone). With no analyzers to edit on this Mac its rows are shown and disabled."""
    st = state(panel)
    got = read(panel, device.role)
    n, last = int(got["channels"]), str(got["last"])
    if last:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_disabled(last)
        imgui.pop_text_wrap_pos()
    _channels_line(got["labels"])
    imgui.separator()
    rows = got["rows"]
    prune_drafts(panel, {r["role"] for r in rows})
    editable = bool(got["editable"])
    if not rows:
        imgui.text_disabled(NO_ANALYZERS)
    imgui.begin_disabled(not editable)
    _rows(panel, rows, n)
    if editable:
        _add_row(panel, device, bool(got["patches"]))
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
