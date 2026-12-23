"""``hyperspace probe``: what a person reads off the screen, read from the running
engine as JSON, so an agent or a script need not ask anyone to read a number
out.

    hyperspace probe frames [--seconds 10]   # frame time, now and over the last seconds: the engine's, each panel's
    hyperspace probe panels                  # each panel process's frames, their parts, its hitches, its stalest read
    hyperspace probe passes [--top 10]       # GPU ms of each render node, as SYSTEM lists them
    hyperspace probe state                   # decks' patches, devices, desk, undo depth, people, levels
    hyperspace probe stages                  # each frame stage against its budget, the hitches (`gpu`)
    hyperspace probe activity [--seconds 5]  # params whose base moved, and desk presses, in a window
    hyperspace probe sample [--panel | --pid N]   # where the main thread spends its time (`probe_sample`)

Each is a read-only client of the engine as its owner, in the panel's role (as
`cli`'s verbs are): the reads are the SYSTEM page's own (`surface.seen`, and the
``status`` and ``costs`` reads), so nothing is measured again here. ``frames``
and ``passes`` cost the frame what SYSTEM's cards cost it: one ``read`` request,
inside the control server's reading time (`wire.server.READS_MS`). An engine
that does not list the ``probe`` read (an older build) is asked by ``status``
instead, which answers the same frames and passes and less of the state; what
it cannot say is listed under ``missing``. ``activity`` takes two snapshots, as
a client's hello does.

**Engine or panel.** The engine's loop and a panel process's are two loops: one
runs at 60 Hz while the other is frozen. ``frames`` answers the engine's numbers
at the top (``of`` says so) and a row per panel process under ``panels``;
``stages``, ``passes`` and ``sample`` without ``--panel`` are the engine's alone.
A panel's row is what it last said of itself (`frametimes.PanelFrames.report`,
sent every second, the ``panel_frames`` op) and ``heard_s``, how long ago the
engine heard it. A panel stuck inside a frame says nothing, so past `SILENT_S`
its row says that and keeps its last numbers apart, under ``last``. ``said``
lists what is wrong in words, and is empty when nothing is. A panel drawn in the
engine's own process has no row: its time is the ``panel`` stage of ``stages``,
and such an app is reached only when it was started with ``--engine``.

The engine's frame times are the control loop's whole frames, from one pass of its loop
to the next, as SYSTEM's frame-time card keeps them: they include whatever the
loop waits on (the swap, the display's refresh), so a loop held to 60 Hz reads
16.7 ms with nothing wrong. The GPU times are each node's median over the last
60 frames. No CPU time is kept per pass.

A leaf of the standard library and `frametimes`, itself one (`daemon` and the
wire client's file through `cli`): it imports nothing of the engine's."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from .frametimes import FROZE_MS, SPAN_S, numbers

TOP = 10
SILENT_S = 3.0         # a panel says its frames each second; nothing for this long is said
STALE_S = 2.0          # a panel read with no fresh answer for this long is said
CLI = "cli"            # the client name this command line's own sessions say hello as (`cli.NAME`)
OLDER = "this engine keeps no panel's frame times: it is an older build"
NO_PANEL = "no panel process is connected"
IN_ENGINE = ("the panel is drawn in the engine's own process: its time is the `panel` stage of "
             "`hyperspace probe stages`")
SILENT = ("nothing heard for {s:.0f} s: the panel is stuck inside a frame, or gone; `last` is what it "
          "said before (`hyperspace probe sample --panel` says where it is)")
NEVER = "it has never said its frame times: an older build, or no panel"
STATUS_READS = [["status", [], {}], ["decks", [], {}], ["undo_said", [], {}], ["lines", [], {}],
                ["alerts", [], {}], ["analyzers", [], {}]]


class ProbeError(Exception):
    """A probe that could not be answered; the words say why."""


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
    `frametimes.numbers` (``loop_hz`` is SYSTEM's Rate). The ring keeps `SPAN_S`; a
    longer ask is answered with that and says so in ``note``."""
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
    out = numbers(take)
    if seconds > SPAN_S:
        out["note"] = f"the ring keeps the last {SPAN_S:g} s; asked {seconds:g}"
    return out


def frames(eng: Any, seconds: float = SPAN_S) -> dict[str, Any]:
    """``probe frames``: `frame_summary` of the engine's ring, over the last `seconds`,
    ``of`` the engine, and ``panels``, each panel process's row (`panels`) with its
    worst hitch and no table of parts."""
    got = _parts(eng, ["frames"])
    ring = got["frames"] if got is not None else asked(eng, [["status", [], {}]])[0].get("frames")
    return {"of": "engine", **frame_summary(ring, seconds), "panels": [_brief(r) for r in panels(eng)["panels"]]}


