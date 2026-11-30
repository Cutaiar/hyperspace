"""The type ratchet (tools/type_ratchet.py): a new pyright complaint fails, an old one doesn't,
and no rule's total rises unless someone says `--raise-baseline`. The one test that runs
pyright runs it for real, in the slow tier."""

from __future__ import annotations

import functools
import importlib.util
import json
import os
import subprocess
import sys
import time
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("type_ratchet", ROOT / "tools" / "type_ratchet.py")
assert _spec and _spec.loader
ratchet = importlib.util.module_from_spec(_spec)
sys.modules["type_ratchet"] = ratchet      # a dataclass looks its module up while it's built
_spec.loader.exec_module(ratchet)

A, B = "hyperspace/a.py", "hyperspace/b.py"
VERSION = "1.1.414"


def diag(file: str, rule: str | None, line: int = 0, severity: str = "error") -> dict:
    d = {"file": str(ROOT / file), "severity": severity, "message": "bad\nmore",
         "range": {"start": {"line": line, "character": 0}}}
    return d if rule is None else {**d, "rule": rule}


def doc(*diags: dict, version: str = VERSION, files: int = 2) -> dict:
    return {"version": version, "generalDiagnostics": list(diags),
            "summary": {"filesAnalyzed": files}}


def base(tmp_path: Path, files: dict, version: str = VERSION) -> Path:
    p = tmp_path / "baseline.json"
    p.write_text(json.dumps({"pyright": version, "files": files}))
    return p


def run(args: list[str], path: Path, *diags: dict, found=lambda m: True, version: str = VERSION):
    return ratchet.main(args, pyright=lambda: ratchet.parse(doc(*diags, version=version)),
                        baseline=path, found=found)


def _ci(module: str) -> bool:
    return module not in ratchet.FULL_SYNC


def missing(name: str) -> dict:
    return {**diag(A, "reportMissingImports"), "message": f'Import "{name}" could not be resolved'}


def _no_range() -> dict:
    d = diag(A, "r")
    del d["range"]       # pyright leaves `range` out when it's empty
    return d


# ---- what fails and what doesn't ----

@pytest.mark.parametrize(("files", "diags", "named"), [
    ({A: {"r": 1}}, [diag(A, "r", 4), diag(A, "r", 7)],
     [f"{A}: r: 2, baseline 1", f"{A}:5: bad", f"{A}:8: bad"]),
    ({A: {"r": 5}}, [diag(A, "s")], [A, "s"]),
    ({A: {"r": 1}}, [diag(A, "r"), diag(B, "r")], [B, "r"]),
    ({A: {"r": 3}, B: {"r": 1}}, [diag(A, "r"), diag(B, "r"), diag(B, "r")], [B, "r"]),
], ids=["one-more", "new-rule", "unnamed-file", "offset-by-fixes"])
def test_a_complaint_over_the_baseline_by_file_and_rule_fails_and_names_it(
        tmp_path, capsys, files, diags, named):
    assert run(["--check"], base(tmp_path, files), *diags) == 1
    out = capsys.readouterr().out
    for text in named:
        assert text in out
    assert "more" not in out


@pytest.mark.parametrize(("files", "diags"), [
    ({A: {"r": 2}}, [diag(A, "r"), diag(A, "r", 9)]),
    ({A: {"r": 1}}, [diag(A, "r", 500)]),
], ids=["at-baseline", "moved"])
def test_an_old_complaint_passes_wherever_it_moves_in_its_file(tmp_path, files, diags):
    assert run(["--check"], base(tmp_path, files), *diags) == 0


@pytest.mark.parametrize(("files", "make", "code", "named"), [
    ({}, lambda: diag(A, "r", severity="information"), 0, None),
    ({}, lambda: diag(A, "r", severity="warning"), 1, None),
    ({}, lambda: diag(A, None), 1, None),
    ({A: {"(no rule)": 1}}, lambda: diag(A, None), 0, None),
    ({}, _no_range, 1, f"{A}:0: bad"),
], ids=["note", "warning", "no-rule", "no-rule-in-baseline", "no-range"])
def test_what_counts_as_a_complaint(tmp_path, capsys, files, make, code, named):
    assert run(["--check"], base(tmp_path, files), make()) == code
    if named:
        assert named in capsys.readouterr().out


@pytest.mark.parametrize(("name", "code"), [
    (".routing_old", 1), ("hyperspace.routing_old", 1), ("nosuchpackage", 1), ("..routing.old", 1),
    ("torch", 0), ("torch.nn", 0), ("objc", 0), ("Vision", 0), ("leap", 0),
])
def test_a_missing_import_is_a_complaint_unless_the_package_is_optional(tmp_path, name, code):
    assert run(["--check"], base(tmp_path, {}), missing(name)) == code


