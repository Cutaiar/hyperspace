"""The displays' rows, as a client in the ``panel`` role reads and edits
them: what each connected display shows (`displays.DisplayList`), its
fullscreen and flips, and the windows open on it now (`displays.Running`).

Read, `displays`: the connected displays across the desk, each with its
target, whether that is an output, its ticks as they show (the open window's,
as the desk may have moved them, else the row's: `Running.shown`) and what
its further window said went wrong (`Running.error`); what a row may choose
(`choices`); what the rows' file said (``said``), whether any display shows
an output (``renders``), what the rows asked that can't be (``notes``), what
the running app says of displays come and gone (``lines``), what the other
Mac chose that waits (``others``), and whether displays have surfaces to
edit (``surfaces``).

Verbs, each a batch of its own:

- ``display_target``: display `id` shows ``target``, one of `choices`
  (`DisplayList.set_target`: the control window goes to one, so another of
  this Mac's displays that has it gives it up).
- ``display_tick``: tick ``tick`` (``fullscreen``, ``flip_x`` or
  ``flip_y``) set to ``on`` on display `id`'s row, and on the window open
  there at once (`Running.tick`). A display that shows no output has none.
- ``display_take``, named by no id: what the other Mac chose for displays
  here acted on (`Hotplug.take_others`).

The rows are shared by both Macs and kept outside the undo stacks, so no
verb is an undo step. A change of target or of a tick acts at the next frame
(`hotplug.py`).

`Running` and its `Hotplug` are duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import placement
from ..displays import CONTROL, NOTHING, TICKS, find, output_of, read_row, wanted
from .commands import Command
from .refusal import BAD_VALUE, NO_NODE, REFUSED, Refusal

DISPLAY_TICKS = tuple(k for k in TICKS if k != "floats_control")
NO_ROWS = "no display rows on this Mac: run without --laptop to choose what each display shows"
NOT_CONNECTED = "no display {tag} is connected"
NO_OUTPUT = "{tag} shows no output: it has no {tick}"
NOTHING_WAITS = "nothing the other Mac chose waits here"


def choices(slots: list) -> list[tuple[str, str]]:
    """(target, words) of what a row may choose: nothing, the control window, every output."""
    return [(NOTHING, "nothing"), (CONTROL, "control window"),
            *((f"output.{sl.n}", sl.label) for sl in slots)]


def read(run: Any) -> dict[str, Any]:
    """The displays' rows as the output section draws them."""
    scr = run.screens()
    tags = run.labels(scr)
    connected = [tags[i] for i in placement.arranged(scr)]
    rows = []
    for tag in connected:
        target = read_row(find(run.store.current, tag))["target"]
        output = output_of(target) is not None
        rows.append({"tag": tag, "target": target, "output": output,
                     **{k: output and run.shown(tag, k) for k in DISPLAY_TICKS},
                     "error": run.error(tag) if output else ""})
    want = wanted(run.store.current, scr, tags)
    plug = run.plug
    return {
        "connected": rows,
        "choices": [list(c) for c in choices(run.slots)],
        "said": run.store.said,
        "renders": bool(want.renders),
        "notes": list(want.notes),
        "lines": list(plug.lines()) if plug is not None else [],
        "others": [list(o) for o in plug.others_chose()] if plug is not None else [],
        "surfaces": run.surfaces is not None,
    }


def check(run: Any, reg: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    """`cmd`, one of `commands.DISPLAY_VERBS`, checked against the running
    app's rows `run` and the registry `reg` its windows' params are on: its
    landing, or why not."""
    if run is None:
        return Refusal(REFUSED, NO_ROWS)
    if cmd.verb == "display_take":
        return _take(run, cmd)
    connected = run.connected()
    if cmd.id not in connected:
        return Refusal(NO_NODE, NOT_CONNECTED.format(tag=cmd.id))
    if cmd.verb == "display_target":
        target = cmd.args["target"]
        picks = [t for t, _ in choices(run.slots)]
        if not isinstance(target, str) or target not in picks:
            return Refusal(BAD_VALUE, f"display_target {cmd.id} takes target as one of "
                                      f"{', '.join(repr(t) for t in picks)}, not {target!r}")

        def land_target() -> dict[str, Any]:
            run.store.set_target(cmd.id, target, connected)
            return {"verb": cmd.verb, "id": cmd.id, "target": target}
        return land_target
    tick, on = cmd.args["tick"], cmd.args["on"]
    if tick not in DISPLAY_TICKS:
        return Refusal(BAD_VALUE, f"display_tick {cmd.id} takes tick as one of "
                                  f"{', '.join(DISPLAY_TICKS)}, not {tick!r}")
    if not isinstance(on, bool):
        return Refusal(BAD_VALUE, f"display_tick {cmd.id} takes on as true or false, not {on!r}")
    if output_of(read_row(find(run.store.current, cmd.id))["target"]) is None:
        return Refusal(REFUSED, NO_OUTPUT.format(tag=cmd.id, tick=tick))

    def land_tick() -> dict[str, Any]:
        run.tick(cmd.id, tick, on, reg)
        return {"verb": cmd.verb, "id": cmd.id, "tick": tick, "on": on}
    return land_tick


def _take(run: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    if cmd.id:
        return Refusal(BAD_VALUE, f"display_take names no display, not {cmd.id!r}: it takes "
                                  "all the other Mac chose")
    plug = run.plug
    if plug is None or not plug.others_chose():
        return Refusal(REFUSED, NOTHING_WAITS)

    def land() -> dict[str, Any]:
        plug.take_others()
        return {"verb": cmd.verb, "id": cmd.id}
    return land
