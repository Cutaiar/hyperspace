"""Cameras: webcams and capture cards as `camera:<name>` sources, read by a program of their own
(`camerasource`) on this computer, or another (``camera:<name>@<computer>``)."""

from __future__ import annotations

from .feeds import HubKind


class CameraKind(HubKind):
    """The video capture devices there are, as sources."""

    kind = "camera"
