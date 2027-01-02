"""Learn's verbs, as a client in the ``panel`` role sends them: arming a
param for the next gesture, letting it go, taking what is bound to it off,
sending it out on a sink port, and putting the picked desk control on it.

Each is a batch of its own and lands through the deck's `learn.Learn` by
its own call, so each keeps the Learn's rules and words:

- ``arm`` (`Learn.arm`): `id` waits for the next gesture; ``want``, one of
  `Learn.wants` or a device's own (`learn.only_want`), says what may
  complete it, none: anything. Arming forgets a held question, as the panel's
  own arm does. No undo step.
- ``disarm`` (`Learn.arm(None)`), named by no id: the armed learn lets go.
- ``unbind`` (`Learn.unbind`): what is bound to `id` in the loaded patch, its
  desk rows unless ``desk`` is false and its routes unless ``routes`` is;
  one undo step, the Learn's own (DEBT: learn-steps-unlabelled), named in
  `row_name`'s words. A meta row
  is never taken off: with nothing else to take, it is refused in the
  Learn's words.
- ``bind`` (`Learn.bind`): `id` takes the control ``source``, a desk's
  (``cc:0:48``) or a pad's button or D-pad direction (``pad:S``), with no learn
  armed: what a gesture on it would have learned, its undo step and its
  refusals the Learn's. Refused in the words ``pick`` says on a control the
  sequencer page holds or the FINE button. A continuous source is ``drive``'s
  (`listens`).
- ``sink`` (`Learn.learn_sink`): `id` sent out on ``port``
  (``<role>:<channel>``), the meta controller's row, written at once, no
  undo step.
- ``map`` (`Learn.map_picked`): the picked desk control takes `id`, one undo
  step, the Learn's own; refused while no control is picked.
- ``pick`` (`Learn.pick`), named by no id: desk control ``source`` is picked,
  click a param to put it there; with no ``source`` the picked control lets
  go, and with ``idle`` (seconds) the Learn says it let go after that long
  with no click. A control the sequencer page holds, and the FINE button, are
  never picked: the Learn says whose they are. No undo step.
- ``complete``, named by no id: ``source`` completes the armed learn, as a move
  of it would: a desk control (`Learn.learn_control`), or by ``how`` a pad's or a
  sender's ``button`` (`Learn.learn_pad_button`) or a ``lane``
  (`Learn.learn_source`, with its ``when``, ``centred``, ``depth`` and ``fader``). The undo
  step is the Learn's own. Refused while no learn is armed, or one the control
  cannot complete is, and on a control the sequencer page holds or the FINE
  button, in the words ``pick`` says.

A deck with no Learn refuses them all.

`reading(deck, devices)` is the Learn as the panel's lines and menu say it:
what is armed and for what, what the last verb said, and what the
devices plugged in can complete a learn from. What a verb said (`Learn.last`) is
its result's ``said``, and a Learn that refused it once it landed
(`Learn.refused`: a meta row, a port that is no sink's) says ``refused``
there, nothing having changed.

Imports `apc40`, `routing`'s names for a source, the desk's rules (`desks`) and the board's words for a
controller (`players.device`); the Learn and the device registry are duck-typed."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from .. import apc40, ddjflx4, generic
from ..routing import Binding, base_scheme
from .commands import Command, finite
from .desks import FINE_OWNS, PAGE_OWNS, is_fine, on_page
from .players import device
from .read import real
from .refusal import BAD_COMMAND, BAD_VALUE, NO_LEARN, NO_PARAM, REFUSED, Refusal

PROFILES = {"apc40": apc40, "ddj-flx4": ddjflx4, "generic": generic}      # a desk's, by name
VERBS = ("arm", "disarm", "unbind", "bind", "sink", "map", "pick", "complete")


def desk_profile(source: str, table: Any, regs: Any) -> Any:
    """The profile of the desk control `source` names, asked of the listed desk
    that holds it: the qualifier's role, or for a bare address the table's first
    MIDI role. With no such desk listed, a bare address has the table's profile
    and a qualified one the profile its role is named for (``apc40-2``, a second
    unit of a model), else none (None)."""
    qualifier = Binding(source, "").device
    primary = getattr(table, "primary_role", None)
    role = qualifier or (primary() if primary is not None else "")
    get = getattr(regs, "get", None)
    d = get(role) if role and get is not None else None
    name = getattr(d, "profile", None) if getattr(d, "kind", "") == "midi" else None
    if name is None:
        name = re.sub(r"-\d+$", "", qualifier) if qualifier else getattr(table, "profile", "apc40")
    return PROFILES.get(name)


def row_name(b: Any, table: Any, router: Any) -> str:
    """A row in the words the menu and Learn's messages use: a desk row by
    its control ("K1 (track knob 1)": the glyph, then Akai's name, on an
    APC40's table), a route as its router describes it ("R height
    positions")."""
    if b.is_midi:
        named = apc40.named(b.source) if getattr(table, "profile", None) == "apc40" else None
        return named or b.describe()
    return router.describe(b) if router is not None else b.describe()


def _flag(cmd: Command, key: str) -> bool | Refusal:
    v = cmd.args.get(key, True)
    if not isinstance(v, bool):
        return Refusal(BAD_VALUE, f"{cmd.verb} {cmd.id} takes {key} as true or false, not {v!r}")
    return v


def check(deck: Any, cmd: Command, words: str, regs: Any = None) -> Callable[[], dict[str, Any]] | Refusal:
    """`cmd`, one of `VERBS`, checked on `deck` (`words` the deck as the panel
    says it): its landing, or why not. `regs`, the device registry, says which
    profile a desk control is read by (`desk_profile`)."""
    lrn = getattr(deck, "learn", None)
    if lrn is None:
        return Refusal(NO_LEARN, f"{words} has no learn")
    if cmd.verb == "disarm":
        return lambda: (lrn.arm(None), _said(lrn, cmd))[1]
    if cmd.verb in ("pick", "complete"):
        source = cmd.args.get("source")
        if (source is not None or cmd.verb == "complete") and (
                not isinstance(source, str) or not source):
            return Refusal(BAD_COMMAND, f"{cmd.verb} names a desk control by its source, "
                                        f"not {source!r}")
    if cmd.verb == "pick":
        return _pick(deck, lrn, cmd)
    if cmd.verb == "complete":
        source = cmd.args["source"]
        if getattr(lrn, "learning", None) is None:
            return Refusal(NO_LEARN, "no learn is armed: arm one first")
        owns = _owns(deck, source)
        if owns is not None:
            return Refusal(REFUSED, owns)
        if not lrn.accepts(source):
            return Refusal(BAD_VALUE, f"the learn armed on {lrn.learning} takes no {source}")
        how = cmd.args.get("how", "control")
        if how == "button":
            return lambda: (lrn.learn_pad_button(source), _said(lrn, cmd, source=source))[1]
        if how == "lane":
            return _lane(lrn, cmd, source)
        if how != "control":
            return Refusal(BAD_VALUE, f"complete takes how as control, button or lane, not {how!r}")
        name = cmd.args.get("profile")
        if name is not None and name not in PROFILES:
            return Refusal(BAD_VALUE, f"complete takes profile as one of {', '.join(PROFILES)}, not {name!r}")
        profile = PROFILES[name] if name is not None else desk_profile(source, lrn.table, regs)
        return lambda: (lrn.learn_control(source, profile, op=cmd.args.get("op")),
                        _said(lrn, cmd, source=source))[1]
    reg = deck.reg
    p = reg.get(cmd.id)
    if p is None:
        return Refusal(NO_PARAM, f"there is no param {cmd.id} on {words}")
    if cmd.verb == "arm":
        want = cmd.args.get("want")
        if want is not None and want not in lrn.wants() and lrn._only_device(want) is None:
            return Refusal(BAD_VALUE, f"nothing here completes a learn of {want!r}: "
                                      f"{', '.join(lrn.wants()) or 'no source'} can")
        return lambda: (lrn.arm(cmd.id, want), _said(lrn, cmd, want=want))[1]
    if cmd.verb == "bind":
        source = cmd.args["source"]
        if not isinstance(source, str) or not _bindable(source):
            return Refusal(BAD_VALUE, f"bind {cmd.id} takes a desk control or a pad's button, "
                                      f"not {source!r}")
        owns = _owns(deck, source)
        if owns is not None:
            return Refusal(REFUSED, owns)
        return lambda: (lrn.bind(source, cmd.id, desk_profile(source, lrn.table, regs)), _said(lrn, cmd, source=source))[1]
    if cmd.verb == "unbind":
        desk, routes = _flag(cmd, "desk"), _flag(cmd, "routes")
        if isinstance(desk, Refusal):
            return desk
        if isinstance(routes, Refusal):
            return routes
        ids = tuple(dict.fromkeys((cmd.id, real(reg, p).id)))   # an alias and its band
        router = getattr(deck, "router", None)
        table = getattr(router, "table", None) or lrn.table       # the table the menu names from

        def unbind() -> dict[str, Any]:
            gone = lrn.unbind(ids, desk=desk, routes=routes,
                              name=lambda b: row_name(b, table, router))
            return _said(lrn, cmd, removed=len(gone))
        return unbind
    if cmd.verb == "sink":
        port = cmd.args["port"]
        return lambda: (lrn.learn_sink(cmd.id, port), _said(lrn, cmd, port=port))[1]
    if getattr(lrn, "control", None) is None:
        return Refusal(NO_LEARN, "no desk control is picked: pick one first")
    return lambda: (lrn.map_picked(cmd.id, desk_profile(lrn.control, lrn.table, regs)), _said(lrn, cmd))[1]


def _lane(lrn: Any, cmd: Command, source: str) -> Callable[[], dict[str, Any]] | Refusal:
    """``complete`` by a lane of a source's."""
    when, depth = cmd.args.get("when"), cmd.args.get("depth")
    centred, fader = cmd.args.get("centred", False), cmd.args.get("fader", False)
    if when is not None and not isinstance(when, str):
        return Refusal(BAD_VALUE, f"complete takes when as a source, not {when!r}")
    if not isinstance(centred, bool):
        return Refusal(BAD_VALUE, f"complete takes centred as true or false, not {centred!r}")
    if not isinstance(fader, bool):
        return Refusal(BAD_VALUE, f"complete takes fader as true or false, not {fader!r}")
    if depth is not None and not finite(depth):
        return Refusal(BAD_VALUE, f"complete takes depth as a number, not {depth!r}")
    return lambda: (lrn.learn_source(source, when, centred=centred, depth=depth, fader=fader),
                    _said(lrn, cmd, source=source))[1]


def _bindable(source: str) -> bool:
    """Is `source` one control of a desk or a button of a pad, which `Learn.bind` takes?"""
    head, _, address = source.partition(":")
    return bool(address) and (Binding(source, "").is_midi or base_scheme(head) in ("pad", "hat"))


def _pick(deck: Any, lrn: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    """``pick``: a control picked, or the picked one let go (see the module)."""
    source, idle = cmd.args.get("source"), cmd.args.get("idle")
    if idle is not None and (not finite(idle) or idle <= 0):
        return Refusal(BAD_VALUE, f"pick takes idle as seconds, not {idle!r}")
    if source is None:
        was = getattr(lrn, "control", None)

        def let_go() -> dict[str, Any]:
            lrn.pick(None)
            if idle is not None and was is not None:
                lrn.said(f"{apc40.glyph(was) or was} let go — no click for {idle:.0f} s")
            return _said(lrn, cmd)
        return let_go
    owns = _owns(deck, source)
    if owns is not None:          # neither learned nor picked: the Learn says whose it is
        return lambda: (lrn.said(owns), _said(lrn, cmd, picked=False))[1]
    return lambda: (lrn.pick(source), _said(lrn, cmd, picked=True))[1]


def _owns(deck: Any, source: str) -> str | None:
    """Whose control `source` is when it is neither picked nor learned (the
    sequencer page's, the FINE button), in the words the Learn says it; None
    for any other."""
    table = getattr(deck, "table", None)
    owns = None if table is None else (
        PAGE_OWNS if on_page(table, source) else FINE_OWNS if is_fine(table, source) else None)
    return None if owns is None else f"{apc40.glyph(source) or source}: {owns}"


def _said(lrn: Any, cmd: Command, **more: Any) -> dict[str, Any]:
    out = {"verb": cmd.verb, "id": cmd.id, "said": getattr(lrn, "last", "") or "", **more}
    if getattr(lrn, "refused", False):
        out["refused"] = True
    return out



def _adapter(devices: Any, kind: str) -> Any:
    """The open adapter of `kind` in the device registry (`DeviceRegistry.adapter`;
    a gamepad's, the one with its hardware now, `live_adapter`); None for none."""
    get = getattr(devices, "live_adapter" if kind == "gamepad" else "adapter", None)
    if get is None:
        get = getattr(devices, "adapter", None)
    return get(kind) if callable(get) else None


def reading(deck: Any, devices: Any) -> dict[str, Any] | None:
    """The deck's Learn as the panel says it, with `devices` the device registry:
    ``learning``, the id armed (None: none); ``want``, what may complete it
    (None: anything); ``only``, the controller an ``@<role>`` want names, as
    the board reads it (`players.device`), else None; ``pair_first``, the +
    pole a pair learn has heard; ``last``, what the last verb said, ``said``,
    how many times anything was said, and ``refused``, whether the last was a
    refusal; ``wants``, what a learn may wait for here (`Learn.wants`);
    ``sinks``, the sink ports as ``[address, label]``; and what is open to
    learn from: ``desk``, a MIDI adapter, ``hands``, the sides the tracker's
    axes belong to (None: no tracker), ``pad``, a gamepad with its hardware
    now. None: the deck has no Learn."""
    lrn = getattr(deck, "learn", None)
    if lrn is None:
        return None
    want = getattr(lrn, "want", None)
    only_of = getattr(lrn, "_only_device", None)
    only = only_of(want) if callable(only_of) else None
    wants: Callable[[], Any] | None = getattr(lrn, "wants", None)
    sinks: Callable[[], Any] | None = getattr(lrn, "sinks", None)
    hands = _adapter(devices, "hands")
    axes = getattr(hands, "axes", None) or []
    return {
        "learning": getattr(lrn, "learning", None), "want": want,
        "only": None if only is None else device(only, getattr(only, "role", "")),
        "pair_first": lrn.__dict__.get("pair_first"),
        "last": getattr(lrn, "last", "") or "", "said": getattr(lrn, "said_n", 0),
        "refused": bool(getattr(lrn, "refused", False)),
        "wants": list(wants()) if wants is not None else [],
        "sinks": [[pt.address, pt.label or ""] for pt in sinks()] if sinks is not None else [],
        "desk": _adapter(devices, "midi") is not None,
        "hands": None if hands is None else [
            s for s in ("left", "right") if any(getattr(x, "side", None) == s for x in axes)],
        "pad": bool(getattr(_adapter(devices, "gamepad"), "on", False)),
    }
