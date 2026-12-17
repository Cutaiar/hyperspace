"""One row per display, this Mac's: the ``displays`` key of its device settings
(`machinestore.DEVICES`, ``<home>/machine.json``).

Which display shows what is a fact about this Mac's hardware. No loadable patch reaches it,
and nothing here reaches a patch.

**A row.** A display, by its label (`placement.labels`: its exact name, or its name and an
ordinal across the desk when two share one), remembers its job: what targets it, whether
it's fullscreen, and its flips. ::

    "devices": {"displays": {"TV #2": {"target": "output.2", "fullscreen": true,
                                       "flip_x": false, "flip_y": false, "at": 1730000000.25}}}

A pair's first and a lone display are one row (`placement.memory`): "TV" is "TV #1" when a
second is plugged in, and "TV" again when it goes; of two rows that are one, the later `at`
stands (`normal`).

`target` is `output.N`, `control`, or "" for nothing. **A display has one target; a target
may go to several displays; the control window goes to one.** The first is the rows' shape,
the second is `wanted`'s, and the third is `set_target`'s. `output.N` is the saved name wires
and bus cuts use, so a row names an output and N never renumbers.

**`wanted(rows, screens)` is the seam.** It takes the rows and the connected list and gives
what should be open, and it opens nothing. A launch (`app._windows`) acts on it, and so does a
running app (`hotplug.py`), when a display comes or goes or a row is chosen.

**What's in charge.** `[output] monitor`, `control_monitor`, `fullscreen` and
`[[output.screens]]` are a seed, read once per Mac (`seed_rows`): where each window would
have opened goes on that display's row, the first launch whose store holds no rows. From then
on config.toml is not read for this, and a note says so. Two outputs asking for one display:
the first has it, and a note says the other has none. A window config.toml has no say on
(`monitor = -1`) goes in only if no row has its target yet. A control window on a display a
render has gets no row of its own, and floats there as it always did: config.toml naming that
display leaves `floats_control` on the row, which says where it opens while no row has it.
**A config.toml that didn't read seeds nothing and spends nothing:** this launch runs on a
default in memory, never written, that gives way to any row chosen.

**`--laptop` leaves all this alone:** no read, no write, no seed. One plain output on the
primary display, by `config.laptop`, as ever.

**No disk on the frame thread.** `set` changes memory and offers the rows to a saver
(`metastore.Saver`, the `devices` owner), whose worker writes them once they have stood;
`look` hands them over, and `close` writes what waits at a quit.

Call everything from the main thread.
"""

from __future__ import annotations

import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import config, machinestore, metastore, placement
from .outputs import MAX_OUTPUTS
from .placement import Screen

CONTROL = "control"
NOTHING = ""
TICKS = ("fullscreen", "flip_x", "flip_y", "floats_control")

_OUTPUT = re.compile(r"output\.([1-9][0-9]*)")

Rows = dict[str, dict]


def row(target: str = NOTHING, *, fullscreen: bool = False, flip_x: bool = False,
        flip_y: bool = False, floats_control: bool = False, at: float = 0.0) -> dict:
    return {"target": target, "fullscreen": fullscreen, "flip_x": flip_x, "flip_y": flip_y,
            "floats_control": floats_control, "at": at}


def output_of(target) -> int | None:
    """N of `output.N`, as far as there are outputs; None for anything else."""
    m = _OUTPUT.fullmatch(target) if isinstance(target, str) else None
    return int(m.group(1)) if m and int(m.group(1)) <= MAX_OUTPUTS else None


def _at(entry: dict) -> float:
    at = config.number(entry.get("at"))
    return 0.0 if at is None else at


def normal(rows: Rows) -> Rows:
    """Each row under its memory (`placement.memory`): the later of any two that are one."""
    out: Rows = {}
    for tag, e in rows.items():
        k = placement.memory(tag)
        if k not in out or _at(e) > _at(out[k]):
            out[k] = e
    return out


