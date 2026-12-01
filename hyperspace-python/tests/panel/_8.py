"""Helper the merged scenario tests of the node-mode, sequencer and sinks files share."""

import inspect


def run_scenario(request, fn) -> None:
    """Call `fn` with the fixtures its parameters name, each built fresh for it."""
    fn(*[request.getfixturevalue(name) for name in inspect.signature(fn).parameters])
