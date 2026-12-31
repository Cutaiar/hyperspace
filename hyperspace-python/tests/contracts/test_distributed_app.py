"""The distributed app's start script, and the Dream layers where it carries one net."""

import importlib.util
from pathlib import Path

import pytest

from hyperspace import dreamhook

BOOT = Path(__file__).resolve().parents[2] / "tools" / "dist" / "hyperspace_boot.py"


@pytest.fixture(scope="module")
def boot():
    spec = importlib.util.spec_from_file_location("hyperspace_boot", BOOT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_one_display_runs_the_laptop_mode(boot):
    assert boot.arguments([], 1) == ["--laptop"]
    assert boot.arguments(["--laptop"], 1) == ["--laptop"]
    assert boot.arguments([], 2) == []


def test_every_layer_is_the_carried_net_where_there_is_one(monkeypatch):
    monkeypatch.setenv(dreamhook.ONLY_NET, "GoogLeNet")
    for index in range(len(dreamhook.LAYERS)):
        layer = dreamhook.params_of({"layer": index})["layer"]
        assert dreamhook.LAYER_INFO[layer][0] == "GoogLeNet"


def test_a_layer_is_itself_where_any_net_may_be_had(monkeypatch):
    monkeypatch.delenv(dreamhook.ONLY_NET, raising=False)
    for index, name in enumerate(dreamhook.LAYERS):
        assert dreamhook.params_of({"layer": index})["layer"] == name
