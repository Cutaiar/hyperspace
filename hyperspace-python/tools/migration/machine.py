"""Old machine files to the current form: this Mac's ``config.toml`` and
``hands.json``, and the surfaces both Macs share (``<library>/surfaces.json``
and this Mac's copy of it).

The app refuses an older form of each in words naming
`tools/migrate_library.py`:

- **config.toml** (`config.older_form`): the ``[overlay]`` section is
  ``[output]`` (a real ``[output]`` wins key by key); the device tables
  ``[gamepad]``, ``[midi]``, ``[hands]`` and ``[bridge]`` are ``[[devices]]``
  entries, all four in their poll order (``pad``, the MIDI profile's name,
  ``leap``, ``bridge``) — or, beside a list that already says, are dropped,
  as the app ignored them; ``[library] git`` is dropped. An ``[[output.screens]]``
  entry's ``scene`` is ``picture`` (`screens_text`). The owner writes
  this file by hand, so it is rewritten as text: every line that is not
  moved keeps its place and its comments, and a device table's comments go
  with it into its entry. The result is checked against the meaning of
  the old file (`config_text`); one that would not read the same is not
  written.
- **hands.json** ``hyperspace.hands/1`` and ``/2`` (and a file with no
  schema): ``/3`` with no box where it had none and the units from the
  box (what the app read them as).
- **surfaces.json** ``surfaces/1`` and ``/2``: ``/3``, each slice with its
  name, on and feather written (``""``, on, 0 where the row had none).

Nothing here is imported under `hyperspace/`.
"""

from __future__ import annotations

import copy
import json
import math
import re
import shutil
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hyperspace import config, deviceentry, surfaces
from hyperspace.hands import core as hands_core

from . import (
    analyzerids,
    cameraids,
    handmaskids,
    handsnodes,
    idrule,
    instanceids,
    outputports,
    patternids,
    pictureids,
    poseids,
    shapeids,
    slotids,
)

CAL_FILE = "hands.json"     # an older build's calibration file in the home
# an older config's single-device tables, as an older build filled them in
OLD_SECTIONS = {"midi": {"enabled": True, **deviceentry.MIDI},
                "gamepad": {"enabled": True, **deviceentry.GAMEPAD},
                "bridge": {"enabled": False, **deviceentry.BRIDGE}}

# the old device tables, in their poll order: (section, kind, role; None: the
# MIDI profile's name), and whether the kind was off with nothing said
OLD_TABLES = (("gamepad", "gamepad", "pad", False), ("midi", "midi", None, False),
              ("hands", "hands", "leap", True), ("bridge", "bridge", "bridge", True))
OLD_OUTPUT = "overlay"
BACKUP_PREFIX = "machine-backup-"
# an older build's surfaces: shared in the library, and this Mac's copy of them
SURFACES_FILE, SURFACES_COPY = "surfaces.json", "surfaces.last.json"

_HEADER = re.compile(r"^\s*(\[\[?)\s*([A-Za-z0-9_.\-\" ]+?)\s*(\]\]?)\s*(#.*)?$")
_KEY = re.compile(r"^\s*([A-Za-z0-9_\-]+)\s*=")


@dataclass
class Lift:
    """One file and what it becomes."""

    path: Path
    old: bytes
    new: bytes
    where: str                   # "home" or "library": the backup's folder
    notes: list[str] = field(default_factory=list)
    # a step of an ordered whole ("seed": the shared list, this Mac's mark, the config):
    # once one of a chain fails, the rest of it is not written
    chain: str = ""


# ---------------------------------------------------------------- config.toml

@dataclass
class _Block:
    name: str | None             # the header's dotted name; None: the lines before any
    array: bool
    lines: list[str]

    @property
    def root(self) -> str | None:
        return None if self.name is None else self.name.split(".")[0].strip().strip('"')


def _blocks(text: str) -> list[_Block]:
    out = [_Block(None, False, [])]
    for line in text.splitlines(keepends=True):
        m = _HEADER.match(line)
        if m and (m.group(1) == "[[") == (m.group(3) == "]]"):
            out.append(_Block(m.group(2).replace(" ", ""), m.group(1) == "[[", [line]))
        else:
            out[-1].lines.append(line)
    return out


def _trailing(header: str) -> str:
    """A header line's own comment, with the space before it; "" for none."""
    m = _HEADER.match(header)
    return f"  {m.group(4)}" if m and m.group(4) else ""


def _body(block: _Block, drop: set[str] = frozenset()) -> list[str]:
    """A block's lines after its header, less the one-line keys in `drop`."""
    return [ln for ln in block.lines[1:]
            if not ((m := _KEY.match(ln)) and m.group(1) in drop)]


def _ended(lines: list[str]) -> list[str]:
    """`lines` ending in a newline (a file's last line may not)."""
    if lines and not lines[-1].endswith("\n"):
        return [*lines[:-1], lines[-1] + "\n"]
    return lines


def _midi_role(t: dict) -> str:
    prof = t.get("profile", deviceentry.MIDI["profile"])
    return prof if isinstance(prof, str) and prof and ":" not in prof else "midi"


