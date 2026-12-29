"""What each render node costs on the GPU, as a client reads it (`read`).

The renderer times every pass (`render.PassTimer`): each node's rolling
median in ms (``ms``, by the name it is timed under), the passes timed under
a name of their own that belong to a node (``owner``, pass → node) and why
there are no times (``note``, "" while there are). While a client draws the
costs it asks each frame (`watch`, `Renderer.gpu_watch`), and the renderer
says on its next frame what each node made (``made``, `render.gpu_made`):
``gpu_ran`` (a pass of its own), ``gpu_free`` (none of its own) and
``gpu_built`` (every node of the frame's graph); None while nobody asked.

Copies of the renderer's last frame, never its dicts. The deck is duck-typed."""

from __future__ import annotations

from typing import Any


def read(deck: Any, watch: bool = False) -> dict[str, Any] | None:
    """`deck`'s GPU costs (see the module); None with no renderer. `watch`:
    the renderer says what each node made on its next frame."""
    r = getattr(deck, "renderer", None)
    if r is None:
        return None
    if watch:
        r.gpu_watch = True
    stats = getattr(r, "stats", None) or {}
    made = ({k: frozenset(stats.get(k, ())) for k in ("gpu_ran", "gpu_free", "gpu_built")}
            if "gpu_ran" in stats else None)
    return {"ms": dict(stats.get("gpu_ms") or {}), "owner": dict(stats.get("gpu_owner") or {}),
            "note": str(stats.get("gpu_note", "") or ""), "made": made}
