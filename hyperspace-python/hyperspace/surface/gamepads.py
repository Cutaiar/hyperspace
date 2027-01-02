"""The pad window's read: the pad the panel draws, what each of its controls
does on the client's deck, and the totem and the poi its header names.

`read(surface, deck)` is one dict, JSON as it stands, read once a frame:

- ``pad``: the pad read now (`reading`), or None with no pad. Its buttons
  held by canonical name, its raw ``axes``, its hat mask and the directions it holds
  (``hats``), every `axis` lane (`LANES` order, each lane's rest where it
  reads none), its touch and motion lanes (None where one reads nothing), its tilt in degrees, what it is
  being sent (``effects``), its battery, link and
  source, its model's name, a wired pad's note, and a Joy-Con's calibration
  at a glance (the sensors in the pad's axes, the stick's raw reading, the
  centre in use, the stick through it in ±1, and where the centre came from).
- ``model``: the model the window draws (`models.shown_model`: the one read
  now, else the one the entry names), by id; None, the Xbox face.
- ``rows``: {source: row} for every control a row acts on (`rows`), and
  ``lanes`` the same by the exact address a row names (`source_rows`). A row
  is its number (``row``: the same row under two sources has one), source,
  bare source, scheme, target, op, value, words and `Binding.describe`; ``own`` when it is the model's own layout's, ``node``
  when node mode fills it; ``poles`` a pair's two sources, (+, −).
- ``made``: which making of the rows these are: a new number whenever they
  are made again, so a client keeps what it made of them until it moves.
- ``filled``: how many rows node mode fills on the pad, and ``away`` whether
  the pad is on the other `Deck` now (`Bindings.node_row_away`, asked each
  read); ``table`` false: the deck has no table, so no rows.
- ``dialed``: the sticks an enabled route reads as a dial (`dialed`), and
  ``dials`` their sectors now (`Pad.dials`), None while the pad is off or
  reads another deck (``here`` false). ``dial_names``: {lane: the param's
  label} for the first enabled `axis` route on each lane (`dial_rows`), what
  a dial's sector drives.
- ``quiet``: the `axis` lanes a route on this pad is not heard on
  (`PadDevice.quiet_stick`, for this deck's rows); ``no_job``: the free
  axes the app's own hand leaves on this model (`totem.reads_stick`).
- ``empty``: the sources of the rows that set an enum on a choice that
  holds nothing (`empty`), drawn dark.
- ``dial_ids``: the param of each stick's dial reading (`params.dial_id`).
- ``totem`` and ``poi`` (`totem`, `poi`): each one's state, or None with
  none in the deck's registry.

`pad_feel(surface, deck)` is the feel plot's: the `axis` lanes as the pad
reads them and after the feel, and their names.

The rows are kept until the table, the model, the pad's role or node mode's
rows move (`_key`), so a frame that changed nothing scans no row.

The pad drawn is the one a deck over a panel holds (``pad``), else the
device registry's live gamepad (`DeviceRegistry.live_adapter`), as the app
points the panel at it. Imports `gamepad`, `params`, `poi`, `routing`,
`totem` and the `pads` leaves `gesture`, `layout` and `models`; the deck, the
device registry and the pad are duck-typed."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from .. import gamepad, poi, totem
from ..pads import gesture, layout, models
from ..params import Kind, dial_id
from ..routing import PAIR_SCHEME, Binding, layout_of, pair_poles

SCHEMES = ("pad", "hat", "axis", "pair", "touch", "motion")   # the schemes a pad control's row can have
LEFT, TRIGGERS = ("axis:LX", "axis:LY"), ("axis:LT", "axis:RT")


# ---------------------------------------------------------------- the rows

def _filled(table: Any, role: str) -> list[Binding]:
    """The rows node mode fills on the pad of `role` ("": no device, so none)."""
    return table.node_rows(role) if role and hasattr(table, "node_rows") else []


def rows(table: Any, model: Any = None, role: str = "") -> dict[str, Binding]:
    """{source: the row that acts} for every enabled pad, D-pad or axis
    row of the table — the first row a control has wins, as the adapters
    read them. Keyed by the layout's source, so a lane addressed by
    number (``axis:4``) lands on the control it names. `model`, the pad
    read: its own layout's rows stand in for the table's (`layout_of`).
    `role`, the pad drawn: what node mode fills on it (only what nothing
    else holds, `NodeDesk._pad_free`)."""
    out: dict[str, Binding] = {}
    every = layout.layout_for(models.MODELS["edge"])   # every control a pad can have
    own = layout_of(model)
    for b in own.rows:
        out[b.source] = b
    for b in _filled(table, role):
        poles = pair_poles(":".join(b.parts)) if b.scheme == PAIR_SCHEME else None
        for source in [p.source for p in poles] if poles else [b.bare]:
            out.setdefault(source, b)
    for b in table.of(*SCHEMES):
        if not b.enabled or own.hides(b):
            continue
        # (the window's controls are the primary's: a second pad's row is not on them)
        poles = pair_poles(":".join(b.parts)) if b.scheme == PAIR_SCHEME and not b.device else None
        for pole in poles or ():         # a pair's row is on both its poles
            out.setdefault(pole.source, b)
        c = layout.control_in(every, b.source)
        if c is not None:
            out.setdefault(c.source, b)
    return out


def source_rows(table: Any, model: Any = None, role: str = "") -> dict[str, Binding]:
    """{source: the row that acts} by the exact address a row names — the
    lanes view's (``touch:pinch`` apart from ``touch:x``), where `rows`
    folds every touch row onto the touchpad. `model` and `role` as `rows`."""
    own = layout_of(model)
    out: dict[str, Binding] = {b.source: b for b in own.rows}
    out.update({b.bare: b for b in _filled(table, role)})
    for b in table.of(*SCHEMES):
        if b.enabled and not own.hides(b):
            out.setdefault(b.source, b)
    return out


def dialed(table: Any) -> set[str]:
    """The sticks ("L", "R") an enabled route reads as a dial (``axis:L.NE`` …,
    gamepad.DIAL_LANES): their X and Y are off the steering job, as `gamepad.claims` has it."""
    out = set()
    for b in table.of("axis"):
        stick, dot, sector = b.source.partition(":")[2].partition(".")
        if (b.enabled and not b.device and dot and stick in gamepad.DIAL_STICKS
                and sector in gamepad.COMPASS):      # (a second pad's row is not this picture's)
            out.add(stick)
    return out


def dial_rows(table: Any) -> dict[str, str]:
    """{source: target} of the first enabled performer row of the `axis`
    scheme on each lane, as the sticks' dials name a sector's param."""
    out: dict[str, str] = {}
    for b in table.mods():
        if b.enabled and b.scheme == "axis":
            out.setdefault(b.source, b.target)
    return out


def _key(table: Any, model: Any, role: str) -> tuple:
    """What the rows depend on, without a scan of them: the list (its
    identity and length: a row added, removed, put in another's stead), the
    table's serials for a row edited in place (`rows_serial`: enabled,
    re-pointed, retargeted; `redraw_serial`: a desk or GRAPH edit), the model
    and node mode's rows on the pad of `role`."""
    node = (role, table.node_rows_serial(role)) if role and hasattr(table, "node_rows_serial") else ()
    return (id(table), id(table.bindings), len(table.bindings), getattr(table, "rows_serial", 0),
            getattr(table, "redraw_serial", 0), getattr(model, "id", ""), node)


