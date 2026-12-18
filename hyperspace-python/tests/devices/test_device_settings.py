"""This Mac's device settings: a model's defaults with this Mac's entry laid over
them, only what differs kept, and the Leap's calibration kept as a document in
the store."""

from __future__ import annotations

import json

import pytest

from hyperspace import devicecatalog as cat
from hyperspace import devicesettings as ds
from hyperspace import machinestore
from hyperspace.hands import core as hc

CAMERA = cat.Model("test-cam", "a test camera", "camera", cat.CAMERA, cat.port_has("Test Cam"),
                   "test-cam", positional=True, defaults={"fps": 30, "mirror": False})


@pytest.fixture()
def catalog(monkeypatch):
    monkeypatch.setattr(cat, "MODELS", (*cat.MODELS, CAMERA))
    monkeypatch.setattr(cat, "ROLES", cat.ROLES | {CAMERA.role})


def test_a_units_settings_are_its_defaults_with_this_macs_entry_over_them(tmp_path, catalog):
    assert ds.settings(tmp_path, "test-cam") == {"fps": 30, "mirror": False}
    assert ds.settings(None, "test-cam-2") == {"fps": 30, "mirror": False}   # a seat: its model's
    assert ds.keep(tmp_path, "test-cam", {"mirror": True, "serial": "A1"})
    assert ds.settings(tmp_path, "test-cam") == {"fps": 30, "mirror": True, "serial": "A1"}
    assert ds.settings(tmp_path, "test-cam-2") == {"fps": 30, "mirror": False}


def test_only_what_differs_from_the_default_is_kept(tmp_path, catalog):
    ds.keep(tmp_path, "test-cam", {"mirror": True, "fps": 30})
    assert ds.stored(tmp_path, "test-cam") == {"mirror": True}
    ds.keep(tmp_path, "test-cam", {"mirror": False})             # back to the default: gone
    assert ds.stored(tmp_path, "test-cam") == {}
    assert ds.settings(tmp_path, "no-such-role") == {}


def test_a_document_is_kept_in_a_setting_as_a_file_would_be(tmp_path):
    place = ds.Place(tmp_path, ds.LEAP, ds.CALIBRATION)
    assert not place.exists()
    with pytest.raises(FileNotFoundError):
        place.read_text()
    ds.keep(tmp_path, ds.LEAP, {"mode": "screentop"})
    place.write_text(json.dumps({"schema": "x", "n": 1}))
    assert place.exists() and json.loads(place.read_text()) == {"schema": "x", "n": 1}
    assert ds.stored(tmp_path, ds.LEAP) == {"mode": "screentop", "calibration": {"schema": "x", "n": 1}}
    assert place == ds.Place(tmp_path, ds.LEAP, ds.CALIBRATION)
    assert "machine.json devices.leap.calibration" in place.name


def test_the_leaps_calibration_round_trips_in_this_macs_store(tmp_path):
    place = ds.Place(tmp_path, ds.LEAP, ds.CALIBRATION)
    box = {"x": (-120.0, 120.0), "y": (80.0, 380.0), "z": None}
    room = {"mode": "desktop", "level": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))}
    hc.save_calibration(place, {"right.y": (150.0, 250.0)}, box, hc.Units(mm=200.0), room)
    assert [p.name for p in tmp_path.iterdir()] == [machinestore.FILE]
    assert hc.refusal(place) == ""
    assert hc.load_calibration(place) == {"right.y": {"lo": 150.0, "hi": 250.0}}
    assert hc.load_box(place) == box
    assert hc.load_units(place).mm == 200.0
    assert hc.load_room(place)["mode"] == "desktop"


def test_a_calibration_of_another_form_in_the_store_is_refused_and_not_read(tmp_path):
    place = ds.Place(tmp_path, ds.LEAP, ds.CALIBRATION)
    place.write_text(json.dumps({"schema": "hyperspace.hands/2", "axes": {}}))
    assert "older form" in hc.refusal(place)
    assert hc.load_box(place) is None and hc.load_calibration(place) == {}
