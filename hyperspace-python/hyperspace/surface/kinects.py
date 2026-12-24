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
- ``fit``: the body fit's settings for this run (`bodytrack.BodyTracker.fit`):
  ``weights`` (a table of a term's weight by name, 0 off), ``iterations`` (the
  settle's budget), ``height`` (the person's, metres; null: measured) and
  ``reseed`` (true: the person forgotten).
- ``people``: the people tracker's (`peopletrack.PeopleTracker`): ``most``
  (the most kept), ``cut`` (the picture cut by its depth), ``cut_far``
  (metres; null: the cloud's far) and ``forget`` (true: everyone gets new
  numbers).
- ``place``: one or more of ``near``, ``far``, ``centre``, ``step`` and
  ``mirror`` for this run, checked as the entry's are
  (`KinectDevice.check_place`), then taken (`KinectDevice.place`). Never saved: the entry is
  detection's, over this Mac's device settings, which ``place`` leaves alone.

Each is a batch of its own and no undo step: no stack keeps the sensor's
state or this run's placement. A device the registry lacks, a sensor not
connected or a value the device does not take is refused in the device's
words, and nothing is asked. What the device says when it is asked (the
sensor went between the check and the landing) is the result's ``said``.

Three reads. `read`: what the pane draws of the device, its telemetry, this
run's placement, its status, the settings a sink drives, and what its body
and people trackers have and are set to (None for a tracker it lacks).
Reading it asks the device to measure for the radar and the telemetry
(`KinectDevice.watch`). `ask`: the body or the people asked for, which keeps
that tracker running while it is read. `cloud_crop`: the crop quads of the patch's first cloud node naming
the Kinect, what the device cuts by while the patch is on air, edited by the
graph verb ``crop`` (`graphview.set_cloud_crop`).

The device registry is duck-typed: `get(role)`."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import fields
from typing import Any

from .. import cropquads
from ..bodyspec import HEIGHT_MAX, HEIGHT_MIN, ITERATIONS_MAX, TERMS, WEIGHT_MAX
from ..kinect2spec import CUT_FAR_MAX, PEOPLE_MAX
from ..kinectspec import PLACEMENT, check, placed
from .commands import Command
from .refusal import BAD_COMMAND, BAD_VALUE, NO_NODE, REFUSED, Refusal

VERBS = ("request", "place", "fit", "people")
ASKS = {"body": "tracker", "people": "people_tracker"}   # what `ask` names, and its tracker
NO_KINECT = "no Kinect {role} is among the devices"
NO_SENSOR = "no Kinect is connected"
NO_PLACE = "place {role} names none of {names}"
NO_BODY = "Kinect {role} fits no body"
NO_PEOPLE = "Kinect {role} finds no people"
NOTHING = "{verb} {role} names none of {names}"
FIT_ARGS = ("weights", "iterations", "height", "reseed")
PEOPLE_ARGS = ("most", "cut", "cut_far", "forget")


def _kinect(regs: Any, role: str) -> Any:
    """The listed device `role` when it is a Kinect, else None."""
    get = getattr(regs, "get", None)
    dev = get(role) if callable(get) else None
    ok = dev is not None and callable(getattr(dev, "request", None)) and hasattr(dev, "options")
    return dev if ok else None


def _fit(tracker: Any) -> dict[str, Any]:
    b, fit = tracker.body, tracker.fit
    body = None if b is None else {
        "state": b.state, "confidence": float(b.confidence),
        "residual": float(b.residual) if math.isfinite(b.residual) else None,
        "height": float(b.height), "settle_ms": float(b.settle_ms),
        "shares": {k: float(v) for k, v in b.shares.items()},
        "joints": b.joints, "joint_confidence": b.joint_confidence}
    return {"wanted": bool(tracker.wanted), "rate": float(tracker.rate), "drops": tracker.drops,
            "error": tracker.error, "weights": dict(fit.weights), "iterations": fit.iterations,
            "height": fit.height, "body": body}


def _people(pt: Any) -> dict[str, Any]:
    s = pt.settings
    return {"wanted": bool(pt.wanted), "said": pt.said, "error": pt.error, "found": pt.found,
            "device": pt.device, "ms": float(pt.ms), "cut_ms": float(pt.cut_ms),
            "rate": float(pt.rate), "drops": pt.drops, "most": s.max_people, "cut": bool(s.cut),
            "cut_far": s.cut_far,
            "people": [{"id": p.id, "state": p.state, "confidence": float(p.confidence),
                        "joints": p.joints} for p in pt.people]}


