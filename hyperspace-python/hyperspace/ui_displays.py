"""The output section's rows: one per connected display, each choosing what
targets it, with its fullscreen and flips, and its surface (`ui_surface`). Not a dropdown
of screens.

What the rows are, and the file they go to, is `displays.py`. The page reads them through the
panel's client (`PanelClient.displays`, the engine's `surface.displays`) and changes them with its
display verbs (``display_target``, ``display_tick``, ``display_take``). A change of target acts at
once (`hotplug.py`, at the next frame), and so do fullscreen and flips on a window that's open
there. Nothing here touches the disk or a window system's list; the read asks `Running.screens`,
only while the section is drawn.
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import ui, ui_client, ui_surface
from .hotplug import OTHER_MAC
from .surface import Command

TIP_TARGET = ("What this display shows: the control window, an output, or nothing. A display has "
              "one target; an output may go to several displays; the control window goes to one. "
              "Both Macs share this, each display remembering its job by name. A change of "
              "target acts at once. Unplug a display and its job comes back with it.")
TIP_FULLSCREEN = ("Borderless, covering this display. No video-mode switch. It covers the control "
                  "window too, if that's on this display.")
TIP_FLIP = ("Mirrors the whole picture on this display, for a glass that reflects it. Each display "
            "of an output has its own.")
TIP_TAKE = "What the other Mac chose for a display here. It waits for you, as it would move a window."
NO_RENDER = "No display shows an output: the picture is only on graph."


def words(target: str, picks: list) -> str:
    """`target` in a row's words, of the (target, words) `picks` a row may choose."""
    return next((w for t, w in picks if t == target), target)


def _warn(line: str) -> None:
    """Words that must be read whole, at any width of the pane."""
    imgui.push_text_wrap_pos(0.0)
    imgui.text_colored(ui.WARN, line)
    imgui.pop_text_wrap_pos()


def _row(panel, run, k: int, row: dict, picks: list, surfaces: bool) -> None:
    """One display: its name, what targets it, and for an output its ticks. `k` is its place
    across the desk: a name may hold anything an id can't. `run` is handed to the surface
    editor (`ui_surface`), which keeps its own."""
    client = ui_client.of(panel)
    tag = row["tag"]
    at = next((i for i, (t, _) in enumerate(picks) if t == row["target"]), 0)
    imgui.align_text_to_frame_padding()
    width = imgui.get_content_region_avail().x
    imgui.text(ui.fit_text(tag, width))
    if imgui.is_item_hovered():
        ui.tooltip(tag)
    imgui.set_next_item_width(-1)
    changed, chosen = imgui.combo(f"##display.{k}.target", at, [w for _, w in picks])
    if imgui.is_item_hovered():
        ui.tooltip(TIP_TARGET)
    if changed and client is not None:
        client.send(Command("display_target", tag, {"target": picks[chosen][0]}),
                    label=f"{tag} shows {picks[chosen][1]}")
    if not row["output"]:
        if ui_surface.opened_on(run, tag):      # its editor closes with its output
            ui_surface.toggle(run, tag)
        return
    for i, (key, text, tip) in enumerate((("fullscreen", "fullscreen", TIP_FULLSCREEN),
                                          ("flip_x", "flip X", TIP_FLIP), ("flip_y", "flip Y", TIP_FLIP))):
        if i:
            ui.beside(ui.check_w(text))
        hit, on = ui.checkbox(f"{text}##display.{k}.{key}", row[key])
        if imgui.is_item_hovered():
            ui.tooltip(tip)
        if hit and client is not None:
            client.send(Command("display_tick", tag, {"tick": key, "on": on}),
                        label=f"{tag} {text} {'on' if on else 'off'}")
    if surfaces:
        ui_surface.chip(run, tag, k)
        if ui_surface.opened_on(run, tag):
            ui_surface.body(panel, run, tag, k)
    if row["error"]:
        imgui.text_colored(ui.WARN, ui.fit_text(row["error"], imgui.get_content_region_avail().x))


def section(panel, run) -> None:
    """Every connected display, across the desk, and what's going on with them. `run` is the
    panel's `displays.Running`, handed on to the surface editor alone."""
    client = ui_client.of(panel)
    got = client.displays() if client is not None else None
    if got is None or not got["connected"]:
        imgui.text_disabled("no display says it's connected")
        return
    picks = [tuple(c) for c in got["choices"]]
    for k, row in enumerate(got["connected"]):
        _row(panel, run, k, row, picks, got["surfaces"])
    if got["said"]:
        _warn(got["said"])
    if not got["renders"]:
        _warn(NO_RENDER)
    for note in got["notes"]:
        _warn(note)
    for line in got["lines"]:
        _warn(line)
    if got["others"]:
        _warn(OTHER_MAC + ", ".join(f"{tag} shows {words(t, picks)}" for tag, t in got["others"]))
        if ui.chip("take it##display.others") and client is not None:
            client.send(Command("display_take"), label="take what the other Mac chose")
        if imgui.is_item_hovered():
            ui.tooltip(TIP_TAKE)
    imgui.dummy(imgui.ImVec2(0, 2))
