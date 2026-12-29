"""The hands tracker as a client in the ``panel`` role reads and drives it:
the setup's axes, what the tracker sees this frame, and its own verb.

**The read** (`read`), as data, or None with no hands setup:

- ``role``: the tracker's device role, the id its verb names (None: no
  tracker is open).
- ``axes``: each axis of the setup (`HandSettings.axes`), its ``name``,
  ``label``, ``side`` and ``feature``, ``conflict``, why its MIDI out is
  a problem ("" for none, `core.conflicts`), and ``twin``, the same axis
  on the other hand (`core.twin`; None for none). Its settings are params
  (`core.register`), read as params are.
- ``transfer``: with an `axis` asked for, that axis's static transfer, the
  shaped output at `TRANSFER_STEPS` + 1 even points of the hand's range
  (`signal.shape`, by its dead zone, curve and centring).
- ``tracker``: None while no tracker is open; else this frame's state:
  ``status``, ``port`` (the DAW port's name), ``error`` (the instrument's,
  else why the DAW port has none), ``last`` (the last MIDI sent),
  ``mode`` (the tracking mode, lower case), ``pinch_gates`` (are the pinch
  switches on), ``pinch_close``; per side ``present``, ``frame`` (the
  hand's features in the box, None while away), ``outside`` (a hand tracked
  but outside the box, None for none) and ``pinches`` (each switch, closed
  or not); ``box`` (the interaction box, each of `BOX_AXES` a (lo, hi) in mm
  or None for open; None for no box); ``axes``, each axis's live state
  (``y``, ``live``, ``target``, ``raw``, ``q``, ``u``, ``lo``, ``hi``);
  ``solo``, ``calibrating`` (seconds left), ``levelling`` (seconds left),
  ``levelled``, ``on_tape`` and ``note``, the calibration's last word; and
  ``dance``, None while the tracker has no dance sources, else ``lanes``
  (each dance, grab and room lane by its address, None while it reads
  nothing), ``pair`` (the two hands' lanes: ``name``, ``address``,
  ``value``) and ``fist`` (how closed each hand is, `core.fist`).

**The verb** ``hands``, named by the tracker's role, ``do`` one of `DOES`:
``solo`` (``axis``, an index: only it goes to the DAW; absent: every axis),
``calibrate`` (a sweep of ``seconds``, `CAL_SECONDS` when not given),
``cancel`` (the sweep), ``reset_ranges``, ``level`` (from the palm held
flat) and ``clear_level``. A batch of its own and no undo step: no stack
keeps the tracker's sweep, levelling or solo, and what a sweep or a
levelling writes is the machine's calibration file. Refused in the
tracker's words while none is open, or while it would not take the ask
(a sweep while one runs, a levelling during a sweep or from a tape).

The device registry is duck-typed: its ``devices`` (each a ``kind``, ``role``
and ``io``) and ``ctx.hand_settings``."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from ..hands.core import BOX_AXES, DANCE, PINCHES, SIDES, conflicts, fist, twin
from ..hands.room import ROOM
from ..hands.signal import shape
from .commands import Command, finite
from .refusal import BAD_COMMAND, BAD_VALUE, NO_NODE, REFUSED, Refusal

DOES = ("solo", "calibrate", "cancel", "reset_ranges", "level", "clear_level")
CAL_SECONDS = 20.0
TRANSFER_STEPS = 48
NO_TRACKER = "no hands tracker {role} is open"
SWEEPING = "a calibration sweep is running: cancel it first"
NOT_SWEEPING = "no calibration sweep is running"
NO_LEVEL = "the room levels with no sweep running and no tape playing"
NOT_LEVELLED = "the room is in the tracking mode's frame already"


def tracker(regs: Any) -> tuple[str | None, Any]:
    """(role, `HandsIO`) of the first open hands device in the registry; (None, None) for none."""
    for d in getattr(regs, "devices", None) or ():
        if getattr(d, "kind", None) == "hands" and getattr(d, "io", None) is not None:
            return d.role, d.io
    return None, None


def settings_of(regs: Any, io: Any) -> Any:
    """The hands setup: the registry's, else the open tracker's; None for none."""
    got = getattr(getattr(regs, "ctx", None), "hand_settings", None)
    return got if got is not None else getattr(io, "settings", None)


def _num(v: Any) -> float | None:
    """A lane's reading; None for NaN, which reads nothing."""
    return None if v is None or math.isnan(v) else float(v)