def read(regs: Any, role: str) -> dict[str, Any] | None:
    """What the pane draws of Kinect `role` in the registry `regs`, and the
    device asked to measure; None: no listed Kinect has the role."""
    dev = _kinect(regs, role)
    if dev is None:
        return None
    watch = getattr(dev, "watch", None)
    if watch is not None:
        watch()
    t, o = dev.telemetry, dev.options
    tracker, people = getattr(dev, "tracker", None), getattr(dev, "people_tracker", None)
    return {"telemetry": {f.name: getattr(t, f.name) for f in fields(t)},
            "options": {k: getattr(o, k) for k in PLACEMENT},
            "status": str(dev.status), "driven": sorted(getattr(dev, "driven", ())),
            "fit": None if tracker is None else _fit(tracker),
            "people": None if people is None else _people(people)}


def ask(regs: Any, role: str, what: str) -> bool:
    """Kinect `role`'s body or people (`ASKS`) asked for; False: it has no
    such tracker."""
    tracker = getattr(_kinect(regs, role), ASKS.get(what, ""), None)
    if tracker is None:
        return False
    tracker.want()
    return True


def _number(v: Any, lo: float, hi: float) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi


def _whole(v: Any, lo: int, hi: int) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def _wrong_fit(args: Any) -> str:
    """Why the ``fit`` arguments `args` are refused, "" when they are not."""
    terms = [n for n, _ in TERMS]
    w = args.get("weights", {})
    if not isinstance(w, dict) or not all(k in terms and _number(v, 0.0, WEIGHT_MAX) for k, v in w.items()):
        return f"a weight is one of {', '.join(terms)} set to 0 to {WEIGHT_MAX:g}, not {w!r}"
    if "iterations" in args and not _whole(args["iterations"], 1, ITERATIONS_MAX):
        return f"the budget is 1 to {ITERATIONS_MAX} steps, not {args['iterations']!r}"
    h = args.get("height")
    if h is not None and not _number(h, HEIGHT_MIN, HEIGHT_MAX):
        return f"a height is {HEIGHT_MIN:g} to {HEIGHT_MAX:g} m, or null for measured, not {h!r}"
    if "reseed" in args and args["reseed"] is not True:
        return f"reseed is true, not {args['reseed']!r}"
    return ""


def _wrong_people(args: Any) -> str:
    """Why the ``people`` arguments `args` are refused, "" when they are not."""
    if "most" in args and not _whole(args["most"], 1, PEOPLE_MAX):
        return f"the most kept is 1 to {PEOPLE_MAX} people, not {args['most']!r}"
    if "cut" in args and not isinstance(args["cut"], bool):
        return f"cut is true or false, not {args['cut']!r}"
    far = args.get("cut_far")
    if far is not None and not _number(far, 0.0, CUT_FAR_MAX):
        return f"the cut's far is 0 to {CUT_FAR_MAX:g} m, or null for the cloud's, not {far!r}"
    if "forget" in args and args["forget"] is not True:
        return f"forget is true, not {args['forget']!r}"
    return ""


def _check_fit(dev: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    tracker = getattr(dev, "tracker", None)
    if tracker is None:
        return Refusal(REFUSED, NO_BODY.format(role=cmd.id))
    args = cmd.args
    if not args:
        return Refusal(BAD_COMMAND, NOTHING.format(verb="fit", role=cmd.id, names=", ".join(FIT_ARGS)))
    if why := _wrong_fit(args):
        return Refusal(BAD_VALUE, why)

    def fit() -> dict[str, Any]:
        for name, v in args.get("weights", {}).items():
            tracker.fit.weights[name] = float(v)
        if "iterations" in args:
            tracker.fit.iterations = args["iterations"]
        if "height" in args:
            tracker.fit.height = None if args["height"] is None else float(args["height"])
        if "reseed" in args:
            tracker.reset()
        return {"verb": "fit", "id": cmd.id, "said": ""}
    return fit


def _check_people(dev: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    pt = getattr(dev, "people_tracker", None)
    if pt is None:
        return Refusal(REFUSED, NO_PEOPLE.format(role=cmd.id))
    args = cmd.args
    if not args:
        return Refusal(BAD_COMMAND,
                       NOTHING.format(verb="people", role=cmd.id, names=", ".join(PEOPLE_ARGS)))
    if why := _wrong_people(args):
        return Refusal(BAD_VALUE, why)

    def people() -> dict[str, Any]:
        if "most" in args:
            pt.settings.max_people = args["most"]
        if "cut" in args:
            pt.settings.cut = args["cut"]
        if "cut_far" in args:
            pt.settings.cut_far = None if args["cut_far"] is None else float(args["cut_far"])
        if "forget" in args:
            pt.reset()
        return {"verb": "people", "id": cmd.id, "said": ""}
    return people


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
    if cmd.verb == "fit":
        return _check_fit(dev, cmd)
    if cmd.verb == "people":
        return _check_people(dev, cmd)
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
