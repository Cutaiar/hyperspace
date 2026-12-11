#!/usr/bin/env python3
"""Inventory and report the panel's tooltip copy.

    python3 tools/tooltip_audit.py inventory OUT.json
    python3 tools/tooltip_audit.py report IN.json OUT.md
    python3 tools/tooltip_audit.py summary

The inventory is static: tooltip calls, `tip=` keyword arguments and the
string producers their expressions can resolve. Dynamic copy stays in the
inventory by expression and call site rather than by guessed runtime text.
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "hyperspace"
WRAP_CHARS = 65
VARIANT_BREAK = "\n--- variant ---\n"


def rel(path: Path) -> str:
    return path.resolve().relative_to(ROOT).as_posix()


def constant_names(tree: ast.Module) -> dict[str, Any]:
    """Module-level uppercase assignments that literal_eval understands."""
    out: dict[str, Any] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign):
            targets, value = [node.target], node.value
        else:
            continue
        if value is None:
            continue
        try:
            literal = ast.literal_eval(value)
        except (ValueError, TypeError, SyntaxError, MemoryError):
            continue
        for target in targets:
            if isinstance(target, ast.Name) and re.fullmatch(r"[A-Z_][A-Z0-9_]*", target.id):
                out[target.id] = literal
    return out


class Resolver:
    """Best-effort static text resolver for one module's constants."""

    def __init__(self, source: str, constants: dict[str, Any]):
        self.source = source
        self.constants = constants
        self.used: set[str] = set()
        self.scopes: list[dict[str, Any]] = []
        self.byte_lines = source.encode().splitlines(keepends=True)

    def segment(self, node: ast.AST) -> str:
        try:
            first = self.byte_lines[node.lineno - 1][node.col_offset:]
            if node.lineno == node.end_lineno:
                return first[: node.end_col_offset - node.col_offset].decode()
            middle = b"".join(self.byte_lines[node.lineno:node.end_lineno - 1])
            last = self.byte_lines[node.end_lineno - 1][: node.end_col_offset]
            return (first + middle + last).decode()
        except (IndexError, TypeError, UnicodeDecodeError):
            return "?"

    def object(self, node: ast.AST, depth: int = 0) -> Any:
        if depth > 8:
            return None
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            for scope in reversed(self.scopes):
                if node.id in scope:
                    return scope[node.id]
            if node.id in self.constants:
                self.used.add(node.id)
                return self.constants[node.id]
        if isinstance(node, ast.JoinedStr):
            return self.text(node, depth)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = self.object(node.left, depth + 1), self.object(node.right, depth + 1)
            if isinstance(left, str) and isinstance(right, str):
                return left + right
            if isinstance(left, list) and isinstance(right, list):
                return left + right
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
            left = self.object(node.left, depth + 1)
            return left if isinstance(left, str) else None
        if isinstance(node, ast.Subscript):
            container = self.object(node.value, depth + 1)
            key = self.object(node.slice, depth + 1)
            try:
                if isinstance(container, dict):
                    if key in container:
                        return container[key]
                    values = [v for v in container.values() if isinstance(v, str)]
                    return VARIANT_BREAK.join(dict.fromkeys(values)) if values else None
                if isinstance(container, (list, tuple)) and isinstance(key, int):
                    return container[key]
            except (KeyError, IndexError, TypeError):
                return None
        if isinstance(node, ast.Lambda):
            return self.object(node.body, depth + 1)
        if isinstance(node, (ast.IfExp, ast.BoolOp)):
            arms = [node.body, node.orelse] if isinstance(node, ast.IfExp) else node.values
            texts = [t for t in (self.object(arm, depth + 1) for arm in arms)
                     if isinstance(t, str) and t]
            return VARIANT_BREAK.join(dict.fromkeys(texts)) if texts else None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            base = self.object(node.func.value, depth + 1)
            if node.func.attr == "format" and isinstance(base, str):
                return base
            if node.func.attr == "join" and isinstance(base, str) and node.args:
                items = self.object(node.args[0], depth + 1)
                if isinstance(items, (list, tuple)) and all(isinstance(x, str) for x in items):
                    return base.join(items)
        return None

    def text(self, node: ast.AST, depth: int = 0) -> str | None:
        if isinstance(node, ast.JoinedStr):
            parts: list[str] = []
            for value in node.values:
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    parts.append(value.value)
                elif isinstance(value, ast.FormattedValue):
                    named = (self.object(value.value, depth + 1)
                             if isinstance(value.value, ast.Name) else None)
                    parts.append(named if isinstance(named, str)
                                 else "{" + self.segment(value.value) + "}")
                else:
                    return None
            return "".join(parts)
        got = self.object(node, depth)
        return got if isinstance(got, str) else None