def _brief(row: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in row.items() if k not in ("parts", "hitches", "last")}
    if row.get("hitches"):
        out["worst_hitch"] = {k: row["hitches"][0][k] for k in ("ms", "ago_s", "part")}
    if "last" in row:
        out["last"] = _brief(row["last"])
    return out


# ---- the panels ----

def panels(eng: Any) -> dict[str, Any]:
    """``probe panels``: ``panels``, a row per panel process (`panel_row`); ``process``,
    how the panel this engine supervises is, in the engine's words; and ``note`` when
    there is no row to give, saying why."""
    out: dict[str, Any] = {"panels": []}
    watch: dict[str, Any] = {}
    try:
        watch = eng.ask({"op": "panel"})["panel"]
        out["process"] = watch.get("line", "")
    except Exception as e:  # noqa: BLE001 — an engine that supervises none refuses
        out["process"] = str(getattr(e, "words", e))
    if "panel_frames" not in (getattr(eng, "welcome", None) or {}).get("ops", ()):
        return {**out, "note": OLDER}
    try:
        got = eng.ask({"op": "panel_frames"})["panel_frames"]
    except Exception as e:  # noqa: BLE001 — the wire's EngineError, said as the probe's
        raise ProbeError(f"the engine did not say its panels: {getattr(e, 'words', e)}") from None
    out["panels"] = [panel_row(r) for r in got
                     if r.get("said") is not None or str(r.get("client", "")).split(".")[0] != CLI]
    if not out["panels"]:
        out["note"] = IN_ENGINE if watch.get("mode") == "here" else NO_PANEL
    return out


def panel_row(heard: dict[str, Any]) -> dict[str, Any]:
    """One panel process as a row, of what the engine `heard` of it (``client``,
    ``heard_s``, ``said``: its last report, None for none): ``of`` (``panel``), its
    ``panel`` (its session's id), ``pid``, ``heard_s``, ``said`` (what is wrong, in
    words; empty when nothing is), then its report's own keys: `frametimes.numbers`,
    ``parts``, ``hitches`` and ``stalest`` (the ``read`` longest without a fresh
    answer and its ``age_s``; None where the panel keeps no ages). Past `SILENT_S`
    the report is under ``last`` instead."""
    rep, age = heard.get("said"), float(heard.get("heard_s") or 0.0)
    row: dict[str, Any] = {"of": "panel", "panel": heard.get("client", ""), "pid": (rep or {}).get("pid"),
                           "heard_s": None if rep is None else round(age, 1), "said": []}
    if rep is None:
        row["said"].append(NEVER)
        return row
    nums = {k: v for k, v in rep.items() if k != "pid"}
    if age > SILENT_S:
        return {**row, "said": [SILENT.format(s=age)], "last": nums}
    froze = [h for h in nums.get("hitches") or [] if h["ms"] > FROZE_MS and h["ago_s"] <= SPAN_S]
    if froze:
        h = froze[0]
        why = (f" (there, its thread's CPU {h['cpu_ms']:.0f} ms and {h['preempted']} forced switches"
               f"{'' if h.get('preempted_of') == 'thread' else ' of the process'}; load {h['load']:.1f})"
               if "cpu_ms" in h else "")
        row["said"].append(f"froze: a frame of {h['ms']:.0f} ms, {h['ago_s']:.0f} s ago, "
                           f"most of it in {h['part']}{why}")
    stalest = nums.get("stalest")
    if stalest and stalest["age_s"] > STALE_S:
        row["said"].append(f"stale: its read {stalest['read']} has had no fresh answer for "
                           f"{stalest['age_s']:.0f} s")
    return {**row, **nums}


def panel_pid(eng: Any, which: str = "") -> int:
    """The pid of the panel process whose session is `which`, or with none named the
    one the engine supervises, else the only one there is; `ProbeError` in words when
    that names none or several."""
    rows = [r for r in panels(eng)["panels"] if r["pid"]]
    if which:
        rows = [r for r in rows if r["panel"] == which]
    elif len(rows) != 1:
        try:
            mine = eng.ask({"op": "panel"})["panel"].get("pid")
        except Exception:  # noqa: BLE001 — an engine that supervises none
            mine = None
        if mine:
            return int(mine)
    if len(rows) == 1:
        return int(rows[0]["pid"])
    if not rows:
        raise ProbeError(f"no panel {which!r} has said its pid: pass --pid" if which
                         else "no panel process has said its pid: pass --pid")
    raise ProbeError("several panels run, name one with --panel: " + ", ".join(r["panel"] for r in rows))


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