def _toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def lifted_config(data: dict) -> tuple[dict, list[str]]:
    """Parsed config `data` as the current form means it, and what was said
    of what did not carry over. A ValueError when an old section is not a
    table."""
    out = copy.deepcopy(data)
    notes: list[str] = []
    for section in config.OLDER_SECTIONS:
        if section in out and not isinstance(out[section], dict):
            raise ValueError(f"[{section}] is not a table ({out[section]!r}): edit it by hand")
    old = out.pop(OLD_OUTPUT, None)
    if old is not None:
        real = out.get("output", {})
        if not isinstance(real, dict):
            raise ValueError(f"[output] is not a table ({real!r}): edit it by hand")
        out["output"] = {**old, **real}
        shadowed = sorted(k for k in old if k in real)
        notes.append("[overlay] is [output]" + (
            f" ([output]'s {', '.join(shadowed)} stood, and stands)" if shadowed else ""))
    lib = out.get("library")
    if isinstance(lib, dict) and "git" in lib:
        del lib["git"]
        notes.append("[library] git dropped: the library is shared through [library] path")
    tables = {s: out.pop(s) for s, *_ in OLD_TABLES if s in out}
    if tables and "devices" in out:
        notes.append(f"{', '.join(f'[{s}]' for s in tables)} dropped: [[devices]] says, "
                     "as it did")
        if tables.get("midi", {}).get("enabled") is False:
            notes.append("[midi] enabled = false dropped: this Mac looks for MIDI ports "
                         "unless every MIDI entry it lists is off")
    elif tables:
        entries = []
        for section, kind, role, off in OLD_TABLES:
            t = tables.get(section, {})
            entry: dict[str, Any] = {"role": role or _midi_role(t), "kind": kind}
            if off and "enabled" not in t:
                entry["enabled"] = False
            entry.update(t)
            entries.append(entry)
        out["devices"] = entries
        notes.append(f"{', '.join(f'[{s}]' for s in tables)} → [[devices]] entries "
                     f"({', '.join(e['role'] for e in entries)})")
    return out, notes


def _entry_lines(section: str, kind: str, role: str, off: bool,
                 block: _Block | None, t: dict) -> list[str]:
    head = "[[devices]]" + (_trailing(block.lines[0]) if block is not None else "") + "\n"
    lines = [head, f"role = {_toml_str(role)}\n", f"kind = {_toml_str(kind)}\n"]
    if off and "enabled" not in t:
        lines.append("enabled = false\n")
    body = _ended(_body(block)) if block is not None else []
    if not body or body[-1].strip():
        body = [*body, "\n"]
    return [*lines, *body]


# what config.toml's text is read by to find a device's send: a comment, a
# table's header, a `send =` key (bare or quoted, ahead of the strings so a
# quoted key is not read as a value), a string as written (a basic one with its
# escapes, a literal one), an array's brackets
_SCAN = re.compile(r'#[^\n]*|^[ \t]*\[\[?[^\]\n]*\]\]?|^[ \t]*(?:send|"send"|\'send\')[ \t]*='
                   r'|"(?:[^"\\\n]|\\.)*"|\'[^\'\n]*\'|\[|\]', re.MULTILINE)
# the tables whose `send` is a device's: a listed entry, the old bridge table
# (a header as `_table` spells it); a list makes the old table one that is dropped
_SEND_TABLES = ("[[devices]]", "[bridge]")


# a send naming a hand mask's old camera choice: no param today, so dropped
SEND_GONE = ("dropped send {send}: a hand mask's old camera choice, a wire into its "
             "camera today, is no param to send")


def _comma_in(text: str, lo: int, hi: int, last: bool = False) -> int | None:
    """Where the comma between two items of a TOML array is in `text[lo:hi]`
    (the gap between them: whitespace, newlines and comments), skipping
    comments; the last one when `last`. None when the gap holds none."""
    found = None
    i = lo
    while i < hi:
        c = text[i]
        if c == "#":
            nl = text.find("\n", i, hi)
            i = hi if nl < 0 else nl
            continue
        if c == ",":
            if not last:
                return i
            found = i
        i += 1
    return found


def _line_of(text: str, at: int) -> tuple[int, int]:
    """The span of the line holding `at`, its newline included."""
    lo = text.rfind("\n", 0, at) + 1
    hi = text.find("\n", at)
    return lo, len(text) if hi < 0 else hi + 1


def _alone(text: str, s: int, e: int) -> bool:
    """Whether `text[s:e]` stands alone on its line: only whitespace before
    it, and after it only whitespace, a comma, or a comment (a CRLF line
    too)."""
    lo, hi = _line_of(text, s)
    before, after = text[lo:s], text[e:hi]
    return not before.strip() and re.fullmatch(
        r"[ \t]*,?[ \t]*(#[^\r\n]*)?\r?\n?", after) is not None


def _line_cut(text: str, s: int, e: int) -> tuple[int, int]:
    """The span that takes `text[s:e]`, alone on its line (`_alone`), out:
    the whole line, or with a comment after it, everything from `s` up to
    the comment, which stays on its own line at the same indent."""
    lo, hi = _line_of(text, s)
    at = text.find("#", e, hi)
    return (lo, hi) if at < 0 else (s, at)


def _gone_spans(text: str, item: tuple[int, int], prev_end: int, next_start: int,
                last_item: bool) -> list[tuple[int, int]]:
    """The spans to cut to take array item `item` (start, end) out of
    `text`: the item and the comma that follows it across whitespace and
    comments (`next_start` the next item's or the closing bracket's start),
    else the comma before it (`prev_end` the previous item's or the opening
    bracket's end); its whole line when it stands alone on one."""
    s, e = item
    after = _comma_in(text, e, next_start)
    before = None if after is not None or last_item and prev_end < 0 else (
        _comma_in(text, prev_end, s, last=True))
    spans = []
    if _alone(text, s, e):
        hi = _line_of(text, s)[1]
        spans.append(_line_cut(text, s, e))
        if after is not None and after >= hi:
            spans.append((after, after + 1))
    else:
        if after is not None:
            end = after + 1
            gap = re.match(r"[ \t]*", text[end:])
            tail = end + (gap.end() if gap and not text[e:after].strip() else 0)
            if not text[e:after].strip():
                spans.append((s, tail))
            else:
                spans += [(s, e), (after, after + 1)]
        else:
            if before is not None:
                gap = text[before + 1:s]
                spans.append((before, s if not gap.strip() else before + 1))
            spans.append((s, e))
    if before is not None and _alone(text, s, e):
        spans.append((before, before + 1))
    return spans


