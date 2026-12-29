#!/usr/bin/env python3
"""The GPU layer's wall: no module outside `hyperspace/gpu/` makes a GL call that
can wait for the GPU.

    .venv/bin/python tools/gpu_wall.py check     # 0 while the wall holds
    .venv/bin/python tools/gpu_wall.py list      # every site found, allowed or not

A **site** is one call, by the module, the function it is in (its qualified
name) and the call as written (``fbo.read_into``), in a module of the package
outside `hyperspace/gpu/` and `glguard` (`LAYER`):

- anywhere: a call of `read_into`, `read_chunks` or `read_chunks_into`, or a
  `finish()` with no arguments;
- in a module that names `moderngl`: a call of `read` or `write`, and a read
  of `.elapsed` or `.primitives` that is not itself called, unless the
  receiver is a module the file imports (``machinestore.read``) or a uniform
  (``prog["u_vp"]``, a subscript by a string, or ``cast(moderngl.Uniform, …)``).

A query's `.samples` is not found here (a framebuffer's `samples` is its
multisampling): `glguard` catches it at run time, as it does any call this
reading misses. A site that is no GL call (a file's `read`, a ring's) is in
`NOT_GL` with what it is. Every other site is in `ALLOW`
(`tools/gpu_wall.json`), each naming the DEBT entry it stands on. The list
only shrinks: a site found and not allowed fails, and so does an allowed site
no longer found (take it out)."""

from __future__ import annotations

import ast
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "hyperspace"
ALLOW = ROOT / "tools" / "gpu_wall.json"
DEBT = ROOT / "docs" / "DEBT.md"
LAYER = ("hyperspace.gpu", "hyperspace.glguard")
ANYWHERE = frozenset({"read_into", "read_chunks", "read_chunks_into"})
GL_MODULE = frozenset({"read", "write"})
LOADS = frozenset({"elapsed", "primitives"})

# sites that are no GL call, with what they are
NOT_GL: dict[str, str] = {
    "hyperspace.fractal_gl:put:u.write": "a uniform's value",
    "hyperspace.fx:FxChain._bind_stack:u.write": "a uniform's value",
    "hyperspace.ghost:_put:u.write": "a uniform's value",
    "hyperspace.graph:Delay.stack:get(self.name).read": "the look-back ring's frame at a depth",
    "hyperspace.mandel:reading:got.read": "the safe ranges' own measure (`Reach.read`), no GL",
    "hyperspace.mandel:run:st.gate.read": "the skip gate's own method (its query read is `SkipGate.read`'s)",
    "hyperspace.media.record:Recorder.publish:self._pass.read": "the NV12 pass's own method (its pack is `Nv12Pass.read`'s)",
    "hyperspace.media.remote:Feed.read:self.seen.read": "a shared picture's frame counter",
    "hyperspace.media.remote:Pictures._read:feed.read": "a shared picture's feed",
    "hyperspace.panelmain:_until_eof:stream.read": "a pipe",
    "hyperspace.panelmain:main:pics.read": "the shared pictures' poll",
}


def module_of(path: Path) -> str:
    return ".".join(path.relative_to(ROOT).with_suffix("").parts).removesuffix(".__init__")


def _uniform(node: ast.expr) -> bool:
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) \
            and isinstance(node.slice.value, str):
        return True
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "cast"
            and bool(node.args) and ast.unparse(node.args[0]).endswith("Uniform"))


def _imported(tree: ast.Module) -> set[str]:
    """The names a file binds to modules by its imports."""
    out: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out |= {(a.asname or a.name).split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module is None:
            out |= {a.asname or a.name for a in n.names}
    return out


class _Scan(ast.NodeVisitor):
    def __init__(self, mod: str, gl_module: bool, modules: set[str]):
        self.mod, self.gl_module, self.modules = mod, gl_module, modules
        self.scope: list[str] = []
        self.sites: list[tuple[str, int]] = []
        self._called: set[int] = set()

    def _qual(self) -> str:
        return ".".join(self.scope) or "<module>"

    def _visit_scope(self, node) -> None:
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = _visit_scope

    def _add(self, node: ast.AST, text: str) -> None:
        self.sites.append((f"{self.mod}:{self._qual()}:{text}", getattr(node, "lineno", 0)))

    def visit_Call(self, node: ast.Call) -> None:
        f = node.func
        if isinstance(f, ast.Attribute):
            name = f.attr
            self._called.add(id(f))
            mod_receiver = isinstance(f.value, ast.Name) and f.value.id in self.modules
            hit = (name in ANYWHERE
                   or (name == "finish" and not node.args and not node.keywords)
                   or (self.gl_module and name in GL_MODULE and not _uniform(f.value)
                       and not mod_receiver))
            if hit:
                self._add(node, f"{ast.unparse(f.value)}.{name}")
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if self.gl_module and node.attr in LOADS and isinstance(node.ctx, ast.Load) \
                and id(node) not in self._called:
            self._add(node, f"{ast.unparse(node.value)}.{node.attr}")
        self.generic_visit(node)


def scan(pkg: Path = PKG) -> dict[str, list[int]]:
    """Every site of the package outside the layer: key → its lines."""
    out: dict[str, list[int]] = {}
    for path in sorted(pkg.rglob("*.py")):
        mod = module_of(path)
        if any(mod == m or mod.startswith(m + ".") for m in LAYER):
            continue
        src = path.read_text()
        tree = ast.parse(src, str(path))
        s = _Scan(mod, re.search(r"\bmoderngl\b", src) is not None, _imported(tree))
        s.visit(tree)
        for key, line in s.sites:
            out.setdefault(key, []).append(line)
    return out


def allowed() -> dict[str, str]:
    """`ALLOW`'s sites, each with its DEBT slug."""
    return json.loads(ALLOW.read_text())["sites"]


def wall(found: dict[str, list[int]] | None = None) -> list[str]:
    """What breaks the wall, in words; empty while it holds."""
    found = scan() if found is None else found
    allow = allowed()
    slugs = set(re.findall(r"^### (\S+)$", DEBT.read_text(), re.MULTILINE))
    out = []
    for key, lines in sorted(found.items()):
        if key in NOT_GL or key in allow:
            continue
        mod = key.split(":", 1)[0]
        out.append(f"{key} (lines {', '.join(map(str, lines))} of {mod}) waits for the GPU outside "
                   "the layer: use `hyperspace.gpu`")
    for key, slug in sorted(allow.items()):
        if key not in found:
            out.append(f"{key} is allowed but no longer found: take it out of {ALLOW.name}")
        if slug not in slugs:
            out.append(f"{key} names DEBT {slug!r}, which DEBT.md does not have")
    for key in sorted(NOT_GL):
        if key not in found:
            out.append(f"{key} is in NOT_GL but no longer found: take it out")
    return out


def check() -> int:
    breaches = wall()
    if breaches:
        print("gpu wall: GL calls that can wait, outside the GPU layer:\n  " + "\n  ".join(breaches))
        return 1
    n = Counter(allowed().values())
    print(f"gpu wall: the wall holds ({sum(n.values())} sites allowed, each on a DEBT entry; "
          f"{len(NOT_GL)} no GL call)")
    return 0


def main(argv: list[str]) -> int:
    if argv[1:] == ["check"]:
        return check()
    if argv[1:] == ["list"]:
        allow = allowed()
        for key, lines in sorted(scan().items()):
            tag = "not GL" if key in NOT_GL else (f"DEBT {allow[key]}" if key in allow else "NOT ALLOWED")
            print(f"{tag:>40}  {key}  {lines}")
        return 0
    print("usage: gpu_wall.py check | list", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
