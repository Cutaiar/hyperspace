"""The Vive sender's maths (`tools/vive_osc.py`) and its messages read by the OSC
device's layout: a controller a reach from the centre lands at 0 or 1 on its lane."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from hyperspace.osc import Layout

PATH = Path(__file__).resolve().parents[2] / "tools" / "vive_osc.py"
spec = importlib.util.spec_from_file_location("vive_osc", PATH)
vive = importlib.util.module_from_spec(spec)
sys.modules["vive_osc"] = vive
spec.loader.exec_module(vive)

AXES = [f"/{s}/{a}" for s in vive.SIDES for a in vive.LANES]


def test_a_controller_a_reach_from_the_centre_reads_an_end_of_its_lane():
    assert vive.lanes((0.5, 1.2, 0.0), (0.0, 1.2, 0.0), 0.5) == (1.0, 0.0, 0.0)
    assert vive.lanes((9.0, -9.0, 0.0), (0.0, 1.2, 0.0), 1.0) == (1.0, -1.0, 0.0)


@pytest.mark.parametrize(("pos", "want"), [((0.0, 1.2, 0.0), 0.5), ((1.0, 1.2, 0.0), 1.0),
                                          ((-1.0, 1.2, 0.0), 0.0)])
def test_the_osc_layout_puts_the_message_on_0_to_1(pos, want):
    layout = Layout({"axes": AXES, "range": [-1.0, 1.0]})
    sent = dict(vive.message("right", pos, 0.0, (0.0, 1.2, 0.0), 1.0))
    assert set(sent) <= set(layout.index)
    assert layout.norm(sent["/right/x"]) == pytest.approx(want)
    assert layout.norm(sent["/right/trigger"]) == 0.0
