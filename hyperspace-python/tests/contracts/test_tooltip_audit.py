"""The tooltip inventory: the panel's hover copy is enumerable and reviewable."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("tooltip_audit", ROOT / "tools/tooltip_audit.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["tooltip_audit"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def inv(tool):
    return tool.inventory()


def test_inventory_finds_hover_calls_and_param_tips(inv):
    rows = inv["surfaces"]
    monitor = next(r for r in rows if r["file"] == "hyperspace/ui_graph.py" and r["expression"] == "MONITOR_TIP")
    assert monitor["source"] == "hover-call" and not monitor["dynamic"]
    assert monitor["text"].startswith("What is on air")
    deck = next(r for r in rows if "deck_tip" in r["expression"])
    assert deck["source"] == "hover-call" and deck["dynamic"]
    xfade = next(r for r in rows if r["subject"] == "output.xfade")
    assert xfade["source"] == "tip-kwarg" and "crossfader" in xfade["text"]
    assert any(r["dynamic"] for r in rows)
    crop = next(r for r in rows if r["file"] == "hyperspace/ui_kinect.py" and "edit crop quad" in r["expression"])
    assert crop["source"] == "tips-list" and crop["dynamic"]
    keyed = next(r for r in rows if r["file"] == "hyperspace/params.py"
                 and r["function"] == "_key_param" and r["expression"] == "tip")
    assert not keyed["dynamic"] and keyed["template"] and "Black is clear" in keyed["text"]


def test_inventory_is_sorted_and_report_names_the_review_queues(tool, inv):
    keys = [(r["file"], r["line"], r["expression"]) for r in inv["surfaces"]]
    assert keys == sorted(keys)
    text = tool.report(inv)
    assert "## Longest statically resolvable copy" in text
    assert "## Dynamic surfaces" in text
    assert "hyperspace/ui_graph.py" in text


def test_resolver_keeps_templates_without_inventing_values(tool):
    import ast

    constants = {"TIP": "Show {name}'s eight inputs"}
    resolver = tool.Resolver("TIP", constants)
    node = ast.parse("TIP", mode="eval").body
    assert resolver.text(node) == "Show {name}'s eight inputs"
    resolver = tool.Resolver("f'input {port.name}: not live'", constants)
    fnode = ast.parse("f'input {port.name}: not live'", mode="eval").body
    assert resolver.text(fnode) == "input {port.name}: not live"
    metrics = tool.text_metrics("short" + tool.VARIANT_BREAK + "x" * 80)
    assert metrics["chars"] == 80 and metrics["wrapped_lines"] == 2


def test_resolver_follows_conditionals_lambdas_and_named_f_string_parts(tool):
    import ast

    constants = {"ON_TIP": "Fold it", "OFF_TIP": "Open it", "TAIL": "drag to turn"}

    def text(source):
        resolver = tool.Resolver(source, constants)
        return resolver.text(ast.parse(source, mode="eval").body), resolver.used

    got, used = text("ON_TIP if folded else OFF_TIP")
    assert got == "Fold it" + tool.VARIANT_BREAK + "Open it" and used == {"ON_TIP", "OFF_TIP"}
    got, used = text("why or OFF_TIP")
    assert got == "Open it" and used == {"OFF_TIP"}
    got, used = text("lambda: ON_TIP.format(n=1)")
    assert got == "Fold it" and used == {"ON_TIP"}
    got, used = text("f'{label}: {TAIL}'")
    assert got == "{label}: drag to turn" and used == {"TAIL"}
