"""An audio interface's analyzers, as a client in the ``panel`` role reads
and edits them: the entries of the shared device list
(`devicelist.DeviceList`) that tap the interface's channels, and which band
patch each analyzer is on (`control.Control`).

Reads:

- `interface`: whether this Mac has a device list to edit (``editable``),
  whether band patches can be opened (``patches``), how many channels the
  interface has now and what it last said (``channels``, ``last``), its
  channel labels (`interface_map.channel_labels`) and its analyzers as rows
  (`interface_map.rows`: role, name, channels, the others that share one).
- `editable`: whether this Mac has a device list to edit, alone.
- `band_patch`: the patch analyzer `role` is on and whether its bands moved
  off it (`Control.current`, `Control.moved`).

Verbs, each a batch of its own, on the analyzer's role (``add_analyzer`` on
the interface's):

- ``rename``: ``name`` checked and cut (`interface_map.validate_name`) and
  kept as the entry's name. Its result says when the name was cut.
- ``retap``: the analyzer listens to ``channels`` of its interface
  (`interface_map.retaps`: an even share stays even, gains set by hand stay,
  a channel the interface lacks is dropped).
- ``add_analyzer``: a new analyzer on the interface's first untapped channel
  under the next free role (`interface_map.next_role`, `analyzer_entry`),
  on no band patch (`Control.forget`), then on ``patch`` when one is given.
  Its result names the new role.
- ``band_patch``: band patch ``patch`` opened on the analyzer
  (`Control.load_preset`).

A list edit lands through the list's own call (`DeviceList.update`,
`adopt`) and then `DeviceRegistry.relist`: the device reopens, its
`Listener` keeps its layout and knobs, and the other Mac follows. It is no
undo step: the list is shared by both Macs and kept outside the stacks. A
band patch opened is one step on the analyzer's own stack, the control's.
What a verb said with nothing refused (a cut name, a patch that did not
open) is its result's ``said``; a patch that did not open says ``refused``
there too.

The registry and the control are duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import interface_map
from .commands import Command
from .refusal import BAD_VALUE, NO_NODE, REFUSED, Refusal

NO_LIST = "no device list on this Mac: analyzers can't be edited here"
GONE = "{role} is no longer in the device list"
NO_INTERFACE = "{role} is no interface the device list holds"
CUT = "the name was cut to {n} characters"
DROPPED = "{name} was not opened on {role}"
NOT_RUNNING = "{role} is not running: {name} was not opened"


def _store(regs: Any) -> Any:
    return getattr(regs, "store", None)


def _entries(regs: Any) -> list[dict]:
    """The device list as the registry runs it."""
    return list(getattr(regs, "entries", None) or ())


def _device(regs: Any, role: str) -> Any:
    """The listed device `role` (`DeviceRegistry.devices`), or None."""
    return next((d for d in getattr(regs, "devices", None) or ()
                 if getattr(d, "role", None) == role), None)


def _channels(regs: Any, role: str) -> int:
    """How many channels the listed device `role` has now."""
    return int(getattr(_device(regs, role), "channels", 0) or 0)


def _patches(control: Any) -> bool:
    return control is not None and hasattr(control, "load_preset")


def interface(regs: Any, control: Any, role: str) -> dict[str, Any]:
    """Interface `role` as its pane draws it."""
    dev = _device(regs, role)
    n = _channels(regs, role)
    names = dev.channel_names() if n >= 1 and hasattr(dev, "channel_names") else None
    rows = interface_map.rows(_entries(regs), role)
    return {
        "editable": editable(regs),
        "patches": _patches(control),
        "channels": n,
        "last": str(getattr(dev, "last", "") or ""),
        "labels": interface_map.channel_labels(names, n),
        "rows": [{"role": r.role, "name": r.name, "channels": list(r.channels),
                  "overlap": list(r.overlap)} for r in rows],
    }


def editable(regs: Any) -> bool:
    """Has this Mac a device list to edit?"""
    return _store(regs) is not None


def band_patch(control: Any, role: str) -> dict[str, Any] | None:
    """The band patch analyzer `role` is on (None: none) and whether its
    bands moved off it; None with no control to open one."""
    if not _patches(control):
        return None
    cur = control.current.get(role)
    return {"patch": cur, "moved": bool(cur) and bool(control.moved(role))}


def check(regs: Any, control: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    """`cmd`, one of `commands.DEVICE_VERBS`, checked against the device list `regs`
    (`devices.DeviceRegistry`) and `control`: its landing, or why not."""
    if cmd.verb == "band_patch":
        return _band_patch(control, cmd)
    store = _store(regs)
    if store is None:
        return Refusal(REFUSED, NO_LIST)
    if cmd.verb == "add_analyzer":
        return _add(regs, store, control, cmd)
    held = next((e for e in _entries(regs) if e.get("role") == cmd.id), None)
    if held is None:
        return Refusal(NO_NODE, GONE.format(role=cmd.id))
    if cmd.verb == "rename":
        name = cmd.args["name"]
        if not isinstance(name, str):
            return Refusal(BAD_VALUE, f"rename {cmd.id} takes name as words, not {name!r}")
        try:
            text = interface_map.validate_name(name)
        except ValueError as e:
            return Refusal(BAD_VALUE, str(e))
        cut = CUT.format(n=interface_map.NAME_MAX) if interface_map.name_is_cut(name) else ""
        return _update(regs, store, cmd, {"name": text}, cut)
    channels = cmd.args["channels"]
    if not isinstance(channels, (list, tuple)) or not all(
            isinstance(c, int) and not isinstance(c, bool) for c in channels):
        return Refusal(BAD_VALUE, f"retap {cmd.id} takes channels as a list of numbers, "
                                  f"not {channels!r}")
    n = _channels(regs, str(held.get("source", "")))
    try:
        taps = interface_map.retaps(held.get("taps"), sorted(channels), n)
    except ValueError as e:
        return Refusal(BAD_VALUE, str(e))
    return _update(regs, store, cmd, {"taps": taps}, "")


def _update(regs: Any, store: Any, cmd: Command, fields: dict[str, Any],
            said: str) -> Callable[[], dict[str, Any]]:
    def land() -> dict[str, Any]:
        if not store.update(cmd.id, **fields):
            return {"verb": cmd.verb, "id": cmd.id, "said": GONE.format(role=cmd.id),
                    "refused": True}
        regs.relist()
        return {"verb": cmd.verb, "id": cmd.id, "said": said}
    return land


def _add(regs: Any, store: Any, control: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    face = cmd.id
    if not any(e.get("role") == face and e.get("kind") == "audio-in" for e in store.raw):
        return Refusal(NO_NODE, NO_INTERFACE.format(role=face))
    patch = cmd.args.get("patch")
    if patch is not None and not isinstance(patch, str):
        return Refusal(BAD_VALUE, f"add_analyzer {face} takes patch as words, not {patch!r}")
    n = _channels(regs, face)

    def land() -> dict[str, Any]:
        taken = [*store.raw]
        mine = interface_map.rows(taken, face)
        role = interface_map.next_role(taken, face)
        entry = interface_map.analyzer_entry(face, role, "", (_first_free(mine, n),))
        role = store.adopt(entry)
        if control is not None and hasattr(control, "forget"):
            control.forget(role)
        regs.relist()
        out: dict[str, Any] = {"verb": cmd.verb, "id": face, "role": role, "said": ""}
        if patch:
            why = _not_opened(control, role, patch)
            if why is None and not _open(control, patch, role):
                why = DROPPED.format(name=patch, role=role)
            if why is not None:
                out["said"], out["refused"] = why, True
        return out
    return land


def _first_free(rows: list[interface_map.Row], n_channels: int) -> int:
    """The lowest channel of 1..`n_channels` no analyzer taps, else 1."""
    taken = {c for r in rows for c in r.channels}
    return next((c for c in range(1, n_channels + 1) if c not in taken), 1)


def _open(control: Any, name: str, role: str) -> bool:
    """Band patch `name` opened on analyzer `role` (`Control.load_preset`): did it open?"""
    return bool(control.load_preset(name, role))


def _not_opened(control: Any, role: str, name: str) -> str | None:
    """Why band patch `name` cannot be opened on analyzer `role` now, or None."""
    if not _patches(control):
        return DROPPED.format(name=name, role=role)
    find = getattr(getattr(control, "audio", None), "analyzer", None)
    if find is None or find(role) is None:
        return NOT_RUNNING.format(role=role, name=name)
    return None


def _band_patch(control: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    name = cmd.args["patch"]
    if not isinstance(name, str) or not name:
        return Refusal(BAD_VALUE, f"band_patch {cmd.id} takes patch as words, not {name!r}")
    why = _not_opened(control, cmd.id, name)
    if why is not None:
        return Refusal(REFUSED, why)

    def land() -> dict[str, Any]:
        if control.load_preset(name, cmd.id):
            return {"verb": cmd.verb, "id": cmd.id, "said": ""}
        return {"verb": cmd.verb, "id": cmd.id, "said": DROPPED.format(name=name, role=cmd.id),
                "refused": True}
    return land