def _row(b: Binding, own: tuple, node: set[int], n: int) -> dict[str, Any]:
    poles = pair_poles(":".join(b.parts)) if b.scheme == PAIR_SCHEME else None
    return {"row": n, "source": b.source, "bare": b.bare, "scheme": b.scheme, "target": b.target,
            "op": b.op, "value": b.value, "words": getattr(b, "words", "") or "",
            "describe": b.describe(), "own": any(b is r for r in own),
            "node": id(b) in node,
            "poles": [p.source for p in poles] if poles else None}


KEPT = 8      # the rows kept, a table and a pad's role each: every deck's, every panel's


def _mapped(cache: dict, table: Any, model: Any, role: str, number: Callable[[], int]) -> dict[str, Any]:
    """The rows as `read` gives them, kept in `cache` per table and role
    until `_key` moves, so panels on two decks each keep their own; each
    making numbered by `number`."""
    key = _key(table, model, role)
    got = cache.get((id(table), role))
    if got is not None and got[0] == key and got[1] is table and "made" in got[2]:
        return got[2]          # one made before a hot reload has no `made`: made again
    node = {id(b) for b in _filled(table, role)}
    own = tuple(layout_of(model).rows)
    made: dict[int, dict[str, Any]] = {}

    def one(b: Binding) -> dict[str, Any]:
        r = made.get(id(b))
        if r is None:
            r = made[id(b)] = _row(b, own, node, len(made))
        return r
    out = {"made": number(), "rows": {s: one(b) for s, b in rows(table, model, role).items()},
           "lanes": {s: one(b) for s, b in source_rows(table, model, role).items()},
           "dialed": sorted(dialed(table)), "filled": len(node), "dial_rows": dial_rows(table)}
    cache.pop((id(table), role), None)
    cache[(id(table), role)] = (key, table, out)
    while len(cache) > KEPT:
        del cache[next(iter(cache))]
    return out


