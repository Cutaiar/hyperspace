"""`tools/wait_green.py` only waits. Its logic runs over a stub `gh` on PATH, a real child process
each read, so the arguments it sends are the ones a real `gh` would get; only the clock is fake."""

from __future__ import annotations

import ast
import importlib.util
import inspect
import json
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "wait_green.py"
HEAD = "abc1234def"
OTHER = "fff0000aaa"

# Answers one call from a script of answers, the last repeating, and logs its arguments.
STUB = """#!{python}
import json, sys
from pathlib import Path
here = Path({here!r})
with (here / "calls.jsonl").open("a") as f:
    f.write(json.dumps(sys.argv[1:]) + chr(10))
name = "head" if sys.argv[1:3] == ["pr", "view"] else "runs"
script = json.loads((here / (name + ".json")).read_text())
turn = here / (name + ".turn")
n = int(turn.read_text()) if turn.exists() else 0
turn.write_text(str(n + 1))
step = script[min(n, len(script) - 1)]
if step.get("fail"):
    sys.stderr.write(step.get("err", ""))
    sys.exit(1)
sys.stdout.write(step["out"])
"""


def _tool():
    spec = importlib.util.spec_from_file_location("wait_green", TOOL)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["wait_green"] = mod
    spec.loader.exec_module(mod)
    return mod


def _out(doc) -> dict:
    return {"out": json.dumps(doc)}


def _head(sha=HEAD) -> dict:
    return _out({"headRefOid": sha})


def _run(status="completed", conclusion="success", workflow="tests", run_id=100, attempt=1) -> dict:
    return {"workflowName": workflow, "status": status, "conclusion": conclusion,
            "databaseId": run_id, "attempt": attempt, "url": f"https://ci/{workflow}/{run_id}"}


GOING = _run(status="in_progress", conclusion="")


class Rig:
    def __init__(self, tool, here: Path):
        self.tool, self.here, self.slept, self.now = tool, here, [], 0.0
        self.script(runs=[_out([_run()])], head=[_head()])

    def script(self, runs=None, head=None):
        """One answer per call, the last repeating; the count starts again."""
        for name, answers in (("runs", runs), ("head", head)):
            if answers is not None:
                (self.here / f"{name}.json").write_text(json.dumps(answers))
                (self.here / f"{name}.turn").unlink(missing_ok=True)

    def _sleep(self, s):
        self.slept.append(s)
        self.now += s

    def wait(self, want=HEAD):
        self.slept = []
        return self.tool.wait("7", want, sleep=self._sleep, clock=lambda: self.now)

    def calls(self) -> list[list[str]]:
        log = self.here / "calls.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


@pytest.fixture
def gh(tmp_path, monkeypatch):
    tool = _tool()
    exe = tmp_path / "gh"
    exe.write_text(STUB.format(python=sys.executable, here=str(tmp_path)))
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    # the real waits are held by their own tests: four polls here, not hundreds of child processes
    monkeypatch.setattr(tool, "APPEAR_S", 40)
    monkeypatch.setattr(tool, "FINISH_S", 80)
    monkeypatch.setattr(tool, "SILENT_S", 30)
    monkeypatch.setattr(tool, "APPEAR_POLL_S", 10)
    monkeypatch.setattr(tool, "FINISH_POLL_S", 20)
    return Rig(tool, tmp_path)


# --- the verdict


_STILL = _run(status="queued", conclusion="", run_id=100)


@pytest.mark.parametrize(
    ("rounds", "slept"),
    [
        pytest.param([([[_run()]], 0)], [], id="a finished green run"),
        pytest.param([([[_run(conclusion="cancelled", run_id=99), _run(run_id=100)]], 0)], None,
                     id="a superseded cancelled run does not red the head"),
        pytest.param(
            [([[_run(run_id=99), _run(conclusion="failure", run_id=100)]], 2),
             ([[_run(conclusion="failure", run_id=100), _run(run_id=99)]], 2)], None,
            id="a newer failure beats an older success in either order"),
        pytest.param([([[_run(conclusion="failure", attempt=1), _run(attempt=2)]], 0)], None,
                     id="the newest attempt speaks"),
        pytest.param(
            [([[_run(), _run(conclusion="failure", workflow="docs", run_id=200)]], 0),
             ([[_run(conclusion="failure"), _run(workflow="docs", run_id=200)]], 2)], None,
            id="another workflow says nothing either way"),
        pytest.param(
            [([[_run(run_id=99), _STILL], [_run(run_id=99), _STILL],
               [_run(run_id=99), _run(run_id=100)]], 0)], [20, 20],
            id="an older finished run does not answer for a newer one still going"),
    ],
)
def test_the_newest_tests_run_on_the_head_decides(gh, capsys, rounds, slept):
    for answers, code in rounds:
        gh.script(runs=[_out(runs) for runs in answers])
        assert gh.wait() == code
    if slept is not None:
        assert gh.slept == slept
    if rounds[0][1] == 0 and len(rounds) == 1 and slept == []:
        assert capsys.readouterr().out == f"CI green on {HEAD}\n"


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "timed_out", "neutral", "skipped",
                                        "", None])
