"""The control API's messages are JSON as they stand, and a message the
protocol cannot read is refused in words, never raised; the package names
no transport but in its one adapter, `wire/`, imports no panel and never
modulates."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from hyperspace import surface
from hyperspace.surface import Batch, Command, Refusal, Reply

PKG = Path(surface.__file__).resolve().parent


def test_a_batch_survives_json_unchanged():
    b = Batch("telephone", (Command("set", "kaleido.1.zoom", {"norm": 0.4, "if": 0.6}),
                            Command("press", "shape.1.reset")), label="zoom in", epoch=7, dry=True)
    back = Batch.from_json(json.loads(json.dumps(b.to_json())))
    assert back == b


def test_a_reply_and_a_refusal_are_json():
    r = Reply(False, Refusal("moved", "it moved", 2), deck="deck 1 · on air", epoch=3, serial=9)
    doc = json.loads(json.dumps(r.to_json()))
    assert doc["refusal"] == {"code": "moved", "words": "it moved", "at": 2}
    assert Refusal.from_json(doc["refusal"]) == Refusal("moved", "it moved", 2)


@pytest.mark.parametrize(("doc", "words"), [
    ([], "a batch is an object, not list"),
    ({"commands": [{"verb": "set", "id": "a", "norm": 1}]}, "a batch names its client"),
    ({"client": "t", "commands": []}, "a batch holds a list of one command or more"),
    ({"client": "t", "epoch": "7", "commands": [{"verb": "press", "id": "a"}]}, "an epoch is a whole number"),
    ({"client": "t", "commands": [{"verb": "fly", "id": "a"}]}, "no verb 'fly'"),
    ({"client": "t", "commands": [{"verb": ["set"], "id": "a"}]}, "no verb ['set']"),
    ({"client": "t", "commands": [{"verb": "set", "id": "a"}]}, "set a takes exactly one of norm, value, choice, at, on"),
    ({"client": "t", "commands": [{"verb": "set", "id": "a", "norm": 1, "value": 2}]},
     "set a takes exactly one of"),
    ({"client": "t", "commands": [{"verb": "press", "id": "a", "norm": 1}]}, "press takes no norm"),
    ({"client": "t", "commands": [{"verb": "set", "norm": 1}]}, "set names no id"),
    ({"client": "t", "dry": "false", "commands": [{"verb": "press", "id": "a"}]},
     "dry is true or false, not 'false'"),
])
def test_a_message_the_protocol_cannot_read_is_refused_in_words(doc, words):
    got = Batch.from_json(doc)
    assert isinstance(got, Refusal) and got.code == "bad-command" and words in got.words


def test_every_refusal_code_is_a_short_stable_slug():
    assert len(set(surface.CODES)) == len(surface.CODES)
    assert all(c == c.lower() and " " not in c for c in surface.CODES)


def _imports(path: Path) -> set[str]:
    out: set[str] = set()
    for n in ast.walk(ast.parse(path.read_text())):
        if isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
            out.add(n.module)
        elif isinstance(n, ast.ImportFrom) and n.module:
            out.add("." * n.level + n.module)
        elif isinstance(n, ast.ImportFrom):
            out |= {"." * n.level + a.name for a in n.names}
    return out


TRANSPORTS = ("zmq", "grpc", "socket", "socketserver", "websockets", "wsproto", "http", "asyncio",
              "aiohttp", "threading")


def test_the_surface_names_no_transport_imports_no_panel_and_never_modulates():
    """The package's own modules name no transport and never import its
    adapter, `wire/`; the adapter, like them, imports no panel and never
    modulates."""
    for path in sorted(PKG.rglob("*.py")):
        mods = _imports(path)
        heads = {m.lstrip(".").split(".")[0] for m in mods}
        if path.parent == PKG:
            assert not heads & set(TRANSPORTS), f"{path.name} imports {sorted(heads & set(TRANSPORTS))}"
            assert "wire" not in heads, f"{path.name} imports the transport adapter"
        assert not any(h == "ui" or h.startswith(("ui_", "imgui", "dkit")) for h in heads), path.name
        for n in ast.walk(ast.parse(path.read_text())):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
                assert n.func.attr not in ("modulate", "feed"), f"{path.name}:{n.lineno}"
    assert sorted(p.name for p in PKG.iterdir() if p.is_dir() and p.name != "__pycache__") == ["wire"]