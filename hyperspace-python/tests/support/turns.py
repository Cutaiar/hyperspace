"""A placement's turn given as two angles, for helpers that take a shape's fields."""

from __future__ import annotations

from hyperspace.view import orientation_of


def turned(kw: dict) -> dict:
    """`kw` with its `yaw` and `pitch` (radians) taken out as the
    `orientation` they turn a placed node by: yaw about y, then pitch about x
    (`view.orientation_of`)."""
    kw = dict(kw)
    if "yaw" in kw or "pitch" in kw:
        kw["orientation"] = orientation_of(kw.pop("yaw", 0.0), kw.pop("pitch", 0.0))
    return kw
