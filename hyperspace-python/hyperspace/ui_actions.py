"""The action log's controls (`surface.actions`): what the person does, on the
panel, the keys and the controllers, logged to be described afterwards (``tools/action_review.py``).

- **The SYSTEM section** (`section`) starts and stops it, marks a stretch,
  and says where it goes.
- **The command palette** has the same three (`commands`).
- **The badge** (`badge`) floats at the window's bottom left while a log
  runs, on every view: how long, how many actions, **Mark** and **Stop**.

All three read the engine's log (`PanelClient.action_log`) and write the
``actions`` verb. Ids: ``##actions.<start|mark|stop>``, the badge's with
``.badge``."""

from __future__ import annotations

from typing import Any

from imgui_bundle import imgui

from . import ui, ui_client, ui_ribbon

BADGE = "##actions.badge"
BADGE_GAP = 12.0          # px from the window's left edge
BADGE_RAISE = ui_ribbon.HEIGHT + 8.0       # px above its foot: clear of the ribbon
IDLE = ("Log what you do (panel, keys, controllers), to describe it afterwards and export "
        "it as training pairs. It stays on this Mac.")
MARK = "Cut here: what comes next is another stretch."
REVIEW = "Describe it with: uv run python tools/action_review.py"


def now(panel) -> dict[str, Any] | None:
    c = ui_client.of(panel)
    return c.action_log() if c is not None else None


def do(panel, what: str) -> None:
    c = ui_client.of(panel)
    if c is not None:
        c.log_actions(what)


def clock(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def line(log: dict[str, Any]) -> str:
    """The log in words."""
    if log["error"]:
        return f"action log: {log['error']}"
    if log["on"]:
        n = log["actions"]
        return f"logging actions · {clock(log['seconds'])} · {n} action{'' if n == 1 else 's'}"
    if log["file"]:
        return f"logged {log['actions']} actions to {log['file']}"
    return ""


def commands(panel) -> list[tuple[str, str, str]]:
    """The palette's rows as (verb, words, icon), for the log as it stands."""
    log = now(panel)
    if log is None:
        return []
    if not log["on"]:
        return [("start", "Start logging actions", "activity")]
    return [("mark", "Mark the action log here", "activity"),
            ("stop", "Stop logging actions", "activity")]


def _buttons(panel, on: bool, at: str = "") -> None:
    if not on:
        if ui.chip(f"Start logging##actions.start{at}"):
            do(panel, "start")
        if imgui.is_item_hovered():
            ui.tooltip(IDLE)
        return
    if ui.chip(f"Mark##actions.mark{at}"):
        do(panel, "mark")
    if imgui.is_item_hovered():
        ui.tooltip(MARK)
    imgui.same_line()
    if ui.chip(f"Stop##actions.stop{at}"):
        do(panel, "stop")


def section(panel) -> None:
    """The SYSTEM section's block."""
    log = now(panel)
    if log is None:
        return
    from . import ui_system
    ui_system.heading("Action log", tip=IDLE)
    _buttons(panel, log["on"])
    words = line(log)
    imgui.push_text_wrap_pos(0.0)
    if words:
        colour = ui.RED if log["error"] else ui.DIM
        ui_system.said(words, colour)
        imgui.text_colored(colour, words)
    if log["file"] and not log["on"]:
        ui_system.said(REVIEW, ui.FAINT)
        imgui.text_colored(ui.FAINT, REVIEW)
        if imgui.is_item_hovered():
            ui.tooltip(log["folder"])
    imgui.pop_text_wrap_pos()


def badge(panel) -> None:
    """The floating badge, while a log runs, and when one could not be
    written, until that is read."""
    log = now(panel)
    if log is None or not (log["on"] or log["error"]):
        return
    view = imgui.get_main_viewport()
    imgui.set_next_window_pos(
        imgui.ImVec2(view.work_pos.x + BADGE_GAP, view.work_pos.y + view.work_size.y - BADGE_RAISE),
        imgui.Cond_.always, imgui.ImVec2(0.0, 1.0))
    flags = (imgui.WindowFlags_.no_decoration | imgui.WindowFlags_.always_auto_resize
             | imgui.WindowFlags_.no_saved_settings | imgui.WindowFlags_.no_focus_on_appearing
             | imgui.WindowFlags_.no_nav | imgui.WindowFlags_.no_move)
    if imgui.begin(BADGE, None, flags)[0]:
        imgui.align_text_to_frame_padding()
        imgui.text_colored(ui.RED, line(log))
        imgui.same_line()
        if log["on"]:
            _buttons(panel, True, ".badge")
        elif ui.chip("OK##actions.read.badge"):
            do(panel, "read")
    imgui.end()
