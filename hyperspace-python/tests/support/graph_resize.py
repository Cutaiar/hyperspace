"""Helpers shared by the tests of the graph_resize module."""

# the factory frame (`wired_wiring(G.Wiring())`'s wires, in its order; the
# look-back off in the old words, so none is drawn)
FACTORY_FRAME = (("shape", "scene.geometry"), ("scene", "output.all.image"),
                 ("hands.layer", "output.all.hands"), ("hands.layer", "output.all.guide"))