def _away(table: Any, role: str) -> bool:
    """Is the pad node mode fills on the other `Deck` now (`Bindings.node_row_away`)?
    Asked each read: a pad's pointer moves with no row changing."""
    filled = _filled(table, role)
    return bool(filled) and hasattr(table, "node_row_away") and bool(
        table.node_row_away(filled[0], role))


def empty(reg: Any, rows: Any) -> list[str]:
    """The sources of `rows` whose row sets an enum on a choice that holds
    nothing (`Param.has`: a bank pad whose slot is empty), which the window
    draws dark, as the desk does (`ui_desk.empty`). Asked each read: a slot
    fills without the table moving."""
    out = []
    for r in rows:
        p = reg.get(r["target"]) if reg is not None and r["op"] == "set" else None
        has = getattr(p, "has", None)
        if p is None or has is None or p.kind is not Kind.ENUM:
            continue
        try:
            if not has(round(r["value"])):
                out.append(r["source"])
        except (TypeError, ValueError):
            continue
    return sorted(set(out))


# ---------------------------------------------------------------- the pad

def drawn(surface: Any, deck: Any) -> Any:
    """The pad the panel draws: the one a deck over a panel holds, else the
    device registry's live gamepad; None with neither."""
    if hasattr(deck, "pad"):
        return deck.pad
    devs = surface._held(deck)[1]
    live = getattr(devs, "live_adapter", None)
    return live("gamepad") if live is not None else None


def _device(devs: Any, pad: Any) -> Any:
    """The device that reads `pad`, or None."""
    if pad is None or devs is None:
        return None
    try:
        listed = list(devs)
    except TypeError:
        return None
    return next((d for d in listed if getattr(d, "io", None) is pad), None)


def _here(dev: Any, deck: Any) -> bool:
    """Does the pad read `deck`? A pad reads the deck it drives, so on the
    other deck its sticks say nothing about this one's dials."""
    pointer = getattr(dev, "pointer", None)
    return pointer is None or pointer.deck.reg is getattr(deck, "reg", None)


def _quiet(model: Any, dev: Any, deck: Any) -> list[int]:
    """The `axis` lanes a route on the pad isn't heard on, for `deck`'s rows
    (`PadDevice.quiet_stick`, the device's own answer)."""
    if not totem.own_layout(model):
        return []
    reg = getattr(deck, "reg", None)
    if dev is None:
        return sorted(gamepad.left_stick_lanes()) if totem.quiet_stick(model, reg, "") else []
    reg = dev.reg if getattr(dev, "reg", None) is not None else reg
    return sorted(dev.quiet_stick(model, reg, drawn=getattr(deck, "router", None)))


def _no_job(model: Any, dev: Any, deck: Any) -> list[str]:
    """The free axes the app's own hand leaves on this model: a pad with a
    layout of its own keeps its triggers, and its stick while the totem
    reads it (`PadDevice._no_steering_job`)."""
    if not totem.own_layout(model):
        return []
    reg = dev.reg if dev is not None and getattr(dev, "reg", None) is not None else getattr(
        deck, "reg", None)
    left = totem.reads_stick(model, reg, dev.role if dev is not None else "")
    return [*TRIGGERS, *(LEFT if left else ())]


def _lanes_of(pad: Any, attr: str) -> list[float | None] | None:
    """A pad's touch or motion lanes, None where one reads nothing (NaN)."""
    read = getattr(pad, attr, None)
    got: Any = read() if callable(read) else None
    if got is None:
        return None
    return [v if math.isfinite(v) else None for v in (float(x) for x in got)]


