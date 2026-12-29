"""The pad drawn on screen: every control a row can name, where it sits on
the device, and its glyph, per model (`layout_for`).

A leaf: the standard library and the package's other leaves (`models`,
`lanes`) only, so the panel draws a pad's face without the reader.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from . import models
from .lanes import AXES, MOTION_SCHEME, TOUCH_SCHEME, control_name

# The APC40's `LAYOUT` for a gamepad:
# every control a row can name, where it sits on the device, and a short
# glyph. Two bands, in a unit grid (x right, y down) that draws like an
# Xbox pad's face: the buttons, the sticks and the D-pad above, the six
# axes as lanes under them — a trigger is an axis, so LT and RT are
# lanes, not a shape of their own.
#
#   LB RB            the bumpers, over each stick
#   LS RS            a stick's click (pad:LSTICK), the well drawn round
#                    with the live stick in it
#   A B X Y          the face buttons, in their diamond
#   BACK START       pad:VIEW and pad:MENU, with the Xbox button (XBOX)
#   SHR              pad:SHARE, on a pad that has one
#   ↑ ↓ ← →          the D-pad (hat:N …)
#   LX LY RX RY      the sticks' axes, and LT RT the triggers' — lanes


@dataclass(frozen=True)
class Control:
    """One control of the pad: its routing source (``pad:S``, ``hat:N``,
    ``axis:LX``), its kind (button, stick, axis), its glyph, and where it
    sits (x, y, w, h in layout units)."""

    source: str
    kind: str
    glyph: str
    x: float
    y: float
    w: float
    h: float

    @property
    def name(self) -> str:
        """The control in words ("left bumper")."""
        return control_name(self.source) or self.source

    @property
    def address(self) -> str:
        return self.source.partition(":")[2]


def _layout() -> list[Control]:
    out: list[Control] = []

    def btn(name: str, glyph: str, x: float, y: float, w: float, h: float) -> None:
        out.append(Control(f"pad:{name}", "button", glyph, x, y, w, h))

    # the bumpers, and the left stick's well under its own
    btn("LB", "LB", 0.3, 0.0, 2.4, 0.8)
    btn("RB", "RB", 9.8, 0.0, 2.4, 0.8)
    out.append(Control("pad:LSTICK", "stick", "LS", 0.3, 1.0, 2.4, 2.6))
    # the middle: BACK and START, the Xbox button, Share beside it
    btn("VIEW", "BACK", 3.6, 0.9, 1.5, 0.8)
    btn("MENU", "START", 5.3, 0.9, 1.5, 0.8)
    btn("GUIDE", "XBOX", 4.45, 1.75, 1.5, 0.8)
    btn("SHARE", "SHR", 6.4, 1.75, 1.3, 0.8)
    # the D-pad, as a cross between the left stick and the middle
    for name, glyph, dx, dy in (("N", "↑", 1.15, 0.0), ("W", "←", 0.0, 0.95),
                                ("E", "→", 2.3, 0.95), ("S", "↓", 1.15, 1.9)):
        out.append(Control(f"hat:{name}", "button", glyph, 2.75 + dx, 2.6 + dy, 1.15, 0.9))
    # the face buttons, in their diamond, and the right stick under them
    # (the Xbox face's own letters: a model with its own says so, `Model.glyphs`)
    for name, glyph, dx, dy in (("N", "Y", 1.25, 0.0), ("W", "X", 0.0, 1.05),
                                ("E", "B", 2.5, 1.05), ("S", "A", 1.25, 2.1)):
        btn(name, glyph, 8.6 + dx, 0.95 + dy, 1.25, 1.0)
    out.append(Control("pad:RSTICK", "stick", "RS", 9.1, 4.2, 2.4, 2.5))
    # the axes, as lanes across the foot
    for k, name in enumerate(AXES):
        out.append(Control(f"axis:{name}", "axis", name, 0.3 + k * 2.05, 6.85, 1.95, 0.65))
    return out


LAYOUT: list[Control] = _layout()
LAYOUT_W = max(c.x + c.w for c in LAYOUT)
LAYOUT_H = max(c.y + c.h for c in LAYOUT)
_BY_SOURCE = {c.source: c for c in LAYOUT}


# ---- a pad's own face ----
# The layout above is the Xbox's. A pad whose model has more draws more,
# in the room the Xbox face leaves: the touchpad across the top (its click
# `pad:TOUCH`, every ``touch:`` row on it), a tilt bubble under the left
# stick (every ``motion:`` row on it), the Edge's back buttons and Fn
# buttons between the D-pad and the right stick — and every glyph its own
# face's (✕ for ``pad:S``). The rows keep the canonical names.
_EXTRA_CONTROLS = {
    "touch": Control("pad:TOUCH", "touchpad", "TOUCH", 3.0, 0.0, 6.5, 0.8),
    "motion": Control("motion:roll", "tilt", "TILT", 0.3, 3.75, 2.3, 2.9),
    "back": (Control("pad:LP", "button", "L4", 5.3, 4.6, 1.6, 0.8),
             Control("pad:RP", "button", "R4", 7.2, 4.6, 1.6, 0.8)),
    "fn": (Control("pad:LFN", "button", "LFn", 5.3, 5.55, 1.6, 0.7),
           Control("pad:RFN", "button", "RFn", 7.2, 5.55, 1.6, 0.7)),
}
_LAYOUTS: dict[str, list[Control]] = {}


def layout_for(model) -> list[Control]:
    """The controls to draw for `model` (pads.models.Model, or None: the
    Xbox face, `LAYOUT`): the Xbox layout with the model's glyphs, then
    the extras its caps name (`_EXTRA_CONTROLS`). Kept per model."""
    if not models.is_model(model) or (not model.glyphs and not model.caps):
        return LAYOUT
    got = _LAYOUTS.get(model.id)
    if got is not None:
        return got
    out: list[Control] = []
    for c in LAYOUT:
        name = c.address if c.source.startswith(("pad:", "axis:")) else ""
        have = f"{models.HAT_PREFIX}{c.address}" if c.source.startswith("hat:") else c.address
        if c.source.startswith(("pad:", "axis:", "hat:")) and not model.has_control(have):
            continue                   # a single Joy-Con: no right stick, no D-pad
        out.append(replace(c, glyph=models.glyph(model, name, c.glyph)) if name else c)
    for cap in ("touch", "motion", "back", "fn"):
        if model.has(cap):
            extra = _EXTRA_CONTROLS[cap]
            for c in (extra if isinstance(extra, tuple) else (extra,)):
                out.append(replace(c, glyph=models.glyph(model, c.address, c.glyph))
                           if c.kind == "button" else c)
    _LAYOUTS[model.id] = out
    return out


def control_in(layout: list[Control], source: str) -> Control | None:
    """The control of `layout` a source names: as `control`, and every
    ``touch:`` row on the touchpad, every ``motion:`` row on the tilt —
    unqualified sources only, as the layout's own are."""
    scheme, _, _addr = source.partition(":")
    if scheme in (TOUCH_SCHEME, MOTION_SCHEME):
        kind = "touchpad" if scheme == TOUCH_SCHEME else "tilt"
        return next((c for c in layout if c.kind == kind), None)
    c = control(source)
    if c is not None:
        return next((d for d in layout if d.source == c.source), c)
    return next((d for d in layout if d.source == source), None)


