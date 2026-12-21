"""``hyperspace probe``: what a person reads off the screen, read from the running
engine as JSON, so an agent or a script need not ask anyone to read a number
out.

    hyperspace probe frames [--seconds 10]   # frame time, now and over the last seconds
    hyperspace probe passes [--top 10]       # GPU ms of each render node, as SYSTEM lists them
    hyperspace probe state                   # decks' patches, devices, desk, undo depth, people, levels
    hyperspace probe stages                  # each frame stage against its budget, the hitches (`gpu`)
    hyperspace probe activity [--seconds 5]  # params whose base moved, and desk presses, in a window
    hyperspace probe sample [--pid N]        # where the frame thread spends its time (`probe_sample`)

Each is a read-only client of the engine as its owner, in the panel's role (as
`cli`'s verbs are): the reads are the SYSTEM page's own (`surface.seen`, and the
``status`` and ``costs`` reads), so nothing is measured again here. ``frames``
and ``passes`` cost the frame what SYSTEM's cards cost it: one ``read`` request,
inside the control server's reading time (`wire.server.READS_MS`). An engine
that does not list the ``probe`` read (an older build) is asked by ``status``
instead, which answers the same frames and passes and less of the state; what
it cannot say is listed under ``missing``. ``activity`` takes two snapshots, as
a client's hello does.

The frame times are the control loop's whole frames, from one pass of its loop
to the next, as SYSTEM's frame-time card keeps them: they include whatever the
loop waits on (the swap, the display's refresh), so a loop held to 60 Hz reads
16.7 ms with nothing wrong. The GPU times are each node's median over the last
60 frames. No CPU time is kept per pass.

A leaf of the standard library (`daemon` and the wire client's file through
`cli`): it imports nothing of the engine's."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from typing import Any

SPAN_S = 10.0                  # the ring's span: `frametimes.SPAN_S`
OVER_MS = (16.7, 20.0, 33.4)   # a frame over each is counted: 60 fps's budget, 50, 30
TOP = 10
STATUS_READS = [["status", [], {}], ["decks", [], {}], ["undo_said", [], {}], ["lines", [], {}],
                ["alerts", [], {}], ["analyzers", [], {}]]


class ProbeError(Exception):
    """A probe that could not be answered; the words say why."""


def percentile(sorted_ms: list[float], q: float) -> float:
    """The nearest-rank `q` (0 to 1) of a sorted list; 0.0 for an empty one."""
    if not sorted_ms:
        return 0.0
    return sorted_ms[min(len(sorted_ms) - 1, max(0, math.ceil(q * len(sorted_ms)) - 1))]


def asked(eng: Any, reads: list[list[Any]]) -> list[Any]:
    """`reads` ([name, args, kwargs] each) answered by the engine, one value each;
    a refusal raises `ProbeError` in the engine's words."""
    try:
        got = eng.ask({"op": "read", "reads": reads})
    except Exception as e:  # noqa: BLE001 — the wire's EngineError, said as the probe's
        raise ProbeError(f"the engine did not answer the read: {getattr(e, 'words', e)}") from None
    out = []
    for name, one in zip((r[0] for r in reads), got.get("read") or [], strict=False):
        if "r" in one:
            raise ProbeError(f"{name} refused ({one['r'].get('code')}): {one['r'].get('words')}")
        out.append(one.get("v"))
    return out


def has_probe(eng: Any) -> bool:
    """Does the engine list the ``probe`` read in its welcome?"""
    return "probe" in (getattr(eng, "welcome", None) or {}).get("reads", ())


def _parts(eng: Any, parts: list[str]) -> dict[str, Any] | None:
    """The `parts` of ``probe``'s read, None when the engine has no such read."""
    if not has_probe(eng):  # DEBT: probe-old-engine-by-status
        return None
    return asked(eng, [["probe", [], {"parts": parts}]])[0]


# ---- frames ----

