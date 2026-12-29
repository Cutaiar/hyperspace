"""tools/app_driver.py script: GRAPH's **gpu cost** chip in the real
app — the default patch on GRAPH, the chip clicked, every render node marked by
its GPU time (its border and ground up a black-to-white ramp, a badge above
it), the head's line with the frame's total and its three costliest, and an
effect switched off saying it made nothing.

    uv run python tools/app_driver.py tools/drive_gpu_cost.py --out /tmp/cost

The frames worth a look are named in ``<out>/marks.json`` when
``GPU_COST_MARKS`` names a file (the panel's frame numbers). Under Xvfb the
times are Mesa's software rasteriser's: the marks are right, the numbers say
nothing about the show Mac.
"""

import json
import os

from imgui_bundle import imgui

from hyperspace import graphview, ui_graph

MARKS: dict[str, int] = {}


def _mark(h, name: str) -> None:
    MARKS[name] = h.n
    path = os.environ.get("GPU_COST_MARKS")
    if path:
        with open(path, "w") as f:
            json.dump(MARKS, f)


def script(d, panel, h):
    st = ui_graph._state(panel)
    yield from d.park()
    yield from d.wait(30)
    _mark(h, "off")
    yield from d.click("graph.canvas")          # the head's canvas menu
    yield from d.wait(3)
    yield from d.click(ui_graph.COST_LABEL)
    yield from d.key(imgui.Key.escape)
    yield from d.park()
    yield from d.wait(90)                       # the medians read back, the marks eased in
    assert st["cost"], "the chip did not light"
    _mark(h, "lit")
    # two effects: Bloom put on the scene's cable to All outputs (it runs, and
    # takes its share), Kaleidoscope added on no wire (unbuilt: made nothing)
    view = st["view"]
    pics = [c for c in view.cables if c.type == graphview.IMAGE]
    cable = next(c for c in pics if c.src_port == "rout:scene")
    at = ui_graph.in_view(panel)
    ui_graph.insert_effect(panel, cable, "bloom", (at[0] + 2490.0, at[1] + 545.0))
    ui_graph.add_render(panel, "effect", "kaleido", (at[0] + 2490.0, at[1] + 885.0))
    yield from d.wait(120)
    _mark(h, "effects")
    yield from h.set("bloom.1.on", False)       # Bloom switched off: it made nothing from the next frame
    yield from d.wait(40)
    _mark(h, "bloom-off")
