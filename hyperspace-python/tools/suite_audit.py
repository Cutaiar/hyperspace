#!/usr/bin/env python3
"""The facts the test-suite audit works from, and the checks that hold it to them.

    .venv/bin/python tools/suite_audit.py inventory <dir>        every test, its tier, its doc references
    .venv/bin/python tools/suite_audit.py coverage <dir> [-n N] [pytest args...]
                                                               what each test runs (one coverage context a test)
    python3 tools/suite_audit.py clusters <dir> [--size 250]     the work list: families of tests, one file each
    python3 tools/suite_audit.py validate <dir> <file.json>      a proposal or verdict file, against the inventory
    python3 tools/suite_audit.py plan <dir>                      proposals + verdicts -> plan.json and its totals
    .venv/bin/python tools/suite_audit.py check <dir> <cluster> --noise [--base REF]
                                                               before consolidating: lines run order alone misses
    .venv/bin/python tools/suite_audit.py check <dir> <cluster> [--base REF] [new test files]
                                                               after consolidating: no line the cluster ran is lost

`coverage` and `check` need pytest-cov, which the project doesn't depend on:
`uv pip install --python .venv/bin/python pytest-cov` (the next `uv sync` drops it).
A worktree runs the main checkout's `.venv/bin/python`; this checkout's package is put
first on the path, so it is the one tested and measured.

`<dir>` is the audit's working folder, outside the repository (a worktree must be
able to read it by an absolute path). The `.claude/workflows/test-audit.js` workflow
reads and writes it; the method is in its header.

`coverage` runs the suite under pytest-cov with `--cov-context=test`, so every line
of `hyperspace/` knows which tests ran it. That is a footprint, not proof: two tests
with one footprint can assert different things. The audit's agents read it as a hint
("these three tests drive the same code"), never as a verdict.

`check` is the one hard rule of applying the plan: the cluster's surviving tests,
run under coverage in the changed tree, still reach every line the cluster's
original tests reached. The app's code must be untouched (`--base`, default
`origin/main`), so the line numbers still mean the same lines.

Standard library only, except `coverage` and `check`, which import coverage.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
TESTS = ROOT / "tests"
ACTIONS = {"delete", "merge", "parametrize", "demote", "speedup", "rewrite"}
REDUCING = {"delete", "merge", "parametrize", "demote"}
SCORES = ("veracity", "effectiveness", "relevance", "gravity")
LENSES = ("behavior", "history")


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


def _family(file: str) -> str:
    stem = Path(file).stem.removeprefix("test_")
    return stem.split("_", 1)[0]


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


# --------------------------------------------------------------------------- clusters

def cmd_clusters(d: Path, size: int) -> None:
    inv = _load(d, "inventory.json")["tests"]
    fp_path = d / "footprints.json"
    fps = json.loads(fp_path.read_text()) if fp_path.exists() else {}
    file_names = fps.pop("__files__", {})
    if not fps:
        print("no footprints.json: clusters carry no coverage hints (run `coverage` first for them)",
              file=sys.stderr)
    secs = _durations(d)
    sets = {t: frozenset(v) for t, v in fps.items()}

    # families (test_desk_*.py -> "desk") packed into clusters of about `size` tests;
    # a family over twice the size is split by file, a file is never split
    fam = defaultdict(lambda: defaultdict(list))
    for it in inv:
        fam[_family(it["file"])][it["file"]].append(it)
    units = []
    for name, files in sorted(fam.items()):
        n = sum(len(v) for v in files.values())
        if n > 2 * size:
            units += [(f"{name}:{Path(f).stem}", {f: v}) for f, v in sorted(files.items())]
        else:
            units.append((name, dict(files)))
    clusters, cur, cur_n = [], [], 0
    for name, files in units:
        n = sum(len(v) for v in files.values())
        if cur and cur_n + n > size * 1.3:
            clusters.append(cur)
            cur, cur_n = [], 0
        cur.append((name, files))
        cur_n += n
    if cur:
        clusters.append(cur)

    # One row a test function: its parametrized cases fold into it, because an id can
    # be enormous (a fuzz case is its input: 200 KB) and an agent reasons about a
    # function and its cases, not case by case. The case ids go in <cid>.cases.json,
    # which only this tool reads.
    case_ids = defaultdict(list)
    for it in inv:
        case_ids[_base(it["id"])].append(it["id"])
    fsets = {}
    for b, cs in case_ids.items():
        got = [sets[c] for c in cs if c in sets]
        if got:
            fsets[b] = frozenset().union(*got)
    fhits = defaultdict(int)
    for fs in fsets.values():
        for k in fs:
            fhits[k] += 1
    by_hash = defaultdict(list)
    for b, fs in fsets.items():
        if fs:
            by_hash[hash(fs)].append(b)

    out_dir = d / "clusters"
    out_dir.mkdir(exist_ok=True)
    index = []
    for i, group in enumerate(clusters):
        cid = f"c{i:02d}"
        tests = [it for _, files in group for v in files.values() for it in v]
        bases = list(dict.fromkeys(_base(t["id"]) for t in tests))
        first = {}
        for t in tests:
            first.setdefault(_base(t["id"]), t)
        members = [b for b in bases if b in fsets]
        rows, secs_total = [], 0.0
        for b in bases:
            t, cs = first[b], case_ids[b]
            sec = round(sum(secs.get(c, 0.0) for c in cs), 3)
            secs_total += sec
            row = {"id": b, "line": t["line"]}
            if len(cs) > 1:
                row["cases"] = len(cs)
                row["params"] = [_short(c[len(b):]) for c in cs[:4]]
            for k in ("tiers", "refs"):
                if t.get(k):
                    row[k] = t[k]
            if sec:
                row["seconds"] = sec
            fs = fsets.get(b)
            if fs is not None:
                cov = {"lines": len(fs), "unique": sum(1 for k in fs if fhits[k] == 1)}
                if len(cs) > 1:
                    cov["footprints"] = len({sets[c] for c in cs if c in sets})
                same = [o for o in by_hash.get(hash(fs), []) if o != b and fsets[o] == fs][:6]
                inside = [o for o in members if o != b and len(fsets[o]) > len(fs)
                          and fs <= fsets[o]][:4]
                if same:
                    cov["same_as"] = same
                if inside:
                    cov["inside"] = inside
                row["cov"] = cov
            rows.append(row)
        targets = defaultdict(int)
        for b in members:
            for k in fsets[b]:
                targets[file_names.get(str(k // 100000), "?")] += 1
        top = [f for f, _ in sorted(targets.items(), key=lambda kv: -kv[1])[:8]]
        files = sorted({t["file"] for t in tests})
        head = {"cluster": cid, "families": [n for n, _ in group], "files": files,
                "targets": top, "functions": len(rows), "cases": len(tests)}
        # one row a line: small, and readable a page at a time
        body = ",\n".join(json.dumps(r, separators=(",", ":")) for r in rows)
        (out_dir / f"{cid}.json").write_text(
            json.dumps(head, separators=(",", ":"))[:-1] + ',"tests":[\n' + body + "\n]}\n")
        (out_dir / f"{cid}.cases.json").write_text(json.dumps({b: case_ids[b] for b in bases}))
        index.append({"id": cid, "families": [n for n, _ in group], "files": files,
                      "tests": len(tests), "functions": len(rows), "seconds": round(secs_total, 1)})
    (d / "clusters.json").write_text(json.dumps(index, indent=1))
    print(f"{len(inv)} tests -> {len(index)} clusters of about {size} -> {d / 'clusters.json'}")


# --------------------------------------------------------------------------- validate

def _known(d: Path) -> dict[str, str]:
    """test id -> cluster id."""
    out = {}
    for p in sorted((d / "clusters").glob("c??.json")):
        c = json.loads(p.read_text())
        for t in c["tests"]:
            out[t["id"]] = c["cluster"]
    return out


def cmd_validate(d: Path, file: Path) -> int:
    known = _known(d)
    doc = json.loads(file.read_text())
    errs = []
    cid = doc.get("cluster")
    if "lens" in doc:                                   # a verdict file
        if doc["lens"] not in LENSES:
            errs.append(f"lens {doc['lens']!r} is not one of {LENSES}")
        prop = d / "proposals" / f"{cid}.json"
        want = set()
        if prop.exists():
            want = {p["id"] for p in json.loads(prop.read_text())["proposals"]
                    if p["action"] in REDUCING}
        got = {v.get("id") for v in doc.get("verdicts", [])}
        for v in doc.get("verdicts", []):
            if not isinstance(v.get("upheld"), bool) or not v.get("reason"):
                errs.append(f"verdict {v.get('id')}: needs upheld (true/false) and a reason")
        if want - got:
            errs.append(f"no verdict for: {sorted(want - got)}")
        if got - want:
            errs.append(f"verdicts for proposals that aren't reducing ones of {cid}: {sorted(got - want)}")
    else:                                               # a proposal file
        seen_tests, seen_ids = {}, set()
        for p in doc.get("proposals", []):
            pid = p.get("id", "?")
            if pid in seen_ids:
                errs.append(f"{pid}: id used twice")
            seen_ids.add(pid)
            if not str(pid).startswith(f"{cid}-"):
                errs.append(f"{pid}: ids start with '{cid}-'")
            if p.get("action") not in ACTIONS:
                errs.append(f"{pid}: action {p.get('action')!r} is not one of {sorted(ACTIONS)}")
            if not p.get("tests"):
                errs.append(f"{pid}: names no tests")
            for t in p.get("tests", []):
                if t not in known:
                    errs.append(f"{pid}: {t!r} is not a collected test id (copy ids from the cluster file)")
                elif known[t] != cid:
                    errs.append(f"{pid}: {t} is in cluster {known[t]}, not {cid}: put it under cross_cluster")
                elif t in seen_tests:
                    errs.append(f"{pid}: {t} is already in {seen_tests[t]}")
                else:
                    seen_tests[t] = pid
            sc = p.get("scores", {})
            for k in SCORES:
                if not isinstance(sc.get(k), int) or not 0 <= sc[k] <= 3:
                    errs.append(f"{pid}: scores.{k} must be an integer 0-3")
            if p.get("action") in {"merge", "parametrize"} and not p.get("into"):
                errs.append(f"{pid}: a {p['action']} says what it becomes (into)")
            if not isinstance(p.get("after"), int) or p["after"] < 0:
                errs.append(f"{pid}: after (test cases left once applied) must be an integer >= 0")
            for k in ("rationale", "assurance_kept", "risk"):
                if not p.get(k):
                    errs.append(f"{pid}: {k} is empty")
        for w in doc.get("weak", []):
            if w.get("test") not in known:
                errs.append(f"weak: {w.get('test')!r} is not a collected test id")
    for e in errs:
        print("✗", e)
    print("ok" if not errs else f"{len(errs)} problem(s) in {file}")
    return 1 if errs else 0


# --------------------------------------------------------------------------- plan

def cmd_plan(d: Path) -> None:
    index = _load(d, "clusters.json")
    total_before = sum(c["tests"] for c in index)
    secs_by_test, cases = {}, {}
    for p in (d / "clusters").glob("c??.json"):
        for t in json.loads(p.read_text())["tests"]:
            secs_by_test[t["id"]] = t.get("seconds", 0.0)
            cases[t["id"]] = t.get("cases", 1)
    plan = {"clusters": {}, "weak": [], "cross_cluster": [], "missing": []}
    removed = saved = 0.0
    for c in index:
        cid = c["id"]
        pp = d / "proposals" / f"{cid}.json"
        if not pp.exists():
            plan["missing"].append(cid)
            continue
        props = json.loads(pp.read_text())
        verdicts = {}
        for lens in LENSES:
            vp = d / "verdicts" / f"{cid}.{lens}.json"
            if vp.exists():
                for v in json.loads(vp.read_text()).get("verdicts", []):
                    verdicts.setdefault(v["id"], {})[lens] = v
        approved, rejected = [], []
        for p in props["proposals"]:
            vs = verdicts.get(p["id"], {})
            if p["action"] in REDUCING:
                ok = len(vs) == len(LENSES) and all(v["upheld"] for v in vs.values())
            else:
                ok = True                               # speedup / rewrite keep the test
            entry = dict(p, verdicts=vs)
            (approved if ok else rejected).append(entry)
            if ok and p["action"] in REDUCING:
                n = sum(cases.get(t, 1) for t in p["tests"])     # a function counts its cases
                removed += n - p["after"]
                # a demoted test still runs, just not in the merge gate
                share = 1.0 if p["action"] in {"delete", "demote"} else \
                    (1 - p["after"] / max(1, n))
                saved += share * sum(secs_by_test.get(t, 0.0) for t in p["tests"])
        plan["clusters"][cid] = {"approved": approved, "rejected": rejected,
                                 "reviewed": props.get("tests_reviewed")}
        plan["weak"] += [dict(w, cluster=cid) for w in props.get("weak", [])]
        plan["cross_cluster"] += [dict(x, cluster=cid) for x in props.get("cross_cluster", [])]
    plan["totals"] = {
        "before": total_before,
        "after_if_applied": int(total_before - removed),
        "approved": sum(len(v["approved"]) for v in plan["clusters"].values()),
        "rejected": sum(len(v["rejected"]) for v in plan["clusters"].values()),
        "seconds_saved_under_coverage": round(saved, 1),
        "seconds_total_under_coverage": round(sum(secs_by_test.values()), 1),
    }
    (d / "plan.json").write_text(json.dumps(plan, indent=1))
    print(json.dumps(plan["totals"], indent=1))
    if plan["missing"]:
        print(f"clusters with no proposals file: {plan['missing']}")


# --------------------------------------------------------------------------- check

def cmd_check(d: Path, cid: str, base: str, extra: list[str], noise_run: bool = False) -> int:
    _need_cov()
    diff = subprocess.run(["git", "diff", "--name-only", base, "--", "hyperspace/"],
                          cwd=ROOT, capture_output=True, text=True, check=False)
    if diff.returncode != 0:
        print(diff.stderr.strip())
        return 2
    if diff.stdout.strip():
        print("the app's code changed; consolidating touches tests only:\n" + diff.stdout)
        return 2
    cluster = json.loads((d / "clusters" / f"{cid}.json").read_text())
    base_fp = json.loads((d / "footprints.json").read_text())
    names = base_fp.pop("__files__")
    before = set()
    for ids in json.loads((d / "clusters" / f"{cid}.cases.json").read_text()).values():
        for t in ids:
            before.update(base_fp.get(t, []))
    files = [f for f in cluster["files"] if (ROOT / f).exists()] + extra
    scratch = d / "check" / cid
    scratch.mkdir(parents=True, exist_ok=True)
    cov = scratch / ".coverage"
    if cov.exists():
        cov.unlink()
    rc = _pytest(["--all", "-q", "-n", "2", "--cov=hyperspace", "--cov-context=test",
                  "--cov-report=", "--timeout=300", *files], env_extra=_cov_env(cov))
    if not cov.exists() or not cov.stat().st_size:
        print(f"no coverage data (pytest exit {rc})")
        return 2
    now = _footprints(cov)
    now_names = now.pop("__files__")
    # the file index is by sorted path, so map both through the path
    def keyed(keys, table):
        return {(table.get(str(k // 100000)), k % 100000) for k in keys}
    after = set()
    for v in now.values():
        after |= keyed(v, now_names)
    lost = keyed(before, names) - after
    # Lines an unchanged tree misses too: run order (a cache warmed by whichever test
    # came first, on whichever worker). `--noise` on the untouched tree records them.
    noise_file = d / "noise" / f"{cid}.json"
    if noise_run:
        noise_file.parent.mkdir(exist_ok=True)
        noise_file.write_text(json.dumps(sorted([f, n] for f, n in lost)))
        print(f"pytest exit {rc}; cluster {cid}: {len(lost)} lines missed by the unchanged tree "
              f"(run order) -> {noise_file}")
        return 0 if rc == 0 else 1
    noise = {tuple(x) for x in json.loads(noise_file.read_text())} if noise_file.exists() else set()
    if not noise_file.exists():
        print(f"no {noise_file}: run `check {cid} --noise` on the unchanged tree first")
    lost = sorted(lost - noise)
    print(f"pytest exit {rc}; cluster {cid}: {len(before)} lines before, {len(lost)} no longer "
          f"reached ({len(noise)} order-dependent lines ignored)")
    by_file = defaultdict(list)
    for f, n in lost:
        by_file[f].append(n)
    for f, ns in sorted(by_file.items()):
        src = (ROOT / f).read_text().splitlines() if f and (ROOT / f).exists() else []
        print(f"\n{f}")
        for n in ns[:40]:
            print(f"  {n:5d}  {src[n - 1].strip() if 0 < n <= len(src) else ''}")
        if len(ns) > 40:
            print(f"  ... {len(ns) - 40} more")
    return 0 if not lost and rc == 0 else 1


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
    elif cmd == "clusters":
        size = int(rest[rest.index("--size") + 1]) if "--size" in rest else 250
        cmd_clusters(d, size)
    elif cmd == "validate":
        return cmd_validate(d, Path(rest[0]))
    elif cmd == "plan":
        cmd_plan(d)
    elif cmd == "check":
        base = rest[rest.index("--base") + 1] if "--base" in rest else "origin/main"
        extra = [a for a in rest[1:] if a not in ("--base", base, "--noise")]
        return cmd_check(d, rest[0], base, extra, noise_run="--noise" in rest)
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
