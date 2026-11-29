#!/usr/bin/env python3
"""The facts the test-suite audit works from, and the checks that hold its agents to them.

    .venv/bin/python tools/suite_audit.py inventory <dir>        every test, its tier, its doc references
    .venv/bin/python tools/suite_audit.py coverage <dir> [-n N] [pytest args...]
                                                               what each test runs (one coverage context a test)
    python3 tools/suite_audit.py areas <dir> [--size 100] [--keep a,b]  each test under its architecture part,
                                                               in units an agent reads at once; --keep leaves
                                                               parts already read as they were
    python3 tools/suite_audit.py validate <dir> <file.json>      a spec, reading, challenge or rebuild file
    python3 tools/suite_audit.py tally <dir>                     readings + challenges -> verdicts.json and totals

`coverage` needs pytest-cov, which the project doesn't depend on:
`uv pip install --python .venv/bin/python pytest-cov` (the next `uv sync` drops it).

`<dir>` is the audit's working folder, outside the repository. The
`.claude/workflows/test-audit.js` workflow reads and writes it; the method is in its header.

The audit asks of every test what it protects, not what it happens to run. Coverage is
used twice and decides nothing: to file each test under the architecture part whose
code it drives (`areas`), and as hints in the unit files (`unique` lines no other test
reaches, `same_as` tests with the identical footprint).

Every file an agent writes goes through `validate`, which checks it against the
inventory: real test ids, every test of a unit judged exactly once, outcome ids that
exist in the part's spec. `tally` applies the challenges to the readings and is the
only place a verdict is decided.

Standard library only, except `coverage`, which runs pytest-cov.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
TESTS = ROOT / "tests"

# The parts of ARCHITECTURE.md §1, by module. The first matching prefix wins, so a
# package's exception comes before the package.
AREAS: list[tuple[str, tuple[str, ...]]] = [
    ("panel", ("hyperspace/hands/panel.py", "hyperspace/ui", "hyperspace/dkit/", "hyperspace/control.py",
               "hyperspace/graphview.py", "hyperspace/imgui_gl.py", "hyperspace/nodemode.py",
               "hyperspace/seq_page.py", "hyperspace/node_desk.py", "hyperspace/groupwords.py")),
    ("registry", ("hyperspace/params.py", "hyperspace/tapers.py", "hyperspace/writes.py")),
    ("routing", ("hyperspace/routing", "hyperspace/modgraph.py", "hyperspace/modifiers.py",
                 "hyperspace/motion.py", "hyperspace/players.py", "hyperspace/pointer.py",
                 "hyperspace/pinch.py")),
    ("learn", ("hyperspace/learn.py",)),
    ("devices", ("hyperspace/devices.py", "hyperspace/devicelist.py", "hyperspace/midi",
                 "hyperspace/apc40.py", "hyperspace/generic.py", "hyperspace/idle_lights.py",
                 "hyperspace/gamepad.py", "hyperspace/pads/", "hyperspace/hands/",
                 "hyperspace/bridge.py", "hyperspace/osc.py", "hyperspace/kinect.py",
                 "hyperspace/hotplug.py", "hyperspace/poi", "hyperspace/totem.py")),
    ("audio", ("hyperspace/audio.py", "hyperspace/analy", "hyperspace/bands.py",
               "hyperspace/offline.py")),
    ("modulators", ("hyperspace/modbank.py", "hyperspace/lfo.py", "hyperspace/envelope.py",
                    "hyperspace/sequencer.py", "hyperspace/tempo.py")),
    ("world", ("hyperspace/world.py", "hyperspace/grip.py")),
    ("graph", ("hyperspace/graph.py",)),
    ("media", ("hyperspace/media", "hyperspace/media_tex.py")),
    ("library", ("hyperspace/library.py", "hyperspace/loadable.py", "hyperspace/patches.py",
                 "hyperspace/config.py", "tools/migration/graphmigrate.py", "hyperspace/sharedfile.py",
                 "hyperspace/playlist.py", "hyperspace/scenes", "tools/migration/palettecompat.py")),
    ("undo", ("hyperspace/undo.py",)),
    ("render", ("hyperspace/geometry.py", "hyperspace/fractal", "hyperspace/mandel.py",
                "hyperspace/shapeframe.py", "hyperspace/view.py", "hyperspace/field.py",
                "hyperspace/render.py", "hyperspace/glsl.py", "hyperspace/fx.py",
                "hyperspace/masks.py", "tools/migration/lookback.py", "hyperspace/dream",
                "hyperspace/segment.py", "hyperspace/ghost.py", "hyperspace/handmesh.py",
                "hyperspace/outputs.py", "hyperspace/overlay.py", "hyperspace/patterns.py",
                "hyperspace/previews.py", "hyperspace/stack.py", "hyperspace/shaders")),
    ("host", ("hyperspace/app.py", "hyperspace/hotreload.py", "hyperspace/hot_slots.py",
              "hyperspace/placement.py", "hyperspace/watchdog.py", "hyperspace/headless.py",
              "hyperspace/deck.py", "hyperspace/displays.py", "hyperspace/pacing.py",
              "hyperspace/replay.py")),
]
# A test that runs no line of hyperspace/: it checks the repository itself (docs,
# tools, CI, the type ratchet) or code outside the package.
CONTRACTS = "contracts"
AREA_NAMES = [a for a, _ in AREAS] + [CONTRACTS]

VERDICTS = ("keep", "cut", "rewrite")
CUT_REASONS = {
    "dead": "its subject is gone from the app, or lives only under tests/",
    "history": "guards how the code got here: a finished migration, a retired name's absence, a plan's step",
    "detail": "pins an internal choice no outcome depends on; a correct refactor breaks it",
    "duplicate": "another kept test proves the same outcome (covered_by names it)",
    "insolvent": "cannot fail, or its body does not check what its name claims",
}
LENSES = ("cuts", "keeps")


# --------------------------------------------------------------------------- pytest plugin
# `inventory` and `coverage` load this module into pytest (`-p suite_audit`) so the
# markers conftest applies by name are read after it has applied them.

def pytest_addoption(parser):
    parser.addoption("--suite-audit-out", default=None)


def pytest_collection_finish(session):
    out = session.config.getoption("--suite-audit-out")
    if not out or hasattr(session.config, "workerinput"):
        return
    items = []
    for item in session.items:
        path = Path(str(item.path)).resolve()
        try:
            rel = path.relative_to(ROOT).as_posix()
        except ValueError:
            rel = path.as_posix()
        loc = item.location[1] if item.location else None
        items.append({
            "id": item.nodeid,
            "file": rel,
            "func": getattr(item, "originalname", None) or item.name,
            "line": (loc + 1) if isinstance(loc, int) else None,
            "tiers": sorted(m.name for m in item.iter_markers()
                            if m.name in ("golden", "slow", "live", "sweep")),
        })
    Path(out).write_text(json.dumps(items))


# --------------------------------------------------------------------------- helpers

def _load(d: Path, name: str):
    p = d / name
    if not p.exists():
        sys.exit(f"{p} is missing: run the step that writes it first")
    return json.loads(p.read_text())


def _base(test_id: str) -> str:
    """`tests/test_x.py::test_a[case]` -> `tests/test_x.py::test_a`."""
    return test_id.split("[", 1)[0]


def _short(param: str, n: int = 48) -> str:
    return param if len(param) <= n else param[: n - 1] + "…"


def _pytest(args: list[str], env_extra: dict | None = None) -> int:
    env = dict(os.environ)
    # this checkout's package first (a worktree run with the main checkout's venv)
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(ROOT), str(ROOT / "tools"), env.get("PYTHONPATH")]))
    env.update(env_extra or {})
    cmd = [sys.executable, "-m", "pytest", "-p", "suite_audit", "-p", "no:cacheprovider", *args]
    print("+", " ".join(cmd), file=sys.stderr)
    return subprocess.call(cmd, cwd=ROOT, env=env)


def _doc_refs(items: list[dict]) -> dict[str, list[str]]:
    """Test function names that a doc, a plan, the review rules or conftest's tier
    tables name: deleting one breaks a reference somewhere (and is a sign of gravity)."""
    by_func = defaultdict(set)
    for it in items:
        by_func[it["func"]].add(it["file"])
    sources = [*ROOT.glob("docs/**/*.md"), REPO / "REVIEW.md", REPO / "README.md",
               ROOT / "README.md", TESTS / "conftest.py", *ROOT.glob("tools/*.py"),
               *REPO.glob(".github/workflows/*.yml"), *REPO.glob(".claude/skills/**/*.md")]
    word = re.compile(r"\btest_\w+")
    refs = defaultdict(set)
    for src in sources:
        if not src.is_file() or src.resolve() == Path(__file__).resolve():
            continue
        rel = src.resolve().relative_to(REPO).as_posix()
        for name in set(word.findall(src.read_text(errors="replace"))):
            if name in by_func:
                refs[name].add(rel)
    return {k: sorted(v) for k, v in refs.items()}


def _durations(d: Path) -> dict[str, float]:
    """Seconds a test, from the coverage run's JUnit report (under coverage: compare,
    don't quote), with tests/ci_durations.json's slow tests over it where it names them."""
    out: dict[str, float] = {}
    junit = d / "junit.xml"
    if junit.exists():
        import xml.etree.ElementTree as ET
        for case in ET.parse(junit).iter("testcase"):
            cls, name = case.get("classname", ""), case.get("name", "")
            parts = cls.split(".")
            # classname "tests.test_x" or "tests.test_x.TestClass"
            file = "/".join(parts[:2]) + ".py" if len(parts) >= 2 else cls
            rest = "::".join(parts[2:] + [name])
            out[f"{file}::{rest}"] = float(case.get("time") or 0)
    ci = TESTS / "ci_durations.json"
    if ci.exists():
        for k, v in json.loads(ci.read_text()).get("tests", {}).items():
            out.setdefault(k, float(v))
    return out


# --------------------------------------------------------------------------- inventory

def cmd_inventory(d: Path) -> None:
    d.mkdir(parents=True, exist_ok=True)
    raw = d / "collected.json"
    rc = _pytest(["--all", "--collect-only", "-q", "-n0", f"--suite-audit-out={raw}"])
    if not raw.exists():
        sys.exit(f"collection wrote nothing (pytest exit {rc})")
    items = json.loads(raw.read_text())
    refs = _doc_refs(items)
    for it in items:
        it["refs"] = refs.get(it["func"], [])
    (d / "inventory.json").write_text(json.dumps({"tests": items}, indent=0))
    files = {it["file"] for it in items}
    print(f"{len(items)} tests in {len(files)} files -> {d / 'inventory.json'}")


# --------------------------------------------------------------------------- coverage

def cmd_coverage(d: Path, rest: list[str]) -> None:
    """One coverage context a test, lines of `hyperspace/` only. Failures don't stop it:
    a test that fails on Linux still ran its lines, and the audit wants the footprint."""
    _need_cov()
    workers = "4"
    if rest[:1] == ["-n"]:
        workers, rest = rest[1], rest[2:]
    cov = d / ".coverage"
    rc = _pytest(["--all", "-q", "-n", workers, "--cov=hyperspace", "--cov-context=test",
                  "--cov-report=", f"--junitxml={d / 'junit.xml'}", "--timeout=300", *rest],
                 env_extra=_cov_env(cov))
    if not cov.exists():
        sys.exit(f"no coverage data (pytest exit {rc})")
    footprints = _footprints(cov, phases=("run",))
    (d / "footprints.json").write_text(json.dumps(footprints))
    print(f"pytest exit {rc}; footprints for {len(footprints)} tests -> {d / 'footprints.json'}")


def _cov_env(cov: Path) -> dict[str, str]:
    """The ctrace core: sys.monitoring, the default on 3.12+, stops reporting a line
    once it has run, so each line lands in the first test context that ran it and a
    per-test footprint is missing most of what the test ran."""
    return {"COVERAGE_FILE": str(cov), "COVERAGE_CORE": "ctrace"}


def _need_cov() -> None:
    try:
        import pytest_cov  # noqa: F401
    except ImportError:
        sys.exit("pytest-cov is not in this venv (a `uv sync` drops it): "
                 "uv pip install --python .venv/bin/python pytest-cov")


def _footprints(cov: Path, phases=("run",)) -> dict[str, list[int]]:
    """test id -> sorted line keys (file index * 100000 + line). Read straight from
    coverage's SQLite: contexts_by_lineno is per file and slow at 10,000 contexts."""
    db = sqlite3.connect(cov)
    files = {fid: p for fid, p in db.execute("select id, path from file")}
    ctx = {cid: c for cid, c in db.execute("select id, context from context")}
    keep = {}
    for cid, c in ctx.items():
        if not c or "|" not in c:
            continue
        test, phase = c.rsplit("|", 1)
        if phase in phases:
            keep[cid] = test
    order = {fid: i for i, fid in enumerate(sorted(files, key=lambda f: files[f]))}
    d_paths = {str(order[f]): _rel(files[f]) for f in files}
    from coverage.numbits import numbits_to_nums
    out = defaultdict(set)
    for fid, cid, bits in db.execute("select file_id, context_id, numbits from line_bits"):
        test = keep.get(cid)
        if test is None:
            continue
        base = order[fid] * 100000
        out[test].update(base + n for n in numbits_to_nums(bits))
    result = {t: sorted(v) for t, v in out.items()}
    result["__files__"] = d_paths
    return result