def _gone(x: object) -> bool:
    """Whether a send names a param that is gone with no successor: a hand
    mask's camera choice, a window's hands mute, a hands node's opacity
    (the laying composite's now, which a machine's file cannot name)."""
    return (handmaskids.old(x) or outputports.old(x)
            or (handsnodes.old(x) and handsnodes.rename(x) == x))


def _source(x: Any) -> Any:
    """A device's send in today's ids: every node by the id rule
    (`idrule.source`), the shape's params `shape.1.<key>` (`shapeids.rename`),
    the faces pattern's `pattern.1.<key>` (`patternids.rename`), a scene's
    eye's its camera's `camera.<n>.<key>` (`cameraids.rename`), the copies'
    their instancing node's `instances.<n>.<key>` (`instanceids.rename`), an
    output's picture mute `output.<n>.picture` (`pictureids.rename`), the
    old analyzer's lanes the `analyzer` device's (`analyzerids.rename`), a
    keyed effect's black is clear its slot 1's (`slotids.rename`), a placed
    node's turn and a cloud's place by its pose params (`poseids.rename`),
    a hands guide's params the guide's own (`handsnodes.rename`). A
    hand mask's old camera choice is no param today: it is left as it is
    here, and dropped, said, from config.toml's text (`sends_text`) and from
    a shared list (`devices_doc`)."""
    return handsnodes.rename(poseids.rename(slotids.rename(analyzerids.rename(
        pictureids.rename(instanceids.rename(cameraids.rename(patternids.rename(
            shapeids.rename(idrule.source(x))))))))))


def _table(header: str) -> str:
    """A table header without its spaces and the quotes of its name:
    ``[[ "devices" ]]`` is ``[[devices]]``."""
    return re.sub(r'[ \t"\']', "", header)


def _device_tables(data: dict) -> list[Any]:
    """The tables of parsed config `data` whose `send` is a device's: each
    listed entry, or with no list the old ``[bridge]`` table (beside a list it
    is dropped, `lifted_config`)."""
    if "devices" in data:
        listed = data["devices"]
        return list(listed) if isinstance(listed, list) else []
    return [data.get("bridge")]


def _sends_lifted(data: dict) -> dict:
    """Parsed config `data` with each device's `send` by the id rule."""
    out = copy.deepcopy(data)
    for t in _device_tables(out):
        if isinstance(t, dict) and "send" in t:
            send = t["send"]
            if isinstance(send, str) and _gone(send):
                del t["send"]
                continue
            t["send"] = ([_source(x) for x in send if not _gone(x)]
                         if isinstance(send, list) else _source(send))
    return out


def _sends(data: dict) -> list[str]:
    """Every string a device's `send` in parsed config `data` names."""
    out: list[str] = []
    for t in _device_tables(data):
        send = t.get("send") if isinstance(t, dict) else None
        out += [x for x in (send if isinstance(send, list) else [send]) if isinstance(x, str)]
    return out


def _same(a: Any, b: Any) -> bool:
    """Parsed TOML equal, a NaN equal to a NaN."""
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b, strict=True))
    return a == b


def sends_text(text: str) -> tuple[str, list[str]]:
    """config.toml `text` with each device's `send` — a `[[devices]]` entry's,
    or with no list the old `[bridge]` table's — naming a node's param by
    today's ids (`_source`: ``"param:delay.hz"`` → ``"param:delay.1.hz"``,
    ``"param:camera.zoom"`` → ``"param:shape.1.scale"``), whichever
    way its strings are quoted; every other byte, comments and other values
    included, as it is; and a note per id that moved. Table headers may be
    spaced and their names and the `send` key quoted. A ValueError, in words,
    when the result does not parse to every device's send lifted — a send
    spelled another way, left as it was, included."""
    old = tomllib.loads(text)
    send_tables = _SEND_TABLES[:1] if "devices" in old else _SEND_TABLES
    notes: list[str] = []
    # the edits, as (start, end, what goes there): a renamed send, and the
    # spans that take a send on a hand mask's old camera choice out
    edits: list[tuple[int, int, str]] = []
    gone_at: list[int] = []
    table, armed, depth = "", False, 0
    # (each send array's items, its brackets' ends, and the `send =` key of a
    # send that is a string)
    items: list[tuple[int, int, Any]] = []
    opened, key_at = -1, -1
    for m in _SCAN.finditer(text):
        token = m.group(0)
        head = token.strip()
        if token.startswith("#"):
            continue
        if depth == 0 and len(head) > 1 and head.startswith("[") and head.endswith("]"):
            table, armed = _table(head), False
            continue
        if head.lstrip("\"'").startswith("send") and head.endswith("=") and depth == 0:
            armed = table in send_tables
            key_at = m.start() + len(token) - len(token.lstrip())   # (the key, past its indent)
            continue
        if token == "[":
            if armed or depth:
                depth += 1
                if depth == 1:
                    opened, items = m.end(), []
            continue
        if token == "]":
            if depth:
                depth -= 1
                armed = armed and depth > 0
                if depth == 0:
                    edits += _gone_in(text, items, opened, m.start(), gone_at)
            continue
        if token[0] in "\"'" and (depth or armed):
            value = tomllib.loads(f"v = {token}")["v"]
            new = _source(value)
            if _gone(value):
                notes.append(SEND_GONE.format(send=value))
                if depth:
                    items.append((m.start(), m.end(), value))
                else:
                    # a send that is the old choice alone: its whole line
                    gone_at.append(m.start())
                    if _alone(text, key_at, m.end()):
                        lo, hi = _line_cut(text, key_at, m.end())
                        edits.append((lo, hi, ""))
            else:
                if depth == 1:
                    items.append((m.start(), m.end(), value))
                if new != value:
                    notes.append(f"send {value} is {new} (today's ids)")
                    edits.append((m.start(), m.end(), json.dumps(new)))
            if not depth:
                armed = False
    new_text = text
    for lo, hi, put in sorted(set(edits), reverse=True):
        new_text = new_text[:lo] + put + new_text[hi:]
    want = _sends_lifted(old)
    try:
        got = tomllib.loads(new_text)
    except tomllib.TOMLDecodeError:
        got = None
    if got is None or not _same(got, want):
        lines = [text.count("\n", 0, at) + 1 for at in gone_at]
        if lines:
            raise ValueError("a device's send names a hand mask's old camera choice where this "
                             "tool cannot cut it: delete it by hand, "
                             + ", ".join(f"line {n}" for n in lines) + " of config.toml")
        stale = [f"{x} as {_source(x)}" for x in _sends(got or {}) if _source(x) != x]
        raise ValueError("a device's send is written in a form this tool does not rewrite "
                         "(an inline table, a dotted key): edit it by hand, "
                         + (", ".join(stale) or "each param by the id rule"))
    return new_text, notes


