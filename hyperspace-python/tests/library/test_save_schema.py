"""A save is always the current loadable schema, carrying both modulator
families and the bins, and a newer build's save is refused whole."""

import json
from pathlib import Path

import frame_runs
import pytest
from support.modulator_wiring import make_app

from hyperspace import loadable, schema
from hyperspace.library import LibraryError

V2, V3, V4 = "hyperspace.preset/2", "hyperspace.preset/3", "hyperspace.preset/4"
V6 = "hyperspace.loadable/24"
CLIP = "shared:loops/tunnel.mp4"



@pytest.fixture()
def app(tmp_path):
    return make_app(tmp_path)


def _under_scene(app, c: str | None) -> None:
    """Channel `c` under the scene (None: none) by a composite at the run's
    head, landed as the GRAPH page lands a frame."""
    from hyperspace import graph as G

    gs = app.loaded_patch.graph
    if c is None:
        gs.land(None)
        return
    section = frame_runs.section(backdrop=c)
    gs.land(G.read_graph(section), section)


def _under_scene_of(app) -> str | None:
    from hyperspace import graph as G

    spec = app.loaded_patch.graph.spec
    return G.channel_into(spec.all_wires(), "composite.1.under") if spec is not None else None


def _pattern_and_bin(app) -> None:
    reg = app.reg
    reg["seq.1.1"].set(True)
    reg["seq.3.5"].set(True)
    reg["env.1.attack"].set(0.4)
    _under_scene(app, "a")                 # (its wire gives the patch channel a)
    reg.media.assign("a", 0, CLIP)


def test_the_app_reads_one_schema_and_the_tool_every_older_one():
    assert loadable.VERSIONS == (24,) and loadable.SAVE_SCHEMA == V6
    assert all(schema.is_old(v) for v in (V2, V3, V4, "hyperspace.loadable/12", "hyperspace.loadable/13"))
    assert not schema.is_old(V6) and not schema.is_old("hyperspace.preset/1")


def test_a_pattern_and_a_bin_save_as_6_and_round_trip(app):
    reg = app.reg
    _pattern_and_bin(app)
    doc = app.loaded_patch.document("both")
    assert doc["schema"] == V6 and next(iter(doc)) == "schema"
    # every value of both families, and the bins — and no id the registry
    # does not hold (the channel under the scene is the graph's wire)
    # (the grip at its defaults, never used, is left out; a fractal's
    # settings are its `fractal` key's)
    assert doc["values"] == {k: v for k, v in reg.snapshot(part="patch").items()
                             if not k.startswith("grip.") and k not in loadable.FRACTAL_PIDS}
    assert not [k for k in doc["values"] if k not in reg]
    assert doc[loadable.MEDIA_KEY] == {"channels": {"a": [CLIP]}}
    app.loaded_patch.save_as("both")
    # undo it all, then load
    reg["seq.1.1"].set(False)
    reg["seq.3.5"].set(False)
    reg["env.1.attack"].set(0.01)
    reg.media.assign("a", 0, None)
    _under_scene(app, None)
    assert app.loaded_patch.load("both") == []
    assert reg["seq.1.1"].value is True and reg["seq.3.5"].value is True
    assert reg["env.1.attack"].value == pytest.approx(0.4)
    assert _under_scene_of(app) == "a"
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


def test_a_media_value_is_saved_wherever_it_stands(app):
    """A media value is written whatever it is — at the group's default
    module's value or at the build default — so a reload lands it rather
    than the module's."""
    from hyperspace import graph as G

    reg, lib = app.reg, app.lib
    spec = G.read_graph({"frame": "wired", "wires": [
        {"from": "shape.1", "to": "scene.geometry"}, {"from": "pattern.1", "to": "shape.1.faces"},
        {"from": "scene", "to": "output.all.image"}]})
    app.loaded_patch.graph.land(spec, spec.to_json())     # the faces pattern, its params
    build = reg["pattern.1.media_alpha"].value
    reg["pattern.1.media_alpha"].set(0.5)
    lib.save_as("pattern", "default")              # the pattern group's default module
    assert lib.defaults("pattern")["pattern.1.media_alpha"] == pytest.approx(0.5)
    doc = app.loaded_patch.document("x")
    assert doc["schema"] == V6 and doc["values"]["pattern.1.media_alpha"] == pytest.approx(0.5)
    reg["pattern.1.media_alpha"].set(build)
    doc = app.loaded_patch.document("x")
    assert doc["schema"] == V6 and doc["values"]["pattern.1.media_alpha"] == build
    app.loaded_patch.save_as("x")
    reg["pattern.1.media_alpha"].set(0.5)
    assert app.loaded_patch.load("x") == []
    assert reg["pattern.1.media_alpha"].value == build


def test_a_grip_at_its_default_target_saves_no_target_and_another_round_trips(tmp_path):
    """A look that uses the grip names its target only when it is not the
    default (`shape.1`): a shipped grip look saves the grip values it saved
    before the grip had a target, and a target of its own comes back on a
    load."""
    import shutil

    from hyperspace import headless, library

    comet = Path(__file__).resolve().parents[2] / "loadable" / "kinetic" / "kinetic-comet.json"
    folder = tmp_path / library.LOADABLE / "kinetic"
    folder.mkdir(parents=True)
    shutil.copy(comet, folder / comet.name)
    app = headless.make_app(tmp_path)
    name = "kinetic/kinetic-comet"
    assert app.loaded_patch.load(name) == []
    reg = app.reg
    assert reg["grip.on"].value is True and reg["grip.target"].value == "shape.1"
    grip = {p.id for p in reg if p.group == "grip"}
    saved = app.loaded_patch.document(name)["values"]
    assert {k for k in saved if k.startswith("grip.")} == grip - {"grip.target"}
    once = app.loaded_patch.save_as(name).read_bytes()
    assert app.loaded_patch.load(name) == []
    assert app.loaded_patch.save_as(name).read_bytes() == once
    reg["grip.target"].set("cloud.1")
    assert app.loaded_patch.document(name)["values"]["grip.target"] == "cloud.1"
    app.loaded_patch.save_as(name)
    reg["grip.target"].set("shape.1")
    assert app.loaded_patch.load(name) == []
    assert reg["grip.target"].value == "cloud.1"