def read(regs: Any, axis: Any = None) -> dict[str, Any] | None:
    """The setup and the tracker (see the module); None with no hands setup."""
    role, io = tracker(regs)
    settings = settings_of(regs, io)
    if settings is None:
        return None
    bad = conflicts(settings)
    out: dict[str, Any] = {
        "role": role,
        "axes": [{"name": a.name, "label": a.label, "side": a.side, "feature": a.feature,
                  "conflict": bad.get(a.name, ""),
                  "twin": None if (t := twin(settings, a.name)) is None else t.name}
                 for a in settings.axes],
        "tracker": None if io is None else _state(io),
    }
    if isinstance(axis, int) and not isinstance(axis, bool) and 0 <= axis < len(settings.axes):
        a = settings.axes[axis]
        out["transfer"] = [shape(j / TRANSFER_STEPS, bipolar=a.bipolar, deadzone=a.deadzone,
                                 c=a.curve) for j in range(TRANSFER_STEPS + 1)]
    return out


def _state(io: Any) -> dict[str, Any]:
    box = getattr(io, "box", None)
    return {
        "status": io.status or "", "port": io.out_name or "",
        "error": io.error or getattr(io, "daw_error", "") or "", "last": io.last or "",
        "mode": str((io.cfg or {}).get("mode", "desktop")).lower(),
        "pinch_gates": bool((io.cfg or {}).get("pinch_gates")),
        "pinch_close": io.settings.pinch_close,
        "present": {s: bool(io.present[s]) for s in SIDES},
        "frame": {s: dict(io.frame[s]) if io.frame[s] is not None else None for s in SIDES},
        "outside": {s: dict(f) if (f := (getattr(io, "outside", None) or {}).get(s)) else None
                    for s in SIDES},
        "pinches": {s: {f: bool(io.gates[s][f].on) for f in PINCHES} for s in SIDES},
        "box": None if not box else {c: None if box.get(c) is None else tuple(box[c])
                                     for c in BOX_AXES},
        "axes": [{"y": st.y, "live": bool(st.follow.live), "target": st.target, "raw": st.raw,
                  "q": st.q, "u": st.u, "lo": st.lo, "hi": st.hi} for st in io.state],
        "solo": io.solo, "calibrating": io.calibrating, "levelling": io.levelling,
        "levelled": getattr(io, "level", None) is not None, "on_tape": bool(io.on_tape),
        "note": io.cal_note or "",
        "dance": _dance(io) if getattr(io, "dance", None) is not None else None,
    }


def _dance(io: Any) -> dict[str, Any]:
    lay, lanes, pair = io.layout, io.lanes(), io.pair_lanes()
    at = [*(lay.dance[(s, k)] for s in SIDES for k in DANCE), *(lay.grab[s] for s in SIDES),
          *(lay.room[(s, k)] for s in SIDES for k in ROOM)]
    return {
        "lanes": {f"hand:{lay.addresses[i]}": _num(lanes[i]) for i in at},
        "pair": [{"name": name, "address": f"hands:{lay.pair_addresses[k]}",
                  "value": _num(pair[k])} for k, name in enumerate(lay.pair_names)],
        "fist": {s: fist(io.dance[s].raw.get("curl")) for s in SIDES},
    }


def check_command(regs: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    """`cmd`, the verb ``hands``, checked against the device registry `regs`:
    its landing, or the refusal."""
    role, io = tracker(regs)
    if io is None or role != cmd.id:
        return Refusal(NO_NODE, NO_TRACKER.format(role=cmd.id))
    do = cmd.args["do"]
    if do not in DOES:
        return Refusal(BAD_COMMAND, f"hands {cmd.id} does one of {', '.join(DOES)}, not {do!r}")
    if do == "solo":
        k = cmd.args.get("axis")
        if k is not None and (isinstance(k, bool) or not isinstance(k, int)
                              or not 0 <= k < len(io.state)):
            return Refusal(BAD_VALUE, f"hands {cmd.id} has axes 0 to {len(io.state) - 1}, "
                                      f"not {k!r}")
        return _landing(cmd, lambda: setattr(io, "solo", k), solo=k)
    if do == "calibrate":
        s = cmd.args.get("seconds", CAL_SECONDS)
        if not finite(s) or s <= 0:
            return Refusal(BAD_VALUE, f"hands {cmd.id} sweeps for seconds above 0, not {s!r}")
        if io.calibrating > 0:
            return Refusal(REFUSED, SWEEPING)
        return _landing(cmd, lambda: io.start_calibration(float(s)))
    if do == "cancel":
        if io.calibrating <= 0:
            return Refusal(REFUSED, NOT_SWEEPING)
        return _landing(cmd, io.cancel_calibration)
    if do == "reset_ranges":
        return _landing(cmd, io.reset_ranges)
    if do == "level":
        if io.calibrating > 0 or io.on_tape:
            return Refusal(REFUSED, NO_LEVEL)
        return _landing(cmd, io.start_level)
    if getattr(io, "level", None) is None or io.on_tape:
        return Refusal(REFUSED, NOT_LEVELLED)
    return _landing(cmd, io.clear_level)


def _landing(cmd: Command, act: Callable[[], Any], **said: Any) -> Callable[[], dict[str, Any]]:
    def land() -> dict[str, Any]:
        act()
        return {"verb": "hands", "id": cmd.id, "do": cmd.args["do"], **said}
    return land
