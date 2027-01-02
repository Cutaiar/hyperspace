"""What a patch says its lights do, and the room's master over every patch.

``light.colour.*`` is the patch's colour. Each of the `spec.GROUPS` groups has
``light.<n>.dimmer``, ``.strobe`` and ``.colour``: ``patch colour`` follows the
patch's, ``own colour`` takes ``light.<n>.hue`` and ``.sat``. The group
``light`` is the patch's, so a route moves these as it moves any param.
``rig.master`` and ``rig.blackout`` are the room's, which no load moves."""

from __future__ import annotations

from typing import Any

from . import spec

PATCH_GROUP = "light"
ROOM_GROUP = "rig"
COLOURS = ("patch colour", "own colour")


def register(reg: Any) -> None:
    """The ``light.*`` params on `reg`, a deck's."""
    if "light.colour.hue" in reg:
        return
    # the objects stay with the registry: a param reads its value off them
    state = reg.lights = {"light.colour.hue": 0.0, "light.colour.sat": 0.0}
    for n in range(1, spec.GROUPS + 1):
        state.update({f"light.{n}.dimmer": 1.0, f"light.{n}.colour": 0, f"light.{n}.hue": 0.0,
                      f"light.{n}.sat": 1.0, f"light.{n}.strobe": 0.0})

    def knob(pid: str, label: str, tip: str) -> None:
        reg.continuous(pid, label, lambda: state[pid], lambda v: state.__setitem__(pid, float(v)),
                       group=PATCH_GROUP, widget="knob", tip=tip)

    knob("light.colour.hue", "Hue", "The patch's light colour: every group on patch colour shows it.")
    knob("light.colour.sat", "Saturation", "0 is white. Every group on patch colour shows it.")
    for n in range(1, spec.GROUPS + 1):
        pid = f"light.{n}.colour"
        knob(f"light.{n}.dimmer", "Brightness", f"How bright group {n}'s fixtures are.")
        reg.enum(pid, "Colour", lambda pid=pid: state[pid],
                 lambda v, pid=pid: state.__setitem__(pid, int(v)), list(COLOURS),
                 group=PATCH_GROUP,
                 tip=f"patch colour: group {n} shows the patch's. own colour: its Hue and Saturation.")
        knob(f"light.{n}.hue", "Hue", f"Group {n}'s own hue, while its Colour is own.")
        knob(f"light.{n}.sat", "Saturation", f"Group {n}'s own saturation, while its Colour is own.")
        knob(f"light.{n}.strobe", "Strobe",
             "Sent to a fixture's strobe channel; what it does there is the fixture's.")


def register_room(reg: Any) -> None:
    """``rig.master`` and ``rig.blackout``, the meta controller's."""
    if "rig.master" in reg:
        return
    state = reg.rig = {"master": 1.0, "blackout": False}
    reg.continuous("rig.master", "Lights master", lambda: state["master"],
                   lambda v: state.__setitem__("master", float(v)), group=ROOM_GROUP,
                   widget="knob", tip="Every fixture's brightness, over whatever the patch says.")
    reg.toggle("rig.blackout", "Blackout", lambda: state["blackout"],
               lambda v: state.__setitem__("blackout", bool(v)), group=ROOM_GROUP,
               tip="Every fixture dark until this is off again.")