def _gone_in(text: str, items: list[tuple[int, int, Any]], opened: int, closed: int,
             gone_at: list[int]) -> list[tuple[int, int, str]]:
    """The cuts that take each item naming a hand mask's old camera choice
    out of one send array (`items`: each item's span and value; `opened`
    the end of its `[`, `closed` the start of its `]`), the items' starts
    put in `gone_at`."""
    out = []
    for k, (s, e, value) in enumerate(items):
        if not _gone(value):
            continue
        gone_at.append(s)
        prev_end = items[k - 1][1] if k else opened
        next_start = items[k + 1][0] if k + 1 < len(items) else closed
        # (the comma before it is taken only when no comma follows it, and
        # never when the item before is itself cut: that one takes its own)
        prev_gone = k > 0 and _gone(items[k - 1][2])
        out += [(lo, hi, "") for lo, hi in _gone_spans(
            text, (s, e), prev_end if not prev_gone else -1, next_start,
            last_item=prev_gone)]
    return out


# the screens tables whose entries' launch key moved (`pictureids.OLD_KEY`):
# today's, and the older section's, which `lifted_config` then renames
_SCREEN_TABLES = ("[[output.screens]]", f"[[{OLD_OUTPUT}.screens]]")
_OLD_SCREEN_KEY = re.escape(pictureids.OLD_KEY)
_SCREEN_KEY = re.compile(rf"^([ \t]*)(?:{_OLD_SCREEN_KEY}|\"{_OLD_SCREEN_KEY}\"|'{_OLD_SCREEN_KEY}')([ \t]*=)")


def _screens_lifted(data: dict) -> dict:
    """Parsed config `data` with each screens entry's `scene` named `picture`."""
    out = copy.deepcopy(data)
    for section in ("output", OLD_OUTPUT):
        t = out.get(section)
        entries = t.get("screens") if isinstance(t, dict) else None
        for e in entries if isinstance(entries, list) else ():
            if isinstance(e, dict) and pictureids.OLD_KEY in e:
                e[pictureids.KEY] = e.pop(pictureids.OLD_KEY)
    return out


def screens_text(text: str) -> tuple[str, list[str]]:
    """config.toml `text` with each `[[output.screens]]` entry's picture mute
    keyed `picture` where it was `scene` (and an older `[[overlay.screens]]`
    entry's alike); every other byte as it is, and a note per output whose
    key moved. A ValueError, in words, when the result does not parse to every
    entry renamed: an entry holding both keys, or one written another way (an
    inline table, a dotted key), is left to be edited by hand."""
    old = tomllib.loads(text)
    want = _screens_lifted(old)
    if _same(want, old):
        return text, []
    for section in ("output", OLD_OUTPUT):
        t = old.get(section)
        for e in (t.get("screens") or []) if isinstance(t, dict) else []:
            if isinstance(e, dict) and pictureids.OLD_KEY in e and pictureids.KEY in e:
                raise ValueError(f"a [[{section}.screens]] entry holds both {pictureids.OLD_KEY} "
                                 f"and {pictureids.KEY}: delete one by hand")
    out: list[str] = []
    notes: list[str] = []
    table, n = "", 0
    for line in text.splitlines(keepends=True):
        m = _HEADER.match(line)
        if m and (m.group(1) == "[[") == (m.group(3) == "]]"):
            table = _table(f"{m.group(1)}{m.group(2)}{m.group(3)}")
            n += table == _SCREEN_TABLES[0] or table == _SCREEN_TABLES[1]
        elif table in _SCREEN_TABLES and (k := _SCREEN_KEY.match(line)):
            line = f"{k.group(1)}{pictureids.KEY}{k.group(2)}{line[k.end():]}"
            notes.append(f"output {n}'s {pictureids.OLD_KEY} is {pictureids.KEY}")
        out.append(line)
    new = "".join(out)
    try:
        got = tomllib.loads(new)
    except tomllib.TOMLDecodeError:
        got = None
    if got is None or not _same(got, want):
        raise ValueError(f"an output's {pictureids.OLD_KEY} is written in a form this tool "
                         f"does not rewrite (an inline table, a dotted key): rename it "
                         f"{pictureids.KEY} by hand")
    return new, notes


HANDS_KEY = "hands"
_HANDS_KEY = re.compile(rf"^[ \t]*(?:{HANDS_KEY}|\"{HANDS_KEY}\"|'{HANDS_KEY}')[ \t]*=")
HANDS_KEY_GONE = ("output {n}'s hands is gone: the hands are the patch's own nodes "
                  "(starters ▸ hands over on GRAPH)")


