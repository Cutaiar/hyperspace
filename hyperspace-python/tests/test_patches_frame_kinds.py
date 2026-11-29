"""Frame kinds in patches — a look-back, the scene and the rest
are held by a patch, and so is the dream (an effect, any number
of instances), so a "dream + fx + composite" patch exists.

- what is refused still is the rig's (`FIXTURE_KINDS`) and the look's one camera;
- a frame kind's params are the ones the canvas says are its, every
  `fx.dream.*` the dream's (the look-back's knobs are retired, its
  trail is public parts), the band scene's no node's;
- what can be made twice is renamed (hands 1 lands as `hands.2`, a trail's
  delay as `delay.2`); what a frame holds one of keeps its name, and a host that
  already has it refuses the spawn in words, nothing landed (the dream is an
  effect: a second one lands as `dream.2`);
"""

from __future__ import annotations

import json

import pytest
from test_ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import graph as G
from hyperspace import (
    graphview,
    headless,
    params,
    patches,
)
from hyperspace.library import PATCHES
from hyperspace.patches import Host, spawn
from hyperspace.routing import Bindings
from tools.migration import fragments


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def put(rig, doc: dict, slug: str | None = None) -> str:
    """A patch in the rig's scratch library."""
    slug = slug or patches.slug(doc["name"])
    (rig.lib.home / PATCHES).mkdir(parents=True, exist_ok=True)
    (rig.lib.home / PATCHES / f"{slug}.json").write_text(json.dumps(doc))
    return slug


# ---------------------------------------------------------------- what a patch holds

@pytest.mark.parametrize("name", ["scene", "shape", "backdrop", "pattern", "lookback",
                                  "lookback.2", "dream", "hands", "hands.layer", "hands.guide",
                                  "hands.2", "acid", "composite.2", "segment",
                                  "cloud", "cloud.2", "backdrop.2"])
def test_a_patch_holds_the_frames_kinds(name):
    assert patches.held_words(name) is None


@pytest.mark.parametrize("name, words", [
    ("output.all", patches.WINDOW_WORDS), ("output.2", patches.WINDOW_WORDS),
    ("channel.a", patches.CHANNEL_WORDS), ("camera", patches.CAMERA_WORDS),
    ("fx", patches.NOT_HELD_WORDS), ("lookback.echo.1", patches.NOT_HELD_WORDS),
])
def test_the_meta_and_the_one_camera_stay_refused(name, words):
    assert patches.held_words(name) == words.format(name=name)


def test_every_frame_kind_is_held_and_every_meta_kind_refused():
    """The lists stay honest as a kind is added."""
    assert set(G.FRAME_KINDS) <= set(patches.MAY_HOLD)
    assert not set(patches.FIXTURE_KINDS) & set(patches.MAY_HOLD)
    assert set(patches.ONE_PER_FRAME) <= set(patches.MAY_HOLD)
    assert "dream" not in patches.ONE_PER_FRAME          # (an effect)


# ---------------------------------------------------------------- whose params

def test_a_frame_kinds_params_are_the_canvas_owners(tmp_path):
    """Over the whole registry: where `patches._param_rows` gives a frame
    kind's param an owner it is the node the canvas puts it on
    (`graphview.OWNERS`); no frame kind owns a shared meta group's param.
    (The dream is an effect, no frame kind.)"""
    app = headless.make_app(tmp_path)
    frame_kinds = ("scene", "shape", "backdrop", "pattern")
    mem = patches._Members(frame_kinds)
    owned = 0
    for p in app.reg:
        pid = p.id
        who = patches._owner(pid, mem.param_rows, ())
        if who is None:
            continue
        owned += 1
        assert p.group in params.PATCH_GROUPS, pid
        rule = graphview.OWNERS.get(p.group)
        got = rule(pid, None) if callable(rule) and p.group != "fx" else (
            "shape" if pid == "fx.face_map" else rule)
        assert got == who, pid
    assert owned > 50


def test_the_dream_owns_its_knobs_and_the_trails_parts_their_own():
    """The dream is an effect — it owns its `fx.dream.*`, no
    other part's; the trail's parts own their own."""
    only_dream = patches._Members(("dream",))
    for pid in ("fx.dream.on", "fx.dream.mix", "fx.dream.k", "fx.dream.layer"):
        assert only_dream.owns(pid), pid
    assert not only_dream.owns("fx.trail.level") and not only_dream.owns("delay.depth")
    trail, delay = patches._Members(("trail",)), patches._Members(("delay",))
    assert trail.owns("fx.trail.level") and not trail.owns("fx.dream.mix")
    assert delay.owns("delay.depth") and not delay.owns("fx.trail.level")


