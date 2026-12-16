# ruff: noqa: F811 — `rig` is the fixture of support.undo_stacks, taken as each test's argument
"""The safety net never breaks a frame or a load; a leaf module that survives a hot reload."""

import ast
import importlib
from pathlib import Path

import pytest
from support.app_boundary import ORDER, Stub, _host
from support.undo_stacks import go, rig  # noqa: F401

from hyperspace import app, undo

PKG = Path(__file__).resolve().parents[2] / "hyperspace"


def test_the_frame_ticks_every_stack_and_one_raising_stops_none():
    """`app.frame` ticks every stack where it ticked the one, in the documented
    place; one that raises is said and does not cost the others their tick."""
    log: list[str] = []
    h = _host(log)
    h.stacks = tuple(Stub(n, log) for n in ("deck1", "deck2", "meta"))
    assert app.frame(h, now=1.0, dt=1 / 60, fps=60.0) is True
    want = [s for s in ORDER if s != "undo.tick"]
    at = want.index("output.apply")
    want[at:at] = ["deck1.tick", "deck2.tick", "meta.tick"]
    assert log == want
    log.clear()

    def boom(now):
        raise RuntimeError("no")

    h.stacks[0].tick = boom
    assert app.frame(h, now=2.0, dt=1 / 60, fps=60.0) is False
    assert "deck2.tick" in log and "meta.tick" in log


def test_a_where_that_raises_counts_as_outside_a_meta_section(rig):
    def boom():
        raise RuntimeError("no")

    undo.where(boom)
    assert undo.here() is rig.one.undo
    rig.reg["edit.undo"].fire()                        # says so; no raise
    assert rig.one.undo.status == "nothing to undo here yet: make a change on deck 1 first"


class _Raising:
    """A registry whose every use raises."""

    def __getattr__(self, name):
        raise RuntimeError("registry gone")

    def __iter__(self):
        raise RuntimeError("registry gone")

    def __getitem__(self, key):
        raise RuntimeError("registry gone")


@pytest.mark.parametrize("call", ["push", "push_on", "push_meta", "keep_open", "let_close",
                                  "undo", "redo"])
def test_an_exception_inside_the_module_calls_is_printed_said_and_the_caller_goes_on(
        rig, call, capsys):
    deck = rig.one.undo
    # push_on goes to the stack over the registry it is given: deck 2's, not the installed one
    target = {"push_meta": rig.meta.undo, "push_on": rig.two.undo}.get(call, deck)
    real = target.reg
    assert call != "push_on" or (undo.watching(real) is target and target is not undo.installed())
    target.reg = _Raising()
    if call == "push_on":
        run = lambda: undo.push_on(real, "x")
    else:
        run = {
            "push": lambda: undo.push("x"),
            "push_meta": lambda: undo.push_meta("x"),
            "keep_open": lambda: undo.keep_open("x", deck),
            "let_close": lambda: undo.let_close(deck),
            "undo": undo.undo,
            "redo": undo.redo,
        }[call]
    if call == "let_close":
        target.reg = real
        deck.keep_open("hold")                          # a hold to close, then the registry breaks
        target.reg = _Raising()
    if call in ("undo", "redo"):
        # a step to take back or put back, then the registry breaks under it
        target.reg = real
        rig.reg["shape.1.bright"].step(3)
        go(rig)
        if call == "redo":
            assert deck.undo()
        target.reg = _Raising()
        deck.status = ""
    capsys.readouterr()
    run()                                               # the caller goes on
    err = capsys.readouterr().err
    assert "undo:" in err and "failed" in err and "registry gone" in err
    assert target.status.startswith("undo:") and "failed" in target.status
    target.reg = real
    undo.push("load", load=True)                        # a following load and frame
    go(rig, 3)


def test_a_hot_reload_keeps_the_stacks_focus_and_watching(rig):
    before = (undo._installed, undo._meta, undo._focused, undo._room, undo._watching)
    keys = list(undo._watching.keys())
    u = rig.one.undo
    importlib.reload(undo)
    after = (undo._installed, undo._meta, undo._focused, undo._room, undo._watching)
    assert all(a is b for a, b in zip(after, before))
    assert list(undo._watching.keys()) == keys
    assert undo.here() is u and undo.watching(rig.one.reg) is u
    # the Undo built before the reload still works
    orig = rig.reg["shape.1.bright"].base
    rig.reg["shape.1.bright"].step(3)
    was = rig.reg["shape.1.bright"].base
    assert was != orig
    go(rig)
    assert len(u.stack) == 1
    assert u.undo() and rig.reg["shape.1.bright"].base == orig
    assert u.redo() and rig.reg["shape.1.bright"].base == was


def test_undo_imports_nothing_from_the_package_but_its_words():
    """undo.py is a leaf (the rule lfo.py and tempo.py keep): the registry
    and the table arrive as arguments, so any module may import it and no
    boundary test moves. Of the package it imports only its words, `undospec`,
    a leaf of the standard library. It never calls `Param.modulate` or `feed`."""
    tree = ast.parse((PKG / "undo.py").read_text())
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            assert not n.level or (n.level == 1 and n.module == "undospec"), \
                f"undo.py imports from the package: {'.' * n.level}{n.module}"
            assert not (n.module or "").startswith("hyperspace"), n.module
        elif isinstance(n, ast.Import):
            assert not any(a.name.startswith("hyperspace") for a in n.names)
        elif isinstance(n, ast.Attribute):
            assert n.attr not in ("modulate", "feed", "_mod", "_base"), n.attr
    assert undo.SETTLE_S == 0.4 and undo.LIMIT == 100
    # with nothing installed the module functions are no-ops
    undo.install(None)
    undo.push("x")
    undo.undo()
    undo.redo()
