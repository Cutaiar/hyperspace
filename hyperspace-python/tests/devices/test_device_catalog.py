"""The device catalog: its records' rules, how a found unit is recognised and
named, and the probe that prints what a Mac sees."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

from hyperspace import devicecatalog as cat
from hyperspace import devices
from hyperspace.pads import models as pads
from hyperspace.players import NAMES as PLAYER_NAMES

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "devices" / "found.json"
UNITS = json.loads(FIXTURE.read_text())


def _probe():
    spec = importlib.util.spec_from_file_location("device_probe", ROOT / "tools" / "device_probe.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- the records

def test_ids_and_roles_are_unique_and_well_formed():
    ids = [m.id for m in (*cat.MODELS, *cat.GENERIC.values())]
    roles = [m.role for m in cat.MODELS]
    assert len(set(ids)) == len(ids)
    assert len(set(roles)) == len(roles)
    for r in roles:
        assert cat.ROLE_RE.match(r), r
        assert r not in PLAYER_NAMES, r


def test_every_kind_is_one_the_registry_opens():
    kinds = set(devices.kinds()) | {"display"}
    for m in (*cat.MODELS, *cat.GENERIC.values()):
        assert m.kind in kinds, (m.id, m.kind)
        assert m.bus in cat.BUSES


def test_every_bus_but_usb_has_a_generic_model():
    assert set(cat.GENERIC) == set(cat.BUSES) - {cat.USB}


def test_every_pad_model_is_a_record_of_its_own():
    pad_ids = {m.id for m in cat.MODELS if m.bus == cat.PAD}
    assert pad_ids == {m.id for m in pads.MODELS.values() if m.id != "generic"}


@pytest.mark.parametrize("unit", UNITS, ids=lambda u: u["model"] + ":" + json.dumps(u["found"]))
def test_each_found_unit_is_its_model_and_role_and_no_two_models_match_it(unit):
    found = cat.Found.from_json(unit["found"])
    assert len(cat.candidates(found)) <= 1, [m.id for m in cat.candidates(found)]
    model = cat.recognise(found)
    assert model is not None and model.id == unit["model"]
    assert cat.role_of(model, found) == unit["role"]


# ---------------------------------------------------------------- recognising

def test_a_vendor_wide_pad_takes_any_product_of_its_vendor_but_an_exact_one():
    any_ms = cat.Found(cat.PAD, "Xbox Wireless Controller", pads.MICROSOFT_VID, 0x0B13)
    assert cat.recognise(any_ms).id == "xbox"
    wired = cat.Found(cat.PAD, "", pads.MICROSOFT_VID, 0x0B13, traits=frozenset({cat.XINPUT}))
    assert [m.id for m in cat.candidates(wired)] == ["x360"]


def test_a_unit_no_model_knows_is_its_bus_generic_named_by_its_name():
    port = cat.Found(cat.MIDI, "IAC Driver Bus 1")
    model = cat.recognise(port)
    assert model is cat.GENERIC[cat.MIDI]
    assert cat.role_of(model, port) == "iac-driver-bus-1"
    assert model.defaults == {"profile": "generic"}


def test_a_usb_device_no_model_knows_is_not_a_device():
    assert cat.recognise(cat.Found(cat.USB, "hub", 0x1234, 0x5678)) is None


def test_a_generic_name_that_is_a_model_role_or_a_player_takes_its_bus_as_a_prefix():
    for name, role in (("p2", "midi-p2"), ("Kinect 360", "midi-kinect-360"), ("midi", "midi-midi"),
                       ("Control", "midi-control")):
        found = cat.Found(cat.MIDI, name)
        assert cat.role_of(cat.recognise(found), found) == role


def test_a_generic_pad_with_no_name_is_named_by_its_usb_id():
    found = cat.Found(cat.PAD, "", 0x2DC8, 0x6101)
    assert cat.role_of(cat.recognise(found), found) == "pad-2dc8-6101"


def test_seats_and_inputs():
    assert [cat.seat("edge", n) for n in (1, 2, 3)] == ["edge", "edge-2", "edge-3"]
    mic = cat.Found(cat.AUDIO, "MacBook Pro Microphone", inputs=1)
    assert cat.inputs_of(cat.recognise(mic), mic) == 1


def test_a_found_unit_reads_back_from_its_json():
    found = cat.Found(cat.PAD, "DualSense Edge", 0x054C, 0x0DF2, "ab12", traits=frozenset({cat.XINPUT}))
    assert cat.Found.from_json(found.to_json()) == found
    with pytest.raises(ValueError):
        cat.Found.from_json({"bus": "floppy"})


# ---------------------------------------------------------------- the probe

def test_the_probe_prints_each_unit_in_the_fixtures_format_and_a_bus_that_fails_as_a_note(monkeypatch):
    probe = _probe()

    def two():
        yield cat.Found(cat.USB, "Xbox NUI Camera", 0x045E, 0x02AE, "A00366A17971042A"), {"bcd": "010b"}
        yield cat.Found(cat.USB, "hub", 0x1234, 0x5678), {}

    def broken():
        raise OSError("no such bus here")
        yield    # (a generator, as the buses are)

    monkeypatch.setattr(probe, "BUSES", (("usb", two), ("midi", broken)))
    got = probe.probe()
    assert got["notes"] == ["midi: OSError: no such bus here"]
    kinect, hub = got["found"]
    assert kinect["model"] == "kinect-360" and kinect["role"] == "kinect-360"
    assert cat.Found.from_json(kinect["found"]).serial == "A00366A17971042A"
    assert hub["model"] is None and hub["role"] is None


def test_player_names_are_the_players_own():
    assert cat.PLAYER_NAMES == PLAYER_NAMES


# ---------------------------------------------------------------- the repository's patches

PATCH_FOLDERS = ("loadable", "spawnable", "patches", "tests/fixtures/patches")
# a row's device by role: `cc@apc40:48`, `note@ddj-flx4:1`; an analyzer's lanes and a
# player's pad name no device
ROW_ROLE = re.compile(r'"(?:cc|note|pitch|pad|axis|hat|pair|hand|hands)@([a-z0-9-]+)[:"]')
KINECT_ROLE = re.compile(r'"(?:kinect|cloud):([a-z0-9-]+)[/"]')


def _named_roles(text: str) -> set[str]:
    return ({r for r in ROW_ROLE.findall(text) if r not in PLAYER_NAMES}
            | set(KINECT_ROLE.findall(text)))


def test_every_device_role_a_patch_in_the_repository_names_is_in_the_catalog():
    named: dict[str, set[str]] = {}
    for folder in PATCH_FOLDERS:
        for path in sorted((ROOT / folder).rglob("*.json")):
            for role in _named_roles(path.read_text()):
                base, dash, n = role.rpartition("-")
                if dash and n.isdecimal() and base in cat.ROLES:
                    role = base                          # a seat: its model's
                named.setdefault(role, set()).add(str(path.relative_to(ROOT)))
    assert named, "the repository's Kinect patches name the Kinect"
    unknown = {r: sorted(p) for r, p in named.items() if r not in cat.ROLES}
    assert not unknown, unknown


def test_the_role_finder_reads_rows_and_kinect_sources():
    text = '{"source": "cc@apc40:48", "x": "pad@p2:A", "y": "lane@vox:3", "z": "kinect:kinect-360/depth"}'
    assert _named_roles(text) == {"apc40", "kinect-360"}


def test_an_xbox_one_kinect_is_its_model_by_either_product_and_its_adaptor_none():
    """The retail sensor and the Kinect for Windows v2 are `kinect-one`, opened by
    the `kinect2` kind; the adaptor they sit behind is a hub, no device."""
    from hyperspace import kinectspec
    for pid in (kinectspec.USB_ONE, kinectspec.USB_ONE_WINDOWS):
        unit = cat.Found(cat.USB, "", kinectspec.USB_VENDOR, pid)
        (model,) = cat.candidates(unit)
        assert (model.id, model.kind, cat.role_of(model, unit)) == ("kinect-one", "kinect2",
                                                                    "kinect-one")
    adaptor = cat.Found(cat.USB, "", kinectspec.USB_VENDOR, kinectspec.USB_ONE_ADAPTOR)
    assert cat.recognise(adaptor) is None
