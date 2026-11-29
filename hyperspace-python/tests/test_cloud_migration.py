"""Plan 93: an old show still draws its point clouds, end to end.

Before `hyperspace.loadable/13` a loadable patch's scene drew one cloud per cloud device
this Mac listed, by the meta controller's standing wire (`cloud[.n] → scene.geometry`),
unless the patch's ``bus`` cut it. A load now says that as the patch's own cloud nodes and
wires (`graphmigrate.thirteen`): each opened here through the library, onto a renderer
holding a real `cloud` device (the fixture recording), drawn, saved as `/13`, loaded again
— the same picture as the same look written by hand in `/13` words — and the first save
over the old file keeps it beside itself (`library.CLOUDS_BACKUP`, `routing.backup`)."""

from __future__ import annotations

import json

import pytest
from test_cloud_node import registry
from test_outputs import H, W, px, views

from hyperspace import graphmigrate as M
from hyperspace.headless import make_app
from hyperspace.outputs import Switches


def _app(tmp_path, ctx=None, roles=("scan",)):
    """The headless app over a scratch library, with a renderer whose device
    registry lists `roles` as recorded clouds (the fixture)."""
    home = tmp_path / "home"
    (home / "loadable").mkdir(parents=True, exist_ok=True)
    app = make_app(home)
    devs = None
    if roles:
        from hyperspace import devices
        devs = registry(tmp_path / "dev", role=roles[0])
        if len(roles) > 1:
            devs = devices.DeviceRegistry(
                [{"role": r, "kind": "cloud", "file": "clouds/knot.npz"} for r in roles],
                devices.Context(home=tmp_path / "dev"), clock=lambda: 0.0)
            devs.open_all()
    if ctx is not None:
        from hyperspace.render import Renderer
        r = Renderer(ctx, fx=app.loaded_patch.graph.fx)
    else:
        from types import SimpleNamespace
        r = SimpleNamespace(wiring=None)
    r.cloud_source = devs
    app.loaded_patch.graph.attach(r)
    return app, r, home


moderngl = pytest.importorskip("moderngl")


def _draw(ctx, r, app, frames=3):
    vs = views(ctx, Switches())
    s = r_view(app)
    for k in range(frames):
        r.cloud_source.poll(1 / 60, 2.0 + k / 60)
        r.draw_outputs(s, W, H, 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    return px(ctx, vs[0].target)


def r_view(app):
    """The view state the app's params write (the registry's `cloud_state`'s owner)."""
    from hyperspace.view import ViewState
    s = ViewState()
    s.clouds = app.reg.cloud_state
    return s


def test_thirteen_is_pure_and_says_the_rows_on_the_shared_look():
    section = {"frame": "wired", "nodes": [],
               "wires": [{"from": "shape", "to": "scene.geometry"},
                         {"from": "scene", "to": "output.all.image"}]}
    doc = {"schema": M.TWELVE_SCHEMA, "graph": section, "values": {"cloud.size": 4.0},
           "routes": [{"source": "band:bass", "target": "cloud.size"}]}
    was = json.dumps(doc, sort_keys=True)
    out, notes, n = M.thirteen(doc, ("scan", "desk"))
    assert json.dumps(doc, sort_keys=True) == was                     # pure
    assert n == 2 and out["values"] == {"cloud.size": 4.0, "cloud.2.size": 4.0}
    assert notes == [M.CLOUD_ROWS_NOTE.format(rows="cloud.size", others="cloud.2")]
    # a section that never names the scene draws no cloud, and gains none
    bare = {**doc, "graph": {"frame": "wired", "nodes": [], "wires": []}}
    assert M.thirteen(bare, ("scan",))[2] == 0
    # a `/13` is never migrated again
    fwd = M.forward({**out, "schema": M.THIRTEEN_SCHEMA}, {}, clouds=("scan", "desk", "x"))
    assert [e for e in fwd.doc["graph"]["nodes"] if e["kind"] == "cloud"] == \
        [e for e in out["graph"]["nodes"] if e["kind"] == "cloud"]


def test_the_device_menu_lists_the_renderers_clouds():
    """device ▸ reads the graph section's renderer (`edit.render` is its last graph)."""
    from types import SimpleNamespace as NS

    from hyperspace import graphview
    devs = [NS(kind="cloud", role="scan"), NS(kind="kinect", role="room"), NS(kind="midi", role="x")]
    gs = NS(renderer=NS(cloud_source=devs))
    e = graphview.Edit(graph=gs, render=NS(nodes={}))
    assert graphview.cloud_devices(e) == ["scan", "room"]
    assert graphview.cloud_devices(graphview.Edit(graph=NS(renderer=None))) == []