def frame_summary(ring: dict[str, Any] | None, seconds: float) -> dict[str, Any]:
    """The frame times of the last `seconds` of a ring read (`FrameTimes.read`) as
    numbers: ``current_ms`` (the newest frame), ``mean_ms``, ``p50_ms``,
    ``p99_ms``, ``max_ms``, ``count``, ``over`` (frames over each of `OVER_MS`),
    ``window_s`` (what they cover) and ``loop_hz`` (1000 / the mean, SYSTEM's
    Rate). The ring keeps `SPAN_S`; a longer ask is answered with that and says so
    in ``note``."""
    ms = list((ring or {}).get("ms") or [])
    if not ms:
        return {"count": 0, "note": "no frames recorded yet" if ring else "the engine keeps no frame times"}
    take: list[float] = []
    total = 0.0
    for x in reversed(ms):
        if total >= seconds * 1000.0:
            break
        take.append(x)
        total += x
    take.reverse()
    s = sorted(take)
    mean = sum(take) / len(take)
    out = {
        "current_ms": round(take[-1], 3), "mean_ms": round(mean, 3),
        "p50_ms": round(percentile(s, 0.50), 3), "p99_ms": round(percentile(s, 0.99), 3),
        "max_ms": round(s[-1], 3), "count": len(take),
        "over": {f"{lim:g}": sum(1 for x in take if x > lim) for lim in OVER_MS},
        "window_s": round(total / 1000.0, 3), "loop_hz": round(1000.0 / mean, 2) if mean > 0 else 0.0,
    }
    if seconds > SPAN_S:
        out["note"] = f"the ring keeps the last {SPAN_S:g} s; asked {seconds:g}"
    return out


def frames(eng: Any, seconds: float = SPAN_S) -> dict[str, Any]:
    """``probe frames``: `frame_summary` of the engine's ring, over the last `seconds`."""
    got = _parts(eng, ["frames"])
    ring = got["frames"] if got is not None else asked(eng, [["status", [], {}]])[0].get("frames")
    return frame_summary(ring, seconds)


# ---- passes ----

def pass_summary(rows: list[dict[str, Any]], owner: dict[str, str], top: int,
                 budget_ms: float = 1000.0 / 60.0) -> dict[str, Any]:
    """The GPU rows (`status.gpu_rows`) as ``decks``: each its ``deck``, ``on_air``,
    ``total_ms`` (the nodes' medians summed, what SYSTEM's card shows), ``share``
    (of one 60 fps frame), ``nodes`` (the `top` dearest, ``name`` and ``ms``,
    dearest first), ``timed`` (how many nodes have a time), ``note`` and
    ``errors``; ``owner`` says which node a pass timed under its own name belongs to."""
    decks = []
    for r in rows:
        ms = {k: float(v) for k, v in (r.get("ms") or {}).items()}
        total = sum(ms.values())
        nodes = sorted(ms.items(), key=lambda kv: kv[1], reverse=True)[:max(top, 0)]
        decks.append({"deck": r.get("deck", ""), "on_air": bool(r.get("on_air")),
                      "total_ms": round(total, 3), "share": round(total / budget_ms, 3),
                      "nodes": [{"name": k, "ms": round(v, 3)} for k, v in nodes], "timed": len(ms),
                      "note": r.get("note", ""), "draws": r.get("draws", True),
                      "errors": list(r.get("errors") or [])})
    return {"decks": decks, "owner": dict(owner), "kind": "gpu_ms_median_of_last_60_frames"}


def stages(eng: Any) -> dict[str, Any]:
    """``probe stages``: the GPU layer's accounting of the engine's frames
    (`surface.seen`'s ``stages``): each stage against its budget, the
    pressure, the newest hitches, the deferred work. An engine with no such
    read, or no layer, says so in ``note``."""
    try:
        got = _parts(eng, ["stages"])
    except ProbeError:          # an engine whose probe has no stages part
        got = None
    if got is None or got.get("stages") is None:
        return {"note": "the engine keeps no stages"}
    return got["stages"]


def passes(eng: Any, top: int = TOP) -> dict[str, Any]:
    """``probe passes``: `pass_summary` of every deck's nodes."""
    got = _parts(eng, ["passes"])
    if got is not None:
        return pass_summary(got["passes"]["decks"], got["passes"]["owner"], top)
    st, cost = asked(eng, [["status", [], {}], ["costs", [], {}]])
    return pass_summary(st.get("gpu_decks") or [], (cost or {}).get("owner") or {}, top)


# ---- state ----

def wall_age(when: str, now: str) -> float | None:
    """Seconds from wall clock `when` to `now`, both HH:MM:SS (a day's wrap taken as
    one); None for a time that does not read."""
    try:
        a = sum(int(x) * k for x, k in zip(when.split(":"), (3600, 60, 1), strict=True))
        b = sum(int(x) * k for x, k in zip(now.split(":"), (3600, 60, 1), strict=True))
    except ValueError:
        return None
    return float((b - a) % 86400)