def test_anything_but_a_success_is_2_and_names_the_run(gh, capsys, conclusion):
    """Skipped too: a `tests` that was skipped checked nothing, where the script passed it."""
    gh.script(runs=[_out([_run(conclusion=conclusion)])])
    assert gh.wait() == 2
    out = capsys.readouterr().out
    assert f"CI NOT green on {HEAD}" in out
    assert f"tests {conclusion} https://ci/tests/100" in out


def test_the_workflows_it_waits_on_are_the_ones_ci_runs():
    for file, name in (("tests.yml", _tool().WORKFLOW), ("sweeps.yml", _tool().SWEEPS)):
        workflow = (ROOT.parent / ".github" / "workflows" / file).read_text()
        assert re.search(r"^name: (\S+)$", workflow, re.MULTILINE)[1] == name, file


_SWEEP_GOING = _run(status="in_progress", conclusion="", workflow="sweeps", run_id=300)


@pytest.mark.parametrize(
    ("answers", "code", "slept", "named"),
    [
        pytest.param([[_run(), _run(workflow="sweeps", run_id=300)]], 0, [], None,
                     id="both green"),
        pytest.param([[_run(), _SWEEP_GOING], [_run(), _SWEEP_GOING],
                      [_run(), _run(workflow="sweeps", run_id=300)]], 0, [20, 20], None,
                     id="a green tests run waits for the sweeps still going"),
        pytest.param([[_run(), _run(conclusion="failure", workflow="sweeps", run_id=300)]], 2,
                     [], "sweeps failure https://ci/sweeps/300", id="a red sweeps run is red"),
        pytest.param([[GOING, _run(conclusion="failure", workflow="sweeps", run_id=300)]], 2,
                     [], "sweeps failure https://ci/sweeps/300",
                     id="a red sweeps run is red before tests finishes"),
        pytest.param([[_run(conclusion="failure", workflow="sweeps", run_id=299),
                       _run(workflow="sweeps", run_id=300), _run()]], 0, [], None,
                     id="the newest sweeps run speaks"),
        pytest.param([[_run(workflow="sweeps", run_id=300)]] * 5, 4, [10] * 4, None,
                     id="a green sweeps run with no tests run is not green"),
    ],
)
def test_a_sweeps_run_on_the_head_gates_it_too(gh, capsys, answers, code, slept, named):
    gh.script(runs=[_out(runs) for runs in answers])
    assert gh.wait() == code
    assert gh.slept == slept
    if named is not None:
        assert named in capsys.readouterr().out


# --- the head


@pytest.mark.parametrize(
    ("head", "runs", "code", "said", "ncalls", "verbs"),
    [
        pytest.param([_head(OTHER)], None, 3, f"head {OTHER} is not {HEAD}", 1, None,
                     id="another head at the start never reads ci"),
        pytest.param([_head(), _head(OTHER)], None, 3, f"head moved from {HEAD} to {OTHER}", None,
                     None, id="a push while waiting is not a stale green"),
        pytest.param([_head(), _head(), _head(OTHER)],
                     [_out([GOING]), _out([_run(conclusion="cancelled")])], 3, None, None, None,
                     id="a run cancelled by the next push is not red"),
        pytest.param(None, [_out([GOING]), _out([GOING]), _out([_run()])], 0, None, None,
                     ["pr", "run", "pr", "run", "pr", "run", "pr"],
                     id="the head is read after the runs on every poll"),
    ],
)
def test_a_head_that_is_not_the_given_one_or_moves_is_3(
        gh, capsys, head, runs, code, said, ncalls, verbs):
    gh.script(head=head, runs=runs)
    assert gh.wait() == code
    if said is not None:
        assert said in capsys.readouterr().out
    if ncalls is not None:
        assert len(gh.calls()) == ncalls
    if verbs is not None:
        assert [c[0] for c in gh.calls()] == verbs


# --- the waits