def test_the_pyright_settings_the_baseline_was_made_under_are_there():
    """The ratchet counts what these settings say, so moving one moves every count."""
    import tomllib

    py = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert py["tool"]["pyright"] == {
        "include": ["hyperspace"],
        "exclude": ["hyperspace/dkit/dev"],   # dkit's workbench: tooling, as tests/ is
        "typeCheckingMode": "basic",
        "pythonVersion": "3.12",
        "pythonPlatform": "Darwin",
        "reportMissingModuleSource": False,
    }
    assert any(d.startswith("pyright[nodejs]==") for d in py["dependency-groups"]["dev"])
    # either of these would take over from the table above
    assert not (ROOT / "pyrightconfig.json").exists()
    assert not (ROOT.parent / "pyrightconfig.json").exists()


@pytest.mark.slow
@pytest.mark.timeout(300)
def test_no_new_complaint_in_the_app():
    """The rule itself. 12-22 s of one worker on the Mac, under the fast tier's other workers."""
    sync = ratchet.sync_of()
    if sync == "mixed":
        pytest.skip("a mixed sync can't be judged: see the tool's sync_of")
    try:
        report = ratchet.run_pyright()
    except ratchet.Unjudged as e:
        if os.environ.get("CI"):        # CI is where the rule holds: never skip it away there
            raise
        pytest.skip(f"pyright can't run here: {e}")
    pin, baseline = ratchet.read(ratchet.BASELINE)
    assert report.version == pin, "the pin and the baseline disagree: see the tool's docstring"
    grown, gone = ratchet.compare(ratchet.limits(baseline, sync), report.counts())
    assert not grown, "new type complaints:\n" + "\n".join(ratchet.describe_new(grown, report))
    if gone:                            # an old rule's fix isn't a failure
        warnings.warn(f"{sync} sync, under the baseline: {gone}", stacklevel=1)


# ---- never read "couldn't run" as "no complaints" ----

def _no_files(tmp_path, capsys):
    p = base(tmp_path, {})
    code = ratchet.main(["--check"], pyright=lambda: ratchet.parse(doc(files=0)), baseline=p)
    assert code == 2 and "no files" in capsys.readouterr().out


def _pyright_not_running(tmp_path, capsys):
    def broken():
        raise ratchet.Unjudged("no node")
    assert ratchet.main(["--check"], pyright=broken, baseline=base(tmp_path, {})) == 2


def _another_pyright(tmp_path, capsys):
    p = base(tmp_path, {A: {"r": 1}}, version="1.1.1")
    assert run(["--check"], p, diag(A, "r")) == 2
    assert "1.1.1" in capsys.readouterr().out
    assert run(["--accept"], p, diag(A, "r")) == 2
    assert run(["--raise-baseline"], p, diag(A, "r")) == 0
    assert ratchet.read(p)[0] == VERSION


def _unreadable_output(bad, tmp_path, capsys):
    code = ratchet.main(["--check"], pyright=lambda: ratchet.parse(bad),
                        baseline=base(tmp_path, {}), found=lambda m: True)
    assert code == 2


def _bad_baseline(text, tmp_path, capsys):
    p = tmp_path / "b.json"
    p.write_text(text)
    assert run(["--check"], p) == 2
    assert run(["--accept"], p) == 2


def _missing_baseline(tmp_path, capsys):
    assert run(["--check"], tmp_path / "none.json") == 2


@pytest.mark.parametrize("case", [
    *[pytest.param(functools.partial(_bad_baseline, text), id=f"bad-baseline-{i}")
      for i, text in enumerate(["not json", "[]", '{"pyright": "1"}', '{"files": {}}',
                                '{"pyright": "1", "files": []}',
                                '{"pyright": "1", "files": {"a": {"r": "x"}}}',
                                '{"pyright": 1, "files": {}}'])],
    pytest.param(_missing_baseline, id="missing-baseline"),
    pytest.param(_no_files, id="no-files-analysed"),
    *[pytest.param(functools.partial(_unreadable_output, bad), id=f"unreadable-output-{i}")
      for i, bad in enumerate([
          {"version": VERSION, "summary": {"filesAnalyzed": 2}},                  # no diagnostics
          {"generalDiagnostics": [], "summary": {"filesAnalyzed": 2}},            # no version
          doc({"file": str(ROOT / A), "severity": "error"}),                      # no message
          doc({**diag(A, "r"), "file": "/elsewhere/a.py"}),                       # outside the root
          doc({**diag(A, "reportMissingImports"), "message": "no quotes"}),
      ])],
    pytest.param(_pyright_not_running, id="pyright-not-running"),
    pytest.param(_another_pyright, id="another-pyright"),
])
def test_a_run_that_cant_be_judged_is_exit_2(tmp_path, capsys, case):
    case(tmp_path, capsys)


