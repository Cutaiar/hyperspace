"""suite_audit's own checks on the audit files, over a scratch audit folder."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("suite_audit", ROOT / "tools" / "suite_audit.py")
assert _spec and _spec.loader
audit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audit)

T1, T2 = "tests/test_a.py::test_one", "tests/test_a.py::test_two"
SPEC = {"area": "demo", "outcomes": [
    {"id": "demo.1", "outcome": "o", "severity": 1, "breaks_as": "b", "where": "w"},
    {"id": "demo.2", "outcome": "o", "severity": 2, "breaks_as": "b", "where": "w"}]}
READING = {"tests": [
    {"id": T1, "verdict": "keep", "why": "w", "outcomes": ["demo.1"]},
    {"id": T2, "verdict": "keep", "why": "w", "outcomes": ["demo.2"]}]}
REBUILD = {"area": "demo", "files": [{"path": "tests/demo/test_x.py", "tests": [
    {"name": "test_x", "how": "as-is", "outcomes": ["demo.1"], "from": [T1]},
    {"name": "test_y", "how": "as-is", "outcomes": ["demo.2"], "from": [T2]}]}]}


@pytest.fixture
def folder(tmp_path):
    for sub in ("units", "spec", "readings", "rebuild"):
        (tmp_path / sub).mkdir()
    (tmp_path / "units" / "demo-1.json").write_text(json.dumps(
        {"area": "demo", "tests": [{"id": T1}, {"id": T2}]}))
    return tmp_path


def _validate(folder: Path, kind: str, stem: str, doc: dict, capsys) -> str:
    path = folder / kind / f"{stem}.json"
    path.write_text(json.dumps(doc))
    capsys.readouterr()
    code = audit.cmd_validate(folder, path)
    out = capsys.readouterr().out
    assert code == (0 if out.strip() == "ok" else 1), out
    return out


def _with(doc: dict, **changes) -> dict:
    return json.loads(json.dumps(doc)) | changes


def test_validate_refuses_an_audit_file_that_drops_invents_or_miscites_tests(folder, capsys):
    out = _validate(folder, "spec", "demo", SPEC, capsys)
    assert out.strip() == "ok"
    assert _validate(folder, "readings", "demo-1", READING, capsys).strip() == "ok"
    assert _validate(folder, "rebuild", "demo", REBUILD, capsys).strip() == "ok"

    # a spec: the wrong area, a bad id, a repeated id
    assert "area must be 'demo'" in _validate(
        folder, "spec", "demo", _with(SPEC, area="other"), capsys)
    bad_id = _with(SPEC, outcomes=[dict(SPEC["outcomes"][0], id="demo.x")])
    assert "ids are demo.<n>" in _validate(folder, "spec", "demo", bad_id, capsys)
    twice = _with(SPEC, outcomes=[SPEC["outcomes"][0], SPEC["outcomes"][0]])
    assert "demo.1: used twice" in _validate(folder, "spec", "demo", twice, capsys)
    unfilled = _with(SPEC, outcomes=[dict(SPEC["outcomes"][0], severity=4, where=""),
                                     SPEC["outcomes"][1]])
    out = _validate(folder, "spec", "demo", unfilled, capsys)
    assert "demo.1: severity is 1, 2 or 3" in out and "demo.1: where is empty" in out
    (folder / "spec" / "demo.json").write_text(json.dumps(SPEC))

    # a reading: a test judged twice, one not judged, one invented, an outcome the spec lacks
    out = _validate(folder, "readings", "demo-1",
                    {"tests": [READING["tests"][0], READING["tests"][0]]}, capsys)
    assert f"{T1}: judged 2 times" in out
    assert f"{T2}: not judged" in out
    invented = {"tests": [*READING["tests"], dict(READING["tests"][0], id="tests/x.py::test_z")]}
    assert "'tests/x.py::test_z': not a test function of demo-1" in _validate(
        folder, "readings", "demo-1", invented, capsys)
    miscited = {"tests": [dict(READING["tests"][0], outcomes=["demo.9"]), READING["tests"][1]]}
    assert "outcome 'demo.9' is not in spec/demo.json" in _validate(
        folder, "readings", "demo-1", miscited, capsys)
    (folder / "readings" / "demo-1.json").write_text(json.dumps(READING))

    # a rebuild: an invented test, a kept test left out, an outcome the spec does not hold
    invented = _with(REBUILD, files=[{"path": "tests/demo/test_x.py", "tests": [
        *REBUILD["files"][0]["tests"],
        {"name": "test_z", "how": "as-is", "outcomes": ["demo.1"], "from": ["tests/x.py::test_z"]},
    ]}])
    assert "'tests/x.py::test_z' is not a test function of this part" in _validate(
        folder, "rebuild", "demo", invented, capsys)
    dropped = _with(REBUILD, files=[{"path": "tests/demo/test_x.py",
                                     "tests": REBUILD["files"][0]["tests"][:1]}])
    assert f"{T2}: kept, but no rebuilt test is built from it" in _validate(
        folder, "rebuild", "demo", dropped, capsys)
    unknown = _with(REBUILD, files=[{"path": "tests/demo/test_x.py", "tests": [
        dict(REBUILD["files"][0]["tests"][0], outcomes=["demo.7"]),
        REBUILD["files"][0]["tests"][1]]}])
    assert "outcome 'demo.7' is not in spec/demo.json" in _validate(
        folder, "rebuild", "demo", unknown, capsys)