# ---------------------------------------------------------------- the dream patch


def test_a_second_dream_is_held_and_lands_as_the_next_instance():
    """Any number of dreams (the hook passes all but one through,
    said): `dream.2` is saved like any effect, and lands renamed where the
    host already has it."""
    spec = G.read_graph({"frame": "wired",
                         "nodes": [{"kind": "effect", "file": "dream", "instance": 2}]})
    mem, said = patches.select(spec, Bindings([]), ["render:dream.2"])
    assert mem.render == ("dream.2",) and said == []
    doc = {"schema": patches.SCHEMA, "name": "d",
           "nodes": [{"kind": "effect", "file": "dream", "instance": 2}]}
    assert patches.check(doc) == []
    landing = spawn(doc, Host(names=frozenset({"dream", "dream.2"})))
    assert landing.taken == () and landing.refusal is None
    assert landing.renames.get("dream.2") not in (None, "dream", "dream.2")


def test_a_file_an_older_build_saved_with_a_layer_alone_still_reads():
    """Files on disk are a format: `hands.2.layer` without `hands.2` was a
    legal save, so only a new save refuses it. Lifted by the tool, it reads,
    and spawns as it did, its values for no param said by the landing."""
    doc = fragments.forward({"schema": "hyperspace.patch/1", "name": "old layer",
                             "nodes": [{"kind": "layer", "instance": 2}],
                             "values": {"ghost.2.alpha": 0.5}})
    assert patches.check(doc) == []
    landing = spawn(patches.forward(doc), Host())
    assert [patches.entry_name(e) for e in landing.nodes] == ["hands.2.layer"]
    assert landing.values == {"ghost.2.alpha": 0.5}


SCENE_THREE = {"frame": "wired", "nodes": [{"kind": "hands", "instance": 2}],
               "wires": [{"from": "hands.2", "to": "scene.geometry"},
                         {"from": "shape", "to": "scene.geometry"},
                         {"from": "hands", "to": "scene.geometry"}]}


def test_an_inlet_into_the_scene_says_where_it_drew():
    """The scene and two hands lifted without the shape between them: the
    shape's inlet says which of the patch's own wires it drew before."""
    spec = G.read_graph(SCENE_THREE)
    doc, refused = patches.lift(spec, Bindings([]), {}, {},
                                ["render:scene", "render:hands", "render:hands.2"])
    assert refused == []
    port = next(p for p in doc["ports"] if p["was"] == "shape")
    assert port["before"] == "hands.2"                # (hands 1 lifts as hands.2)
    landed = spawn({**doc, "name": "s"}, Host(names=frozenset({"hands.2"})))
    assert next(p for p in landed.ports if p["was"] == "shape")["before"] == "hands.3"


def test_a_read_orders_ports_by_number():
    doc = {"ports": [{"id": f"in.{n}"} for n in (10, 2, 3)] + [{"id": "out"}, {"id": "in"}]}
    assert [p["id"] for p in patches.read(doc).ports] == ["in", "in.2", "in.3", "in.10", "out"]


def test_read_keeps_the_scenes_draw_order():
    """The scene's geometry takes several wires; their order is the draw
    order, so a patch holding the scene does not sort it away."""
    doc = {"schema": patches.SCHEMA, "name": "s",
           "nodes": [{"kind": "scene"}, {"kind": "shape"}, {"kind": "hands", "instance": 2}],
           "wires": [{"from": "shape", "to": "scene.geometry"},
                     {"from": "hands.2", "to": "scene.geometry"}]}
    assert [w["from"] for w in patches.read(doc).wires] == ["shape", "hands.2"]
    doc["wires"].reverse()
    assert [w["from"] for w in patches.read(doc).wires] == ["hands.2", "shape"]


# ---------------------------------------------------------------- the empty frame

def everything(p) -> list[str]:
    spec, table, _values, _layout = p
    ids = [f"render:{n}" for n in sorted(patches.spec_names(spec))]
    return ids + [m.id for m in table.modifiers]