def test_a_timed_out_pyright_leaves_no_process_behind(tmp_path):
    """The wrapper's node child, about 1 GB, goes with it: a stand-in with a child of its own."""
    pid_file = tmp_path / "pid"
    stand_in = tmp_path / "stand_in.py"
    stand_in.write_text(
        "import pathlib, subprocess, sys, time\n"
        "kid = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(kid.pid))\n"
        "time.sleep(60)\n")
    with pytest.raises(subprocess.TimeoutExpired):
        ratchet._run([sys.executable, str(stand_in)], 3)
    kid = int(pid_file.read_text())
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            os.kill(kid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    os.kill(kid, 9)
    pytest.fail("the stand-in's child outlived the timeout")


# ---- the baseline only falls ----

def test_a_plain_run_lowers_the_baseline_only_where_errors_went(tmp_path, capsys):
    p = base(tmp_path, {A: {"r": 3, "s": 1}, B: {"r": 1}})
    assert run([], p, diag(A, "r")) == 0
    assert ratchet.read(p)[1] == {A: {"r": 1}}
    assert "4 gone, baseline lowered" in capsys.readouterr().out
    before = p.read_text()
    assert run([], p, diag(A, "r")) == 0         # nothing gone: nothing written
    assert p.read_text() == before
    assert run(["--check"], p, diag(A, "r"), diag(A, "r")) == 1    # the old count is refused
    (tmp_path / "other").mkdir()
    q = base(tmp_path / "other", {A: {"r": 3}})
    assert run([], q, diag(A, "r"), diag(B, "r")) == 1     # lowered, and the new one not taken in
    assert ratchet.read(q)[1] == {A: {"r": 1}}


def test_check_reports_what_went_and_writes_nothing(tmp_path, capsys):
    p = base(tmp_path, {A: {"r": 3}})
    before = p.read_text()
    assert run(["--check"], p, diag(A, "r")) == 0
    assert p.read_text() == before
    assert "2 gone" in capsys.readouterr().out


def test_accept_takes_a_split_only_if_no_rules_total_rose(tmp_path, capsys):
    p = base(tmp_path, {A: {"r": 1}})
    assert run(["--check"], p, diag(B, "r")) == 1
    assert run(["--accept"], p, diag(B, "r")) == 0
    assert ratchet.read(p) == (VERSION, {B: {"r": 1}})
    assert run(["--check"], p, diag(B, "r")) == 0
    capsys.readouterr()

    p = base(tmp_path, {A: {"r": 1}})
    before = p.read_text()
    assert run(["--accept"], p, diag(B, "r"), diag(B, "r")) == 1
    assert p.read_text() == before
    assert "r: 2 over the app, baseline 1" in capsys.readouterr().out

    assert run(["--accept"], p, diag(B, "s")) == 1
    assert p.read_text() == before


def test_raise_baseline_is_the_one_way_up(tmp_path):
    p = base(tmp_path, {A: {"r": 1}})
    assert run(["--raise-baseline"], p, diag(B, "r"), diag(B, "r")) == 0
    assert ratchet.read(p) == (VERSION, {B: {"r": 2}})


# ---- a machine without the full sync (CI) ----

def test_only_a_full_sync_writes_the_baseline(tmp_path, capsys):
    """Fewer types means fewer complaints: lowering to CI's count would fail the Mac after."""
    assert ratchet.sync_of(lambda m: True) == "full"
    assert ratchet.sync_of(_ci) == "ci"
    assert ratchet.sync_of(lambda m: m != "torch") == "mixed"
    p = base(tmp_path, {A: {"r": 2}})
    before = p.read_text()
    assert run([], p, diag(A, "r"), found=_ci) == 2
    assert run(["--accept"], p, diag(A, "r"), found=_ci) == 2
    assert run(["--raise-baseline"], p, diag(A, "r"), found=_ci) == 2
    assert p.read_text() == before
    assert "--check" in capsys.readouterr().out
    assert run(["--check"], p, diag(A, "r"), found=_ci) == 0
    assert p.read_text() == before
    q = base(tmp_path, {A: {"r": 1}})
    assert run(["--check"], q, diag(A, "r"), found=lambda m: m != "torch") == 2
    assert "can't be judged" in capsys.readouterr().out


def test_on_cis_sync_the_limits_are_the_baseline_moved_by_ci_sync(tmp_path, monkeypatch):
    up, down = "hyperspace/up.py", "hyperspace/down.py"
    monkeypatch.setattr(ratchet, "CI_SYNC", {up: {"r": +1}, down: {"r": -2}, A: {"r": -5}})
    p = base(tmp_path, {up: {"r": 1}, down: {"r": 3}, A: {"r": 1}})
    two, one = [diag(up, "r")] * 2, [diag(down, "r")]
    # one more is the known difference and a second is new; where CI sees fewer, no spare room
    assert run(["--check"], p, *two, found=_ci) == 0
    assert run(["--check"], p, *two) == 1
    assert run(["--check"], p, *two, diag(up, "r"), found=_ci) == 1
    assert run(["--check"], p, *one, found=_ci) == 0
    assert run(["--check"], p, *one, *one, found=_ci) == 1
    # a difference larger than the baseline never makes a limit negative
    assert run(["--check"], p, diag(A, "r"), found=_ci) == 1
    got = ratchet.limits({A: {"r": 1}}, "ci")
    assert got[A] == {"r": 0}
    assert all(n >= 0 for rules in got.values() for n in rules.values())
    assert ratchet.limits({A: {"r": 1}}, "full") == {A: {"r": 1}}
