"""The GPU layer's wall (tools/gpu_wall.py): no module outside `hyperspace/gpu/`
makes a GL call that can wait for the GPU but the sites `tools/gpu_wall.json`
allows, each on a DEBT entry, and the list only shrinks."""

from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _tool():
    if "gpu_wall" in sys.modules:
        return sys.modules["gpu_wall"]
    spec = importlib.util.spec_from_file_location("gpu_wall", ROOT / "tools" / "gpu_wall.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gpu_wall"] = mod
    spec.loader.exec_module(mod)
    return mod


wall = _tool()


def _sites(src: str, gl: bool = True) -> list[str]:
    tree = ast.parse(src)
    s = wall._Scan("hyperspace.x", gl, wall._imported(tree))
    s.visit(tree)
    return [k for k, _ in s.sites]


def test_the_wall_holds():
    assert wall.wall() == []


def test_a_waiting_call_outside_the_layer_is_a_site_by_function_and_call():
    got = _sites("import moderngl\n"
                 "class A:\n"
                 "    def f(self, fbo, tex, q, ctx):\n"
                 "        fbo.read_into(bytearray(4))\n"
                 "        tex.write(b'x')\n"
                 "        t = q.elapsed\n"
                 "        ctx.finish()\n")
    assert got == ["hyperspace.x:A.f:fbo.read_into", "hyperspace.x:A.f:tex.write",
                   "hyperspace.x:A.f:q.elapsed", "hyperspace.x:A.f:ctx.finish"]


def test_uniforms_imported_modules_and_called_elapsed_are_no_sites():
    got = _sites("import moderngl\nfrom typing import cast\nfrom . import machinestore\n"
                 "def f(prog, rec):\n"
                 "    prog['u_vp'].write(b'')\n"
                 "    cast(moderngl.Uniform, prog['u']).write(b'')\n"
                 "    machinestore.read(1)\n"
                 "    rec.elapsed()\n")
    assert got == []


def test_read_and_write_count_only_in_a_module_that_names_moderngl():
    assert _sites("def f(fh):\n    fh.read()\n    fh.read_into(x)\n", gl=False) == ["hyperspace.x:f:fh.read_into"]


def test_a_new_site_and_a_stale_entry_each_break_the_wall():
    found = {k: [1] for k in wall.allowed()} | {k: [1] for k in wall.NOT_GL}
    assert wall.wall(found) == []
    stale = next(iter(wall.allowed()))
    del found[stale]
    found["hyperspace.render:new:fbo.read"] = [9]
    said = wall.wall(found)
    assert any("hyperspace.render:new:fbo.read" in s and "outside the layer" in s for s in said)
    assert any(stale in s and "no longer found" in s for s in said)
