"""Rekordbox's window read through the macOS Accessibility API.

Rekordbox is a JUCE app whose accessibility tree holds the text it draws:
each deck's title, BPM, tempo percent, elapsed and remaining time. `AX` reads
the tree, `build_layout` finds each deck's fields in a flat walk, `Reader`
polls them and `deck_state` parses one deck's numbers.

Read only: no AX action, no value set, no keystroke, no click, no focus change.
The walk is flat and hundreds of elements wide, and each read is a round trip
that Rekordbox's main thread answers, so none of it belongs on the frame thread.
``AXHelp`` (the tooltip, in English) is the locator where there is one; deck
positions are not used, since deck 2's elements report deck 1's.
"""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass, field

PROCESS = "rekordbox"
WALK_ATTRS = ["AXRole", "AXTitle", "AXValue", "AXHelp", "AXSize", "AXChildren"]
K_AX_ERROR_INVALID_ELEMENT = -25202
K_AX_ERROR_CANNOT_COMPLETE = -25204
K_AX_ERROR_NO_VALUE = -25212


def ax():
    """The ApplicationServices module (macOS, pyobjc); ImportError where there is none."""
    import ApplicationServices  # type: ignore[import-not-found]
    return ApplicationServices


def rekordbox_pid() -> int | None:
    """Rekordbox's process id, or None while it is not running."""
    out = subprocess.run(["pgrep", "-x", PROCESS], capture_output=True, text=True,
                         check=False).stdout.split()
    return int(out[0]) if out else None


@dataclass
class Node:
    """One element of the window, flattened in pre-order."""
    index: int                    # position in the flat pre-order list
    path: tuple                   # child indices from the window
    role: str | None
    title: str | None
    value: str | None
    help: str | None              # first line of AXHelp (Rekordbox's tooltip)
    size: tuple | None            # (w, h) points
    ref: object = field(repr=False, default=None)

    def sig(self) -> dict:
        return {"index": self.index, "path": list(self.path), "role": self.role,
                "title": self.title, "value": self.value, "help": self.help,
                "size": list(self.size) if self.size else None}


class AX:
    """Read-only access to one process's accessibility tree."""

    def __init__(self, pid: int):
        self.AS = ax()
        self.pid = pid
        self.trusted = bool(self.AS.AXIsProcessTrusted())
        self.app = self.AS.AXUIElementCreateApplication(pid)
        from CoreFoundation import CFEqual, CFGetTypeID  # type: ignore[import-not-found]
        self._typeid, self.equal = CFGetTypeID, CFEqual
        self._axvalue_typeid = self.AS.AXValueGetTypeID()

    def get(self, el, attr):
        """(error, value) of one attribute; value None on error."""
        err, v = self.AS.AXUIElementCopyAttributeValue(el, attr, None)
        return err, (v if err == 0 else None)

    def value(self, el):
        """(error, AXValue as text). A button with no value reads ('', no-value error)."""
        err, v = self.AS.AXUIElementCopyAttributeValue(el, "AXValue", None)
        if err == 0:
            return 0, _text(v)
        return err, None

    def many(self, el, attrs):
        """Several attributes in one call; an attribute it lacks comes back None."""
        err, vals = self.AS.AXUIElementCopyMultipleAttributeValues(el, attrs, 0, None)
        if err != 0 or vals is None:
            return err, [None] * len(attrs)
        return 0, [self._clean(v) for v in vals]

    def _clean(self, v):
        if v is not None and self._typeid(v) == self._axvalue_typeid:
            t = self.AS.AXValueGetType(v)
            if t == self.AS.kAXValueAXErrorType:
                return None
            if t == self.AS.kAXValueCGSizeType:
                ok, s = self.AS.AXValueGetValue(v, t, None)
                return (round(s.width), round(s.height)) if ok else None
            if t == self.AS.kAXValueCGPointType:
                ok, p = self.AS.AXValueGetValue(v, t, None)
                return (round(p.x), round(p.y)) if ok else None
        return v

    def window(self):
        """Rekordbox's main window: the largest AXWindow titled 'rekordbox'.

        Raises `WindowGone` when the application lists no AXWindow at all.
        Rekordbox can be in that state with its window on screen: the
        application then reports itself as its own window and child, so a
        walk from it would never end.
        """
        err, wins = self.get(self.app, "AXWindows")
        if err or not wins:
            raise WindowGone(f"no windows (AX error {err}); is Accessibility allowed?")
        best, area = None, -1
        roles = []
        for w in wins:
            _, (role, title, size) = self.many(w, ["AXRole", "AXTitle", "AXSize"])
            roles.append(_text(role))
            if role != "AXWindow":
                continue
            a = size[0] * size[1] if size else 0
            if (_text(title) or "").lower().startswith("rekordbox") and a > area:
                best, area = w, a
        if best is None:
            raise WindowGone(
                f"Rekordbox lists no AXWindow (its windows report roles {roles}). Its "
                "accessibility tree has lost the main window; a dialog or menu left open, "
                "or Rekordbox's own state, can do this. Close any dialog in Rekordbox and run again.")
        return best

    def walk(self, max_depth=48) -> list[Node]:
        """Every element under the main window, pre-order, one IPC per element.
        An element that is the application, or deeper than `max_depth`, is not entered."""
        nodes: list[Node] = []

        def visit(el, path):
            _, (role, title, val, hlp, size, kids) = self.many(el, WALK_ATTRS)
            nodes.append(Node(len(nodes), path, _text(role), _text(title), _text(val),
                              (_text(hlp) or "").split("\n")[0] or None, size, el))
            if role == "AXApplication" or len(path) >= max_depth:
                return
            for i, k in enumerate(kids or ()):
                visit(k, path + (i,))

        visit(self.window(), ())
        return nodes


