"""An entry point moves into its Mac app bundle: the same command line in the
same process, and only where a bundle is built."""

import sys

import pytest

from hyperspace import macapp


@pytest.fixture
def mac(monkeypatch, tmp_path):
    """A Mac whose environment is `tmp_path`; the list of what was exec'd."""
    ran = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    monkeypatch.setattr(sys, "orig_argv", ["python", "-m", "hyperspace.panelmain", "--dir", "x"])
    monkeypatch.setattr(sys, "_xoptions", {})
    monkeypatch.setattr(macapp.os, "execv", lambda exe, argv: ran.append((str(exe), argv)))
    return ran


def build(kind):
    exe = macapp.launcher(kind)
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    exe.chmod(0o755)
    return str(exe)


def test_an_entry_point_runs_its_command_line_again_in_its_bundle(mac):
    exe = build(macapp.PANEL)
    macapp.enter(macapp.PANEL)
    assert mac == [(exe, [exe, "-m", "hyperspace.panelmain", "--dir", "x"])]


def test_each_kind_enters_its_own_bundle_from_the_others(mac, monkeypatch):
    build(macapp.PANEL)
    exe = build(macapp.ENGINE)
    monkeypatch.setattr(sys, "_xoptions", {macapp.XOPTION: macapp.PANEL})
    macapp.enter(macapp.ENGINE)
    assert [e for e, _ in mac] == [exe]


def test_a_process_already_in_its_bundle_stays(mac, monkeypatch):
    build(macapp.PANEL)
    monkeypatch.setattr(sys, "_xoptions", {macapp.XOPTION: macapp.PANEL})
    macapp.enter(macapp.PANEL)
    assert mac == [] and macapp.inside() == macapp.PANEL


def test_with_no_bundle_built_the_process_stays(mac):
    macapp.enter(macapp.ENGINE)
    assert mac == []


def test_off_macos_the_process_stays(mac, monkeypatch):
    build(macapp.ENGINE)
    monkeypatch.setattr(sys, "platform", "linux")
    macapp.enter(macapp.ENGINE)
    assert mac == []


def test_a_launcher_that_cannot_be_run_leaves_the_process_as_it_is(mac, monkeypatch, capsys):
    build(macapp.ENGINE)

    def refused(*_a):
        raise OSError("bad executable")

    monkeypatch.setattr(macapp.os, "execv", refused)
    macapp.enter(macapp.ENGINE)
    assert "running without the app bundle" in capsys.readouterr().err