def _screens_unmuted(data: dict) -> dict:
    """Parsed config `data` with no screens entry holding a `hands` key."""
    out = copy.deepcopy(data)
    for section in ("output", OLD_OUTPUT):
        t = out.get(section)
        entries = t.get("screens") if isinstance(t, dict) else None
        for e in entries if isinstance(entries, list) else ():
            if isinstance(e, dict):
                e.pop(HANDS_KEY, None)
    return out


def screens_hands_text(text: str) -> tuple[str, list[str]]:
    """config.toml `text` less each `[[output.screens]]` entry's `hands` line
    (a window's hands mute, which is gone); every other byte as it is, a note
    per line dropped, and one for an entry whose `picture` is false with the
    hands left on: it showed the hands alone and shows its ground now. A
    ValueError, in words, when the key is written in a form this does not
    rewrite (an inline table, a dotted key)."""
    old = tomllib.loads(text)
    want = _screens_unmuted(old)
    notes: list[str] = []
    k = 0
    for section in ("output", OLD_OUTPUT):
        t = old.get(section)
        for e in (t.get("screens") or []) if isinstance(t, dict) else []:
            k += 1
            if (isinstance(e, dict) and e.get(pictureids.KEY, True) is False
                    and e.get(HANDS_KEY, True) is not False):
                notes.append(outputports.SCREEN_PICTURE.format(n=k))
    if _same(want, old):
        return text, notes
    out: list[str] = []
    table, n = "", 0
    for line in text.splitlines(keepends=True):
        m = _HEADER.match(line)
        if m and (m.group(1) == "[[") == (m.group(3) == "]]"):
            table = _table(f"{m.group(1)}{m.group(2)}{m.group(3)}")
            n += table in _SCREEN_TABLES
        elif table in _SCREEN_TABLES and _HANDS_KEY.match(line):
            notes.append(HANDS_KEY_GONE.format(n=n))
            continue
        out.append(line)
    new = "".join(out)
    try:
        got = tomllib.loads(new)
    except tomllib.TOMLDecodeError:
        got = None
    if got is None or not _same(got, want):
        raise ValueError(f"an output's {HANDS_KEY} is written in a form this tool does not "
                         "rewrite (an inline table, a dotted key): delete it by hand")
    return new, notes


def config_text(text: str) -> tuple[str, list[str]]:
    """config.toml `text` in the current form, keeping its lines and comments,
    and what was said of the move; `text` itself, and no note, when it is
    current. A device's `send` names its params by the id rule (`sends_text`).
    A ValueError, in words, when it does not parse or could not be
    rewritten to mean what it meant."""
    tomllib.loads(text)
    text, sent = sends_text(text)
    text, keys = screens_text(text)
    sent += keys
    text, keys = screens_hands_text(text)
    sent += keys
    data = tomllib.loads(text)
    if not config.older_form(data):
        return text, sent
    want, notes = lifted_config(data)
    notes = sent + notes
    blocks = _blocks(text)
    if any(b.root in config.OLDER_SECTIONS and b.name != b.root for b in blocks):
        raise ValueError("an old section has a sub-table: edit it by hand")
    if any(b.root in config.OLDER_SECTIONS and b.array for b in blocks):
        raise ValueError("an old section is an array of tables: edit it by hand")
    named = {b.name: b for b in blocks if b.name is not None and not b.array}
    tables = {s: named.get(s) for s, *_ in OLD_TABLES if s in data}
    listed = "devices" in data
    out: list[str] = []
    placed_devices = False
    output_body: list[str] = []
    overlay = named.get(OLD_OUTPUT)
    real_output = named.get("output")
    if overlay is not None and real_output is not None:
        real = data.get("output", {})
        output_body = [ln for ln in _body(overlay, set(real)) if ln.strip()]
    # [overlay] renamed where it is, or before the first output.* block (a table
    # before its sub-tables)
    rename = min((i for i, b in enumerate(blocks) if b.root in ("output", OLD_OUTPUT)),
                 default=None)
    for i, b in enumerate(blocks):
        if overlay is not None and real_output is None and i == rename:
            head = "[output]" + _trailing(overlay.lines[0]) + "\n"
            body = _ended(_body(overlay))
            out += [head, *body] + ([] if body and not body[-1].strip() else ["\n"])
        if b.name == OLD_OUTPUT:
            continue
        if overlay is not None and b is real_output:
            lines = _ended(b.lines)
            k = len(lines)
            while k > 1 and not lines[k - 1].strip():
                k -= 1
            out += [*lines[:k], *_ended(output_body), *(lines[k:] or ["\n"])]
            continue
        if b.root in tables:
            if not listed and not placed_devices:
                placed_devices = True
                for section, kind, role, off in OLD_TABLES:
                    t = data.get(section, {})
                    out += _entry_lines(section, kind, role or _midi_role(t), off,
                                        tables.get(section), t)
            continue
        if b.root == "library" and not b.array and b.name == "library":
            out += _ended([b.lines[0], *_body(b, {"git"})])
            continue
        out += _ended(b.lines) if i < len(blocks) - 1 else b.lines
    new = "".join(out)
    try:
        got = tomllib.loads(new)
    except ValueError as e:
        raise ValueError(f"the rewrite would not parse ({e}): edit it by hand") from e
    if not _same(got, want):
        raise ValueError("the rewrite would not mean what the file meant: edit it by hand")
    return new, notes


def read_config(path: Path) -> dict:
    """The config at `path` as the app reads it once this tool has lifted it
    (`config.loads`): an older form read as its current one, nothing written."""
    try:
        text = path.read_text()
    except (OSError, UnicodeError) as e:
        return config.loads("", path, error=f"config: {e}")
    try:
        text, _ = config_text(text)
    except tomllib.TOMLDecodeError:
        pass                    # (the app's words)
    except ValueError as e:
        cfg = config.loads(text, path)
        if cfg.get("error"):
            cfg["error"] = f"{path}: not migrated ({e})"
        return cfg
    return config.loads(text, path)