class WindowGone(RuntimeError):
    """Rekordbox's accessibility tree shows no main window."""


def _text(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "1" if v else "0"
    return str(v)


# ---------------------------------------------------------------- layout

DECK_TEXT = ("title", "info_0", "info_1", "key", "remaining", "remaining_tenths",
             "elapsed", "elapsed_tenths", "bpm", "tempo", "tempo_range")
DECK_BUTTONS = ("beat_sync", "key_sync", "master", "play", "master_tempo", "tempo_mode", "quantize")
HELP = {  # first line of Rekordbox's tooltip → field
    "Key:": "key", "Beat Sync:": "beat_sync", "Key Sync:": "key_sync",
    "Sync Master:": "master", "PLAY/PAUSE:": "play", "Master Tempo:": "master_tempo",
    "Switch ABSOLUTE / RELATIVE / INTERNAL mode.": "tempo_mode", "Quantize:": "quantize",
}
GLOBAL_HELP = {
    "CROSSFADER:": "crossfader", "Channel Fader:": "channel_fader",
    "CROSSFADER Assign button:": "xfader_assign", "Trim knob:": "trim",
    "Enable/disable Ableton Link.": "link", "Sampler BPM:": "sampler_bpm",
    "Change layout:": "layout",
}
LOCATORS = {
    "title": "AXStaticText, height 16–20, width ≥ 300, the nearest such before a 'Key:' text",
    "header block": "from the title to the deck's 'Sync Master:' button (else the next '%')",
    "info_*": "AXStaticTexts with no tooltip between the title and the 'Key:' text, in order",
    "key": "AXStaticText whose AXHelp starts 'Key:'",
    "remaining": "after 'Key Sync:', the AXStaticText whose value looks like '-MM:SS'",
    "remaining_tenths": "the AXStaticText '.N' right after remaining",
    "elapsed": "after remaining, the AXStaticText whose value looks like 'MM:SS'",
    "elapsed_tenths": "the AXStaticText '.N' right after elapsed",
    "bpm": "before the k-th tempo range (or '%') text, the one whose AXHelp is 'Deck BPM display:' (a loaded "
           "deck's AXTextArea), else the AXStaticText of height ≥ 18 nearest before it",
    "tempo": "the AXStaticTexts between bpm and '%', joined (sign and number); a synced deck has none",
    "tempo_range": "an AXStaticText '± N' or 'WIDE'",
    "buttons": "AXButton by the first line of AXHelp: " + ", ".join(HELP),
    "deck order": "k-th header block pairs with k-th BPM block, in tree order; "
                  "screen positions are not used (deck 2 reports deck 1's)",
}
REMAINING = re.compile(r"^-\d+:\d\d$")
ELAPSED = re.compile(r"^\d+:\d\d$")
TENTHS = re.compile(r"^\.\d$")
RANGE = re.compile(r"±\s*\d{1,3}|WIDE")
BPM = re.compile(r"\d{1,3}\.\d\d")


@dataclass
class Layout:
    """Where each deck's fields sit in a flat walk, and what was not found."""
    decks: list[dict]                       # field → Node, one dict per deck
    globals: dict                           # field → Node or [Node]
    missing: list[str]
    nodes: list[Node]
    paired: bool = True      # False: a deck's header and its BPM block may not be the same deck's

    def poll_set(self, decks=None, extras=False):
        """[(deck, field, Node)] read on every poll."""
        out = []
        for d, fields in enumerate(self.decks):
            if decks is not None and d not in decks:
                continue
            for name, n in fields.items():
                if isinstance(n, list):
                    out += [(d, f"{name}_{i}", x) for i, x in enumerate(n)]
                else:
                    out.append((d, name, n))
        if extras:
            for name, n in self.globals.items():
                if isinstance(n, list):
                    out += [(-1, f"{name}_{i}", x) for i, x in enumerate(n)]
                else:
                    out.append((-1, name, n))
        return out


def _is_percent(n: Node) -> bool:
    return (n.value or "").strip() == "%"


def _is_range(n: Node) -> bool:
    return RANGE.fullmatch((n.value or "").strip()) is not None


def build_layout(nodes: list[Node]) -> Layout:
    texts = [n for n in nodes if n.role == "AXStaticText"]
    missing: list[str] = []

    # header blocks: anchored on each 'Key:' text
    keys = [n for n in nodes if n.role == "AXStaticText" and n.help == "Key:"]
    headers = []
    named: set[int] = set()        # the indices of titles and track info: any text at all
    for k, key in enumerate(keys):
        nxt = keys[k + 1].index if k + 1 < len(keys) else len(nodes)
        end = next((n.index + 1 for n in nodes[key.index:nxt]
                    if n.role == "AXButton" and n.help == "Sync Master:"), None)
        if end is None:
            end = next((t.index for t in texts if t.index > key.index and (t.value or "").strip() == "%"), nxt)
        nxt = min(nxt, end)
        title = next((t for t in reversed(texts) if t.index < key.index and t.size
                      and 16 <= t.size[1] <= 20 and t.size[0] >= 300), None)
        start = title.index if title else key.index
        block = nodes[start:nxt]
        f: dict = {}
        if title:
            f["title"] = title
        else:
            missing.append(f"deck {k + 1}: title")
        infos = [t for t in block if t.role == "AXStaticText" and not t.help
                 and t.index < key.index and t is not title]
        for i, t in enumerate(infos[:2]):
            f[f"info_{i}"] = t
        f["key"] = key
        named.update(t.index for t in [*infos, *([title] if title else [])])
        after = []
        for n in block:
            fld = HELP.get(n.help or "")
            if fld and n.role == "AXButton" and fld not in f:
                f[fld] = n
            if n.role == "AXStaticText" and n.index > key.index and not n.help:
                after.append(n)
        for i, n in enumerate(after):
            v = n.value or ""
            nxt_t = after[i + 1] if i + 1 < len(after) else None
            if REMAINING.match(v) and "remaining" not in f:
                f["remaining"] = n
                if nxt_t is not None and TENTHS.match(nxt_t.value or ""):
                    f["remaining_tenths"] = nxt_t
            elif ELAPSED.match(v) and "elapsed" not in f:
                f["elapsed"] = n
                if nxt_t is not None and TENTHS.match(nxt_t.value or ""):
                    f["elapsed_tenths"] = nxt_t
        headers.append(f)

    # BPM blocks: anchored on each tempo range text, or on a '%' with none after
    # it. A beat-synced deck shows its track's BPM where the others show a
    # percentage and '%'.
    # (a loaded deck's BPM readout is an AXTextArea whose tooltip is
    # 'Deck BPM display:'; an empty deck's is an AXStaticText)
    readable = [n for n in nodes if n.role in ("AXStaticText", "AXTextArea")]
    anchors = []                             # (anchor, its '%' or None, its range or None)
    drawn = [t for t in texts if t.index not in named]
    for i, t in enumerate(drawn):
        if _is_range(t):
            pct = drawn[i - 1] if i and _is_percent(drawn[i - 1]) else None
            anchors.append((pct or t, pct, t))
        elif _is_percent(t) and not (i + 1 < len(drawn) and _is_range(drawn[i + 1])):
            anchors.append((t, t, None))
    blocks = []
    for a, pct, rng in anchors:
        before = [t for t in readable if a.index - 8 <= t.index < a.index]
        big = next((t for t in reversed(before) if t.help == "Deck BPM display:"), None) \
            or next((t for t in reversed(before) if t.size and t.size[1] >= 18), None)
        # a range with no '%' is a deck's only with a BPM before it
        if pct is not None or (big is not None and BPM.fullmatch((big.value or "").strip())):
            blocks.append((a, pct, rng, before, big))
    bpms = []
    for k, (a, pct, rng, before, big) in enumerate(blocks):
        f = {}
        if big is None:
            missing.append(f"deck {k + 1}: bpm")
        else:
            f["bpm"] = big
            if pct is not None:
                f["tempo"] = [t for t in before if t.index > big.index]
        if rng is not None:
            f["tempo_range"] = rng
        nxt = blocks[k + 1][0].index if k + 1 < len(blocks) else len(nodes)
        for n in nodes[a.index:nxt]:
            fld = HELP.get(n.help or "")
            if fld and n.role == "AXButton" and fld not in f:
                f[fld] = n
        bpms.append(f)

    if len(headers) != len(bpms):
        missing.append(f"header blocks ({len(headers)}) and BPM blocks ({len(bpms)}) differ in number")
    decks = []
    for k in range(max(len(headers), len(bpms))):
        d = {}
        d.update(headers[k] if k < len(headers) else {})
        for name, n in (bpms[k] if k < len(bpms) else {}).items():
            d.setdefault(name, n)
        for name in DECK_TEXT + DECK_BUTTONS:
            if name.startswith("info_"):
                continue
            if name not in d:
                missing.append(f"deck {k + 1}: {name}")
        decks.append(d)
    if not decks:
        missing.append("no decks: no 'Key:' text and no tempo block in the tree")

    g: dict = {}
    for n in nodes:
        fld = GLOBAL_HELP.get(n.help or "")
        if fld in ("channel_fader", "xfader_assign", "trim"):
            g.setdefault(fld, []).append(n)
        elif fld and fld not in g:
            g[fld] = n
    clock = next((t for t in texts if re.match(r"^\d\d:\d\d$", t.value or "")
                  and (not decks or t.index < min(x.index for x in _flat(decks[0])))), None)
    if clock is not None:
        g["clock"] = clock
    for name in ("crossfader", "channel_fader", "link"):
        if name not in g:
            missing.append(f"global: {name}")
    return Layout(decks, g, missing, nodes, paired=len(headers) == len(bpms))


def _flat(fields: dict):
    for n in fields.values():
        yield from (n if isinstance(n, list) else [n])


def discover_layout(axr: AX):
    t = time.perf_counter()
    nodes = axr.walk()
    walk_ms = (time.perf_counter() - t) * 1e3
    return build_layout(nodes), walk_ms


# ---------------------------------------------------------------- reading a deck

class Reader:
    """Reads a layout's poll set, re-discovering when a cached element dies."""

    def __init__(self, axr: AX, decks=None, extras=False, fields=None):
        self.ax, self.decks, self.extras = axr, decks, extras
        self.fields = fields
        self.rediscoveries: list[dict] = []
        self.errors: dict = {}
        self.tears = 0
        self.layout, self.walk_ms = discover_layout(axr)
        self.items = self._select(self.layout.poll_set(decks, extras))
        self.child_count = self._child_count()

    def _select(self, items):
        """Only the fields named in `fields`; 'tempo' also takes its parts tempo_0, tempo_1 …"""
        if not self.fields:
            return items
        return [it for it in items
                if any(it[1] == f or re.fullmatch(re.escape(f) + r"_\d+", it[1]) for f in self.fields)]

    def _child_count(self):
        """Number of elements, cheaply: the size of the largest container's children."""
        parents = {}
        for n in self.layout.nodes:
            if n.path:
                parents[n.path[:-1]] = parents.get(n.path[:-1], 0) + 1
        self._container = max(parents, key=parents.__getitem__) if parents else ()
        node = next((n for n in self.layout.nodes if n.path == self._container), None)
        self._container_ref = node.ref if node else None
        return parents.get(self._container, 0)

    def structure_changed(self) -> bool:
        """True when the main container's child count moved (a layout change)."""
        if self._container_ref is None:
            return False
        err, n = self.ax.AS.AXUIElementGetAttributeValueCount(self._container_ref, "AXChildren", None)
        return err != 0 or n != self.child_count

    def rediscover(self, why: str) -> bool:
        """Walk again; False, keeping the old layout, while the window is gone."""
        t = time.perf_counter()
        try:
            self.layout, self.walk_ms = discover_layout(self.ax)
        except WindowGone as e:
            self.rediscoveries.append({"at": t, "why": why, "failed": str(e)[:80]})
            return False
        self.items = self._select(self.layout.poll_set(self.decks, self.extras))
        self.child_count = self._child_count()
        self.rediscoveries.append({"at": t, "why": why,
                                   "ms": round((time.perf_counter() - t) * 1e3, 2)})
        return True

    def read(self, retry=True, items=None) -> dict:
        """{(deck, field): text} for one poll of `items` (default: the whole poll set).
        An invalid element triggers one re-walk; a read of given `items`, whose
        elements the walk replaces, then answers {}. While the window is gone
        every field reads None."""
        whole = items is None
        items = self.items if whole else items
        out = {}
        for d, name, n in items:
            err, v = self.ax.value(n.ref)
            if err == K_AX_ERROR_INVALID_ELEMENT:
                if retry and self.rediscover(f"invalid element at deck {d + 1} {name}"):
                    return self.read(retry=False) if whole else {}
                return {(dd, nm): None for dd, nm, _ in items}
            if err not in (0, K_AX_ERROR_NO_VALUE):
                self.errors[err] = self.errors.get(err, 0) + 1
            out[(d, name)] = v
        self._untear(out, items)
        return out

    def _untear(self, out: dict, items):
        """Re-read a deck's elapsed MM:SS after its tenths, so a rollover between
        the two reads (12:34 then .0 of 12:35) is not taken for a jump back."""
        for d, name, n in items:
            if name != "elapsed":
                continue
            err, again = self.ax.value(n.ref)
            if err == 0 and again != out.get((d, name)):
                self.tears += 1
                out[(d, name)] = again
                tn = next((x for dd, nm, x in items if dd == d and nm == "elapsed_tenths"), None)
                if tn is not None:
                    out[(d, "elapsed_tenths")] = self.ax.value(tn.ref)[1]


def deck_state(vals: dict, d: int) -> dict:
    """One deck's parsed numbers from a poll."""
    g = lambda k: vals.get((d, k))
    s = {"title": g("title"), "bpm": _num(g("bpm"))}
    parts = [vals[k] or "" for k in sorted(vals) if k[0] == d and k[1].startswith("tempo_")
             and k[1] != "tempo_range" and k[1] != "tempo_mode"]
    s["tempo_pct"] = _num("".join(parts).replace("−", "-").replace(" ", ""))
    s["elapsed_s"] = _clock(g("elapsed"), g("elapsed_tenths"))
    s["remaining_s"] = _clock((g("remaining") or "").lstrip("-"), g("remaining_tenths"))
    return s


def _num(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _clock(mmss, tenths):
    if not mmss or not ELAPSED.match(mmss):
        return None
    m, s = mmss.split(":")
    t = _num(tenths) if tenths and TENTHS.match(tenths) else 0.0
    return int(m) * 60 + int(s) + (t or 0.0)
