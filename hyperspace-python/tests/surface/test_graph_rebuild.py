"""GRAPH's view built again after an edit equals one built whole: random
edits (`support.graph_edits`) on five loadable patches, each read built
again from what the client's last build kept and compared with a read by a
client that never read (`graph_edits.as_cold`) after every edit."""

from __future__ import annotations

import random

import pytest
from support import graph_edits
from support.undo import SETTLE

from tools.graph_build_cost import PATCHES
from tools.graph_json_cost import engine

SEEDS = 48             # one in the fast tier, of `FAST_STEPS`; the rest the sweeps', of `STEPS`
STEPS = 80
FAST_STEPS = 20


@pytest.mark.parametrize(("seed", "steps"), [(0, FAST_STEPS), *(
    pytest.param(k, STEPS, marks=pytest.mark.slow) for k in range(1, SEEDS))])
def test_a_view_built_again_equals_one_built_whole_after_every_random_edit(seed, steps):
    rng = random.Random(seed)
    first = PATCHES[seed % len(PATCHES)]
    others = [p for p in PATCHES if p != first]
    with engine(first, also=tuple(others)) as r:
        r.cd = r.slot
        heard: list[tuple[str, bool]] = []
        opened: list[str] = []
        for _ in range(steps):
            opened = graph_edits.edit(r, rng, opened, r.step, [first, *others], SETTLE, heard)
            graph_edits.as_cold(r, opened)
        landed = {kind for kind, ok in heard if ok}
        assert len(landed) >= (10 if steps >= STEPS else 5), sorted(landed)