def config_devices(path: Path) -> list[dict]:
    """The device entries an older build opened from the config at `path`:
    its ``[[devices]]`` tables once this tool has lifted it, else that
    build's default list (`devicelistfile.DEFAULTS`), each checked as the app
    checks an entry (`deviceentry.checked`). [] for a file that does not read."""
    from . import devicelistfile
    try:
        text = path.read_text()
        try:
            text, _ = config_text(text)
        except ValueError:
            pass
        data = tomllib.loads(text)
    except (OSError, UnicodeError, ValueError):
        return []
    raw = data.get("devices")
    raw = [dict(e) for e in devicelistfile.DEFAULTS] if raw is None else raw
    if not isinstance(raw, list):
        return []
    return deviceentry.checked([e for e in raw if isinstance(e, dict)], path.parent)[0]


# ---------------------------------------------------------------- hands.json

def hands_doc(doc: dict) -> dict | None:
    """A calibration file's document as ``hyperspace.hands/3``; None when it is
    current. Only a document that is an old calibration is lifted: one marked
    ``hyperspace.hands/1`` or ``/2``, or an unmarked one holding ``axes`` and
    nothing else. Anything else is a ValueError, and its file is left as it is."""
    schema = doc.get("schema")
    if schema == hands_core.CAL_SCHEMA:
        return None
    old = (schema in hands_core.CAL_OLDER and schema is not None) or (
        "schema" not in doc and set(doc) == {"axes"})
    if not old or not isinstance(doc.get("axes", {}), dict):
        raise ValueError("not an old hands calibration: left as it is")
    axes = doc.get("axes")
    out: dict[str, Any] = {"schema": hands_core.CAL_SCHEMA,
                           "axes": axes if isinstance(axes, dict) else {},
                           "box": doc.get("box"),
                           "units": hands_core.Units().to_json()}
    if "room" in doc:
        out["room"] = doc["room"]
    return out


# ---------------------------------------------------------------- surfaces.json

def surfaces_doc(doc: dict) -> dict | None:
    """A surfaces file's document as `surfaces.SCHEMA`; None when it is current.
    A ValueError for a schema that is not an older one."""
    schema = doc.get("schema")
    if schema == surfaces.SCHEMA:
        return None
    if schema not in surfaces.OLDER:
        raise ValueError(f"schema {schema!r} is no surfaces file this tool knows")
    out = copy.deepcopy(doc)
    out["schema"] = surfaces.SCHEMA
    rows = out.get("displays")
    for row in (rows.values() if isinstance(rows, dict) else ()):
        for sl in (row.get("slices") or ()) if isinstance(row, dict) else ():
            if isinstance(sl, dict):
                sl.setdefault("name", "")
                sl.setdefault("on", True)
                sl.setdefault("feather", 0.0)
    return out


# ---------------------------------------------------------------- devices.json

def devices_doc(doc: dict) -> dict | None:
    """A shared device list's document (or this Mac's copy of it) with each
    entry's `send` naming its params by the id rule (`_source`), and the
    default analyzer when no entry is `analyzer` (`analyzerids.device_list`);
    None when nothing moves."""
    out = copy.deepcopy(doc)
    entries = [e for e in out.get("devices") or () if isinstance(e, dict)]
    entries += [w["entry"] for w in out.get("unwritten") or ()
                if isinstance(w, dict) and isinstance(w.get("entry"), dict)]
    for e in entries:
        send = e.get("send")
        if isinstance(send, list):
            e["send"] = [_source(x) for x in send if not _gone(x)]
        elif isinstance(send, str) and _gone(send):
            del e["send"]
        elif isinstance(send, str):
            e["send"] = _source(send)
    if isinstance(out.get("devices"), list):
        out["devices"] = analyzerids.device_list(out["devices"])
    return None if out == doc else out


# ---------------------------------------------------------------- the files

def _json_lift(path: Path, where: str, lift, indent, sort_keys: bool = False,
               problems: list[str] | None = None) -> Lift | None:
    try:
        old = path.read_bytes()
    except FileNotFoundError:
        return None
    try:
        doc = json.loads(old)
        got = lift(doc) if isinstance(doc, dict) else None
    except ValueError as e:
        if problems is not None:
            problems.append(f"{path}: not migrated ({e})")
        return None
    if got is None:
        return None
    new = (json.dumps(got, indent=indent, sort_keys=sort_keys) + "\n").encode()
    return Lift(path, old, new, where, [f"{doc.get('schema')} → {got['schema']}"])


def old_seed(data: dict) -> tuple[list[dict], dict[str, bool]]:
    """What the old device tables in parsed config `data` seeded the shared device list
    with: each table's entry as the list holds it (what differs from its kind's defaults;
    the hands' and the bridge's on or off always), in poll order; and what this Mac said
    of on and off (each table's own `enabled`)."""
    seed: list[dict] = []
    here: dict[str, bool] = {}
    for section, kind, role, off in OLD_TABLES:
        t = data.get(section) if isinstance(data.get(section), dict) else {}
        base = hands_core.DEFAULTS if section == "hands" else OLD_SECTIONS[section]
        full = {**base, **t}
        r = role or _midi_role(t)
        defaults = deviceentry.kind_defaults(kind)
        entry: dict[str, Any] = {"role": r, "kind": kind}
        if off:
            entry["enabled"] = bool(full.get("enabled", True))
        entry.update({k: copy.deepcopy(v) for k, v in full.items()
                      if k != "enabled" and (k not in defaults or defaults[k] != v)})
        seed.append(entry)
        if isinstance(t.get("enabled"), bool):
            here[r] = t["enabled"]
    return seed, here


