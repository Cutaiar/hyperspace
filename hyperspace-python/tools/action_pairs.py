"""An action log (`hyperspace.actionlog`) cut into stretches, described, and
exported as training pairs.

A **unit** is what one stretch may not be cut inside: a batch, a key, or
every batch of one drag. A **review** says where the stretches start (by the
``seq`` of their first unit) and, for each start, its words (``text``, one
request a line), whether it is left out (``discard``) and which of its
params are said as moves (``relative``):

    {"idle": 3.0, "starts": [1, 7], "stretches": {"7": {"text": "slower"}}}

A stretch's **changes** are each param's first before and last after, so a
drag, or a knob nudged back and forth, is one change, and what was put back
is none.

The commands a pair targets are joined by ``; ``, each ``set <param id>
<value>``: a continuous param 0–100 along its range (the taper's position,
what ``set`` by ``norm`` takes), or ``+N`` / ``-N`` on that scale; a choice
by name; ``on`` / ``off``. A stretch that did anything those cannot say
(a load, a button, a cable, a node) is kept in the log and left out of the
export."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hyperspace import actionlog

IDLE_S = 3.0          # a pause this long ends a stretch
TURN_S = 0.5          # a controller or a key still this long has finished its move
# verbs whose effect is all in the values they move
SAID_BY_VALUES = frozenset({"set", "nudge", "ramp", "cancel", "touch", "undo", "redo", "select"})
UNDO_KEYS = frozenset({"edit.undo", "edit.redo"})
# verbs that put another patch on the deck: a stretch of their own
LOADS = frozenset({"load", "step", "reset", "new", "patch_in"})
# …and the params that do, set or pressed: the bank's
LOADERS = ("preset.select", "preset.load.", "preset.next", "preset.prev", "preset.list.",
           "preset.home")


def units(records: list[dict]) -> list[dict]:
    """The log's units in order: each its ``seq`` (its first record's), the
    records, when it began and ended, the context it began in, whether a mark
    came just before it, and whether it put another patch up."""
    out: list[dict] = []
    params: dict[str, dict] = {}
    contexts: dict[Any, dict] = {}
    mark = False
    for rec in records:
        kind = rec.get("t")
        if kind == "context":
            params.update(rec.get("params") or {})
            contexts[deck_of(rec)] = rec
        elif kind == "mark":
            mark = True
        elif kind == "do":
            gesture = rec.get("gesture")
            last = out[-1] if out else None
            # a panel's drag says when it ends; a controller's does not
            if (gesture and last and not mark and last["gesture"] == gesture
                    and not is_load(rec) and not is_load(last["records"][-1])
                    and last["via"] == rec.get("via") and last["deck"] == deck_of(rec)
                    and (rec.get("via") == "panel" or rec["at"] - last["end"] <= TURN_S)):
                last["records"].append(rec)
                last["end"] = rec["at"]
            else:
                out.append({"seq": rec["seq"], "records": [rec], "at": rec["at"],
                            "end": rec["at"], "gesture": gesture, "via": rec.get("via"),
                            "context": contexts.get(deck_of(rec), {}), "deck": deck_of(rec),
                            "params": params, "mark": mark})
                mark = False
    for u in out:
        u["load"] = any(is_load(r) for r in u["records"])
        u["selects"] = {c["verb"] for r in u["records"] for c in r["commands"]} == {"select"}
    return out


def is_load(rec: dict) -> bool:
    """Did this record put another patch up? A key or a controller that changed
    a deck's patch or graph did, whatever it wrote."""
    return (any(c["verb"] in LOADS or c["id"].startswith(LOADERS) for c in rec["commands"])
            or bool(rec.get("reshaped")) and rec.get("via") != "panel")


def deck_of(rec: dict) -> Any:
    """Which deck a record is about."""
    return rec.get("deck_n") or rec.get("deck")


def starts(us: list[dict], idle: float = IDLE_S) -> list[int]:
    """Where stretches start when nobody has said: at a mark, after a pause
    of `idle` seconds, on each side of a load, and where the deck changes. No pause cuts a selection
    from what is done to it."""
    out = []
    for i, u in enumerate(us):
        prev = us[i - 1] if i else None
        paused = prev is not None and not prev["selects"] and u["at"] - prev["end"] > idle
        if (prev is None or u["mark"] or u["load"] or prev["load"] or paused
                or u["deck"] != prev["deck"]):
            out.append(u["seq"])
    return out


def net(us: list[dict]) -> dict[str, list]:
    """Each param these units moved, ``[first before, last after]``."""
    out: dict[str, list] = {}
    for u in us:
        for r in u["records"]:
            for pid, (before, after) in r.get("changes", {}).items():
                out[pid] = [out[pid][0] if pid in out else before, after]
    return out


def scale(entry: list) -> int | None:
    """A param's ``[norm, value]`` on 0–100."""
    return None if entry[0] is None else round(entry[0] * 100)


def said(pid: str, kind: str, before: list, after: list, relative: bool) -> str | None:
    """One change as a command, or None where it says nothing: no move on
    the scale, or a kind the language has no word for."""
    if kind == "continuous":
        was, now = scale(before), scale(after)
        if now is None or was == now:
            return None
        if relative and was is not None:
            return f"set {pid} {now - was:+d}"
        return f"set {pid} {now}"
    if before[1] == after[1]:
        return None
    if kind == "toggle":
        return f"set {pid} {'on' if after[1] else 'off'}"
    if kind == "enum":
        return f"set {pid} {after[1]}"
    return None


