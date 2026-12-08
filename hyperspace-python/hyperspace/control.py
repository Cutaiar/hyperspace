"""Headless analyzer controls — the logic behind a desk's analyzer buttons and
an analyzer's preset row, with no imgui in it.

An analyzer is an environment device (`audio.Listener`, owner `audio.ENV`,
its ``band.<id>.*`` on the meta registry) or a node of a deck's loaded patch
(owner that deck's lane layer, its ``band.<id>.*`` patch params in that
deck's registry, `deck.AnalyzerNodes`). A desk reaches one of them, the
analyzer it controls: the on-air deck's node with the lowest id, else the
environment's listed one with the lowest id (`AudioEngine.controls`). Its
open band (`selb`, ``band.select``) is the one ``band.sel.*`` stands for;
adding, removing and moving a band go through it.

Every edit here lands where the analyzer's params live (`home`): a device's
on the meta registry, one step on that device's own undo stack
(`undo.push_device`); a node's in its deck's registry, one step on that
deck's stack (`undo.push_on`). A device and a node of one id never share an
open band or a preset (`key`). An analyzer is named by its id and its
`owner` (`audio.ENV` by default: a device).

The analyzer's presets are band presets: the library's ``patches/band/`` files,
each a patch of the group `band` whose values (``band.<i>.<key>``) and layout
name no analyzer. Opening one on analyzer `id` lands its layout as
``band.<id>.layout`` and its values as ``band.<id>.<i>.<key>``, one step. A
desk opens one by its place in the list (`open_preset`, the APC40's clip
grid on ``band.preset``) and reloads the current one (`reload_preset`,
``band.reload``). A band's reset puts its strip back to what the analyzer's
current preset landed, or, when none has, a reference band to its own strip
and any other band to the default strip.

Which preset a node is on is its patch param ``band.<id>.patch``
(`params.declare_analyzer_node`): saved with the loadable, put back by its
deck's undo, and what that preset lands is read from the library when asked
(`_landed_of`). Which preset a device is on lasts the run (`current`,
`_landed`).
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from . import undo
from .analyzer import band_strip, layout_refusal, stock_values, strip_rows
from .audio import ENV
from .library import LibraryError

if TYPE_CHECKING:
    from .params import Registry

BAND_GROUP = "band"


def _band_key(pid: str) -> str | None:
    """A band preset's value id less its head (``band.3.atk`` → ``3.atk``);
    None for any other id."""
    head, dot, rest = pid.partition(".")
    return rest if head == BAND_GROUP and dot and rest.partition(".")[0].isdecimal() else None


def is_node(lst) -> bool:
    """Is analyzer `lst` a deck's node rather than an environment device?"""
    return getattr(lst, "owner", ENV) != ENV


def key(lst):
    """What `Control.sel` keys analyzer `lst`'s open band by: a device's id,
    a node's (owner, id), so a node never takes a device's of its id."""
    return (lst.owner, lst.id) if is_node(lst) else lst.id