def state(eng: Any) -> dict[str, Any]:
    """``probe state``: what the owner reads by eye. ``decks`` (name, on air, the patch
    each last loaded or saved), ``devices``, ``desk`` (the last presses, newest
    first, each with ``age_s``), ``undo`` (steps each stack holds), ``footer`` (what
    the undo line says), ``lines`` (the library's warnings, errors and status),
    ``alerts``, ``people`` and ``analyzers`` (levels 0 to 1). ``missing`` names what
    an engine without the ``probe`` read cannot say."""
    got = _parts(eng, ["state"])
    missing: list[str] = []
    if got is not None:
        st = got["state"]
        rest = asked(eng, [["undo_said", [], {}], ["lines", [], {}], ["alerts", [], {}]])
        said, lines, alerts = rest
    else:
        status, decks, said, lines, alerts, listed = asked(eng, STATUS_READS)
        patch = _snapshot_patch(eng)
        st = {"decks": [{"deck": f"deck {i}", "on_air": bool(d.get("on_air")), "yours": bool(d.get("yours")),
                         "patch": patch if d.get("yours") else None}
                        for i, d in enumerate((decks or {}).get("decks") or [], 1)],
              "devices": status.get("device_rows") or [],
              "desk": {"rows": status.get("desk_rows") or [], "wall": time.strftime("%H:%M:%S")},
              "undo": None,
              "people": [{"role": t["role"], "found": None, "rate": t["rate"], "said": t["said"]}
                         for t in ((status.get("vision") or {}).get("trackers") or [])],
              "analyzers": [{"id": a["id"], "label": a["label"], "levels": None} for a in listed or []]}
        missing = ["undo depth", "the patch of the deck not yours", "people found", "analyzer levels"]
    wall = st["desk"]["wall"]
    desk = [{**r, "age_s": wall_age(r.get("when", ""), wall)} for r in st["desk"]["rows"]]
    out = {"decks": st["decks"], "devices": st["devices"], "desk": desk, "undo": st["undo"],
           "footer": (said or {}).get("status", ""), "lines": lines, "alerts": alerts,
           "people": st["people"], "analyzers": st["analyzers"]}
    if missing:
        out["missing"] = missing
    return out


def _snapshot_patch(eng: Any) -> Any:
    try:
        return eng.snapshot().get("patch")
    except Exception:  # noqa: BLE001 — a snapshot refused busy leaves the patch unsaid
        return None


# ---- activity ----

def _bases(snap: dict[str, Any]) -> dict[str, Any]:
    cols = snap["values"]["columns"]
    i_id, i_base = cols.index("id"), cols.index("base")
    return {row[i_id]: row[i_base] for row in snap["values"]["rows"]}


def activity(eng: Any, seconds: float = 5.0, sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """``probe activity``: after `seconds`, the params whose base moved (a hand on a
    control, a route's write, a load: what a modulation riding on it does not
    count) with ``from`` and ``to``, and the desk's presses in the window, each
    with its ``age_s`` at the end. Two snapshots a client's hello makes too, one
    at each end."""
    try:
        before = _bases(eng.snapshot())
        sleep(seconds)
        after_snap = eng.snapshot()
    except Exception as e:  # noqa: BLE001 — the wire's EngineError, said as the probe's
        raise ProbeError(f"the engine did not give a snapshot: {getattr(e, 'words', e)}") from None
    after = _bases(after_snap)
    moved = [{"id": k, "from": before[k], "to": v} for k, v in sorted(after.items())
             if k in before and before[k] != v]
    st = _parts(eng, ["state"])
    if st is not None:
        wall, rows = st["state"]["desk"]["wall"], st["state"]["desk"]["rows"]
    else:      # an engine without `probe`: its desk log, its clock being this Mac's
        wall, rows = time.strftime("%H:%M:%S"), asked(eng, [["status", [], {}]])[0].get("desk_rows") or []
    desk = [{**r, "age_s": age} for r in rows
            if (age := wall_age(r.get("when", ""), wall)) is not None and age <= seconds]
    return {"seconds": seconds, "params_moved": moved, "desk": desk, "patch": after_snap.get("patch"),
            "new_params": len(set(after) - set(before)), "gone_params": len(set(before) - set(after))}
