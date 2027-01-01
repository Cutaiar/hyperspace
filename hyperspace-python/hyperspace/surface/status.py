"""The SYSTEM page's status lines: what the engine's own watchers say.

`read(surface, deck)` is one dict, read a frame while the page is drawn:

- ``reload``: the hot reloader's ``status``, ``error`` and ``restart``
  (`hotreload.HotReloader`), or None with no reloader.
- ``stall``: the stall log's ``error``, its ``line`` (`Watchdog.status`)
  and ``stalls``, how many it has logged; None with no watchdog.
- ``frames``: the control loop's recent frame times and their mean,
  jitter and worst (`frametimes.FrameTimes.read`); None with no ring.
- ``gpu``: the GPU blocks' lines (`gpu_lines`), the deck on air's, then the
  deck off air's while there are two; ``gpu_decks`` the same as data
  (`gpu_rows`).
- ``devices``: one line per listed device (`device_lines`), and ``listed``
  how many there are; None with no device registry. ``device_rows``: the
  same devices as data (`device_rows`), None with no registry. ``wanted``:
  what the loaded patch's rows want that the registry lacks (`devices.wanted_lines`);
  ``wanted_rows`` the same as data (`want_rows`).
- ``publish``: one line per output published out (`publish.lines`);
  ``publish_rows`` the same as data (`publish.rows`).
- ``desk_log``: the desk's last presses, newest first (`midi.DeskLog.lines`);
  ``desk_rows`` the same as data (`desk_log_rows`).
- ``vision``: Apple Vision's people trackers and the hardware it runs on
  (`vision`), None while no listed device has a people tracker.
- ``panel``: where the panel is drawn and, for a panel process the engine
  supervises, how it is (`panelwatch.Watch.read`: its ``mode``, ``state``,
  ``pid``, ``line`` and whether the line is a warning, ``bad``); None when
  the app handed over no watch. ``sources``: the same of each program that reads
  this computer's hardware, ``of`` what (`sourcewatch.Watches.read`). ``computers``: the others
  paired with this one, and the code shown (`computers.Computers.read`), or None.

`wants(surface, deck)` is what the loaded patch wants that this Mac
lacks, as the status line, the PRESET strip and OUTPUT say it: ``chip``, "2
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

The reloader, the watchdog, the frame-time ring, the render watch, the fade
and the panel watch are the app's, handed to the surface
(`Surface.reloader` …); a surface of one deck and no meta controller reads
the deck's own. Imports `devices`, `graphview`, `media.publish`, `pointer`, the
package's `media` (`handle`) and `refusal`; the watchers, renderers and the device registry are
duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import devices, graphview, hwload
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


def gpu_rows(fade: Any, renderer: Any) -> list[dict[str, Any]]:
    """`gpu_lines` as data, a dict per deck, the deck on air's first:
    ``deck`` its name ("deck 2"; "" with one deck), ``on_air``, ``ms`` its
    nodes' rolling medians in ms (`stats["gpu_ms"]`, in the renderer's
    order), ``note`` why it has none, ``draws`` (the deck off air: whether
    it drew this frame, a fade or the panel's backdrop) and ``errors``, what
    the deck off air's draws raised."""
    def row(r: Any, deck: str, on_air: bool, draws: bool = True,
            errors: tuple[str, ...] = ()) -> dict[str, Any]:
        st = _stats(r)
        return {"deck": deck, "on_air": on_air, "ms": dict(st.get("gpu_ms") or {}) if draws else {},
                "note": str(st.get("gpu_note") or ""), "draws": draws, "errors": list(errors)}

    if fade is None:
        return [row(renderer, "", True)]
    on_air = fade.on_air.renderer
    said = tuple(str(e) for e in (fade.error, fade.warm_error, getattr(on_air, "mix_error", ""))
                 if e)
    return [row(on_air, f"deck {deck_number(fade.decks, fade.on_air)}", True),
            row(fade.off_air.renderer, f"deck {deck_number(fade.decks, fade.off_air)}", False,
                bool(fade.drew or fade.previewed), said)]


def device_rows(registry: Any) -> list[dict[str, Any]]:
    """One dict per listed device (`DeviceRegistry.lines`): ``role``,
    ``kind``, ``words`` (the kind as the SYSTEM page names it,
    `devices.kind_words`), ``status`` (``connected``, ``lost``, ``off`` or ``error: …``),
    ``sources`` (how many), ``last``, and ``under``: for an analyzer, the
    role of the listed device it listens to (`AnalyzerDevice.source`), ""
    otherwise. In the registry's order, but an analyzer under a listed source
    stands right after that source, in its order; ``analyzer`` is True for
    every analyzer, one on the engine's own source (mic, file, mix) or on a
    source not listed included."""
    sources = {d.role: str(getattr(d, "source", "")) for d in getattr(registry, "devices", ())
               if getattr(d, "kind", "") == "analyzer"}
    rows = registry.lines()
    listed = {r[0] for r in rows}
    under: dict[str, list] = {}
    for r in rows:
        src = sources.get(r[0])
        if src is not None and src in listed and src not in sources:
            under.setdefault(src, []).append(r)

    def said(role, kind, status, n, last, src="") -> dict[str, Any]:
        return {"role": str(role), "kind": str(kind), "words": devices.kind_words(str(kind)),
                "status": str(status), "sources": int(n),
                "last": str(last or ""), "under": src, "analyzer": role in sources}

    out = []
    placed = {r[0] for rs in under.values() for r in rs}
    for r in rows:
        if r[0] in placed:
            continue
        out.append(said(*r))
        out += [said(*a, src=r[0]) for a in under.get(r[0], ())]
    return out


def device_lines(registry: Any, rows: list[dict[str, Any]] | None = None) -> list[str]:
    """One line per listed device, in `device_rows`' order (`rows`, when the
    caller has read them): ``role  ·  kind  ·  status  ·  n sources  ·
    last`` (the last part only when the device has one); an analyzer's line
    indented."""
    out = []
    for r in device_rows(registry) if rows is None else rows:
        n = r["sources"]
        line = (f"{ANALYZER_INDENT if r['analyzer'] else ''}{r['role']}  ·  {r['kind']}  ·  "
                f"{r['status']}  ·  {n} source{'' if n == 1 else 's'}")
        out.append(f"{line}  ·  {r['last']}" if r["last"] else line)
    return out


def want_rows(ws: Any) -> list[dict[str, Any]]:
    """One dict per wanted device that is not there (`devices.Want.lacking`):
    ``role``, ``state`` (``lost``, ``off`` or ``missing``), ``words`` (the
    state in words, `devices.STATE_WORDS`) and ``count`` ("6 controls")."""
    return [{"role": w.role, "state": w.state, "words": devices.STATE_WORDS[w.state],
             "count": w.count} for w in ws if w.lacking]


def desk_log_lines(midi: Any) -> list[str]:
    """The MIDI adapter's last twenty desk events, newest first
    (`midi.DeskLog.lines`); none with no adapter, or one from before a hot
    reload that has no log yet."""
    log = getattr(midi, "desk_log", None) if midi is not None else None
    return log.lines() if log is not None else []


def desk_log_rows(midi: Any) -> list[dict[str, str]]:
    """`desk_log_lines` as data, newest first: ``when``, ``control``,
    ``what`` and ``layer`` (`midi.DeskEvent`)."""
    log = getattr(midi, "desk_log", None) if midi is not None else None
    events = getattr(log, "events", None)
    if events is None:
        return []
    return [{"when": str(e.when), "control": str(e.control), "what": str(e.what),
             "layer": str(e.layer)} for e in reversed(events)]


def vision(registry: Any, sampler: Any = None) -> dict[str, Any] | None:
    """Each listed device's people tracker (`peopletrack.PeopleTracker`) as
    ``trackers``: ``role``, ``device`` (what Vision runs on, "" before its
    first picture), ``ms`` (its cost per picture), ``rate`` (pictures a
    second), ``wanted`` and ``said`` (why it finds nothing, or its error);
    and the hardware's last second (`hwload.Load`, asking `sampler`, the
    app's `hwload.SAMPLER` by default): ``ane_w``, ``gpu_w``, ``gpu_busy``
    (None where unknown) and ``load_said``. None while no listed device has
    a people tracker, and then the hardware is not sampled."""
    ts = [(str(d.role), d.people_tracker) for d in getattr(registry, "devices", ())
          if getattr(d, "people_tracker", None) is not None]
    if not ts:
        return None
    load = (sampler or hwload.SAMPLER).want()
    return {"trackers": [{"role": role, "device": str(pt.device or ""), "ms": float(pt.ms),
                          "rate": float(pt.rate), "wanted": bool(pt.wanted),
                          "said": str(pt.error or pt.said or "")} for role, pt in ts],
            "ane_w": load.ane_w, "gpu_w": load.gpu_w, "gpu_busy": load.gpu_busy,
            "load_said": load.said}


def frames(ring: Any) -> dict[str, Any] | None:
    """The frame-time ring's read (`FrameTimes.read`); None with no ring."""
    return None if ring is None else ring.read()


def midi_of(deck: Any, registry: Any) -> Any:
    """The desk whose log the page shows: the deck's own, else the first
    MIDI adapter the device registry has open."""
    if hasattr(deck, "midi"):
        return deck.midi
    find = getattr(registry, "adapter", None)
    return find("midi") if find is not None else None


def read(surface: Any, deck: Any) -> dict[str, Any]:  # DEBT: system-status-lines-unread
    """The SYSTEM page's status lines on `deck` (see the module)."""
    reloader = handle(surface, deck, "reloader")
    wd = handle(surface, deck, "watchdog")
    registry = surface._held(deck)[1]
    if not hasattr(registry, "lines"):     # a deck over a panel that holds no list
        registry = None
    table = getattr(getattr(deck, "router", None), "table", None)
    fade, renderer = handle(surface, deck, "fade"), getattr(deck, "renderer", None)
    ws = [] if registry is None or table is None else devices.wants(table, registry)
    slots = handle(surface, deck, "outputs")
    midi = midi_of(deck, registry)
    rows = None if registry is None else device_rows(registry)
    return {
        "reload": None if reloader is None else {
            "status": str(reloader.status or ""), "error": str(reloader.error or ""),
            "restart": str(reloader.restart or "")},
        "stall": None if wd is None else {"error": str(wd.error or ""),
                                          "line": str(wd.status() or ""),
                                          "stalls": int(getattr(wd, "stalls", 0) or 0)},
        "frames": frames(handle(surface, deck, "frames")),
        "gpu": gpu_lines(fade, renderer),
        "gpu_decks": gpu_rows(fade, renderer),
        "devices": None if registry is None else device_lines(registry, rows),
        "device_rows": rows,
        "listed": 0 if registry is None else len(registry),
        "wanted": devices.wanted_lines(ws),
        "wanted_rows": want_rows(ws),
        "publish": publish.lines(slots),
        "publish_rows": publish.rows(slots),
        "desk_log": desk_log_lines(midi),
        "desk_rows": desk_log_rows(midi),
        "vision": None if registry is None else vision(registry),
        "panel": _panel(handle(surface, deck, "panels")),
        "sources": _sources(handle(surface, deck, "source_watch")),
        "computers": None if (c := handle(surface, deck, "computers")) is None else c.read(),
    }


def _sources(watches: Any) -> list[dict[str, Any]]:
    return [] if watches is None else [{"of": w.words, **(_panel(w) or {})} for w in watches.all]


def _panel(watch: Any) -> dict[str, Any] | None:
    """The panel's line (`panelwatch.Watch.read`); None with no watch, or
    one that raises: the status read never takes the page down."""
    read = getattr(watch, "read", None)
    if read is None:
        return None
    try:
        return dict(read())
    except Exception as e:  # noqa: BLE001 — said as the line, never raised into the page
        return {"mode": "", "state": "", "pid": None, "line": f"panel watch: {type(e).__name__}: {e}"[:160],
                "bad": True}


def wants(surface: Any, deck: Any) -> dict[str, Any]:
    """What `deck`'s loaded patch wants that this Mac lacks (see the module)."""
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
