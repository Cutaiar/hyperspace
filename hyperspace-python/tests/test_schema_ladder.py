"""The pattern/envelope family and the media family together: one schema
ladder, ``/4`` = ``/3`` + media, read whole by a load. A save is always
``/6``, carrying both families and the bins; it never saves at the lowest
schema that fits and never leaves a value out at its default.

`fixtures/merge-31-32/` holds what each family's own code wrote for the
same state: ``v3-only.json`` (`test_modulator_wiring.make_app`, two steps on
and an envelope's attack moved), ``media-free.json`` (`test_loadable.boot`,
one view value moved)."""

import json
from pathlib import Path

import pytest
from lifted import lifted
from test_loadable import boot
from test_modulator_wiring import make_app

from hyperspace import loadable, schema
from hyperspace.library import LibraryError

FIXTURES = Path(__file__).parent / "fixtures" / "merge-31-32"
V2, V3, V4 = "hyperspace.preset/2", "hyperspace.preset/3", "hyperspace.preset/4"
V6 = "hyperspace.loadable/13"
CLIP = "shared:loops/tunnel.mp4"


@pytest.fixture()
def app(tmp_path):
    return make_app(tmp_path)


def _backdrop(app, c: str | None) -> None:
    """Channel `c` under the scene (None: none) as the GRAPH page lands it
    (the wire `media.<c> → backdrop.image`)."""
    from hyperspace import graph as G

    gs = app.loaded_patch.graph
    if c is None:
        gs.land(None)
        return
    old = {"wires": [{"from": "frame", "to": "fx.image"},
                     {"from": f"media.{c}", "to": "backdrop.image"}]}
    # a GRAPH landing is a wired frame
    from tools.migration import graphmigrate as M
    section = M.wired_section(M.renamed(old), G.read_graph(old))
    gs.land(G.read_graph(section), section)


def _backdrop_of(app) -> str | None:
    from hyperspace import graph as G

    spec = app.loaded_patch.graph.spec
    return G.channel_into(spec.all_wires(), "backdrop.image") if spec is not None else None


def _pattern_and_bin(app) -> None:
    reg = app.reg
    reg["seq.1.1"].set(True)
    reg["seq.3.5"].set(True)
    reg["env.1.attack"].set(0.4)
    reg.media.assign("a", 0, CLIP)
    _backdrop(app, "a")


def test_the_app_reads_one_schema_and_the_tool_every_older_one():
    assert loadable.VERSIONS == (13,) and loadable.SAVE_SCHEMA == V6
    assert all(schema.is_old(v) for v in (V2, V3, V4, "hyperspace.loadable/12"))
    assert not schema.is_old(V6) and not schema.is_old("hyperspace.preset/1")


def test_a_pattern_and_a_bin_save_as_6_and_round_trip(app):
    reg = app.reg
    _pattern_and_bin(app)
    doc = app.loaded_patch.document("both")
    assert doc["schema"] == V6 and next(iter(doc)) == "schema"
    # every value of both families, and the bins — and no retired id (the
    # channel under the scene is the graph's wire)
    from tools.migration import graphmigrate as M
    # (the grip at its defaults, never used, is left out; a fractal's
    # settings are its `fractal` key's)
    assert doc["values"] == {k: v for k, v in reg.snapshot(part="patch").items()
                             if not k.startswith("grip.") and k not in loadable.FRACTAL_PIDS}
    assert not [k for k in doc["values"] if M.retired(k)]
    assert doc[loadable.MEDIA_KEY] == {"channels": {"a": [CLIP]}}
    app.loaded_patch.save_as("both")
    # undo it all, then load
    reg["seq.1.1"].set(False)
    reg["seq.3.5"].set(False)
    reg["env.1.attack"].set(0.01)
    reg.media.assign("a", 0, None)
    _backdrop(app, None)
    assert app.loaded_patch.load("both") == []
    assert reg["seq.1.1"].value is True and reg["seq.3.5"].value is True
    assert reg["env.1.attack"].value == pytest.approx(0.4)
    assert _backdrop_of(app) == "a"
    assert reg.media.channels["a"].bin[0] == CLIP
    # and stable through a load (once a load has read the file's integers
    # back as floats, as every loadable patch does)
    again = app.loaded_patch.save_as("both").read_bytes()
    assert app.loaded_patch.load("both") == []
    assert app.loaded_patch.save_as("both").read_bytes() == again


def test_a_newer_builds_save_is_refused_whole(app):
    """A file a newer build saved (a higher version of the kind) is refused
    whole, in words, rather than half read and stripped on a re-save."""
    _pattern_and_bin(app)
    path = app.loaded_patch.save_as("both")
    lib = app.lib
    assert lib.read("loadable", "both")["schema"] == V6
    newer = json.loads(path.read_text())
    newer["schema"] = f"{schema.LOADABLE_KIND}/{schema.SAVE_VERSION + 1}"
    path.write_text(json.dumps(newer))
    lib._sync()
    with pytest.raises(LibraryError, match="git pull and uv sync"):
        lib.read("loadable", "both")


def test_what_each_branch_wrote_loads_and_saves_as_6(app, tmp_path):
    """The files the pattern family's code (a pattern, `/3`) and the media
    family's (one view value, `/2`) wrote for the same state, lifted by the
    tool, load with what they said and save the current schema with it."""
    doc = json.loads((FIXTURES / "v3-only.json").read_text())
    assert doc["schema"] == V3
    assert app.loaded_patch.load_doc(lifted(doc)) == []
    reg = app.reg
    assert reg["seq.1.1"].value is True and reg["seq.3.5"].value is True
    assert reg["env.1.attack"].value == pytest.approx(0.4)
    out = app.loaded_patch.document("pattern")
    assert out["schema"] == V6 and out["values"]["seq.1.1"] is True
    r = boot(tmp_path / "plain")
    doc = json.loads((FIXTURES / "media-free.json").read_text())
    assert doc["schema"] == V2
    assert r.loaded_patch.load_doc(lifted(doc)) == []
    assert r.reg["view.bright"].value == pytest.approx(1.5)
    out = r.loaded_patch.document("plain")
    assert out["schema"] == V6 and out["values"]["view.bright"] == pytest.approx(1.5)


def test_a_media_value_is_saved_wherever_it_stands(app):
    """A media value is written whatever it is — at the group's default
    module's value or at the build default — so a reload lands it rather
    than the module's."""
    reg, lib = app.reg, app.lib
    build = reg["view.media_alpha"].value
    reg["view.media_alpha"].set(0.5)
    lib.save_as("view", "default")                 # the view group's default module
    assert lib.defaults("view")["view.media_alpha"] == pytest.approx(0.5)
    doc = app.loaded_patch.document("x")
    assert doc["schema"] == V6 and doc["values"]["view.media_alpha"] == pytest.approx(0.5)
    reg["view.media_alpha"].set(build)
    doc = app.loaded_patch.document("x")
    assert doc["schema"] == V6 and doc["values"]["view.media_alpha"] == build
    app.loaded_patch.save_as("x")
    reg["view.media_alpha"].set(0.5)
    assert app.loaded_patch.load("x") == []
    assert reg["view.media_alpha"].value == build