def control(source: str) -> Control | None:
    """The layout's control a routing source names, or None. An axis row
    may address its lane by number (``axis:4``, what an older file holds),
    which names the same control as ``axis:LT``."""
    c = _BY_SOURCE.get(source)
    if c is not None:
        return c
    scheme, _, addr = source.partition(":")
    if scheme == "axis" and addr.isdigit() and int(addr) < len(AXES):
        return _BY_SOURCE.get(f"axis:{AXES[int(addr)]}")
    return None


def glyph(source: str) -> str | None:
    """The glyph of the control a source names ("pad:LB" → "LB",
    "hat:N" → "↑"), None for a source no gamepad sends."""
    c = control(source)
    return c.glyph if c is not None else None


def named(source: str) -> str | None:
    """A control in the words a message uses: the glyph, then its name
    ("LB (left bumper)"), or None when the pad has no such control."""
    c = control(source)
    return f"{c.glyph} ({c.name})" if c is not None else None



def paired_with(source: str, model=None) -> str | None:
    """The other pole of the natural pair the discrete control `source` is on
    (``hat:N`` → ``hat:S``), None when it is on none of `model`'s."""
    for a, b in models.natural_pairs(model if models.is_model(model) else None):
        a, b = models.pole_source(a), models.pole_source(b)
        if source in (a, b):
            return b if source == a else a
    return None