def _rel(p: str) -> str:
    """`hyperspace/render.py`, whichever checkout ran it: a worktree imports its own
    package or the main checkout's editable one, and the two must compare."""
    p = Path(p).as_posix()
    i = p.rfind("/hyperspace-python/")
    return p[i + len("/hyperspace-python/"):] if i >= 0 else p


# --------------------------------------------------------------------------- areas

def area_of(path: str) -> str | None:
    for name, prefixes in AREAS:
        if any(path.startswith(p) for p in prefixes):
            return name
    return None


def cmd_areas(d: Path, size: int, keep: list[str]) -> None:
    inv = _load(d, "inventory.json")["tests"]
    fp_path = d / "footprints.json"
    if not fp_path.exists():
        sys.exit("no footprints.json: run `coverage` first; a test's part is read from what it runs")
    fps = json.loads(fp_path.read_text())
    file_names = fps.pop("__files__", {})
    secs = _durations(d)
    sets = {t: frozenset(v) for t, v in fps.items()}

    case_ids = defaultdict(list)
    for it in inv:
        case_ids[_base(it["id"])].append(it["id"])
    fsets = {}
    for b, cs in case_ids.items():
        got = [sets[c] for c in cs if c in sets]
        fsets[b] = frozenset().union(*got) if got else frozenset()
    fhits = Counter(k for fs in fsets.values() for k in fs)
    by_set = defaultdict(list)
    for b, fs in fsets.items():
        if fs:
            by_set[fs].append(b)

    # A test file named for a module (test_deck_crossfade.py -> deck.py) belongs to that
    # module's part: what a test sets up with runs as many lines as what it checks.
    # Otherwise a test belongs to the part whose lines it runs, each line weighted by
    # how few tests run it: the registry's build runs under nearly every test.
    named = {}
    for it in inv:
        if it["file"] not in named:
            named[it["file"]] = _named_area(it["file"])
    unmapped = Counter()
    area = {}
    for b, fs in fsets.items():
        file = b.split("::", 1)[0]
        if named.get(file):
            area[b] = named[file]
            continue
        score = defaultdict(float)
        for k in fs:
            path = file_names.get(str(k // 100000), "?")
            a = area_of(path)
            if a is None:
                unmapped[path] += 1
                continue
            score[a] += 1.0 / fhits[k]
        area[b] = max(score, key=score.get) if score else CONTRACTS

    first = {}
    for it in inv:
        first.setdefault(_base(it["id"]), it)
    by_area = defaultdict(list)
    for b in case_ids:
        by_area[area[b]].append(b)

    # a part already read keeps its units: its readings and challenges name them
    out_dir = d / "units"
    out_dir.mkdir(exist_ok=True)
    prev = json.loads((d / "areas.json").read_text())["units"] if (d / "areas.json").exists() else []
    kept = [u for u in prev if u["area"] in keep]
    missing = set(keep) - {u["area"] for u in kept}
    if missing:
        sys.exit(f"--keep {', '.join(sorted(missing))}: no units of that part in {d / 'areas.json'}")
    for old in out_dir.glob("*.json"):
        if old.name.split(".")[0].rsplit("-", 1)[0] not in keep:
            old.unlink()
    index = list(kept)
    for a in AREA_NAMES:
        if a in keep:
            continue
        bases = sorted(by_area.get(a, []), key=lambda b: (first[b]["file"], first[b]["line"] or 0))
        if not bases:
            continue
        # units of about `size` functions; a file is split only when it alone is larger
        units, cur = [], []
        for f, grp in _group_by_file(bases, first):
            if cur and len(cur) + len(grp) > size * 1.3:
                units.append(cur)
                cur = []
            while len(grp) > size * 1.3:
                units.append(grp[:size])
                grp = grp[size:]
            cur += grp
        if cur:
            units.append(cur)
        for i, ub in enumerate(units, 1):
            uid = f"{a}-{i}"
            rows = [_row(b, first[b], case_ids[b], secs, fsets, fhits, by_set) for b in ub]
            files = sorted({first[b]["file"] for b in ub})
            targets = Counter()
            for b in ub:
                for k in fsets[b]:
                    targets[file_names.get(str(k // 100000), "?")] += 1
            head = {"unit": uid, "area": a, "files": files,
                    "targets": [f for f, _ in targets.most_common(8)],
                    "functions": len(rows), "cases": sum(len(case_ids[b]) for b in ub)}
            body = ",\n".join(json.dumps(r, separators=(",", ":")) for r in rows)
            (out_dir / f"{uid}.json").write_text(
                json.dumps(head, separators=(",", ":"))[:-1] + ',"tests":[\n' + body + "\n]}\n")
            index.append({"unit": uid, "area": a, "files": files, "functions": len(rows),
                          "cases": head["cases"],
                          "seconds": round(sum(r.get("seconds", 0.0) for r in rows), 1)})
    areas = {}
    for u in index:
        s = areas.setdefault(u["area"], {"area": u["area"], "units": [], "functions": 0, "cases": 0})
        s["units"].append(u["unit"])
        s["functions"] += u["functions"]
        s["cases"] += u["cases"]
    (d / "areas.json").write_text(json.dumps({"areas": list(areas.values()), "units": index}, indent=1))
    for s in areas.values():
        print(f"{s['area']:<11} {s['cases']:>6} tests  {s['functions']:>5} functions  {len(s['units'])} units")
    print(f"{len(inv)} tests -> {len(index)} units in {len(areas)} parts -> {d / 'areas.json'}")
    if unmapped:
        print("lines in modules no part names (add them to AREAS):",
              ", ".join(f"{p} ({n})" for p, n in unmapped.most_common(12)), file=sys.stderr)


def _named_area(file: str) -> str | None:
    """The part of the module a test file is named for, the longest name first:
    test_ui_desk_lights.py tries ui_desk_lights, ui_desk, then ui."""
    parts = Path(file).stem.removeprefix("test_").split("_")
    for n in range(len(parts), 0, -1):
        name = "_".join(parts[:n])
        for rel in (f"hyperspace/{name}.py", f"hyperspace/{name}/"):
            if (ROOT / rel).exists():
                return area_of(rel)
    return None


def _group_by_file(bases, first):
    out = []
    for b in bases:
        f = first[b]["file"]
        if out and out[-1][0] == f:
            out[-1][1].append(b)
        else:
            out.append((f, [b]))
    return out


def _row(b, t, cs, secs, fsets, fhits, by_set) -> dict:
    """One row a test function: its parametrized cases fold into it, because an id can
    be enormous (a fuzz case is its input) and an agent judges a function, not a case."""
    row = {"id": b, "line": t["line"]}
    if len(cs) > 1:
        row["cases"] = len(cs)
        row["params"] = [_short(c[len(b):]) for c in cs[:4]]
    for k in ("tiers", "refs"):
        if t.get(k):
            row[k] = t[k]
    sec = round(sum(secs.get(c, 0.0) for c in cs), 3)
    if sec:
        row["seconds"] = sec
    fs = fsets.get(b)
    if fs:
        cov = {"lines": len(fs), "unique": sum(1 for k in fs if fhits[k] == 1)}
        same = [o for o in by_set.get(fs, []) if o != b][:6]
        if same:
            cov["same_as"] = same
        row["cov"] = cov
    return row


# --------------------------------------------------------------------------- validate

def _units(d: Path) -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text()) for p in sorted((d / "units").glob("*.json"))}


def _all_ids(units: dict[str, dict]) -> dict[str, str]:
    """test function id -> unit id."""
    return {t["id"]: uid for uid, u in units.items() for t in u["tests"]}


def _spec_ids(d: Path, area: str) -> set[str]:
    p = d / "spec" / f"{area}.json"
    return {o["id"] for o in json.loads(p.read_text()).get("outcomes", [])} if p.exists() else set()


def cmd_validate(d: Path, file: Path) -> int:
    doc = json.loads(file.read_text())
    units = _units(d)
    errs = []
    kind = file.parent.name
    if kind == "spec":
        errs = _check_spec(doc, file.stem)
    elif kind == "readings":
        errs = _check_reading(d, doc, units, file.stem)
    elif kind == "challenges":
        errs = _check_challenge(d, doc, units, file.stem)
    elif kind == "rebuild":
        errs = _check_rebuild(d, doc, units, file.stem)
    else:
        errs = [f"{file} is not under spec/, readings/, challenges/ or rebuild/ of the audit folder"]
    for e in errs[:60]:
        print("✗", e)
    if len(errs) > 60:
        print(f"... {len(errs) - 60} more")
    print("ok" if not errs else f"{len(errs)} problem(s) in {file}")
    return 1 if errs else 0


def _check_spec(doc, area) -> list[str]:
    errs = []
    if doc.get("area") != area:
        errs.append(f"area must be {area!r}")
    seen = set()
    for o in doc.get("outcomes", []):
        oid = o.get("id", "")
        if not re.fullmatch(rf"{re.escape(area)}\.\d+", oid):
            errs.append(f"outcome id {oid!r}: ids are {area}.<n>")
        if oid in seen:
            errs.append(f"{oid}: used twice")
        seen.add(oid)
        if o.get("severity") not in (1, 2, 3):
            errs.append(f"{oid}: severity is 1, 2 or 3")
        for k in ("outcome", "breaks_as", "where"):
            if not o.get(k):
                errs.append(f"{oid}: {k} is empty")
    if not seen:
        errs.append("no outcomes")
    return errs


def _check_reading(d, doc, units, uid) -> list[str]:
    errs = []
    if uid not in units:
        return [f"no unit {uid} in {d / 'units'}"]
    unit = units[uid]
    ids = _all_ids(units)
    spec = _spec_ids(d, unit["area"])
    if not spec:
        errs.append(f"no spec/{unit['area']}.json: the spec is written before the readings")
    new = {f"new.{i}" for i in range(1, len(doc.get("spec_missing", [])) + 1)}
    for i, m in enumerate(doc.get("spec_missing", []), 1):
        if not m.get("outcome") or m.get("severity") not in (1, 2, 3):
            errs.append(f"spec_missing new.{i}: needs an outcome and a severity 1-3")
    want = [t["id"] for t in unit["tests"]]
    got = Counter(r.get("id") for r in doc.get("tests", []))
    for t in want:
        if got[t] == 0:
            errs.append(f"{t}: not judged")
        elif got[t] > 1:
            errs.append(f"{t}: judged {got[t]} times")
    for t in got:
        if t not in set(want):
            errs.append(f"{t!r}: not a test function of {uid} (copy ids from the unit file)")
    for r in doc.get("tests", []):
        t, v = r.get("id"), r.get("verdict")
        if v not in VERDICTS:
            errs.append(f"{t}: verdict is one of {VERDICTS}")
            continue
        if not r.get("why"):
            errs.append(f"{t}: why is empty")
        if v in ("keep", "rewrite"):
            oc = r.get("outcomes") or []
            if not oc:
                errs.append(f"{t}: a {v} names the outcome(s) it protects")
            for o in oc:
                if o not in spec and o not in new:
                    errs.append(f"{t}: outcome {o!r} is not in spec/{unit['area']}.json or spec_missing")
            if v == "rewrite" and not r.get("rewrite"):
                errs.append(f"{t}: a rewrite says what the test should assert instead (rewrite)")
        else:
            if r.get("reason") not in CUT_REASONS:
                errs.append(f"{t}: a cut's reason is one of {sorted(CUT_REASONS)}")
            if r.get("reason") == "duplicate" and r.get("covered_by") not in ids:
                errs.append(f"{t}: a duplicate's covered_by is a collected test function id")
    return errs


def _check_challenge(d, doc, units, stem) -> list[str]:
    uid, _, lens = stem.rpartition(".")
    if lens not in LENSES:
        return [f"challenge files are <unit>.<lens>.json, lens one of {LENSES}"]
    rp = d / "readings" / f"{uid}.json"
    if not rp.exists():
        return [f"no readings/{uid}.json"]
    readings = {r["id"]: r for r in json.loads(rp.read_text())["tests"]}
    side = {"cut"} if lens == "cuts" else {"keep", "rewrite"}
    want = {t for t, r in readings.items() if r["verdict"] in side}
    errs = []
    got = Counter(v.get("id") for v in doc.get("verdicts", []))
    for t in sorted(want - set(got)):
        errs.append(f"{t}: no verdict")
    for t in sorted(set(got) - want):
        errs.append(f"{t}: not a {'cut' if lens == 'cuts' else 'keep or rewrite'} in readings/{uid}.json")
    for t, n in got.items():
        if n > 1:
            errs.append(f"{t}: {n} verdicts")
    spec = _spec_ids(d, units[uid]["area"]) if uid in units else set()
    for v in doc.get("verdicts", []):
        t = v.get("id")
        if not isinstance(v.get("overturn"), bool) or not v.get("why"):
            errs.append(f"{t}: needs overturn (true/false) and why")
            continue
        if v["overturn"] and lens == "cuts":
            if not v.get("break"):
                errs.append(f"{t}: overturning a cut names the break that would get through (break)")
            if not v.get("outcomes") or any(o not in spec for o in v["outcomes"]):
                errs.append(f"{t}: overturning a cut names the spec outcome(s) that break would hurt")
        if v["overturn"] and lens == "keeps" and v.get("reason") not in CUT_REASONS:
            errs.append(f"{t}: overturning a keep gives a cut reason, one of {sorted(CUT_REASONS)}")
    return errs


def _final(d: Path, uid: str) -> dict[str, dict]:
    """The verdict on every test function of a unit once its challenges are applied."""
    rp = d / "readings" / f"{uid}.json"
    if not rp.exists():
        return {}
    out = {r["id"]: dict(r, overturned=False) for r in json.loads(rp.read_text())["tests"]}
    for lens in LENSES:
        cp = d / "challenges" / f"{uid}.{lens}.json"
        if not cp.exists():
            continue
        for v in json.loads(cp.read_text()).get("verdicts", []):
            r = out.get(v.get("id"))
            if not r or not v.get("overturn"):
                continue
            r["overturned"] = True
            r["challenge"] = v.get("why")
            if lens == "cuts":
                r["verdict"], r["outcomes"] = "keep", v.get("outcomes", [])
                r["break"] = v.get("break")
            else:
                r["verdict"], r["reason"] = "cut", v.get("reason")
    return out


def _check_rebuild(d, doc, units, area) -> list[str]:
    errs = []
    if doc.get("area") != area:
        errs.append(f"area must be {area!r}")
    spec = _spec_ids(d, area)
    survivors, cut = set(), set()
    for uid, u in units.items():
        if u["area"] != area:
            continue
        fin = _final(d, uid)
        if not fin:
            errs.append(f"no readings/{uid}.json")
        for t, r in fin.items():
            (survivors if r["verdict"] != "cut" else cut).add(t)
    placed = Counter()
    news = set()
    for f in doc.get("files", []):
        p = f.get("path", "")
        if not p.startswith(f"tests/{area}/") or not p.endswith(".py"):
            errs.append(f"file {p!r}: the rebuilt part's files are tests/{area}/test_<topic>.py")
        for t in f.get("tests", []):
            name = t.get("name", "?")
            if t.get("how") not in ("as-is", "merge", "rewrite", "new"):
                errs.append(f"{p}::{name}: how is as-is, merge, rewrite or new")
            for o in t.get("outcomes") or []:
                if o not in spec:
                    errs.append(f"{p}::{name}: outcome {o!r} is not in spec/{area}.json")
                news.add(o)
            if not t.get("outcomes"):
                errs.append(f"{p}::{name}: names the outcome(s) it proves")
            if t.get("how") != "new" and not t.get("from"):
                errs.append(f"{p}::{name}: says which kept tests it is built from (from)")
            for s in t.get("from") or []:
                placed[s] += 1
                if s in cut:
                    errs.append(f"{p}::{name}: built from {s}, which was cut")
                elif s not in survivors:
                    errs.append(f"{p}::{name}: {s!r} is not a test function of this part")
    for s in sorted(survivors - set(placed)):
        errs.append(f"{s}: kept, but no rebuilt test is built from it")
    for s, n in placed.items():
        if n > 1:
            errs.append(f"{s}: built into {n} tests; each kept test lands in one")
    gaps = set(doc.get("gaps") or [])
    for o in sorted(spec - news - gaps):
        errs.append(f"outcome {o}: no rebuilt test proves it and it is not listed under gaps")
    return errs


# --------------------------------------------------------------------------- tally

def cmd_tally(d: Path) -> None:
    units = _units(d)
    out = {"areas": {}, "missing": []}
    tot = Counter()
    for uid, u in units.items():
        fin = _final(d, uid)
        if not fin:
            out["missing"].append(uid)
            continue
        cases = {t["id"]: t.get("cases", 1) for t in u["tests"]}
        a = out["areas"].setdefault(u["area"], {"functions": Counter(), "cases": Counter(),
                                                "cut_reasons": Counter(), "overturned": Counter(),
                                                "tests": {}})
        for t, r in fin.items():
            v = r["verdict"]
            a["functions"][v] += 1
            a["cases"][v] += cases.get(t, 1)
            tot[v] += cases.get(t, 1)
            if v == "cut":
                a["cut_reasons"][r.get("reason", "?")] += cases.get(t, 1)
            if r["overturned"]:
                a["overturned"]["to_" + v] += 1
            a["tests"][t] = r
    before = sum(t.get("cases", 1) for u in units.values() for t in u["tests"])
    judged = sum(tot.values())
    out["totals"] = {"tests_before": before, "tests_judged": judged,
                     "keep": tot["keep"], "rewrite": tot["rewrite"], "cut": tot["cut"],
                     "units_missing": len(out["missing"])}
    # parts finish at different times and each tallies: replace the file whole
    tmp = d / f"verdicts.json.{os.getpid()}"
    tmp.write_text(json.dumps(out, indent=1, default=dict))
    tmp.replace(d / "verdicts.json")
    print(json.dumps(out["totals"], indent=1))
    for name, a in out["areas"].items():
        print(f"{name:<11} keep {a['cases']['keep']:>5}  rewrite {a['cases']['rewrite']:>4}  "
              f"cut {a['cases']['cut']:>5}  {dict(a['cut_reasons'])}")
    if out["missing"]:
        print(f"units with no readings: {', '.join(out['missing'])}")


# --------------------------------------------------------------------------- main

def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 1
    cmd, d, rest = argv[0], Path(argv[1]).resolve(), argv[2:]
    if cmd == "inventory":
        cmd_inventory(d)
    elif cmd == "coverage":
        cmd_coverage(d, rest)
    elif cmd == "areas":
        size = int(rest[rest.index("--size") + 1]) if "--size" in rest else 100
        keep = rest[rest.index("--keep") + 1].split(",") if "--keep" in rest else []
        cmd_areas(d, size, keep)
    elif cmd == "validate":
        return cmd_validate(d, Path(rest[0]).resolve())
    elif cmd == "tally":
        cmd_tally(d)
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
