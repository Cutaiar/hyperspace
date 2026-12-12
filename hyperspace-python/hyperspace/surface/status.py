"""The SYSTEM page's status lines: what the engine's own watchers say.

`read(surface, deck)` is one dict, read a frame while the page is drawn:

- ``reload``: the hot reloader's ``status``, ``error`` and ``restart``
  (`hotreload.HotReloader`), or None with no reloader.
- ``stall``: the stall log's ``error`` and its ``line`` (`Watchdog.status`),
  or None with no watchdog.
- ``gpu``: the GPU blocks' lines (`gpu_lines`), the deck on air's, then the
  deck off air's while there are two.
- ``devices``: one line per listed device (`device_lines`), and ``listed``
  how many there are; None with no device list. ``wanted``: what the
  loaded patch's rows want that the list lacks (`devices.wanted_lines`).
- ``publish``: one line per output published out (`publish.lines`).
- ``desk_log``: the desk's last presses, newest first (`midi.DeskLog.lines`).

`wants(surface, deck)` is what the loaded patch wants that this environment
lacks, as GRAPH's head, the PRESET strip and OUTPUT say it: ``chip``, "2
devices missing" (`devices.missing_chip`; None while every wanted device is
there), ``lines``, one per device lacking (`devices.want_lines`), and
``windows``, one per output window the patch wires or cuts that nothing
shows here (`graphview.wanted_windows`, `graphview.WINDOW_WANTED`).

`alerts(surface, deck)` is what the control window's red banner says: the
render watch's lines (`watchdog.RenderWatch.alerts`: a live render error or
stall, and the warnings it keeps until dismissed) and whether it keeps any
to dismiss. `dismiss(surface, deck)` is the ``dismiss`` verb's landing: the
render watch lets its kept lines go, a live error or stall staying.
`dream_rate(deck)` is the dream worker's steps a second, 0.0 with none.

The reloader, the watchdog, the render watch and the fade are the app's, handed to the surface
(`Surface.reloader` …); a surface of one deck and no meta controller reads
the deck's own. Imports `devices`, `graphview`, `media.publish`, `pointer`, the
package's `media` (`handle`) and `refusal`; the watchers, renderers and the device list are
duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import devices, graphview
from ..media import publish
from ..pointer import deck_number
from .media import handle
from .refusal import REFUSED, Refusal

ANALYZER_INDENT = "    ↳ "     # an analyzer's line under the source it listens to


def gpu_block(stats: dict, head: str) -> list[str]:
    """A GPU block from a renderer's `stats`: a heading and a line per node of
    its rolling median in ms (`stats["gpu_ms"]`), then the ends that ran
    (`stats["ends"]`); with no timer queries, the one line saying why
    (`stats["gpu_note"]`); none before a frame has been timed."""
    ms = stats.get("gpu_ms") or {}
    note = stats.get("gpu_note") or ""
    ends = [f"ends: {' · '.join(stats['ends'])}"] if stats.get("ends") else []
    if not ms:
        return [f"{head}: {note}"] if note else []
    width = max(len(name) for name in ms)
    return ([f"{head} per node, ms (median of the last frames):"]
            + [f"  {name:<{width}}  {v:6.2f}" for name, v in ms.items()] + ends)


def _stats(renderer: Any) -> dict:
    return getattr(renderer, "stats", None) or {}


def gpu_lines(fade: Any, renderer: Any) -> list[str]:
    """The GPU timing per node: with one deck, `renderer`'s block; with two
    (`fade`), the deck on air's by its number, then what the deck off air
    costs — a block like it while it draws (a fade, or the panel's
    backdrop), one line otherwise — and what its draw raised, or its last
    warm draw's. Either deck can be off air, so each is named by its number."""
    if fade is None:
        return gpu_block(_stats(renderer), "gpu")
    on_air = fade.on_air.renderer
    out = gpu_block(_stats(on_air), f"deck {deck_number(fade.decks, fade.on_air)} (on air) gpu")
    deck = f"deck {deck_number(fade.decks, fade.off_air)}"
    said = [f"{deck}: {e}" for e in (fade.error, fade.warm_error, getattr(on_air, "mix_error", ""))
            if e]
    if not (fade.drew or fade.previewed):
        return [*out, f"{deck}: off air, draws nothing", *said]
    return [*out, *gpu_block(_stats(fade.off_air.renderer), f"{deck} gpu"), *said]


def device_lines(registry: Any) -> list[str]:
    """One line per listed device, in the list's order: ``role  ·  kind  ·
    status  ·  n sources  ·  last`` (the last part only when the device has
    one) — but an analyzer's line stands under the device it listens to
    (`AnalyzerDevice.source`), indented, in list order; one on the engine's
    own source (mic, file, mix) or on a source not listed stays where it
    is, indented the same."""
    sources = {d.role: str(getattr(d, "source", "")) for d in getattr(registry, "devices", ())
               if getattr(d, "kind", "") == "analyzer"}
    rows = registry.lines()
    listed = {r[0] for r in rows}
    under: dict[str, list] = {}
    for r in rows:
        src = sources.get(r[0])
        if src is not None and src in listed and src not in sources:
            under.setdefault(src, []).append(r)

    def said(role, kind, status, n, last, indent="") -> str:
        line = f"{indent}{role}  ·  {kind}  ·  {status}  ·  {n} source{'' if n == 1 else 's'}"
        return f"{line}  ·  {last}" if last else line

    out = []
    placed = {r[0] for rs in under.values() for r in rs}
    for r in rows:
        if r[0] in placed:
            continue
        out.append(said(*r, indent=ANALYZER_INDENT if r[0] in sources else ""))
        out += [said(*a, indent=ANALYZER_INDENT) for a in under.get(r[0], ())]
    return out