def _usable_copy(home: Path) -> list[dict] | None:
    """This Mac's copy of the shared list (``devices.last.json``) as a launch with no
    shared file starts from: its entries and the adopts not yet written, unless the copy
    is marked ``held`` (a launch that read only defaults) or doesn't read."""
    from tools.migration import devicelistfile as devicelist
    try:
        doc = json.loads((home / devicelist.COPY).read_bytes())
    except (OSError, ValueError):
        return None
    if (not isinstance(doc, dict) or doc.get("schema") != devicelist.SCHEMA
            or not isinstance(doc.get("devices"), list) or doc.get("held") is True):
        return None
    raw = [dict(e) for e in doc["devices"] if isinstance(e, dict)]
    for w in doc.get("unwritten", ()):
        e = w.get("entry") if isinstance(w, dict) else None
        if isinstance(e, dict) and "role" in e and not any(
                str(r.get("role", "")) == str(e["role"]) for r in raw):
            raw.append(dict(e))
    return raw


def seed_root(cfg: dict, home: Path) -> Path:
    """The library a launch on `cfg` (a config that reads) opens its device list in, by
    `DeviceList.open`'s rule."""
    from tools.migration import devicelistfile as devicelist
    lp = cfg.get("library", {}).get("path", "")
    root, _ = devicelist.library_root(lp, False, home / devicelist.COPY, home, devicelist.FILE)
    return root


def seed_lifts(data: dict, home: Path, library: Path | None, cfg: dict
               ) -> tuple[list[Lift], str]:
    """This Mac's one seed of the shared device list, done here for a config whose old
    device tables become `[[devices]]` entries: the app seeds a listed config with every
    entry, where the old tables added only what they changed from the defaults. So the
    tool adds that to the device list of the library a launch on the lifted config `cfg`
    opens (`seed_root`), and writes ``<home>/devices.here.json``, the mark that this Mac
    has seeded, with what its tables said of on and off. The list it adds to is the shared
    file, else this Mac's usable copy (`_usable_copy`), else none (the whole old seed); on
    a role in both, the list's stands. Nothing when there are no old tables, a list
    beside them, or this Mac has seeded already.

    The steps are one chain, written in order (`Lift.chain`): the list, then the mark,
    then the config (`plan` adds it); a step that fails stops the rest, so a run after it
    finds the old tables and does the seed again. ([], why) when the seed has to wait:
    the library away, its list unreadable, or this run's library not the one the config
    names; then the config is not lifted either."""
    from tools.migration import devicelistfile as devicelist
    tables = [s for s, *_ in OLD_TABLES if s in data]
    here_path = home / devicelist.HERE
    if not tables or "devices" in data or here_path.exists():
        return [], ""
    root = seed_root(cfg, home)
    if library is not None and root.resolve() != library.resolve():
        return [], (f"this Mac's device seed goes to {root}, the library its config names, "
                    f"and this run's is {library}: run the tool against {root}")
    if library is None or not root.is_dir():
        return [], ("this Mac's device seed needs the library: run the tool again with the "
                    "library there")
    seed, said = old_seed(data)
    path = root / devicelist.FILE
    lifts: list[Lift] = []
    try:
        old = path.read_bytes()
    except FileNotFoundError:
        old = b""
    except OSError as e:
        return [], f"{path} does not read ({e}): this Mac's device seed waits for it"
    if old:
        try:
            raw, doc = devicelist.parse(old)
        except ValueError as e:
            return [], f"{path} does not read ({e}): this Mac's device seed waits for it"
        more = {k: v for k, v in doc.items() if k not in ("schema", "devices")}
        whence = "this Mac's seed adds"
    else:
        raw, more = _usable_copy(home), {}
        whence = "made from this Mac's copy of the list, and its seed adds"
    if raw is None:
        new, said_new = seed, [e["role"] for e in seed]
        whence = "made from this Mac's old tables:"
    else:
        roles = {str(e.get("role", "")) for e in raw}
        add = [e for e in seed if e not in devicelist.DEFAULTS and e["role"] not in roles]
        new, said_new = [*raw, *add], [e["role"] for e in add]
    # (each entry's send by the id rule, in the one write of the list)
    new = (devices_doc({"devices": new}) or {"devices": new})["devices"]
    if new != (raw if old else None):
        lifts.append(Lift(path, old, devicelist.text(new, **more).encode(), "library",
                          [f"{whence} {', '.join(said_new) or 'nothing'}"], chain="seed"))
    here = json.dumps({"schema": devicelist.HERE_SCHEMA, "on": said}, indent=2) + "\n"
    lifts.append(Lift(here_path, b"", here.encode(), "home",
                      ["this Mac's device seed done" + (
                          f" (on or off: {', '.join(f'{r} {v}' for r, v in said.items())})"
                          if said else "")], chain="seed"))
    return lifts, ""


def said_of_config(home: Path) -> list[str]:
    """What there is to say of this Mac's config.toml that no rewrite says: a
    screens entry whose `picture` is false showed the hands alone, and shows
    its ground (`outputports.SCREEN_PICTURE`). None for no file, or one
    that does not parse."""
    path = home / config.FILE
    try:
        return screens_hands_text(path.read_text())[1] if path.is_file() else []
    except (OSError, UnicodeDecodeError, ValueError):
        return []


