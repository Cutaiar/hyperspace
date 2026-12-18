"""Headless analyzer controls — the logic behind a desk's analyzer buttons and
an analyzer's preset row, with no imgui in it.

Every analyzer is a device (`audio.Listener`, ``band.<id>.*``). A desk reaches
one of them, the analyzer it controls: the listed one with the lowest id
(`AudioEngine.controls`). Its open band (`selb`, ``band.select``) is the one
``band.sel.*`` stands for; adding, removing and moving a band go through it.

The analyzer's presets are band presets: the library's ``patches/band/`` files,
each a patch of the group `band` whose values (``band.<i>.<key>``) and layout
name no analyzer. Opening one on analyzer `id` lands its layout as
``band.<id>.layout`` and its values as ``band.<id>.<i>.<key>``, one step on that
analyzer's own undo stack (`undo.push_device`). A desk opens one by its place
in the list (`open_preset`, the APC40's clip grid on ``band.preset``) and
reloads the current one (`reload_preset`, ``band.reload``). A band's reset
puts its strip back to what the analyzer's current preset landed, or, when
none has, a reference band to its own strip and any other band to the default
strip. Which preset each analyzer is on lasts the run (`current`); its
values are the meta controller's.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from . import undo
from .analyzer import band_strip, layout_refusal, stock_values, strip_rows
from .library import LibraryError

if TYPE_CHECKING:
    from .params import Registry

BAND_GROUP = "band"


def _band_key(pid: str) -> str | None:
    """A band preset's value id less its head (``band.3.atk`` → ``3.atk``);
    None for any other id."""
    head, dot, rest = pid.partition(".")
    return rest if head == BAND_GROUP and dot and rest.partition(".")[0].isdecimal() else None


class Control:
    def __init__(self, audio, library=None):
        self.audio = audio
        self.library = library   # the band presets' library; None in the headless tests
        self.reg: Registry | None = None   # the meta registry; set by params.build_meta
        self.sel: dict[str, int] = {}          # each analyzer's open band
        self.current: dict[str, str] = {}      # each analyzer's current band preset
        self._landed: dict[str, dict] = {}     # …and the values it landed, by key

    # ---- which analyzer ----

    @property
    def lst(self):
        """The analyzer the desk controls (`AudioEngine.controls`), or None."""
        find = getattr(self.audio, "controls", None)
        return find() if find is not None else None

    def _of(self, ident: str | None):
        if ident is None:
            return self.lst
        find = getattr(self.audio, "analyzer", None)
        return find(ident) if find is not None else None

    def selected(self, ident: str, n: int) -> int:
        """Analyzer `ident`'s open band, kept inside its `n` bands."""
        k = min(max(int(self.sel.get(ident, 0)), 0), max(n - 1, 0))
        self.sel[ident] = k
        return k

    @property
    def selb(self) -> int:
        lst = self.lst
        return 0 if lst is None else self.selected(lst.id, lst.chain.n)

    @selb.setter
    def selb(self, i: int) -> None:
        lst = self.lst
        if lst is not None:
            self.sel[lst.id] = int(i)
            self.selected(lst.id, lst.chain.n)

    # ---- layout ----

    def _layout_changed(self) -> None:
        changed = getattr(self.audio, "analyzers_changed", None)
        if changed is not None:
            changed()

    def add_band(self, ident: str | None = None) -> int | None:
        """A new band in the widest gap; it becomes the open strip. One step
        on the analyzer's stack; None with no analyzer or at `N_MAX`."""
        lst = self._of(ident)
        if lst is None:
            return None
        from .analyzer import N_MAX
        if lst.chain.n >= N_MAX:
            return None
        undo.push_device(lst.id, "add a band", load=True)
        self.sel[lst.id] = lst.chain.add_band()
        self._layout_changed()
        return self.sel[lst.id]

    def append_band(self, ident: str | None = None) -> int | None:
        """A new band after the last, in the widest gap, landed through the
        analyzer's layout param (``band.<id>.layout``), so no band's number
        moves; it becomes the open strip. One step on the analyzer's stack
        that holds the layout. None with no analyzer, no registry or at
        `N_MAX`."""
        lst = self._of(ident)
        from .analyzer import N_MAX
        p = None if self.reg is None or lst is None else self.reg.get(f"band.{lst.id}.layout")
        if lst is None or p is None or lst.chain.n >= N_MAX:
            return None
        undo.push_device(lst.id, "add a band", load=True)
        layout = lst.chain.layout()
        layout["bands"].append({"f": lst.chain._widest_gap(), "q": 1.0, "curve": "rect"})
        p.set(json.dumps(layout, sort_keys=True))
        self.sel[lst.id] = lst.chain.n - 1
        return self.sel[lst.id]

    def remove_band(self, i: int | None = None, ident: str | None = None) -> None:
        """Drop band `i` (the open one by default); the last band stays."""
        lst = self._of(ident)
        if lst is None or lst.chain.n <= 1:
            return
        i = self.selected(lst.id, lst.chain.n) if i is None else i
        undo.push_device(lst.id, f"remove {lst.chain.band_names[i]}", load=True)
        lst.chain.remove_band(i)
        self.selected(lst.id, lst.chain.n)
        self._layout_changed()

    def move_band(self, i: int, j: int, ident: str | None = None) -> None:
        """Strip order; the open strip follows the band it was on."""
        lst = self._of(ident)
        if lst is None or i == j:
            return
        sel = self.selected(lst.id, lst.chain.n)
        undo.push_device(lst.id, "move a band", load=True)
        lst.chain.move_band(i, j)
        order = list(range(lst.chain.n))
        order.insert(j, order.pop(i))
        self.sel[lst.id] = order.index(sel)
        self._layout_changed()

    # ---- presets ----

    def forget(self, ident: str) -> None:
        """Analyzer `ident` is a new one: it is on no preset, nothing landed, and its open
        band is the first."""
        self.current.pop(ident, None)
        self._landed.pop(ident, None)
        self.sel.pop(ident, None)

    def preset_names(self) -> list[str]:
        """The band presets in the library's list order; none without a library."""
        lib = self.library
        return [] if lib is None else lib.list(BAND_GROUP)

    def preset_of(self, ident: str) -> int:
        """Analyzer `ident`'s current band preset's place in `preset_names`; -1 for none."""
        names = self.preset_names()
        cur = self.current.get(ident)
        return names.index(cur) if cur in names else -1

    @property
    def preset(self) -> int:
        """The desk's analyzer's current preset's place in the list; -1 for none."""
        lst = self.lst
        return -1 if lst is None else self.preset_of(lst.id)

    def open_preset(self, k: int, ident: str | None = None) -> None:
        """Load the band preset at place `k` of the list onto the analyzer
        (the desk's by default); past its end, nothing. The current one, as
        it landed, is not loaded again: a knob on ``band.preset`` sends one
        choice many times in a turn."""
        names = self.preset_names()
        lst = self._of(ident)
        if lst is None or not 0 <= int(k) < len(names):
            return
        name = names[int(k)]
        if self.current.get(lst.id) == name and not self.moved(lst.id):
            return
        self.load_preset(name, lst.id)

    def reload_preset(self, ident: str | None = None) -> None:
        """Load the analyzer's current band preset again, whole; nothing when none is."""
        lst = self._of(ident)
        if lst is None:
            return
        cur = self.current.get(lst.id)
        if cur is not None:
            self.load_preset(cur, lst.id)

    def load_preset(self, name: str, ident: str | None = None) -> bool:
        """Land band preset `name` on the analyzer whole: its layout, then every
        band's strip — a key it does not name takes the band's fresh value
        (`_landed_values`' rule) — one step on the analyzer's stack. False, said by the library and
        before anything lands, when it does not read or its layout won't."""
        lst, lib = self._of(ident), self.library
        if lst is None or lib is None:
            return False
        try:
            doc = lib.read(BAND_GROUP, name)
        except LibraryError as e:
            lib.say(warning=str(e))
            return False
        layout = doc.get("layout")
        why = None if layout is None else layout_refusal(layout)
        if why is not None:
            lib.say(warning=f"{name}: {why}")
            return False
        named = {pid: v for pid, v in (doc.get("values") or {}).items()
                 if _band_key(pid) is not None}
        names = ([row.get("name") or "" for row in layout["bands"]]
                 if isinstance(layout, dict) else lst.chain.band_names)
        # whole: a strip key the patch does not name takes the band's fresh
        # value — a reference band its own strip, by name, any other the default
        whole = {**band_strip({**stock_values(names), **named}, len(names)), **named}
        values = {_band_key(pid): v for pid, v in whole.items()}
        undo.push_device(lst.id, f"load {name}", load=True)
        if isinstance(layout, dict):
            self._set(f"band.{lst.id}.layout", json.dumps(layout, sort_keys=True))
        for key, v in values.items():
            self._set(f"band.{lst.id}.{key}", v)
        self.current[lst.id] = name
        self._landed[lst.id] = values
        self.selected(lst.id, lst.chain.n)
        lib.say(f"{lst.label}: {name}")
        return True

    def save_preset(self, name: str, ident: str | None = None):
        """Write the analyzer's bands as band preset `name` (its layout and every
        band's strip, no analyzer named) and make it the analyzer's current one.
        The path written; LibraryError, in words, when the library refuses."""
        lst, lib = self._of(ident), self.library
        if lst is None or lib is None or self.reg is None:
            raise LibraryError("no analyzer to save")
        pre = f"band.{lst.id}."
        values = {}
        for p in self.reg:
            key = p.id[len(pre):] if p.id.startswith(pre) else ""
            if p.persist and strip_rows({f"{BAND_GROUP}.{key}": None}):
                values[f"{BAND_GROUP}.{key}"] = p.base
        path = lib.save_band(name, values, lst.chain.layout())
        self.current[lst.id] = name
        self._landed[lst.id] = {k[len(BAND_GROUP) + 1:]: v for k, v in values.items()}
        return path

    def moved(self, ident: str) -> bool:
        """Have analyzer `ident`'s bands moved off its current preset as it
        landed: a band added or removed, or a value changed."""
        lst, landed = self._of(ident), self._landed.get(ident)
        if lst is None or landed is None or self.reg is None:
            return True
        bands = {k.partition(".")[0] for k in landed}
        if bands and len(bands) != lst.chain.n:
            return True
        for key, v in landed.items():
            p = self.reg.get(f"band.{ident}.{key}")
            if p is not None and p.base != v:
                return True
        return False

    def _set(self, pid: str, v) -> None:
        p = None if self.reg is None else self.reg.get(pid)
        if p is not None:
            p.set(v)

    def _landed_values(self, lst) -> dict:
        """The band values a reset goes back to: what the current preset
        landed; with none, each reference band its own strip, by its name
        (`stock_values`), so a band added or moved never takes another's."""
        landed = self._landed.get(lst.id)
        if landed is None:
            return stock_values(lst.chain.band_names)
        return {f"{BAND_GROUP}.{k}": v for k, v in landed.items()}

    def reset_band(self, i: int | None = None, ident: str | None = None) -> None:
        """Band `i`'s whole strip (the open one by default) back to what its
        analyzer's preset landed."""
        lst = self._of(ident)
        if lst is None:
            return
        i = self.selected(lst.id, lst.chain.n) if i is None else i
        strip = band_strip(self._landed_values(lst), lst.chain.n, bands=(i,))
        if self.reg is None:
            for b, row in strip_rows(strip).items():
                lst.chain.apply_band_strip(b, row)
            return
        for pid, v in strip.items():
            key = _band_key(pid)
            if key is not None:
                self._set(f"band.{lst.id}.{key}", v)
