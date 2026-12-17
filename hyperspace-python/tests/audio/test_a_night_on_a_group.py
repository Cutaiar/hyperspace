"""The case the meta controller's groups are for, end to end: a group of
analyzers on an 18-input interface spawned into the meta controller, a
patch's rows on their lanes moving; another patch loaded and the analyzers
untouched; the group deleted and spawned again with the same ids and its own
tuning, the rows live with no edit; and the analyzers waiting with no
interface and running when it is plugged in."""

from __future__ import annotations

import json

import numpy as np
import pytest
from support.audio import FakeStream, fake_sd  # noqa: F401

from hyperspace import devicecatalog as cat
from hyperspace import devices, groupmeta
from hyperspace.audio import AudioEngine
from hyperspace.control import Control
from hyperspace.detected import Detector, DeviceSet
from hyperspace.library import Library
from hyperspace.params import build_registry
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.routing_sources import Sources
from hyperspace.view import ViewState

RATE = 48_000.0
DT = 1 / 60
EIGHTEEN = cat.Model("test-18", "an 18-input interface", "audio-in", cat.AUDIO,
                     cat.port_has("Test 18in"), "test-18", inputs=18)
INTERFACE = {"name": "Test 18in USB", "max_input_channels": 18}
BAND = {"kick": {"source": "test-18", "taps": [[1, 1.0]], "name": "kick", "tuning": {"gain": 0.9}},
        "snare": {"source": "test-18", "taps": [[2, 1.0]]},
        "bass": {"source": "test-18", "taps": [[5, 0.5], [6, 0.5]]},
        "gtr": {"source": "test-18", "taps": [[7, 0.5], [8, 0.5]]},
        "vox": {"source": "test-18", "taps": [[9, 0.5], [10, 0.5]], "name": "vocals"}}
ROW = Binding("lane@kick:0", "shape.1.bright", "push", 0.5)


class _Rest:
    def look(self):
        return False

    def checked(self):
        return [], [], []

    def take_renames(self):
        return []

    def close(self):
        pass


@pytest.fixture()
def catalog(monkeypatch):
    monkeypatch.setattr(cat, "MODELS", (*cat.MODELS, EIGHTEEN))
    monkeypatch.setattr(cat, "ROLES", cat.ROLES | {EIGHTEEN.role})


class Night:
    """A Mac: its library, its registry and engine, the device registry over the
    meta controller's analyzers, and a deck's router with `ROW`."""

    def __init__(self, home):
        self.eng = AudioEngine()
        self.lib = Library(home, period=0.0)
        self.reg = build_registry(ViewState(), Control(self.eng), self.eng, self.lib.install)
        self.lib.attach(self.reg)
        self.sources = Sources()
        self.store = DeviceSet(_Rest(), Detector(None, usb=None, start=False),
                               analyzers=lambda: self.lib.install.analyzers)
        self.devices = devices.DeviceRegistry(self.store.checked()[0],
                                              devices.Context(audio=self.eng), store=self.store)
        self.devices.open_all()
        self.router = self.patch()

    def patch(self) -> Router:
        """A patch loaded: a router of its own whose row names the kick's lane."""
        router = Router(self.reg, Bindings(), sources=self.sources)
        router.table.add(ROW)
        return router

    def spawn(self) -> list[str]:
        replaced = groupmeta.land(self.lib, "full-band", BAND)
        self.devices.watch()
        return replaced

    def play(self, frames: int = 30, hz: float = 50.0) -> None:
        stream = next(s for s in reversed(FakeStream.opened) if s.channels == 18)
        block = np.zeros((4800, 18))
        block[:, 0] = 0.5 * np.sin(2 * np.pi * hz * np.arange(4800) / RATE)
        for k in range(frames):
            stream.callback(block, len(block), None, None)
            self.devices.poll(DT, k * DT)
            self.eng.step(DT)
            self.eng.publish(self.sources)
            self.router.modulate(DT)
            self.reg.apply()


def test_a_group_of_five_analyzers_drives_a_patchs_rows_all_night(catalog, fake_sd, tmp_path):  # noqa: F811
    fake_sd.devices.append(dict(INTERFACE))
    n = Night(tmp_path)
    assert n.spawn() == []
    roles = {d.role: d for d in n.devices}
    assert set(roles) == {"test-18", *BAND} and roles["test-18"].status == "connected"
    base = n.reg["shape.1.bright"].value
    n.play()
    assert n.reg["shape.1.bright"].value != pytest.approx(base), "the rows move"
    assert n.reg["band.kick.gain"].value == pytest.approx(0.9), "the group's tuning"

    # another patch: the analyzers keep running, untouched
    kick = n.devices.get("kick")
    n.router = n.patch()
    n.play()
    assert n.devices.get("kick") is kick and n.reg["shape.1.bright"].value != pytest.approx(base)

    # tuned during the night, deleted, spawned again: same ids, the group's tuning
    n.reg["band.kick.gain"].set_value(0.3)
    assert groupmeta.remove(n.lib, "full-band") == list(BAND)
    n.devices.watch()
    assert n.devices.get("kick") is None
    n.spawn()
    assert {d.role for d in n.devices} == {"test-18", *BAND}
    assert n.reg["band.kick.gain"].value == pytest.approx(0.9)
    n.router = n.patch()
    n.play()
    assert n.reg["shape.1.bright"].value != pytest.approx(base), "the rows live with no edit"


def test_with_no_interface_the_analyzers_wait_and_run_when_it_is_plugged_in(catalog, fake_sd,  # noqa: F811
                                                                            tmp_path):
    n = Night(tmp_path)
    n.spawn()
    assert n.devices.get("test-18").status == "lost"
    assert n.devices.get("test-18").last == "waiting for test-18"
    fake_sd.devices.append(dict(INTERFACE))
    for k in range(400):                     # the registry's retry schedule
        n.devices.poll(DT, k * DT)
        if n.devices.get("test-18").status == "connected":
            break
    assert n.devices.get("test-18").status == "connected"


def test_two_macs_on_one_library_spawn_the_same_analyzers(catalog, tmp_path):
    one, two = Night(tmp_path / "one"), Night(tmp_path / "two")
    one.spawn()
    two.spawn()
    assert one.lib.install.analyzers == two.lib.install.analyzers
    assert {d.role for d in one.devices} == {d.role for d in two.devices}
    one.lib.close_meta()
    held = json.loads((tmp_path / "one" / "machine.json").read_text())["meta"]["analyzers"]
    assert set(held) == set(BAND)
