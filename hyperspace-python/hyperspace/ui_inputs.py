"""The AUDIO page's Inputs section: this Mac's audio inputs (`inputs.Inputs`), each with
its name, the device it opens, its channels, its gain and a remove; an add below them.

The device combo lists `audio.input_devices()` when it is opened, and keeps that list
while it stays open: PortAudio is asked on a click, never every frame. A name is kept
on Enter or on leaving the field (`Inputs.rename`); a refusal is said under the section.
The gain is the shared meta param ``input.<name>.gain``, drawn as the panel draws any
param, so its edit is undoable; it is kept in this Mac's `inputs.json`, never an install.

Control ids (the text after ``##``): ``inputs.<name>.name``, ``inputs.<name>.device``,
``inputs.<name>.remove``, ``inputs.add``; the gain's is its param id.
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import audio, ui
from .inputs import FILE, gain_id

ADD = "add input"
ADD_TIP = ("A new input on this Mac, on the system's default input device: pick its device "
           "beside its name. Analyzers listen to it by its name.")
NAME_TIP = ("What this input is called: an analyzer's source names it. This Mac's own: the "
            "other Mac has its own inputs. Enter keeps it.")
DEVICE_TIP = "The device this input opens, every channel it has. Listed when you open this."
NO_DEVICE = "pick a device"
REMOVE = "×"
REMOVE_TIP = "Remove this input from this Mac: analyzers listening to it rest"
NONE = "no input on this Mac: add one to listen to a device's channels"
NO_DEVICES = "no input devices"


def state(panel) -> dict:
    """The section's own state: names typed and not yet kept, the device list while a
    combo is open (None when none is), and the last refusal's words."""
    return panel.__dict__.setdefault("_inputs_state", {"draft": {}, "listed": None, "said": ""})


def _listed(st: dict) -> list[dict]:
    if st["listed"] is None:
        try:
            st["listed"] = audio.input_devices()
        except Exception as e:  # noqa: BLE001 — a failed scan is said, not raised
            st["listed"], st["said"] = [], f"audio devices: {e}"
    return st["listed"]


def _name_field(panel, ins, name: str, room: float) -> None:
    st = state(panel)
    draft = st["draft"].get(name, name)
    imgui.set_next_item_width(-room)
    changed, text = ui.input_text_with_hint(
        f"##inputs.{name}.name", name, draft, imgui.InputTextFlags_.enter_returns_true)
    kept = None
    if changed:
        st["draft"].pop(name, None)
        kept = text
    elif imgui.is_item_active():
        st["draft"][name] = text
    else:
        typed = st["draft"].pop(name, None)
        if imgui.is_item_deactivated() and typed is not None:
            kept = typed
    if kept is not None and kept.strip() != name:
        st["said"] = ins.rename(name, kept) or ""
    if imgui.is_item_hovered():
        ui.tooltip(NAME_TIP)


def _device_combo(panel, ins, inp) -> bool:
    """Input `inp`'s device: True while its list is open."""
    st = state(panel)
    imgui.set_next_item_width(-1)
    if not imgui.begin_combo(f"##inputs.{inp.name}.device", inp.device or NO_DEVICE):
        if imgui.is_item_hovered():
            ui.tooltip(DEVICE_TIP)
        return False
    devices = _listed(st)
    if not devices:
        imgui.text_disabled(NO_DEVICES)
    for d in devices:
        words = f"{d['name']}  ·  {d['channels']} ch"
        if imgui.selectable(f"{words}##inputs.{inp.name}.device.{d['index']}",
                            d["name"] == inp.device)[0]:
            ins.set_device(inp.name, d["name"])
    imgui.end_combo()
    return True


def _row(panel, ins, inp) -> bool:
    imgui.push_id(f"inputs.{inp.name}")
    try:
        name = inp.name
        _name_field(panel, ins, name, ui.button_w(REMOVE) + imgui.get_style().item_spacing.x)
        imgui.same_line()
        if ui.button(f"{REMOVE}##inputs.{name}.remove"):
            ins.remove(name)
            return False
        if imgui.is_item_hovered():
            ui.tooltip(REMOVE_TIP)
        open_ = _device_combo(panel, ins, inp)
        if gain_id(name) in panel.reg:
            panel._slider(gain_id(name))
        if inp.bus is not None:
            imgui.text_disabled(inp.last)
        elif inp.last:
            imgui.push_text_wrap_pos(0.0)
            imgui.text_colored(ui.WARN, inp.last)
            imgui.pop_text_wrap_pos()
        return open_
    finally:
        imgui.pop_id()


def section(panel) -> None:
    """The Inputs section, on the AUDIO page; nothing when the engine has no inputs."""
    ins = getattr(getattr(panel, "audio", None), "inputs", None)
    if ins is None:
        return
    st = state(panel)
    panel._section("inputs", note=f"this Mac's · {FILE}")
    if ins.said:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_colored(ui.WARN, ins.said)
        imgui.pop_text_wrap_pos()
    if not ins.inputs:
        imgui.text_disabled(NONE)
    open_ = False
    for inp in list(ins.inputs.values()):
        open_ = _row(panel, ins, inp) or open_
        imgui.spacing()
    if not open_:
        st["listed"] = None                # the next open asks PortAudio again
    if ins.writable and ui.button(f"{ADD}##inputs.add"):
        st["said"] = ""
        ins.add()
    if imgui.is_item_hovered():
        ui.tooltip(ADD_TIP)
    if st["said"]:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_colored(ui.WARN, st["said"])
        imgui.pop_text_wrap_pos()
    imgui.spacing()