def _effects(e: Any) -> dict[str, Any] | None:
    """What the pad is being sent (`pads.sony.Effects`), as values."""
    if e is None:
        return None

    def trig(t: Any) -> dict[str, Any]:
        return {"mode": str(getattr(t, "mode", "off")), "start": float(getattr(t, "start", 0.0)),
                "strength": float(getattr(t, "strength", 0.0) or 0.0),
                "freq": float(getattr(t, "freq", 0.0))}
    return {"light": [int(v) for v in getattr(e, "light", (0, 0, 0))],
            "players": int(getattr(e, "players", 0) or 0), "mic": int(getattr(e, "mic", 0) or 0),
            "rumble_low": float(getattr(e, "rumble_low", 0.0)),
            "rumble_high": float(getattr(e, "rumble_high", 0.0)),
            "left": trig(getattr(e, "left", None)), "right": trig(getattr(e, "right", None))}


def _calibration(pad: Any, report: Any, model: Any) -> dict[str, Any]:
    """What the pad's reader knows past the lanes: the sensors in the pad's
    axes through its calibration and axis map, and a Joy-Con's raw stick with
    the centre in use, the stick through it, and where the centre came from."""
    out: dict[str, Any] = {"sensors": None, "stick_raw": None, "stick_centre": None,
                           "stick_norm": None, "centre_from": ""}
    reader = getattr(pad, "hid_pad", None)
    cal = getattr(reader, "calibration", None)
    if report is None or cal is None or not hasattr(cal, "gyro_dps"):
        return out
    if getattr(report, "full", False):
        amap = gesture.axis_map_of(getattr(pad, "axis_map", None), reader)   # the one rule
        try:
            out["sensors"] = [[float(v) for v in amap.pick(cal.gyro_dps(report.gyro), amap.gyro)],
                              [float(v) for v in amap.pick(cal.accel_g(report.accel), amap.accel)]]
        except (TypeError, ValueError, AttributeError):
            out["sensors"] = None
    sticks = getattr(report, "raw_sticks", ())
    if sticks and getattr(model, "family", "") == "nintendo":
        kind = models.nintendo_kind(getattr(model, "id", ""))
        raw = tuple(sticks[1] if kind == "r" else sticks[0])
        out["stick_raw"] = [int(v) for v in raw]
        stick = getattr(cal, "right" if kind == "r" else "left", None)
        if stick is not None:
            out["stick_centre"] = [int(stick.cx), int(stick.cy)]
            out["stick_norm"] = [float(v) for v in stick.norm(*raw)]
            out["centre_from"] = ("rest" if getattr(reader, "recentred", False)
                                  else "nominal" if getattr(cal, "nominal", True)
                                  else "user" if getattr(cal, "user_stick", False) else "flash")
    return out


def reading(pad: Any) -> dict[str, Any] | None:
    """`pad` (a `gamepad.Pad`) as it reads now, whatever it lacks left empty
    (see the module); None for none."""
    if pad is None:
        return None
    on = bool(getattr(pad, "on", False))
    model = models.shown_model(pad)
    named = getattr(pad, "buttons_named", None)
    down = sorted(n for n, i in (named if isinstance(named, dict) else gamepad.ALL_BUTTONS).items()
                  if on and pad.down(i))
    got = [float(v) for v in list(pad.lanes())[:len(gamepad.LANES)]] if on else []
    motion = _lanes_of(pad, "motion_lanes") if on else None
    m = getattr(pad, "motion", None)
    roll, pitch, yaw = (getattr(m, k, None) for k in ("roll", "pitch", "yaw"))
    degrees = [roll, pitch, yaw] if motion is not None and isinstance(roll, float) else None
    report = getattr(pad, "report", None)
    bat = getattr(report, "battery", -1)
    full = report is not None and on and bool(getattr(report, "full", False))
    return {
        "on": on, "model": getattr(model, "id", None), "down": down,
        "axes": [float(v) for v in getattr(pad, "axes", ())] if on else [],
        "hat": int(getattr(pad, "hat", 0) or 0) if on else 0,
        "hats": sorted(n for n, bit in gamepad.HATS.items()
                       if on and int(getattr(pad, "hat", 0) or 0) & bit),
        "lanes": got + list(gamepad.LANE_RESTS[len(got):]),
        "touch": _lanes_of(pad, "touch_lanes") if on else None, "motion": motion,
        "degrees": degrees, "effects": _effects(getattr(pad, "effects", None)),
        "battery": bat if isinstance(bat, int) else -1,
        "link": str(getattr(pad, "link", "") or ""),
        "source": getattr(pad, "source", None),
        "name": str(getattr(getattr(pad, "model", None), "name", "") or ""),
        "note": str(getattr(getattr(getattr(pad, "claims", None), "hub", None), "note", "") or ""),
        "raw_sensors": ([list(report.gyro), list(report.accel)]
                        if full and report is not None else None),
        **(_calibration(pad, report, model) if on else _calibration(None, None, None)),
    }


