"""The SYSTEM page's status lines through the control API: the hot reloader's,
the stall log's, the GPU blocks of one deck or two, the devices and what the
loaded patch wants of them, the outputs published out and the desk log; the
app's watchers handed to the surface win over a deck's own; the panel's alone."""

from __future__ import annotations

from types import SimpleNamespace as NS

from hyperspace import devices, routing
from hyperspace.params import Registry
from hyperspace.surface import PANEL, Surface, status
from hyperspace.surface.refusal import ROLE, Refusal

STATS = {"gpu_ms": {"acid": 1.25, "shown(acid)": 0.5}, "ends": ["out 1"]}


class Watchdog:
    def __init__(self, error: str = "", line: str = ""):
        self.error, self.line = error, line

    def status(self) -> str:
        return self.line


def _deck(**kw):
    table = routing.Bindings(kw.pop("rows", []))
    return NS(reg=Registry(), router=NS(table=table), renderer=NS(stats=dict(STATS)),
              devices=kw.pop("devices", None), **kw)


def _api(deck):
    api = Surface(deck=deck)
    return api, api.hello("panel", role=PANEL)


def test_with_nothing_watching_the_page_reads_its_gpu_block_alone():
    api, me = _api(_deck())
    got = api.status(me)
    assert got["reload"] is None and got["stall"] is None
    assert got["devices"] is None and got["listed"] == 0 and got["wanted"] == []
    assert got["publish"] == [] and got["desk_log"] == []
    assert got["gpu"] == ["gpu per node, ms (median of the last frames):",
                          "  acid           1.25", "  shown(acid)    0.50", "ends: out 1"]


def test_the_reloader_and_the_stall_log_say_their_lines():
    reloader = NS(status="reloaded ui", error="ui.py:3: bad", restart="restart for app.py")
    api, me = _api(_deck(reloader=reloader, watchdog=Watchdog("stall log: denied", "stall log: x")))
    got = api.status(me)
    assert got["reload"] == {"status": "reloaded ui", "error": "ui.py:3: bad",
                             "restart": "restart for app.py"}
    assert got["stall"] == {"error": "stall log: denied", "line": "stall log: x"}


def test_what_the_app_hands_the_surface_wins_over_the_decks_own():
    api, me = _api(_deck(watchdog=Watchdog(line="the deck's")))
    api.watchdog = Watchdog(line="the app's")
    api.reloader = NS(status="", error="", restart="")
    got = api.status(me)
    assert got["stall"]["line"] == "the app's" and got["reload"]["status"] == ""


def test_two_decks_name_each_block_by_its_number_and_the_deck_off_air_says_what_it_costs():
    one, two = (NS(renderer=NS(stats=dict(STATS), mix_error="")) for _ in range(2))
    fade = NS(decks=[one, two], on_air=two, off_air=one, error="", warm_error="boom",
              drew=False, previewed=False)
    api, me = _api(_deck(fade=fade))
    got = api.status(me)["gpu"]
    assert got[0] == "deck 2 (on air) gpu per node, ms (median of the last frames):"
    assert got[-2:] == ["deck 1: off air, draws nothing", "deck 1: boom"]
    fade.drew = True
    got = api.status(me)["gpu"]
    assert "deck 1 gpu per node, ms (median of the last frames):" in got
    assert got[-1] == "deck 1: boom"


def test_a_timerless_renderer_says_why_it_has_no_block():
    assert status.gpu_lines(None, NS(stats={"gpu_ms": {}, "gpu_note": "no timers"})) == [
        "gpu: no timers"]
    assert status.gpu_lines(None, None) == []


def test_the_devices_their_wants_the_outputs_and_the_desk_log_are_said():
    reg = devices.DeviceRegistry(devices=[])
    out = NS(publishers=[NS(kind="ndi", name="main", status="on", fps=60.0, readback_ms=1.5),
                         NS(kind="syphon", name="b", status="error: gone", fps=0.0,
                            readback_ms=0.0)])
    midi = NS(desk_log=NS(lines=lambda: ["K1 → shape.1.bright (layer 1)"]))
    deck = _deck(devices=reg, outputs=[out], midi=midi,
                 rows=[routing.Binding("cc:16", "shape.1.bright", "position")])
    api, me = _api(deck)
    got = api.status(me)
    assert got["devices"] == [] and got["listed"] == 0
    assert got["wanted"] == devices.wanted_lines(devices.wants(deck.router.table, reg))
    assert got["wanted"] and got["wanted"][0].startswith("wanted by the patch: apc40")
    assert got["publish"] == ["ndi out main — 60 fps, readback 1.5 ms", "syphon out b — error: gone"]
    assert got["desk_log"] == ["K1 → shape.1.bright (layer 1)"]


class Listed:
    """A device list with no device but a desk adapter open."""

    def __init__(self, midi):
        self.midi, self.devices = midi, []

    def __len__(self) -> int:
        return 0

    def lines(self) -> list:
        return []

    def adapter(self, kind: str):
        return self.midi if kind == "midi" else None


def test_a_deck_with_no_desk_of_its_own_reads_the_lists_midi_adapter():
    api = Surface(deck=NS(reg=Registry(), router=None, renderer=None))
    api.devices = Listed(NS(desk_log=NS(lines=lambda: ["pressed"])))
    me = api.hello("panel", role=PANEL)
    assert api.status(me)["desk_log"] == ["pressed"]


def test_a_performer_may_not_read_the_status_lines():
    api, _ = _api(_deck())
    got = api.status(api.hello("desk"))
    assert isinstance(got, Refusal) and got.code == ROLE
