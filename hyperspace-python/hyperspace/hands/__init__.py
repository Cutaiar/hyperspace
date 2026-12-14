"""Ultraleap hands — a self-contained instrument, host optional.

This package is written to be lifted out whole. The rule that keeps it
liftable: **core.py, room.py and signal.py import nothing from hyperspace** (except
that core.py imports the one leaf `writes`, which goes with it). They
are the instrument — tracking, features, the analog chain, the pinch
switches, MIDI out. Everything they need from a host arrives as an
argument, duck-typed, never imported:

  register(reg, settings)     `reg` is anything with .continuous / .enum
                              / .toggle — the parameter registry. Drop it
                              and the setup is still plain dataclasses.
  HandsIO(settings, cfg,      `source` is anything with .latest() (the
          source=…, out=…)    tracker by default; tests substitute one).
                              `out` is anything with .send(): with none,
                              the DAW MIDI waits in `outbox` for the host
                              to carry (`carry`).
  HandsIO.poll(dt, learn,     `learn` needs .learning / .learn_source(src,
                router)       when=, centred=, depth=) (learn.Learn); `router` needs
                              .feed and defines the .labels / .gates / .rests
                              (and, to resolve ``hand:right.roll``, .names)
                              dicts that poll fills — for two schemes: ``hand``
                              (each hand: axes, presence, pinches, the dance
                              sources, the grab, the room lanes) and ``hands``
                              (the two together: gap, twist). Pass neither and
                              the hands still run.

panel.py is the one piece that knows this host: it draws the HANDS page
with the host's imgui panel and palette. Extracting the package means
replacing panel.py, nothing else. tests/devices/test_import_walls.py fails the
build if core or signal ever grows a hyperspace import.

What the host must still provide when embedded (see app.py):
  * call register() once, so the setup becomes saveable params
  * call poll() once a render frame
  * an entry in ui.PAGE_KEYS, a section in ui_pane.SECTIONS and a page method,
    to reach panel.page()
"""

from __future__ import annotations

from .core import (
    DANCE,
    DEFAULTS,
    FEATURES,
    GROUP,
    PAIR,
    PALM_W,
    PINCHES,
    SIDES,
    AxisSettings,
    Dance,
    Gate,
    HandSettings,
    HandsIO,
    Layout,
    addresses,
    conflicts,
    curls,
    default_addresses,
    features,
    fist,
    grab_name,
    mirror,
    pair_addresses,
    pinch_name,
    pinches,
    register,
    skeleton,
    spread,
)
from .room import ROOM

# what the host, the panel, the tools and the tests reach for; everything
# else (calibration files, the tracking source, the constants) is core's
__all__ = [
    "DANCE", "DEFAULTS", "FEATURES", "GROUP", "PAIR", "PALM_W", "PINCHES", "ROOM", "SIDES",
    "AxisSettings", "Dance", "Gate", "HandSettings", "HandsIO", "Layout", "addresses",
    "conflicts", "curls", "default_addresses", "features", "fist", "grab_name", "mirror",
    "pair_addresses", "pinch_name", "pinches", "register", "skeleton", "spread",
]