def short_expression(text: str, limit: int = 240) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def text_metrics(text: str) -> dict[str, int]:
    def one(variant: str) -> dict[str, int]:
        lines = variant.splitlines() or [variant]
        return {
            "chars": len(variant),
            "lines": len(lines),
            "wrapped_lines": sum(max(1, math.ceil(len(line) / WRAP_CHARS)) for line in lines),
            "sentences": len(re.findall(r"[.!?](?:\s|$)", variant)),
        }

    variants = [one(v) for v in text.split(VARIANT_BREAK)]
    return {key: max(v[key] for v in variants) for key in variants[0]}


def subsystem(file: str) -> str:
    name = Path(file).name
    if file.startswith(("hyperspace/ui_graph", "hyperspace/graphview")):
        return "graph"
    if file.startswith(("hyperspace/ui_routing", "hyperspace/routing")):
        return "routing"
    if file.startswith(("hyperspace/params", "hyperspace/ui_fields", "hyperspace/ui.py")):
        return "controls"
    if file.startswith(("hyperspace/ui_media", "hyperspace/media", "hyperspace/outputs",
                        "hyperspace/ui_surface", "hyperspace/ui_displays")):
        return "media-output"
    if file.startswith(("hyperspace/hands", "hyperspace/ui_pad", "hyperspace/ui_kinect",
                        "hyperspace/apc40", "hyperspace/gamepad", "hyperspace/devices")):
        return "input-devices"
    if file.startswith(("hyperspace/ui_loadable", "hyperspace/ui_strip", "hyperspace/ui_pane",
                        "hyperspace/ui_switcher", "hyperspace/ui_browse", "hyperspace/ui_playlist")):
        return "library-navigation"
    return name.removeprefix("ui_").removesuffix(".py")