def desk_log_lines(midi: Any) -> list[str]:
    """The MIDI adapter's last twenty desk events, newest first
    (`midi.DeskLog.lines`); none with no adapter, or one from before a hot
    reload that has no log yet."""
    log = getattr(midi, "desk_log", None) if midi is not None else None
    return log.lines() if log is not None else []


def _midi(deck: Any, registry: Any) -> Any:
    """The desk whose log the page shows: the deck's own, else the first
    MIDI adapter the device list has open."""
    if hasattr(deck, "midi"):
        return deck.midi
    find = getattr(registry, "adapter", None)
    return find("midi") if find is not None else None


def read(surface: Any, deck: Any) -> dict[str, Any]:
    """The SYSTEM page's status lines on `deck` (see the module)."""
    reloader = handle(surface, deck, "reloader")
    wd = handle(surface, deck, "watchdog")
    registry = surface._held(deck)[1]
    if not hasattr(registry, "lines"):     # a deck over a panel that holds no list
        registry = None
    table = getattr(getattr(deck, "router", None), "table", None)
    return {
        "reload": None if reloader is None else {
            "status": str(reloader.status or ""), "error": str(reloader.error or ""),
            "restart": str(reloader.restart or "")},
        "stall": None if wd is None else {"error": str(wd.error or ""),
                                          "line": str(wd.status() or "")},
        "gpu": gpu_lines(handle(surface, deck, "fade"), getattr(deck, "renderer", None)),
        "devices": None if registry is None else device_lines(registry),
        "listed": 0 if registry is None else len(registry),
        "wanted": ([] if registry is None or table is None
                   else devices.wanted_lines(devices.wants(table, registry))),
        "publish": publish.lines(handle(surface, deck, "outputs")),
        "desk_log": desk_log_lines(_midi(deck, registry)),
    }


def wants(surface: Any, deck: Any) -> dict[str, Any]:
    """What `deck`'s loaded patch wants that this environment lacks (see the module)."""
    registry = surface._held(deck)[1]
    table = getattr(getattr(deck, "router", None), "table", None)
    ws = (devices.wants(table, registry) if hasattr(registry, "lines") and table is not None
          else [])
    lp = getattr(deck, "loaded_patch", None)
    windows: list[str] = []
    if lp is not None:
        spec = getattr(getattr(lp, "graph", None), "spec", None)
        # (one that has a slot and nothing to show it, as an empty slot has no `missing`, wants one)
        slots = handle(surface, deck, "outputs") or ()
        have = {sl.n for sl in slots if getattr(sl, "drawn", sl.opened) or sl.missing}
        windows = [graphview.WINDOW_WANTED.format(n=n)
                   for n in graphview.wanted_windows(spec, getattr(lp, "bus", None))
                   if n not in have]
    return {"chip": devices.missing_chip(ws), "lines": devices.want_lines(ws), "windows": windows}


def alerts(surface: Any, deck: Any) -> dict[str, Any]:
    """The red banner's ``lines`` from the render watch, and whether it keeps
    any a dismiss lets go (``dismissible``); none with no render watch. A
    render watch that raises is said as a line: the banner never takes the
    panel down."""
    rw = handle(surface, deck, "render_watch")
    if rw is None:
        return {"lines": [], "dismissible": False}
    try:
        lines = [str(x) for x in rw.alerts()]
    except Exception as e:  # noqa: BLE001 — said on the banner, never raised into the panel
        lines = [f"render watch: {type(e).__name__}: {e}"[:160]]
    return {"lines": lines, "dismissible": bool(getattr(rw, "dismissible", False))}


def dismiss(surface: Any, deck: Any) -> Callable[[], dict[str, Any]] | Refusal:
    """The ``dismiss`` verb on `deck`: the render watch's kept lines let go
    (`RenderWatch.dismiss`); refused with no render watch."""
    rw = handle(surface, deck, "render_watch")
    if rw is None or not callable(getattr(rw, "dismiss", None)):
        return Refusal(REFUSED, f"{surface.words(deck)} has no render watch to dismiss")

    def land() -> dict[str, Any]:
        rw.dismiss()
        return {"verb": "dismiss"}
    return land


def dream_rate(deck: Any) -> float:
    """The steps the dream worker on `deck`'s renderer finished in the last
    second (its ``stats()["hz"]``); 0.0 with no worker."""
    worker = getattr(getattr(getattr(deck, "renderer", None), "fx", None), "dream_source", None)
    stats = getattr(worker, "stats", None)
    said = stats() if callable(stats) else None
    return float(said.get("hz", 0.0)) if isinstance(said, dict) else 0.0
