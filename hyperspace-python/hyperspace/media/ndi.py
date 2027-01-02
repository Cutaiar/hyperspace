"""NDI in: another machine's picture over the network — Resolume
or TouchDesigner on the next laptop — as `ndi:<sender>` sources, received by a program of their own
(`ndisource`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .feeds import HubKind

UNVERIFIED = "extra_ips via NDI config (unverified)"


class NdiKind(HubKind):
    """NDI senders on the network as sources.
    Entry: ``extra_ips = ["192.168.1.50", …]`` (default none), written where the app's own NDI config is."""

    kind = "ndi"
    kind_words = "NDI in"
    afar = False                # (every computer on the network hears the same ones)

    @property
    def extra_ips(self) -> list[str]:
        ips = self.entry.get("extra_ips") or []
        if isinstance(ips, str):
            ips = [ips]
        return [str(i).strip() for i in ips if str(i).strip()]

    @property
    def status(self) -> str:
        s = super().status
        return f"{s}; {UNVERIFIED}" if self.extra_ips and not s.startswith("error") else s

    def settings(self) -> dict[str, Any]:
        ips, home = self.extra_ips, self.ctx.home
        return {"extra_ips": ips, "folder": str(Path(home) / "ndi")} if ips and home is not None else {}
