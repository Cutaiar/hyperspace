"""The analyzers, as a client in the ``panel`` role reads and edits them:
the meta controller's analyzers (`detected.DeviceSet`, over
`MetaState.analyzers`), each tapping an interface's channels, which band patch each analyzer is on and its bands
(`control.Control`), and each analyzer's analysis as the audio engine runs
it (`audio.AudioEngine`, an `audio.Listener` each).

Reads:

- `interface`: whether the analyzers can be edited here (``editable``),
  whether band patches can be opened (``patches``), how many channels the
  interface has now and what it last said (``channels``, ``last``), its
  channel labels (`interface_map.channel_labels`) and its analyzers as rows
  (`interface_map.rows`: role, name, channels, the others that share one).
- `editable`: whether the analyzers can be edited here, alone.
- `band_patch`: the patch analyzer `role` is on and whether its bands moved
  off it (`Control.current`, `Control.moved`).
- `listed`: every analyzer the audio engine lists, by id and label, in
  listed order; None with no audio engine.
- `analyzer`: one of them as its pane draws it: its label, source and taps,
  whether its source is live, whether it is the one a desk controls
  (`AudioEngine.controls`), its bands' names and its open band
  (`Control.selected`).
- `band_patches`: the library's band patches by name
  (`Control.preset_names`); None with no control to open one.
- `lane_planes`: the rotation planes an analyzer's lane drives, from the
  deck's routes (a meter's tooltip).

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

Verbs on an analyzer's bands (`ANALYZER_VERBS`), each a batch of its own on
the analyzer's role, landed through the control:

- ``add_band``: a band after the last, in the widest gap, through the
  layout param (`Control.append_band`), so no band's number moves; it
  becomes the open band. Its result names the new band (``band``).
- ``remove_band``: band ``band`` dropped (`Control.remove_band`); the last
  band stays.
- ``open_band``: band ``band`` is the analyzer's open band (`Control.sel`),
  the one its strip shows and a desk's band buttons reach. It writes no
  param.
- ``save_band_patch``: the analyzer's bands written as band patch ``patch``
  (`Control.save_preset`), which becomes its current one. A library that
  refuses says so in its own words (`Library.say`), and the result says it
  with ``refused``.

A band added or removed is one step on the analyzer's own stack
(`undo.push_device`), holding its layout; opening a band, and saving a band
patch, is none.

An analyzer edit lands through the registry's store (`DeviceSet.update`,
`adopt`), which changes the meta controller's analyzers, and then
`DeviceRegistry.relist`: the device reopens, its `Listener` keeps its layout
and knobs. The meta controller saves it. A
band patch opened is one step on the analyzer's own stack, the control's.
What a verb said with nothing refused (a cut name, a patch that did not
open) is its result's ``said``; a patch that did not open says ``refused``
there too.

The registry and the control are duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import interface_map
from ..analyzer import N_MAX
from ..library import LibraryError
from .commands import ANALYZER_VERBS, Command
from .refusal import BAD_VALUE, NO_NODE, REFUSED, Refusal

NO_LIST = "no meta controller holds the analyzers here: they can't be edited"
GONE = "{role} is no longer one of the devices"
NO_INTERFACE = "{role} is no audio interface the device registry lists"
CUT = "the name was cut to {n} characters"
DROPPED = "{name} was not opened on {role}"
NOT_RUNNING = "{role} is not running: {name} was not opened"
NO_ANALYZER = "{role} is no analyzer the audio engine runs"
NO_BANDS = "no band controls on this Mac: {role}'s bands can't be edited here"
FULL = "{role} has {n} bands already: the most it can"
LAST = "the last band stays"
NO_BAND = "{role} has bands 0 to {last}, not {band!r}"


def _store(regs: Any) -> Any:
    return getattr(regs, "store", None)


def _entries(regs: Any) -> list[dict]:
    """The device entries as the registry runs them."""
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
    """Can the analyzers be edited here (has the registry a store)?"""
    return _store(regs) is not None


def band_patch(control: Any, role: str) -> dict[str, Any] | None:
    """The band patch analyzer `role` is on (None: none) and whether its
    bands moved off it; None with no control to open one."""
    if not _patches(control):
        return None
    cur = control.current.get(role)
    return {"patch": cur, "moved": bool(cur) and bool(control.moved(role))}


def listed(audio: Any) -> list[dict[str, Any]] | None:
    """Every analyzer `audio` lists, by id and label; None with no audio engine."""
    find = getattr(audio, "listed", None)
    if find is None:
        return None
    return [{"id": lst.id, "label": lst.label} for lst in find()]


def _listener(audio: Any, role: str) -> Any:
    """The analysis behind analyzer `role` (an `audio.Listener`), or None."""
    find = getattr(audio, "analyzer", None)
    return find(role) if find is not None else None


def analyzer(audio: Any, control: Any, role: str) -> dict[str, Any] | None:
    """Analyzer `role` as its pane draws it; None while the audio engine runs
    no such analyzer."""
    lst = _listener(audio, role)
    if lst is None:
        return None
    controls = getattr(audio, "controls", None)
    names = list(lst.chain.band_names)
    n = len(names)
    sel = getattr(control, "sel", None)
    at = sel.get(lst.id, 0) if isinstance(sel, dict) else 0
    open_band = min(max(int(at), 0), max(n - 1, 0))
    return {
        "id": lst.id,
        "label": lst.label,
        "source": lst.source,
        "taps": [[int(ch), float(g)] for ch, g in lst.taps],
        "live": bool(lst.live),
        "controls": controls is not None and controls() is lst,
        "bands": names,
        "open": open_band,
    }


def band_patches(control: Any) -> list[str] | None:
    """The library's band patches by name (none without a library); None
    with no control to open one."""
    if not _patches(control):
        return None
    return list(control.preset_names())


def check(regs: Any, control: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    """`cmd`, one of `commands.DEVICE_VERBS`, checked against the device registry `regs`
    (`devices.DeviceRegistry`) and `control`: its landing, or why not."""
    if cmd.verb in ANALYZER_VERBS:
        return _bands(control, cmd)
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


def _bands(control: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    """One of `ANALYZER_VERBS` on analyzer `cmd.id`'s bands, checked: its
    landing through `control`, or why not."""
    role = cmd.id
    if control is None or not hasattr(control, "append_band"):
        return Refusal(REFUSED, NO_BANDS.format(role=role))
    lst = _listener(getattr(control, "audio", None), role)
    if lst is None:
        return Refusal(NO_NODE, NO_ANALYZER.format(role=role))
    n = lst.chain.n
    out: dict[str, Any] = {"verb": cmd.verb, "id": role, "said": ""}
    if cmd.verb == "add_band":
        reg = getattr(control, "reg", None)
        if reg is None or reg.get(f"band.{role}.layout") is None:
            return Refusal(REFUSED, NO_BANDS.format(role=role))
        if n >= N_MAX:
            return Refusal(REFUSED, FULL.format(role=role, n=N_MAX))

        def add() -> dict[str, Any]:
            got = control.append_band(role)
            if got is None:
                return {**out, "said": NO_BANDS.format(role=role), "refused": True}
            return {**out, "band": got}
        return add
    if cmd.verb == "save_band_patch":
        name = cmd.args["patch"]
        if not isinstance(name, str) or not name.strip():
            return Refusal(BAD_VALUE, f"save_band_patch {role} takes patch as words, not {name!r}")

        def save() -> dict[str, Any]:
            try:
                control.save_preset(name, role)
            except LibraryError as e:
                lib = getattr(control, "library", None)
                if lib is not None:
                    lib.say(warning=str(e))
                return {**out, "said": str(e), "refused": True}
            return out
        return save
    band = cmd.args["band"]
    if isinstance(band, bool) or not isinstance(band, int) or not 0 <= band < n:
        return Refusal(BAD_VALUE, NO_BAND.format(role=role, last=n - 1, band=band))
    if cmd.verb == "remove_band":
        if n <= 1:
            return Refusal(REFUSED, LAST)
        return lambda: (control.remove_band(band, role), out)[1]

    def select() -> dict[str, Any]:
        control.sel[role] = band
        return out
    return select


def lane_planes(deck: Any, scheme: str, index: int) -> list[str]:
    """The rotation planes lane `index` of `scheme` (``lane@<role>``) drives on
    `deck`, from its router's table: each enabled ``lane`` row on a
    ``shape.1.rate.*`` target, by the plane's name, a push row with its
    direction (the sign of its depth: ``xy forward``, ``zw reverse``). Empty
    with no router."""
    table = getattr(getattr(deck, "router", None), "table", None)
    if table is None:
        return []
    out = []
    for b in table.of("lane"):
        if b.head == scheme and b.index == index and b.enabled \
                and b.target.startswith("shape.1.rate."):
            plane = b.target.rsplit(".", 1)[-1]
            if b.op == "push":
                plane += " forward" if b.value >= 0 else " reverse"
            out.append(plane)
    return out