class Control:
    def __init__(self, audio, library=None):
        self.audio = audio
        self.library = library   # the band presets' library; None in the headless tests
        self.reg: Registry | None = None   # the meta registry; set by params.build_meta
        self.sel: dict = {}                    # each analyzer's open band, by `key`
        self.current: dict[str, str] = {}      # each analyzer device's current band preset
        self._landed: dict[str, dict] = {}     # …and the values it landed, by key
        self._read: dict[str, dict] = {}       # a preset's values as it lands, by name (nodes'; `__dict__`: one from before a hot reload has none)

    # ---- which analyzer ----

    @property
    def lst(self):
        """The analyzer the desk controls (`AudioEngine.controls`), or None."""
        find = getattr(self.audio, "controls", None)
        return find() if find is not None else None

    def _of(self, ident: str | None, owner=ENV):
        if ident is None:
            return self.lst
        find = getattr(self.audio, "analyzer", None)
        if find is None:
            return None
        return find(ident) if owner == ENV else find(ident, owner)

    def home(self, lst) -> Registry | None:
        """The registry that holds analyzer `lst`'s ``band.<id>.*``: the meta
        registry for a device; for a node, the registry of the deck whose
        analyzer nodes it is (`deck.AnalyzerNodes`), None while no deck
        that follows the meta registry holds it."""
        reg = self.reg
        if not is_node(lst):
            return reg
        for d in getattr(reg, "decks", ()):
            nodes = d.__dict__.get("analyzer_nodes")
            if nodes is not None and nodes.owner is lst.owner:
                return d
        return None

    def _push(self, lst, label: str) -> None:
        """One step on `lst`'s undo stack, before the change: a device's own
        (its layout held as what is loaded), a node's deck's."""
        if not is_node(lst):
            undo.push_device(lst.id, label, load=True)
            return
        home = self.home(lst)
        if home is not None and undo.watching(home) is not None:
            undo.push_on(home, label)

    def selected(self, lst, n: int) -> int:
        """Analyzer `lst`'s open band, kept inside its `n` bands."""
        k = min(max(int(self.sel.get(key(lst), 0)), 0), max(n - 1, 0))
        self.sel[key(lst)] = k
        return k

    @property
    def selb(self) -> int:
        lst = self.lst
        return 0 if lst is None else self.selected(lst, lst.chain.n)

    @selb.setter
    def selb(self, i: int) -> None:
        lst = self.lst
        if lst is not None:
            self.sel[key(lst)] = int(i)
            self.selected(lst, lst.chain.n)

    # ---- layout ----

    def _layout_changed(self) -> None:
        changed = getattr(self.audio, "analyzers_changed", None)
        if changed is not None:
            changed()

    def add_band(self, ident: str | None = None, owner=ENV) -> int | None:
        """A new band in the widest gap; it becomes the open strip. One step
        on the analyzer's stack; None with no analyzer or at `N_MAX`."""
        lst = self._of(ident, owner)
        if lst is None:
            return None
        from .analyzer import N_MAX
        if lst.chain.n >= N_MAX:
            return None
        self._push(lst, "add a band")
        self.sel[key(lst)] = lst.chain.add_band()
        self._layout_changed()
        return self.sel[key(lst)]

    def remove_band(self, i: int | None = None, ident: str | None = None, owner=ENV) -> None:
        """Drop band `i` (the open one by default); the last band stays."""
        lst = self._of(ident, owner)
        if lst is None or lst.chain.n <= 1:
            return
        i = self.selected(lst, lst.chain.n) if i is None else i
        self._push(lst, f"remove {lst.chain.band_names[i]}")
        lst.chain.remove_band(i)
        self.selected(lst, lst.chain.n)
        self._layout_changed()

    def move_band(self, i: int, j: int, ident: str | None = None, owner=ENV) -> None:
        """Strip order; the open strip follows the band it was on."""
        lst = self._of(ident, owner)
        if lst is None or i == j:
            return
        sel = self.selected(lst, lst.chain.n)
        self._push(lst, "move a band")
        lst.chain.move_band(i, j)
        order = list(range(lst.chain.n))
        order.insert(j, order.pop(i))
        self.sel[key(lst)] = order.index(sel)
        self._layout_changed()

    # ---- presets ----

    def forget(self, ident: str) -> None:
        """Analyzer device `ident` is a new one: it is on no preset, nothing
        landed, and its open band is the first."""
        self.current.pop(ident, None)
        self._landed.pop(ident, None)
        self.sel.pop(ident, None)

    def preset_names(self) -> list[str]:
        """The band presets in the library's list order; none without a library."""
        lib = self.library
        return [] if lib is None else lib.list(BAND_GROUP)

    def on_preset(self, ident: str | None = None, owner=ENV) -> str | None:
        """The band preset analyzer `ident` of `owner` is on (the desk's by
        default): a node's ``band.<id>.patch``, a device's `current`; None
        for none."""
        lst = self._of(ident, owner)
        if lst is None:
            return None
        if not is_node(lst):
            return self.current.get(lst.id)
        home = self.home(lst)
        p = None if home is None else home.get(f"band.{lst.id}.patch")
        return (str(p.base) or None) if p is not None else None

    def preset_of(self, ident: str, owner=ENV) -> int:
        """Analyzer `ident`'s current band preset's place in `preset_names`; -1 for none."""
        names = self.preset_names()
        cur = self.on_preset(ident, owner)
        return names.index(cur) if cur in names else -1

    @property
    def preset(self) -> int:
        """The desk's analyzer's current preset's place in the list; -1 for none."""
        lst = self.lst
        return -1 if lst is None else self.preset_of(lst.id, lst.owner)

    def open_preset(self, k: int, ident: str | None = None, owner=ENV) -> None:
        """Load the band preset at place `k` of the list onto the analyzer
        (the desk's by default); past its end, nothing. The current one, as
        it landed, is not loaded again: a knob on ``band.preset`` sends one
        choice many times in a turn."""
        names = self.preset_names()
        lst = self._of(ident, owner)
        if lst is None or not 0 <= int(k) < len(names):
            return
        name = names[int(k)]
        if self.on_preset(lst.id, lst.owner) == name and not self.moved(lst.id, lst.owner):
            return
        self.load_preset(name, lst.id, lst.owner)

    def reload_preset(self, ident: str | None = None, owner=ENV) -> None:
        """Load the analyzer's current band preset again, whole; nothing when none is."""
        lst = self._of(ident, owner)
        if lst is None:
            return
        cur = self.on_preset(lst.id, lst.owner)
        if cur is not None:
            self.load_preset(cur, lst.id, lst.owner)

    def _values(self, doc: dict, lst) -> dict:
        """What band preset `doc` lands on `lst`, by key (``3.atk``): every
        band's whole strip — a strip key the preset does not name takes the
        band's fresh value, a reference band its own strip, by name, any
        other the default."""
        layout = doc.get("layout")
        named = {pid: v for pid, v in (doc.get("values") or {}).items()
                 if _band_key(pid) is not None}
        names = ([row.get("name") or "" for row in layout["bands"]]
                 if isinstance(layout, dict) else lst.chain.band_names)
        whole = {**band_strip({**stock_values(names), **named}, len(names)), **named}
        return {_band_key(pid): v for pid, v in whole.items()}

    def load_preset(self, name: str, ident: str | None = None, owner=ENV) -> bool:
        """Land band preset `name` on the analyzer whole: its layout, then every
        band's strip (`_values`) — one step on the analyzer's stack. False,
        said by the library and before anything lands, when it does not read,
        its layout won't, or a node's deck is not found."""
        lst, lib = self._of(ident, owner), self.library
        if lst is None or lib is None:
            return False
        home = self.home(lst)
        if home is None:
            lib.say(warning=f"{lst.label}: no deck holds this analyzer")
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
        values = self._values(doc, lst)
        self._push(lst, f"load {name}")
        if isinstance(layout, dict):
            self._set(home, f"band.{lst.id}.layout", json.dumps(layout, sort_keys=True))
        for k, v in values.items():
            self._set(home, f"band.{lst.id}.{k}", v)
        self._on(lst, home, name, values)
        self.selected(lst, lst.chain.n)
        lib.say(f"{lst.label}: {name}")
        return True

    def _on(self, lst, home, name: str, values: dict) -> None:
        """`lst` is on band preset `name`, which landed `values`."""
        if is_node(lst):
            self.__dict__.setdefault("_read", {})[name] = values
            self._set(home, f"band.{lst.id}.patch", name)
        else:
            self.current[lst.id] = name
            self._landed[lst.id] = values

    def save_preset(self, name: str, ident: str | None = None, owner=ENV):
        """Write the analyzer's bands as band preset `name` (its layout and every
        band's strip, no analyzer named) and make it the analyzer's current one.
        The path written; LibraryError, in words, when the library refuses."""
        lst, lib = self._of(ident, owner), self.library
        home = None if lst is None else self.home(lst)
        if lst is None or lib is None or home is None:
            raise LibraryError("no analyzer to save")
        pre = f"band.{lst.id}."
        values = {}
        for p in home:
            k = p.id[len(pre):] if p.id.startswith(pre) else ""
            if p.persist and strip_rows({f"{BAND_GROUP}.{k}": None}):
                values[f"{BAND_GROUP}.{k}"] = p.base
        path = lib.save_band(name, values, lst.chain.layout())
        self._on(lst, home, name, {k[len(BAND_GROUP) + 1:]: v for k, v in values.items()})
        return path

    def _landed_of(self, lst) -> dict | None:
        """What `lst`'s current preset landed, by key; None with no preset.
        A node's is read from the library the first time it is asked for
        (after a relaunch: the preset as the library holds it now); one that
        no longer reads is none."""
        if not is_node(lst):
            return self._landed.get(lst.id)
        name = self.on_preset(lst.id, lst.owner)
        if name is None:
            return None
        got = self.__dict__.setdefault("_read", {}).get(name)
        if got is None and self.library is not None:
            try:
                got = self._values(self.library.read(BAND_GROUP, name), lst)
            except LibraryError:
                return None
            self.__dict__.setdefault("_read", {})[name] = got
        return got

    def moved(self, ident: str, owner=ENV) -> bool:
        """Have analyzer `ident`'s bands moved off its current preset as it
        landed: a band added or removed, or a value changed."""
        lst = self._of(ident, owner)
        if lst is None:
            return True
        landed, home = self._landed_of(lst), self.home(lst)
        if landed is None or home is None:
            return True
        bands = {k.partition(".")[0] for k in landed}
        if bands and len(bands) != lst.chain.n:
            return True
        for k, v in landed.items():
            p = home.get(f"band.{lst.id}.{k}")
            if p is not None and p.base != v:
                return True
        return False

    @staticmethod
    def _set(reg, pid: str, v) -> None:
        p = None if reg is None else reg.get(pid)
        if p is not None:
            p.set(v)

    def _landed_values(self, lst) -> dict:
        """The band values a reset goes back to: what the current preset
        landed; with none, each reference band its own strip, by its name
        (`stock_values`), so a band added or moved never takes another's."""
        landed = self._landed_of(lst)
        if landed is None:
            return stock_values(lst.chain.band_names)
        return {f"{BAND_GROUP}.{k}": v for k, v in landed.items()}

    def reset_band(self, i: int | None = None, ident: str | None = None, owner=ENV) -> None:
        """Band `i`'s whole strip (the open one by default) back to what its
        analyzer's preset landed."""
        lst = self._of(ident, owner)
        if lst is None:
            return
        i = self.selected(lst, lst.chain.n) if i is None else i
        strip = band_strip(self._landed_values(lst), lst.chain.n, bands=(i,))
        home = self.home(lst)
        if home is None:
            for b, row in strip_rows(strip).items():
                lst.chain.apply_band_strip(b, row)
            return
        for pid, v in strip.items():
            k = _band_key(pid)
            if k is not None:
                self._set(home, f"band.{lst.id}.{k}", v)