def plan(home: Path, library: Path | None) -> tuple[list[Lift], list[str]]:
    """Every machine file this Mac and its library hold in an older form, with
    what each becomes; and the files that could not be lifted, in words."""
    lifts: list[Lift] = []
    problems: list[str] = []
    cfg_path = home / config.FILE
    if cfg_path.is_file():
        old = cfg_path.read_bytes()
        try:
            text = old.decode("utf-8")
            new, notes = config_text(text)
            if new.encode() != old:
                seed, why = seed_lifts(tomllib.loads(text), home, library,
                                       config.loads(new, cfg_path))
                if why:
                    problems.append(f"{cfg_path}: not migrated ({why})")
                else:
                    lifts += seed
                    lifts.append(Lift(cfg_path, old, new.encode(), "home", notes,
                                      chain="seed" if seed else ""))
        except (UnicodeDecodeError, ValueError) as e:
            problems.append(f"{cfg_path}: not migrated ({e})")
    # every hands entry's calibration: the config's seed, the shared device list the app
    # opens from and this Mac's copy of it (relative paths are this Mac's home's, as
    # `DeviceList` reads them)
    cals = {home / CAL_FILE}
    entries = config_devices(cfg_path) if cfg_path.is_file() else []
    listed = library / "devices.json" if library is not None else None
    if listed is not None and listed.is_file():
        from tools.migration import devicelistfile as devicelist
        try:
            raw, _ = devicelist.parse(listed.read_bytes())
            entries += deviceentry.checked(raw, home)[0]
        except (OSError, ValueError) as e:
            problems.append(f"{listed}: its calibration paths not read ({e})")
    # …and this Mac's copy of that list, which a launch with the library away opens from
    from tools.migration import devicelistfile as devicelist
    copy_path = home / devicelist.COPY
    try:
        doc = json.loads(copy_path.read_bytes())
    except FileNotFoundError:
        doc = None
    except (OSError, ValueError) as e:
        doc = None
        problems.append(f"{copy_path}: its calibration paths not read ({e})")
    if (isinstance(doc, dict) and doc.get("schema") == devicelist.SCHEMA
            and isinstance(doc.get("devices"), list)):
        raw = [e for e in doc["devices"] if isinstance(e, dict)]
        raw += [w["entry"] for w in doc.get("unwritten", ())
                if isinstance(w, dict) and isinstance(w.get("entry"), dict)]
        entries += deviceentry.checked(raw, home)[0]
    cals |= {Path(e["calibration"]) for e in entries
             if e.get("kind") == "hands" and isinstance(e.get("calibration"), str)
             and e["calibration"]}
    # (a shared list can name any path: only a file in this Mac's home or the library)
    inside = [p.resolve() for p in (home, library) if p is not None]
    for cal in sorted(cals):
        real = cal.resolve()
        if not any(real == p or p in real.parents for p in inside):
            if cal.exists():
                problems.append(f"{cal}: not migrated (outside this Mac's home and the "
                                "library: left as it is)")
            continue
        got = _json_lift(cal, "home", hands_doc, 1, problems=problems)
        if got is not None:
            lifts.append(got)
    # (a list the seed writes has its sends lifted in that one write)
    seeded = {lift.path.resolve() for lift in lifts}
    for path, where in ((copy_path, "home"),
                        *(((listed, "library"),) if listed is not None else ())):
        if path.resolve() in seeded:
            continue
        got = _json_lift(path, where, devices_doc, 2, problems=problems)
        if got is not None:
            lifts.append(got)
    for path, where in ((home / SURFACES_COPY, "home"),
                        *(((library / SURFACES_FILE, "library"),) if library else ())):
        got = _json_lift(path, where, surfaces_doc, 2, sort_keys=True, problems=problems)
        if got is not None:
            lifts.append(got)
    return lifts, problems


def said(lifts: list[Lift]) -> list[str]:
    return [f"{lift.path.name} ({lift.where}): " + "; ".join(lift.notes) for lift in lifts]


def _backup_path(folder: Path, path: Path, home: Path | None) -> Path:
    """Where `path`'s copy goes in `folder`: its path under `home` when it is
    there (``rig/hands.json``), else its name, and a free name either way, so two
    files of one name never share a copy."""
    rel = Path(path.name)
    if home is not None:
        try:
            rel = path.resolve().relative_to(home.resolve())
        except ValueError:
            pass
    got, k = folder / rel, 2
    while got.exists():
        got = folder / rel.with_name(f"{rel.stem}-{k}{rel.suffix}")
        k += 1
    return got


def write(lifts: list[Lift], home: Path) -> tuple[Path | None, list[str]]:
    """Each file first copied into ``<home>/machine-backup-<stamp>/<where>/`` (a
    home file under its path there, `_backup_path`),
    then written whole (`_put`), in order; (the backup folder, a line per file that
    failed). A file whose copy fails is not written, and once a step of a chain
    (`Lift.chain`) fails, the rest of that chain is not written either."""
    if not lifts:
        return None, []
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = home / f"{BACKUP_PREFIX}{stamp}"
    k = 2
    while dest.exists():
        dest = home / f"{BACKUP_PREFIX}{stamp}-{k}"
        k += 1
    problems: list[str] = []
    failed: set[str] = set()
    for lift in lifts:
        if lift.chain and lift.chain in failed:
            problems.append(f"{lift.path}: not written (an earlier step of the {lift.chain} "
                            "failed: run the tool again)")
            continue
        try:
            if lift.old:                # (a file made new has nothing to keep)
                kept = _backup_path(dest / lift.where, lift.path,
                                    home if lift.where == "home" else None)
                kept.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(lift.path, kept)
        except OSError as e:
            problems.append(f"{lift.path}: not written, no backup ({e})")
            failed.add(lift.chain)
            continue
        try:
            _put(lift.path, lift.new)
        except OSError as e:
            problems.append(f"{lift.path}: not written ({e})")
            failed.add(lift.chain)
    return dest, problems


def _put(path: Path, data: bytes) -> None:
    """`data` as the whole of `path`, through a file beside it; an OSError if not."""
    tmp = path.with_name(path.name + ".migrate.tmp")
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