def _slow_gh(tool, monkeypatch, runs):
    """Every `gh` takes the whole timeout. The real waits, on a fake clock."""
    now = [0.0]

    def fake(*args):
        now[0] += tool.GH_TIMEOUT_S
        return {"headRefOid": HEAD} if args[0] == "pr" else runs

    monkeypatch.setattr(tool, "_gh", fake)

    def sleep(s):
        assert s >= 0   # `time.sleep` raises on less, and a clock going back would hide an overrun
        now[0] += s

    return now, sleep


@pytest.mark.parametrize(
    ("runs", "code", "slept", "said"),
    [
        pytest.param([_out([])], 4, [10] * 4, f"no CI run appeared for {HEAD}",
                     id="no run ever"),
        pytest.param([_out([_run(workflow="docs"), _run(conclusion="skipped", workflow="pages")])],
                     4, None, None, id="only other workflows, even all green"),
        pytest.param([_out([]), {"fail": True}, _out([_run()])], 0, [10, 10], None,
                     id="a run that appears late is waited for"),
        pytest.param("slow", 4, None, None, id="a slow gh cannot stretch the ten minutes"),
    ],
)
def test_no_run_in_ten_minutes_is_4(gh, capsys, monkeypatch, runs, code, slept, said):
    if runs == "slow":
        tool = _tool()      # the real waits, not the fixture's shortened ones
        now, sleep = _slow_gh(tool, monkeypatch, [])
        assert tool.wait("7", HEAD, sleep=sleep, clock=lambda: now[0]) == code
        assert tool.APPEAR_S <= now[0] - tool.GH_TIMEOUT_S <= tool.APPEAR_S + 10 + 2 * tool.GH_TIMEOUT_S
        return
    gh.script(runs=runs)
    assert gh.wait() == code
    if slept is not None:
        assert gh.slept == slept
    if said is not None:
        assert said in capsys.readouterr().out


@pytest.mark.parametrize(
    ("rounds", "slept", "said"),
    [
        pytest.param([([_out([GOING])], 5)], [20] * 4, f"CI still running after 30 min on {HEAD}",
                     id="a run that never finishes"),
        pytest.param([([_out([]), _out([]), _out([GOING])], 5)], [10, 10] + [20] * 4, None,
                     id="the finish wait starts when the run appears"),
        pytest.param([([_out([GOING]), _out([])], 5), ([_out([GOING]), {"fail": True}], 6)], None,
                     None, id="runs that vanish while waiting are never green"),
        pytest.param("slow", None, None, id="a slow gh cannot stretch the thirty minutes"),
    ],
)
def test_a_run_still_going_thirty_minutes_after_it_appeared_is_5(
        gh, capsys, monkeypatch, rounds, slept, said):
    if rounds == "slow":
        tool = _tool()      # the real waits, not the fixture's shortened ones
        now, sleep = _slow_gh(tool, monkeypatch, [GOING])
        assert tool.wait("7", HEAD, sleep=sleep, clock=lambda: now[0]) == 5
        first_poll_done = 3 * tool.GH_TIMEOUT_S
        assert (tool.FINISH_S <= now[0] - first_poll_done
                <= tool.FINISH_S + tool.FINISH_POLL_S + 2 * tool.GH_TIMEOUT_S)
        return
    for runs, code in rounds:
        gh.script(runs=runs)
        assert gh.wait() == code
    if slept is not None:
        assert gh.slept == slept
    if said is not None:
        assert said in capsys.readouterr().out


# --- no answer