def blockers(us: list[dict]) -> list[str]:
    """What these units did that ``set`` cannot say, in words."""
    out: list[str] = []
    if len({u["deck"] for u in us}) > 1:
        out.append("two decks in one stretch")
    for u in us:
        for r in u["records"]:
            for c in r["commands"]:
                verb, pid = c["verb"], c["id"]
                if pid.startswith(LOADERS):
                    out.append("loads a patch from the bank")
                elif verb not in SAID_BY_VALUES and not (verb == "press" and pid in UNDO_KEYS):
                    out.append(f"{verb} {pid}".strip())
            if r.get("reshaped"):
                out.append("changes the patch or its graph")
            if r.get("failed"):
                out.append("a command failed")
            for pid in r.get("changes", {}):
                if u["params"].get(pid, {}).get("kind") == "text":
                    out.append(f"types into {pid}")
    return list(dict.fromkeys(out))


def words(unit: dict) -> str:
    """One unit in a line, for the person reviewing."""
    out = []
    moved = net([unit])
    for pid, (before, after) in moved.items():
        out.append(f"{pid} {_shown(before)} → {_shown(after)}")
    if not out or blockers([unit]):
        first = unit["records"][0]["commands"]
        out.insert(0, "; ".join(f"{c['verb']} {c['id']}".strip() for c in first))
    if len(out) > 4:
        out = [*out[:3], f"and {len(out) - 3} more"]
    return " · ".join(out)


def _shown(entry: list) -> str:
    norm, value = entry
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, str):
        return value
    return "?" if norm is None else str(round(norm * 100))


def stretches(us: list[dict], review: dict) -> list[dict]:
    """The units as the review cuts them."""
    cuts = set(review.get("starts") or ())
    groups: list[list[dict]] = []
    for u in us:
        if not groups or u["seq"] in cuts:
            groups.append([])
        groups[-1].append(u)
    out = []
    for group in groups:
        start = group[0]["seq"]
        notes = review.get("stretches", {}).get(str(start), {})
        relative = set(notes.get("relative") or ())
        params = group[0]["params"]
        changes, commands = [], []
        for pid, (before, after) in net(group).items():
            kind = params.get(pid, {}).get("kind", "")
            line = said(pid, kind, before, after, pid in relative)
            if line is None:
                continue
            commands.append(line)
            changes.append({"id": pid, "label": params.get(pid, {}).get("label", pid),
                            "kind": kind, "before": _shown(before), "after": _shown(after),
                            "relative": pid in relative, "command": line})
        context = group[0]["context"]
        out.append({
            "start": start, "at": group[0]["at"],
            "seconds": round(group[-1]["end"] - group[0]["at"], 1),
            "patch": context.get("patch"), "deck": context.get("deck"),
            "units": [{"seq": u["seq"], "at": u["at"], "via": u["via"], "words": words(u)}
                      for u in group],
            "changes": changes, "commands": "; ".join(commands), "blockers": blockers(group),
            "text": notes.get("text", ""), "discard": bool(notes.get("discard")),
        })
    return out


def _selected(us: list[dict], start: int) -> str | None:
    """The node selected as the stretch from `start` began."""
    node = None
    for u in us:
        for r in u["records"]:
            for c in r["commands"]:
                if c["verb"] == "select":
                    node = c["id"] or None
        if u["seq"] >= start:
            break
    return node


def pairs(path: Path, review: dict | None = None) -> tuple[list[dict], dict[str, int]]:
    """The training pairs of the log at `path` under its `review`, and how
    many described stretches were left out, by why. A stretch gives a pair
    for each line of its text."""
    us = units(actionlog.read(path))
    review = load_review(path, us) if review is None else review
    out: list[dict] = []
    left = {"not sayable": 0, "no change": 0}
    for s in stretches(us, review):
        requests = [line.strip() for line in s["text"].splitlines() if line.strip()]
        if s["discard"] or not requests:
            continue
        if s["blockers"]:
            left["not sayable"] += 1
            continue
        if not s["commands"]:
            left["no change"] += 1
            continue
        moved = net([u for u in us if u["seq"] in {x["seq"] for x in s["units"]}])
        before = {c["id"]: c["before"] for c in s["changes"] if c["id"] in moved}
        for request in requests:
            out.append({"request": request, "commands": s["commands"], "patch": s["patch"],
                        "selected": _selected(us, s["start"]), "before": before,
                        "recording": path.name, "stretch": s["start"]})
    return out, left


def review_path(path: Path) -> Path:
    return path.with_name(path.stem + ".review.json")


def load_review(path: Path, us: list[dict]) -> dict[str, Any]:
    """The log's saved review, or a new one cut at `starts`. A unit logged
    since the review was saved is cut as a new one would be."""
    try:
        got = json.loads(review_path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"idle": IDLE_S, "starts": starts(us), "stretches": {}, "seen": _last(us)}
    later = [s for s in starts(us, got.get("idle", IDLE_S)) if s > got.get("seen", _last(us))]
    return {**got, "starts": sorted(set(got.get("starts", [])) | set(later)), "seen": _last(us)}


def _last(us: list[dict]) -> int:
    return us[-1]["seq"] if us else 0


def save_review(path: Path, review: dict) -> None:
    target = review_path(path)
    part = target.with_name(target.name + ".part")
    part.write_text(json.dumps(review, indent=1), encoding="utf-8")
    part.replace(target)