def find(rows: Rows, tag: str) -> dict | None:
    """The row of the display labelled `tag`, in `normal` rows."""
    return rows.get(placement.memory(tag))


def read_row(entry: dict | None) -> dict:
    """A row as it may be used, whatever the file held."""
    e = entry if isinstance(entry, dict) else {}
    target = e.get("target")
    return {"target": target if isinstance(target, str) else NOTHING,
            **{k: e.get(k) is True for k in TICKS}, "at": _at(e)}


# ---------------------------------------------------------------- what should be open

@dataclass(frozen=True)
class Opening:
    """One display's window: `display` its label, `index` in the connected list."""

    display: str
    index: int
    fullscreen: bool = False
    flip_x: bool = False
    flip_y: bool = False


@dataclass
class Wanted:
    """What should be open. `renders`: each output's displays across the desk; `control`:
    the control window's, None for no row of its own; `floats`: the display it opens on with
    none, None for wherever it was; `away`: outputs with a row on a display
    that isn't connected; `notes`: what the rows asked that can't be; `shown`: each connected
    label's target, as it takes effect."""

    renders: dict[int, list[Opening]] = field(default_factory=dict)
    control: Opening | None = None
    floats: Opening | None = None
    away: dict[int, list[str]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    shown: dict[str, str] = field(default_factory=dict)


def wanted(rows: Rows, scr: list[Screen], tags: list[str] | None = None) -> Wanted:
    """The rows and the connected list, and what should be open. `tags`: each
    screen's label, a running app's (`Running.labels`); by default, by arrangement."""
    out = Wanted()
    rows = normal(rows)
    tags = placement.labels(scr) if tags is None else tags
    used: set[int] = set()
    for i in placement.arranged(scr):
        tag = tags[i]
        entry = find(rows, tag)
        if entry is None:
            out.shown[tag] = NOTHING
            continue
        used.add(id(entry))
        r = read_row(entry)
        target, n = r["target"], output_of(r["target"])
        here = Opening(tag, i, r["fullscreen"], r["flip_x"], r["flip_y"])
        if r["floats_control"] and out.floats is None:
            out.floats = here
        if target == CONTROL:
            if out.control is None:
                out.control = here
            else:
                out.notes.append(f"displays: {tag} and {out.control.display} both say the control window, "
                                 f"which goes to one: it opens on {out.control.display}")
                target = NOTHING
        elif n is not None:
            out.renders.setdefault(n, []).append(here)
        elif target != NOTHING:
            out.notes.append(f"displays: {tag} says {target!r}, which isn't an output here: nothing on it")
            target = NOTHING
        out.shown[tag] = target
    for tag, entry in rows.items():
        n = output_of(read_row(entry)["target"])
        if n is not None and id(entry) not in used:
            out.away.setdefault(n, []).append(tag)
    return out


# ---------------------------------------------------------------- the seed

def seed_rows(cfg: dict, scr: list[Screen], seen: dict, notes: list[str],
              render_size: tuple[int, int] = (1280, 820),
              control_size: tuple[int, int] = (960, 900), no_say: set[str] | None = None) -> Rows:
    """The rows `cfg`'s `[output]` says, once: where each window would have opened, by
    `placement`, as that display's row. An output asking for a display another has gets
    none, and a note. `seen`: `placement.load`'s. The sizes are the windows' defaults.
    `no_say` gets the rows config.toml has no say on: where a window merely was."""
    if not scr:
        return {}
    tags = placement.labels(scr)
    oc = cfg.get("output", {}) if isinstance(cfg, dict) else {}
    oc = oc if isinstance(oc, dict) else {}
    out: Rows = {}

    def where(monitor, key: str, remembered, kind: str, size) -> str | None:
        """The label `monitor` asks for, by name even if that display is away; None for an
        index no display has."""
        name = placement.named(monitor)
        if name:
            i, said = placement.resolve(name, scr)
            if said:
                notes.append(f"config: {key} = {name!r} {said}")
            return tags[i] if i >= 0 else name
        wish, _ = placement.read(key, monitor)
        if wish >= len(scr):
            notes.append(f"config: {key} = {wish}, but {len(scr)} connected: no display remembers it")
            return None
        rect, _ = placement.place(kind, size, scr, wish, remembered)
        return tags[scr.index(placement.on_screen(rect, scr) or scr[0])]

    for k, e in enumerate(config.screens(cfg)):
        n = k + 1
        if not e.get("window", True) and k:
            continue                # publish-only: it asks for no display
        tag = where(e.get("monitor", -1), f"output {n} monitor", placement.spot(seen, "", n),
                    "render", render_size)
        if tag is None:
            continue
        key = placement.memory(tag)
        if no_say is not None and key not in out and placement.read("monitor", e.get("monitor", -1))[0] < 0 \
                and not placement.named(e.get("monitor", -1)):
            no_say.add(key)
        if key in out:
            notes.append(f"displays: output {n} and {out[key]['target']} both ask for {tag}, and a "
                         f"display has one target: output {n} has none, so choose it one")
            continue
        out[key] = row(f"output.{n}", fullscreen=bool(e.get("fullscreen")),
                       flip_x=e.get("flip_x") is True, flip_y=e.get("flip_y") is True)
    tag = where(oc.get("control_monitor", -1), "[output] control_monitor", seen.get("control"),
                "control", control_size)
    key = placement.memory(tag) if tag is not None else None
    if key is not None and key not in out:
        out[key] = row(CONTROL)
        if no_say is not None and oc.get("control_monitor", -1) == -1:
            no_say.add(key)
    elif key is not None and oc.get("control_monitor", -1) != -1:
        out[key]["floats_control"] = True      # it asked for this display: it floats here
    return out


def _config_says(cfg: dict) -> list[str]:
    """What config.toml says of this that it no longer decides."""
    oc = cfg.get("output", {}) if isinstance(cfg, dict) else {}
    oc = oc if isinstance(oc, dict) else {}
    says = [k for k in ("monitor", "control_monitor") if oc.get(k, -1) != -1]
    says += ["fullscreen"] if oc.get("fullscreen") else []
    says += ["[[output.screens]]"] if isinstance(oc.get("screens"), list) else []
    return says


# ---------------------------------------------------------------- this Mac's rows

KEY = "displays"        # the rows' key in the store's `devices` namespace


def stored(home: Path) -> Rows | None:
    """The rows this Mac's store holds, or None when it holds none yet (the seed
    is not spent)."""
    raw = machinestore.read(home, machinestore.DEVICES).get(KEY)
    if not isinstance(raw, dict):
        return None
    return normal({str(t): e for t, e in raw.items() if isinstance(e, dict)})


class DisplayList:
    """The rows, on this Mac (the module's words). `home` this Mac's folder (None: tests,
    nothing kept). `said` is what the panel shows, "" when all's well. `seed` is what this Mac's
    config.toml says, spent once; `hold_seed`: this launch could not read it, and `seed` is
    only a default to run on. `chosen`: the rows chosen on this Mac since a running app last
    looked (`set`), which it acts on at once."""

    chosen: tuple[str, ...] = ()

    def __init__(self, home: Path | None = None, *, seed: Rows | None = None,
                 hold_seed: bool = False, notes: list[str] | None = None,
                 config_says: list[str] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], float] = time.time, no_say: set[str] | None = None):
        self.home = Path(home) if home is not None else None
        self.notes = notes if notes is not None else []
        self.clock, self.wall = clock, wall
        self.rows: Rows = {}
        self.fallback: Rows = {}        # a default nobody chose: run on, never written
        self.held = ""                  # what stands all run: the seed not read
        self._saver = (metastore.Saver(self.home, clock=clock, owner=machinestore.DEVICES)
                       if self.home is not None else None)
        self._open(seed or {}, hold_seed, config_says or [], no_say or set())

    @classmethod
    def open(cls, cfg: dict, home: Path, scr: list[Screen],
             sizes: tuple[tuple[int, int], tuple[int, int]] = ((1280, 820), (960, 900))) -> DisplayList:
        """This launch's rows, from this Mac's store: called before the windows."""
        notes = cfg.setdefault("notes", [])
        hold = bool(cfg.get("error"))
        no_say: set[str] = set()
        seed = seed_rows(cfg, scr, placement.load(home), [] if hold else notes, *sizes, no_say=no_say)
        return cls(home, seed=seed, hold_seed=hold, notes=notes, config_says=_config_says(cfg),
                   no_say=no_say)

    @property
    def said(self) -> str:
        saver = self.__dict__.get("_saver")
        return (saver.error if saver is not None and saver.error else "") or self.held

    @property
    def current(self) -> Rows:
        """What to act on: the rows, over a launch's default while no row has been chosen."""
        return {**self.fallback, **self.rows}

    # ---- the launch ----

    def _open(self, seed: Rows, hold: bool, config_says: list[str], no_say: set[str]) -> None:
        had = stored(self.home) if self.home is not None else None
        self.rows = had or {}
        if self._saver is not None:
            self._saver.seed({KEY: self.rows})
        if hold:
            self.held = ("config.toml didn't read, so the displays it names weren't either: fix it "
                         "and relaunch. A display you choose here is kept.")
            self._note(f"displays: {self.held}")
            if not self.rows:
                self.fallback = {t: dict(e) for t, e in normal(seed).items()}
            return
        if had is None:
            # this Mac's one read of its config.toml's output keys
            seed = normal(seed)
            self.rows = {t: e for t, e in seed.items() if t not in no_say}
            taken = {read_row(e)["target"] for e in self.rows.values()}
            self.rows.update({t: e for t, e in seed.items() if t in no_say
                              and read_row(e)["target"] not in taken})
            if seed:
                self._keep()
        elif config_says:
            self._note(f"displays: config.toml's {', '.join(config_says)} isn't read: this Mac's "
                       "display rows say, and they're set on the output section")

    # ---- keeping ----

    def _keep(self) -> None:
        if self._saver is not None:
            self._saver.offer({KEY: {t: dict(e) for t, e in self.rows.items()}})

    def look(self) -> None:
        """Each frame, and it reads memory: a change is handed to the saver once it stood."""
        if self._saver is not None:
            self._saver.tick()

    def sync(self, timeout: float = 0.0) -> None:
        """Write what waits now, for what isn't the frame: the tests, and tools."""
        if self._saver is not None:
            self._saver.flush()

    def close(self) -> None:
        """A quit, or ⌘R: what waits is written here and now, and a failure is said."""
        if self._saver is None:
            return
        self._saver.flush()
        if self._saver.error:
            words = f"displays: {self._saver.error}: a row just chosen is lost"
            self._note(words)
            print(words, file=sys.stderr)

    # ---- choosing ----

    def set(self, tag: str, **changes: Any) -> None:
        """A row's fields, chosen now. Memory only: the saver writes it."""
        old = read_row(find(self.current, tag))
        at = round(max(self.wall(), old["at"] + 0.001), 3)
        self.rows[placement.memory(tag)] = {**old, **changes, "at": at}
        self.chosen = (*self.chosen, placement.memory(tag))
        self._keep()

    def set_target(self, tag: str, target: str, connected: list[str]) -> None:
        """`target` on the display `tag`. The control window goes to one, so another of this
        Mac's displays that has it gives it up. A display away keeps its memory."""
        if target == CONTROL:
            for other in connected:
                if other != tag and read_row(find(self.current, other))["target"] == CONTROL:
                    self.set(other, target=NOTHING)
        self.set(tag, target=target)

    # ---- saying ----

    def _note(self, note: str) -> None:
        self.notes.append(note[:200])


