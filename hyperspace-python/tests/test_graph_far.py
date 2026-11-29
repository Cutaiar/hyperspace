"""GRAPH zoomed out: a node's words, its widgets and its unwired pins are
left out once they are too small to read, and off the canvas its title and
picture too — its size, its place and the pins of its cables are not
(`ui_graph._node_shown`)."""

from test_ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import ui_graph

NEAR, FAR = 1.0, 5.0


def test_the_threshold_holds_between_its_two_sides_and_while_a_button_is_down():
    text = 20.0
    out, back = text / ui_graph.FAR_PX, text / ui_graph.NEAR_PX
    between = (out + back) / 2
    assert back < between < out
    assert not ui_graph.is_far(False, between, text) and ui_graph.is_far(True, between, text)
    assert ui_graph.is_far(False, out * 1.01, text) and not ui_graph.is_far(True, back * 0.99, text)
    assert not ui_graph.is_far(False, out * 2, text, held=True)     # a drag keeps its pin
    assert ui_graph.is_far(True, 1.0, text, held=True)


