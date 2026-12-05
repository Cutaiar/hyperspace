"""Rewrite the shape's old ids in Python sources' string literals to today's.

    uv run python tools/shape_ids.py FILE_OR_FOLDER ...

Only the text of string literals (f-strings' literal parts too) is touched,
so an attribute (`view.shape`, `s.zoom`) is never read as an id. In a literal:

- each old param id of the shape (`tools/migration/shapeids.RENAMES`:
  `view.bright` → `shape.1.bright`, `camera.zoom` → `shape.1.scale`,
  `rot.rate.XY` → `shape.1.rate.XY` …) and a head an f-string or a prefix
  test completes (`view.plane.{`, `rot.rate.`, `rot.phase.`, `camera.pan.`);
- the shape node's name as a wire end or canvas id: a literal that is
  exactly `shape.faces` or `render:shape`, and `"shape"` as a wire's
  `"from"` (`{"from": "shape", …}`, `Wire("shape", …)`, a `("shape",
  "scene.geometry")` pair).

What a token map cannot tell apart (words in a sentence, an old-form
migration input) is left to the reader of the diff. Prints the files changed.
"""

from __future__ import annotations

import io
import re
import sys
import tokenize
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.migration.shapeids import RENAMES

_IDS = sorted(RENAMES, key=len, reverse=True)
_ID = re.compile(r"(?<![\w.])(" + "|".join(re.escape(i) for i in _IDS) + r")(?![\w])")
# a head an f-string or a prefix test completes (`f"rot.rate.{name}"`, `"rot.rate."`)
_HEADS = re.compile(r"(?<![\w.#])(view\.plane|rot\.rate|rot\.phase|camera\.pan)\.(?=\{|$|[\"'])")
_HEAD_NEW = {"view.plane": "shape.1.plane", "rot.rate": "shape.1.rate",
             "rot.phase": "shape.1.phase", "camera.pan": "shape.1.position"}
_WHOLE = {"shape.faces": "shape.1.faces", "render:shape": "render:shape.1"}
# `"shape"` as what a wire comes from
_FROM = (re.compile(r"""(["']from["']\s*:\s*["'])shape(["'])"""),
         re.compile(r"""(\bWire\(\s*["'])shape(["'])"""),
         re.compile(r"""(\(\s*["'])shape(["']\s*,\s*["']scene\.geometry["'])"""))


def _literal(text: str) -> str:
    text = _ID.sub(lambda m: RENAMES[m.group(1)], text)
    return _HEADS.sub(lambda m: _HEAD_NEW[m.group(1)] + ".", text)


def rewrite(src: str) -> str:
    """`src` with its string literals' old ids in today's form."""
    out: list[str] = []
    lines = src.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    pos = 0
    strings = (tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", -1),
               getattr(tokenize, "TSTRING_MIDDLE", -1))
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type not in strings:
            continue
        start = offsets[tok.start[0] - 1] + tok.start[1]
        end = offsets[tok.end[0] - 1] + tok.end[1]
        text = src[start:end]
        new = _literal(text)
        body = new[1:-1] if tok.type == tokenize.STRING and new[:1] in "\"'" else None
        if body in _WHOLE:
            new = new[0] + _WHOLE[body] + new[-1]
        if new != text:
            out.append(src[pos:start] + new)
            pos = end
    out.append(src[pos:])
    got = "".join(out)
    for pat in _FROM:
        got = pat.sub(lambda m: f"{m.group(1)}shape.1{m.group(2)}", got)
    return got


def main(argv: list[str]) -> int:
    paths = [Path(a) for a in argv] or [Path(".")]
    files = [f for p in paths for f in ([p] if p.is_file() else sorted(p.rglob("*.py")))]
    for f in files:
        src = f.read_text()
        try:
            new = rewrite(src)
        except (tokenize.TokenError, SyntaxError) as e:
            print(f"{f}: not rewritten ({e})", file=sys.stderr)
            continue
        if new != src:
            f.write_text(new)
            print(f)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