@pytest.mark.parametrize(
    "case",
    [
        *[pytest.param({"head": [answer], "code": 6, "out": "gh did not answer about PR 7"},
                       id=f"head answer {i}")
          for i, answer in enumerate([{"fail": True}, {"out": "not json"}, _out([]), _out({}),
                                      _out({"headRefOid": None}), _out({"headRefOid": ""})])],
        pytest.param({"head": [{"fail": True, "err": "gh auth login: you are logged out\n"}],
                      "code": 6, "err": "you are logged out"}, id="gh's own stderr comes through"),
        *[pytest.param({"runs": [answer], "code": 6, "min_now": 30,
                        "out": f"gh stopped answering about {HEAD}"}, id=f"runs answer {i}")
          for i, answer in enumerate([{"fail": True}, {"out": "not json"}, _out({}), _out(["x"])])],
        pytest.param({"runs": [{"fail": True, "err": "HTTP 403: rate limit\n"}, {"fail": True},
                               _out([_run()])], "code": 0, "err": "rate limit"},
                     id="a rate limit that ends is only a pause"),
        pytest.param({"raises": subprocess.TimeoutExpired("gh", 60), "code": 6, "err_start": "gh: "},
                     id="a hung gh"),
        pytest.param({"raises": FileNotFoundError("gh"), "code": 6, "err_start": "gh: "},
                     id="a missing gh"),
        pytest.param({"head": [_head(), {"fail": True}, _head(OTHER)], "code": 3},
                     id="no verdict from a read whose head could not be checked"),
    ],
)
def test_gh_giving_no_answer_is_6_with_its_stderr(gh, monkeypatch, capfd, case):
    gh.script(head=case.get("head"), runs=case.get("runs"))
    if "raises" in case:
        def run(*a, **k):
            raise case["raises"]

        monkeypatch.setattr(gh.tool.subprocess, "run", run)
    assert gh.wait() == case["code"]
    assert gh.now >= case.get("min_now", 0)
    seen = capfd.readouterr()
    assert case.get("out", "") in seen.out
    assert case.get("err", "") in seen.err
    if "err_start" in case:
        assert seen.err.startswith(case["err_start"])


# --- the arguments: argparse's own usage code is 2, which here would say "red"


@pytest.mark.parametrize("argv", [[], ["7"], ["7", ""], ["7", "a"], ["7", HEAD[:6]], ["", HEAD],
                                  ["7", HEAD, "extra"], ["--help"], ["-h"], ["7", HEAD, "--help"],
                                  ["7", HEAD[:7]]])
def test_bad_arguments_are_1_and_ask_gh_nothing(gh, argv):
    """`["7", ""]`: an empty head is a prefix of every commit, and the script waved it through.
    Seven characters are enough, and CI is then asked about the whole head."""
    if argv == ["7", HEAD[:7]]:
        assert gh.tool.main(argv) == 0
        assert gh.calls()[1][2:4] == ["--commit", HEAD]
        assert gh.wait(want=HEAD[:7]) == 0
        assert gh.calls()[-2][2:4] == ["--commit", HEAD]
        return
    with pytest.raises(SystemExit) as e:
        gh.tool.main(argv)
    assert e.value.code == 1
    assert gh.calls() == []


def test_the_waits_are_the_scripts_and_on_a_monotonic_clock():
    tool = _tool()
    assert (tool.APPEAR_S, tool.FINISH_S, tool.SILENT_S) == (10 * 60, 30 * 60, 5 * 60)
    assert inspect.signature(tool.wait).parameters["clock"].default is time.monotonic


# --- it can't merge


def test_wait_green_can_only_read(gh):
    roads = ([_out([_run()])], [_out([_run(conclusion="failure")])], [_out([])], [_out([GOING])],
             [{"fail": True}])
    for runs in roads:
        gh.script(runs=runs)
        gh.now = 0.0
        gh.wait()
    gh.script(head=[_head(OTHER)])
    gh.wait()
    gh.script(head=[{"fail": True}])
    gh.wait()
    calls = gh.calls()
    assert len(calls) > 7
    for call in calls:
        assert call[:2] in (["pr", "view"], ["run", "list"]), call

    # the source starts one child process, on two literal reads, and holds no other road to one
    tree = ast.parse(TOOL.read_text())
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))
            and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    words = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            words |= set(re.findall(r"[-a-z]+", n.value.lower()))
    assert not words & {"merge", "--auto", "ready", "api", "push", "close", "git", "edit", "comment"}

    gh_calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                and getattr(n.func, "id", "") == "_gh"]
    assert sorted((c.args[0].value, c.args[1].value) for c in gh_calls) == [("pr", "view"), ("run", "list")]

    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not attrs & {"Popen", "popen", "system", "call", "check_call", "check_output", "getoutput"}
    runs = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute) and n.func.attr == "run"]
    assert len(runs) == 1
    assert not any(k.arg == "shell" for k in runs[0].keywords)

    imports = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imports |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            imports.add(n.module.split(".")[0])
    assert imports <= set(sys.stdlib_module_names)


def test_wait_green_runs_on_a_bare_python(gh):
    """The documented road is `python3 tools/wait_green.py`: `-I -S` sees no project and no packages."""
    gh.script(head=[_head(OTHER)])
    done = subprocess.run([sys.executable, "-I", "-S", str(TOOL), "7", HEAD], capture_output=True,
                          text=True, check=False, cwd="/")
    assert done.returncode == 3, done.stderr
    assert "uv run" not in _tool().__doc__.split("Standard library")[0]