# ---------------------------------------------------------------- the running app's side

@dataclass
class Running:
    """What the panel's rows act on: the rows, the connected list (`screens`, a call), the
    slots, and `opened`, each display's target as it's open now (`hotplug.py` keeps it). A display
    is always asked for by its label now and matched by its memory: a second of its name plugged
    in mid-run makes "TV" "TV #1", and it's the same window. `held`: the numbers displays keep for
    the run (`placement.labels`). `plug`: the running app's `hotplug.Hotplug`, None in a test.
    `surfaces`: each display's surface, edited from its row."""

    store: DisplayList
    screens: Callable[[], list[Screen]]
    slots: list
    opened: dict[str, str] = field(default_factory=dict)
    held: dict[int, str] = field(default_factory=dict)
    plug: Any = None
    surfaces: Any = None            # the running app's `surfacelist.SurfaceList`; None: no editor

    def labels(self, scr: list[Screen]) -> list[str]:
        """Each of `scr`'s labels, this run: see `placement.labels`."""
        return placement.labels(scr, self.held)

    def window_on(self, tag: str) -> tuple[Any, Any] | None:
        """(slot, its `Also` or None for its first display) of the window open on `tag`."""
        key = placement.memory(tag)
        for sl in self.slots:
            if sl.opened and placement.memory(sl.display) == key:
                return sl, None
            for also in sl.also:
                if placement.memory(also.display) == key:
                    return sl, also
        return None

    def opened_on(self, tag: str) -> str:
        """What this run opened on the display labelled `tag`."""
        return self.opened.get(placement.memory(tag), NOTHING)

    def connected(self) -> list[str]:
        """Each connected display's label, across the desk (`placement.arranged`)."""
        scr = self.screens()
        tags = self.labels(scr)
        return [tags[i] for i in placement.arranged(scr)]

    def _open_for(self, tag: str) -> tuple[Any, Any] | None:
        """`window_on(tag)` while what's open there is the row's target, else None."""
        open_on = self.window_on(tag)
        target = read_row(find(self.store.current, tag))["target"]
        if open_on is None or self.opened_on(tag) != target:
            return None
        return open_on

    def shown(self, tag: str, key: str) -> bool:
        """What tick `key` (one of `TICKS`) says on `tag`'s row: the open window's, as the
        desk may have moved it; else the row's."""
        kept = read_row(find(self.store.current, tag))[key]
        open_on = self._open_for(tag)
        if open_on is None:
            return kept
        sl, also = open_on
        if key == "fullscreen":
            window = also.output if also is not None else sl.output
            return kept if window is None else bool(window.fullscreen)
        return bool(getattr(also if also is not None else sl.switches, key))

    def tick(self, tag: str, key: str, on: bool, reg: Any) -> None:
        """Tick `key` on `tag`'s row, and on the window open there for its target, at once.
        The window's first display goes through the params of `reg` the desk's rows name."""
        open_on = self._open_for(tag)
        self.store.set(tag, **{key: on})
        if open_on is None:
            return
        sl, also = open_on
        if also is not None:
            if key == "fullscreen":
                if also.output is not None:
                    also.output.fullscreen = on
            else:
                setattr(also, key, on)
        elif key == "fullscreen":
            if sl.n == 1 and "output.fullscreen" in reg:
                reg["output.fullscreen"].set(on)
            elif sl.output is not None:
                sl.output.fullscreen = on
        elif f"output.{sl.n}.{key}" in reg:
            reg[f"output.{sl.n}.{key}"].set(on)
        else:
            setattr(sl.switches, key, on)

    def error(self, tag: str) -> str:
        """What a further display's window open on `tag` said went wrong, "" for none."""
        open_on = self.window_on(tag)
        return open_on[1].error if open_on is not None and open_on[1] is not None else ""


def opened_of(slots: list, control: Opening | None) -> dict[str, str]:
    """Each display's target, as these slots have them, by its memory."""
    out = {placement.memory(sl.display): f"output.{sl.n}" for sl in slots if sl.opened and sl.display}
    out.update({placement.memory(a.display): f"output.{sl.n}" for sl in slots for a in sl.also})
    if control is not None:
        out[placement.memory(control.display)] = CONTROL
    return out