# ---------------------------------------------------------------- the header's

def totem_state(reg: Any) -> dict[str, Any] | None:
    """The totem as the pad window's header names it: on, its live planes
    (`totem.readout`), whether it reads a pad now, its last note and whether
    it has a target; None with no totem in `reg`."""
    state = getattr(reg, "totem", None)
    if state is None or reg is None or "totem.on" not in reg:
        return None
    return {"on": bool(state.on), "readout": totem.readout(state) if state.on else "",
            "reading": totem.reading(state) is not None, "note": str(state.note or ""),
            "target": reg.get("totem.target") is not None}


def poi_state(reg: Any, pad: Any = None) -> dict[str, Any] | None:
    """The poi as the header names it: on, its dials' readout
    (`poi.readout`), whether a pad drives it, whether `pad` moves no
    position (a Joy-Con), its last note and whether it has a target; None
    with no poi in `reg`."""
    state = getattr(reg, "poi", None)
    if state is None or reg is None or "poi.on" not in reg:
        return None
    return {"on": bool(state.on), "readout": poi.readout(state) if state.on else "",
            "driving": state.driving is not None, "no_position": bool(poi.no_position(pad)),
            "note": str(state.note or ""), "target": reg.get("poi.target") is not None}


# ---------------------------------------------------------------- the read

def _made(surface: Any) -> int:
    """The next number a making of the rows is known by: on the surface, so
    one a hot reload kept goes on counting."""
    n = surface.__dict__.get("pad_rows_made", 0) + 1
    surface.__dict__["pad_rows_made"] = n
    return n


def read(surface: Any, deck: Any) -> dict[str, Any]:
    """The pad window's read on `deck` (see the module)."""
    pad = drawn(surface, deck)
    dev = _device(surface._held(deck)[1], pad)
    model = models.shown_model(pad)
    role = (getattr(dev, "role", "") or "") if dev is not None else ""
    here = _here(dev, deck)
    table = getattr(getattr(deck, "router", None), "table", None)
    cache = surface.__dict__.setdefault("pad_rows", {})
    mapped = (_mapped(cache, table, model, role, lambda: _made(surface)) if table is not None
              else {"made": 0, "rows": {}, "lanes": {}, "dialed": [], "filled": 0, "dial_rows": {}})
    on = pad is not None and bool(getattr(pad, "on", False))
    dials = None
    read_dials = getattr(pad, "dials", None)
    if on and here and read_dials is not None:
        dials = [v if math.isfinite(v) else 0.0 for v in (float(v) for v in read_dials())]
    reg = getattr(deck, "reg", None)
    named = {}
    for source, target in mapped.get("dial_rows", {}).items():
        p = reg.get(target) if reg is not None else None
        named[source] = p.label if p is not None else target
    every = {id(r): r for r in (*mapped["rows"].values(), *mapped["lanes"].values())}
    away = table is not None and bool(mapped["filled"]) and _away(table, role)
    return {"pad": reading(pad), "empty": empty(reg, every.values()), "away": away, "model": getattr(model, "id", None), "role": role, "here": here,
            "table": table is not None, **mapped, "dials": dials,
            "dial_names": named, "quiet": _quiet(model, dev, deck), "no_job": _no_job(model, dev, deck),
            "dial_ids": {s: dial_id(s) for s in gamepad.DIAL_SIDES},
            "totem": totem_state(reg), "poi": poi_state(reg, pad)}


def pad_feel(surface: Any, deck: Any) -> dict[str, Any] | None:
    """The `axis` lanes as the feel plot samples them: ``raw`` as the pad
    reads them (the pad's own while it is on, since the shared feed is what
    routes hear and a quiet stick reads NaN there while it orbits), ``felt``
    after the feel (`Router.felt_lanes`), each None with none, and ``names``
    the lanes' names; None with no router."""
    router = getattr(deck, "router", None)
    if router is None:
        return None
    pad = drawn(surface, deck)
    raw = pad.lanes() if pad is not None and getattr(pad, "on", False) else router.feeds.get("axis")
    felt = router.felt_lanes("axis")
    return {"raw": None if raw is None else [float(v) for v in raw],
            "felt": None if felt is None else [float(v) for v in felt],
            "names": list(router.labels.get("axis") or [])}