class SurfaceScanner(ast.NodeVisitor):
    def __init__(self, file: str, source: str, constants: dict[str, Any]):
        self.file = file
        self.source = source
        self.resolver = Resolver(source, constants)
        self.scope: list[str] = []
        self.rows: list[dict[str, Any]] = []

    def where(self) -> str:
        return ".".join(self.scope) or "<module>"

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.scope.append(node.name)
        self.resolver.scopes.append({})
        self.generic_visit(node)
        self.resolver.scopes.pop()
        self.scope.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def assign(self, target: ast.AST, value: ast.AST | None) -> None:
        if not self.resolver.scopes or not isinstance(target, ast.Name):
            return
        scope = self.resolver.scopes[-1]
        if value is None:
            scope.pop(target.id, None)
            return
        got = self.resolver.object(value)
        if got is None or target.id in scope:
            scope.pop(target.id, None)
        else:
            scope[target.id] = got

    def visit_Assign(self, node: ast.Assign) -> None:
        if len(node.targets) == 1:
            self.assign(node.targets[0], node.value)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.assign(node.target, node.value)
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self.assign(node.target, None)
        self.generic_visit(node)

    def add(self, node: ast.AST, source: str, expression: ast.AST, *, callee: str = "",
            subject: str = "") -> None:
        text = self.resolver.text(expression)
        row = {
            "file": self.file,
            "line": getattr(node, "lineno", 0),
            "function": self.where(),
            "source": source,
            "callee": callee,
            "subject": subject,
            "expression": short_expression(self.resolver.segment(expression)),
            "dynamic": text is None,
            "template": bool(text and ("{" in text or VARIANT_BREAK in text)),
            "text": text,
            "subsystem": subsystem(self.file),
        }
        if text is not None:
            row.update(text_metrics(text))
        self.rows.append(row)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        is_tooltip = ((isinstance(func, ast.Attribute) and func.attr == "tooltip")
                      or (isinstance(func, ast.Name) and func.id == "tooltip"))
        if is_tooltip and node.args:
            self.add(node.args[0], "hover-call", node.args[0], callee=self.resolver.segment(func))
        if (isinstance(func, ast.Attribute) and func.attr == "_tip"
                and len(node.args) >= 2):
            self.add(node.args[1], "hover-call", node.args[1], callee=self.resolver.segment(func))
        for keyword in node.keywords:
            if keyword.arg == "tip":
                subject = ""
                if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    subject = node.args[0].value
                self.add(keyword.value, "tip-kwarg", keyword.value, callee=self.resolver.segment(func), subject=subject)
            elif keyword.arg == "tips":
                if isinstance(keyword.value, (ast.List, ast.Tuple)):
                    for item in keyword.value.elts:
                        self.add(item, "tips-list", item, callee=self.resolver.segment(func))
                else:
                    self.add(keyword.value, "tips-list", keyword.value, callee=self.resolver.segment(func))
        self.generic_visit(node)


def producer_rows(file: str, constants: dict[str, Any], used: set[str]) -> list[dict[str, Any]]:
    rows = []
    for name, value in sorted(constants.items()):
        if not (name.endswith(("_TIP", "_TIPS")) or name == "TIP"):
            continue
        values: list[tuple[str, str]] = []
        if isinstance(value, str):
            values.append(("", value))
        elif isinstance(value, dict):
            values.extend((str(k), v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))
                          if isinstance(v, str))
        for key, text in values:
            rows.append({
                "file": file,
                "name": name,
                "key": key,
                "used": name in used,
                "text": text,
                "subsystem": subsystem(file),
                **text_metrics(text),
            })
    return rows


def scan_file(path: Path) -> dict[str, Any]:
    source = path.read_text(errors="replace")
    tree = ast.parse(source, filename=str(path))
    constants = constant_names(tree)
    scanner = SurfaceScanner(rel(path), source, constants)
    scanner.visit(tree)
    return {
        "surfaces": scanner.rows,
        "producers": producer_rows(rel(path), constants, scanner.resolver.used),
    }


def inventory() -> dict[str, Any]:
    surfaces: list[dict[str, Any]] = []
    producers: list[dict[str, Any]] = []
    skipped: list[str] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        if "dkit/dev" in path.as_posix():
            continue
        try:
            got = scan_file(path)
        except SyntaxError:
            skipped.append(rel(path))
            continue
        surfaces.extend(got["surfaces"])
        producers.extend(got["producers"])
    surfaces.sort(key=lambda r: (r["file"], r["line"], r["expression"]))
    producers.sort(key=lambda r: (r["file"], r["name"], r["key"]))
    return {
        "version": 1,
        "wrap_chars": WRAP_CHARS,
        "surfaces": surfaces,
        "producers": producers,
        "skipped": skipped,
    }


