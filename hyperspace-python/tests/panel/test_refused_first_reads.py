"""A read the engine refuses before it has ever answered reaches the pages
as nothing to draw, never as the refusal itself."""

from __future__ import annotations

from types import SimpleNamespace

from hyperspace import ui_client, ui_routing, ui_tempo
from hyperspace.surface import Refusal
from hyperspace.surface.clients import PANEL, Client
from hyperspace.surface.wire.remote import TIMEOUT


class _Refusing:
    """An engine that greets the panel and then refuses every read, as a
    first read that timed out is refused."""

    def __init__(self) -> None:
        self.clients = {"panel": Client("panel", PANEL)}     # the sessions, as a surface keeps them

    def hello(self, *a, **k):
        return self.clients["panel"]

    def events(self, since, run=None):
        return {"seq": 0, "run": "r", "events": []}

    def __getattr__(self, name):
        return lambda *a, **k: Refusal(TIMEOUT, "the engine did not answer read in time")


def _client() -> ui_client.PanelClient:
    return ui_client.PanelClient(_Refusing(), None)


def test_a_refused_clock_sequencer_routing_learn_or_questions_read_is_none():
    c = _client()
    assert c.tempo() is None
    assert c.sequencer() is None
    assert c.routing() is None
    assert c.routing(fresh=True) is None
    assert c.armed() is None
    assert c.questions() == []


def test_the_head_draws_no_clock_card_when_the_first_clock_read_is_refused():
    panel = SimpleNamespace(client=_client())
    assert ui_tempo.now(panel) is None


def test_routing_reads_its_empty_table_when_the_read_is_refused():
    panel = SimpleNamespace(client=_client())
    assert ui_routing.table_read(panel) is ui_routing.EMPTY
    assert ui_routing._first(panel, lambda read: next(iter(read["routes"]), None)) is None
