"""Headless panel state — the non-visual logic behind the control surface.

The analyzer's presets are band module presets: the library's
``patches/band/`` files, listed, loaded, saved and stepped through the band
strip like any group's. A desk opens one by its place in that list
(`open_preset`, the APC40's clip grid on ``band.preset``) and reloads the
current one (`reload_preset`, ``band.reload``): both are the library's own
module-preset load, one undo step, layout included. A band's reset puts its
strip back to what the current preset landed, or, when none has, a
reference band to its own strip and any other band to the default strip.

The analyzer has N bands, so the panel also adds, removes and
moves them and applies a loadable patch's layout. Every one of those changes the
set of `band.*` ids the registry declares; `on_layout` is the hook
build_registry installs to rebuild them, and every path that can change
the layout — including a preset or an undo that carries one — calls it.

Kept free of imgui so tests can drive it directly; ui.py only draws it.
"""

from __future__ import annotations

from .analyzer import Analyzer, band_strip, layout_values, stock_values, strip_rows
from .library import LibraryError

BAND_GROUP = "band"


class Control:
    def __init__(self, chain: Analyzer, library=None):
        self.chain = chain
        self.library = library   # the band presets' library; None in the headless tests
        self.selb = 0            # band whose strip is open
        self.on_layout = None    # rebuilds the band.* params; set by build_registry

    # ---- layout ----

    def _layout_changed(self) -> None:
        self.selb = max(0, min(self.selb, self.chain.n - 1))
        if self.on_layout is not None:
            self.on_layout()

    def apply_layout(self, layout: dict) -> None:
        """A loadable patch's layout: applied before its values."""
        self.chain.apply_layout(layout)
        self._layout_changed()

    @staticmethod
    def layout_values(layout: dict) -> dict:
        """The ``band.{i}.f``/``q``/``curve`` values `layout` sets, read
        without applying it (`Library.on_layout`)."""
        return layout_values(layout)

    def add_band(self) -> int:
        """A new band in the widest gap; it becomes the open strip."""
        self.selb = self.chain.add_band()
        self._layout_changed()
        return self.selb

    def remove_band(self, i: int | None = None) -> None:
        if self.chain.n <= 1:
            return               # the last band stays
        self.chain.remove_band(self.selb if i is None else i)
        self._layout_changed()

    def move_band(self, i: int, j: int) -> None:
        """Strip order; the open strip follows the band it was on."""
        if i == j:
            return
        sel = self.selb
        self.chain.move_band(i, j)
        order = list(range(self.chain.n))
        order.insert(j, order.pop(i))
        self.selb = order.index(sel)
        self._layout_changed()

    # ---- presets ----

    def preset_names(self) -> list[str]:
        """The band presets in the library's list order; none without a library."""
        lib = self.library
        return [] if lib is None else lib.list(BAND_GROUP)

    @property
    def preset(self) -> int:
        """The current band preset's place in `preset_names`; -1 for none."""
        lib = self.library
        cur = None if lib is None else lib.current(BAND_GROUP)
        names = self.preset_names()
        return names.index(cur) if cur in names else -1

    def open_preset(self, k: int) -> None:
        """Load the band preset at place `k` of the list; past its end, nothing.
        The current one, clean, is not loaded again: a knob on ``band.preset``
        sends one choice many times in a turn."""
        names, lib = self.preset_names(), self.library
        if lib is None or not 0 <= int(k) < len(names):
            return
        name = names[int(k)]
        if lib.current(BAND_GROUP) == name and not self._moved_from(name):
            return
        lib.load(BAND_GROUP, name)

    def _moved_from(self, name: str) -> bool:
        """Have the bands moved off band preset `name` as it landed: a value
        changed (`is_dirty`), or a band added or removed, which no value of
        the preset's own says."""
        lib = self.library
        if lib is None or lib.is_dirty(BAND_GROUP):
            return True
        try:
            bands = (lib.read(BAND_GROUP, name).get("layout") or {}).get("bands")
        except LibraryError:
            return True
        return bands is not None and len(bands) != self.chain.n

    def reload_preset(self) -> None:
        """Load the current band preset again, whole; nothing when none is current."""
        lib = self.library
        cur = None if lib is None else lib.current(BAND_GROUP)
        if lib is not None and cur is not None and lib.path_of(BAND_GROUP, cur) is not None:
            lib.load(BAND_GROUP, cur)

    def _landed_values(self) -> dict:
        """The band values a reset goes back to: what the current preset
        landed; with none, each reference band its own strip, by its name
        (`stock_values`), so a band added or moved never takes another's."""
        lib = self.library
        if lib is None or lib.current(BAND_GROUP) is None:
            return stock_values(self.chain.band_names)
        return dict(lib.landed(BAND_GROUP)[1] or {})

    def _land(self, strip: dict) -> None:
        """Strip values onto the bands: through the registry when the
        library has one (is_dirty reads clean straight away), else onto the
        analyzer's Params (the headless tests, no library), the bands it
        names only."""
        lib = self.library
        if lib is not None and lib.reg is not None:
            lib.restore(strip)
        else:
            for i, row in strip_rows(strip).items():
                self.chain.apply_band_strip(i, row)

    def reset_band(self, i: int | None = None) -> None:
        i = self.selb if i is None else i
        self._land(band_strip(self._landed_values(), self.chain.n, bands=(i,)))

    # ---- band strip ----

    def set_shaper(self, band: int, fn: int) -> None:
        self.chain.params[band].fn = fn
        self.chain.st[band] = {}     # scratch state belongs to the old transfer