def esc(text: str, limit: int = 120) -> str:
    text = " ".join(text.split()).replace("|", "\\|")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def table(headers: list[str], rows: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    out += ["| " + " | ".join(row) + " |" for row in rows]
    return out


def report(doc: dict[str, Any]) -> str:
    surfaces, producers = doc["surfaces"], doc["producers"]
    static = [r for r in surfaces if r.get("text")]
    dynamic = [r for r in surfaces if not r.get("text")]
    long_static = sorted((r for r in static if r.get("chars", 0) > 160),
                         key=lambda r: -r.get("chars", 0))
    many_lines = sorted((r for r in static if r.get("wrapped_lines", 0) >= 5),
                        key=lambda r: -r.get("wrapped_lines", 0))
    by_file = Counter(r["file"] for r in surfaces)
    by_system = Counter(r["subsystem"] for r in surfaces)
    exact = defaultdict(list)
    for r in static:
        if VARIANT_BREAK not in r["text"]:
            exact[re.sub(r"\s+", " ", r["text"].strip())].append(r)
    duplicates = sorted((v for v in exact.values() if len(v) > 1), key=len, reverse=True)
    unused = [p for p in producers if not p["used"]]

    lines = [
        "# Tooltip audit inventory",
        "",
        f"- Surfaces: **{len(surfaces)}** ({len(static)} statically resolvable, {len(dynamic)} dynamic)",
        f"- Producers: **{len(producers)}** named tooltip strings/templates ({len(unused)} not resolved from a surface)",
        f"- Files with surfaces: **{len(by_file)}**",
        f"- Wrap assumption: **{doc.get('wrap_chars', WRAP_CHARS)} characters**",
        "",
        "## By subsystem",
        "",
        *table(["subsystem", "surfaces"], [[k, str(v)] for k, v in by_system.most_common()]),
        "",
        "## Longest statically resolvable copy",
        "",
        *table(["chars", "wrap lines", "location", "copy"],
               [[str(r.get("chars", 0)), str(r.get("wrapped_lines", 0)),
                 f"`{r['file']}:{r['line']}`", esc(r.get("text") or "")]
                for r in long_static[:80]]),
        "",
        "## Copy estimated at five wrapped lines or more",
        "",
        *table(["wrap lines", "chars", "location", "copy"],
               [[str(r.get("wrapped_lines", 0)), str(r.get("chars", 0)),
                 f"`{r['file']}:{r['line']}`", esc(r.get("text") or "")]
                for r in many_lines[:80]]),
        "",
        "## Dynamic surfaces",
        "",
        "These need runtime capture or manual code inspection; static resolution did not produce copy.",
        "",
        *table(["location", "function", "expression"],
               [[f"`{r['file']}:{r['line']}`", f"`{r['function']}`", esc(r["expression"], 100)]
                for r in dynamic[:160]]),
        "",
        "## Duplicate copy",
        "",
        *table(["copies", "first location", "copy"],
               [[str(len(rows)), f"`{rows[0]['file']}:{rows[0]['line']}`", esc(rows[0].get("text") or "")]
                for rows in duplicates[:80]]),
        "",
        "## Files",
        "",
        *table(["file", "surfaces"], [[f"`{k}`", str(v)] for k, v in by_file.most_common()]),
        "",
    ]
    if doc.get("skipped"):
        lines += ["## Files not parsed", "", *[f"- `{x}`" for x in doc["skipped"]], ""]
    return "\n".join(lines)


def write_json(doc: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")


def cmd_inventory(args) -> int:
    write_json(inventory(), Path(args.out))
    return 0


def cmd_report(args) -> int:
    doc = json.loads(Path(args.inventory).read_text())
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report(doc))
    return 0


def cmd_summary(_args) -> int:
    doc = inventory()
    surfaces = doc["surfaces"]
    static = sum(1 for r in surfaces if r.get("text"))
    print(f"surfaces={len(surfaces)} static={static} dynamic={len(surfaces) - static} "
          f"producers={len(doc['producers'])} files={len({r['file'] for r in surfaces})}")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    inv = sub.add_parser("inventory", help="write the static inventory as JSON")
    inv.add_argument("out")
    inv.set_defaults(func=cmd_inventory)
    rep = sub.add_parser("report", help="write a Markdown report from an inventory")
    rep.add_argument("inventory")
    rep.add_argument("out")
    rep.set_defaults(func=cmd_report)
    summ = sub.add_parser("summary", help="print inventory counts")
    summ.set_defaults(func=cmd_summary)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
