"""A Kinect's requests and its placement, as a client in the ``panel`` role
sends them: verbs on the device `id` names by its role (`kinect.KinectDevice`,
``device:<role>`` on GRAPH), reached through the device registry
(`devices.DeviceRegistry.get`).

- ``request``: ``kind`` (a 360's ``tilt``, ``led``, ``ir``, ``exposure``,
  ``video``, a flag, ``restart`` or ``reconnect``; a Kinect v2's
  `kinect2spec.check`) with ``value`` where it takes one, checked and made
  right as the device's model checks it (`KinectDevice.check_request`), then
  queued (`KinectDevice.request`) for the device's own thread, which serves
  it between two reads; what it did is the telemetry's ``said``.
- ``place``: one or more of ``near``, ``far``, ``centre``, ``step`` and
  ``mirror`` for this run, checked as the entry's are
  (`KinectDevice.check_place`), then taken (`KinectDevice.place`). Never saved: the entry is
  detection's, over this Mac's device settings, which ``place`` leaves alone.

Each is a batch of its own and no undo step: no stack keeps the sensor's
state or this run's placement. A device the registry lacks, a sensor not
connected or a value the device does not take is refused in the device's
words, and nothing is asked. What the device says when it is asked (the
sensor went between the check and the landing) is the result's ``said``.

A read, `cloud_crop`: the crop quads of the patch's first cloud node naming
the Kinect, what the device cuts by while the patch is on air, edited by the
graph verb ``crop`` (`graphview.set_cloud_crop`).

The device registry is duck-typed: `get(role)`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import cropquads
from ..kinectspec import PLACEMENT, check, placed
from .commands import Command
from .refusal import BAD_COMMAND, BAD_VALUE, NO_NODE, REFUSED, Refusal

VERBS = ("request", "place")
NO_KINECT = "no Kinect {role} is among the devices"
NO_SENSOR = "no Kinect is connected"
NO_PLACE = "place {role} names none of {names}"


def _kinect(regs: Any, role: str) -> Any:
    """The listed device `role` when it is a Kinect, else None."""
    get = getattr(regs, "get", None)
    dev = get(role) if callable(get) else None
    ok = dev is not None and callable(getattr(dev, "request", None)) and hasattr(dev, "options")
    return dev if ok else None


def cloud_crop(deck: Any, role: str) -> dict[str, Any] | None:
    """The first cloud node of `deck`'s patch naming device `role`: its name
    and its crop quads as tables (`cropquads.row_of`); None: none names it."""
    spec = getattr(getattr(getattr(deck, "loaded_patch", None), "graph", None), "spec", None)
    for c in getattr(spec, "clouds", ()) or ():
        if role and c.device == role:
            return {"cloud": c.name, "quads": [cropquads.row_of(q) for q in c.crop]}
    return None


def check_command(regs: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    """`cmd` checked against the device registry `regs`: its landing, or the refusal."""
    dev = _kinect(regs, cmd.id)
    if dev is None:
        return Refusal(NO_NODE, NO_KINECT.format(role=cmd.id))
    if cmd.verb == "request":
        kind, value = str(cmd.args["kind"]), cmd.args.get("value")
        _, why = getattr(dev, "check_request", check)(kind, value)
        if why:
            return Refusal(BAD_VALUE, why)
        if not getattr(dev.telemetry, "live", False):
            return Refusal(REFUSED, NO_SENSOR)

        def ask() -> dict[str, Any]:
            return {"verb": "request", "id": cmd.id, "kind": kind, "said": dev.request(kind, value)}
        return ask
    changes = {k: v for k, v in cmd.args.items() if k in PLACEMENT}
    if not changes:
        return Refusal(BAD_COMMAND, NO_PLACE.format(role=cmd.id, names=", ".join(PLACEMENT)))
    _, why = getattr(dev, "check_place", placed)(dev.options, changes)
    if why:
        return Refusal(BAD_VALUE, why)

    def place() -> dict[str, Any]:
        return {"verb": "place", "id": cmd.id, "said": dev.place(**changes)}
    return place
