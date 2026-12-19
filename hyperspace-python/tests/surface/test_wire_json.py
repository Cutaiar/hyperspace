"""The wire's JSON (`wire.server.encode`, `decode`): orjson's, read back as
the standard library's `json` reads its own encoding (`encode_json`), and the
standard library's where orjson would read or write otherwise."""

from __future__ import annotations

import dataclasses
import datetime
import enum
import json
import math
from types import SimpleNamespace

import numpy as np
import orjson
import pytest

from hyperspace.surface.wire import server as wire_server


class _Mode(enum.Enum):
    ON = "on"


class _Half(float):
    pass


@dataclasses.dataclass
class _Spot:
    x: int


def _alike(doc) -> bytes:
    """`doc` encoded, asserted to read back, by `json.loads` and by
    `decode`, as `encode_json`'s encoding does: the same keys in the same
    order and the same values of the same types."""
    data = wire_server.encode(doc)
    want = json.dumps(json.loads(wire_server.encode_json(doc)))
    assert json.dumps(json.loads(data)) == want
    assert json.dumps(wire_server.decode(data)) == want
    return data


@pytest.mark.parametrize("doc", [
    {"op": "read", "ask": 7, "read": [{"v": {"a": [1, 2.5, None, True, False], "b": (3, 4)}}]},
    {"x": 0.1, "y": -0.0, "z": 1e16, "w": 5e-324, "v": 1.7976931348623157e308, "u": 123456789.125},
    {"ints": [0, -1, 2**63 - 1, -(2**63), 2**64 - 1]},
    {"nan": math.nan, "inf": [math.inf, -math.inf]},
    {"spectrum": np.array([[-90.0, -math.inf]], dtype=np.float32), "freqs": np.arange(3.0)},
    {"scalars": [np.float64(0.1), np.float32(0.1), np.int64(3)]},
    {"words": "a \"quoted\" \\ line\nbreak \t and \x00\x1f"},
])
def test_an_ascii_message_is_written_byte_for_byte_as_the_standard_librarys(doc):
    assert _alike(doc) == wire_server.encode_json(doc)


@pytest.mark.parametrize(("doc", "ours", "theirs"), [
    ({"w": "é — ✓ 😀"}, '{"w":"é — ✓ 😀"}'.encode(), rb'{"w":"\u00e9 \u2014 \u2713 \ud83d\ude00"}'),
    ({"w": "\u2028\x7f"}, '{"w":"\u2028\x7f"}'.encode(), rb'{"w":"\u2028\u007f"}'),
    ({"t": 1e-7}, b'{"t":1e-7}', b'{"t":1e-07}'),
])
def test_text_past_ascii_goes_as_utf8_and_a_small_exponent_without_its_zero(doc, ours, theirs):
    assert wire_server.encode_json(doc) == theirs
    assert _alike(doc) == ours


@pytest.mark.parametrize("doc", [
    {"big": 2**64},
    {"small": -(2**63) - 1},
    {3: "three", True: "yes", None: "none", 1.5: "half"},
    {"lone": "\ud800"},
    {"half": _Half(0.5)},
    {"spot": _Spot(1)},
    {"when": datetime.date(2026, 1, 2)},
    {"held": frozenset({"a"})},
    {"bytes": b"x"},
])
def test_what_orjson_refuses_is_written_by_the_standard_library(doc):
    with pytest.raises(orjson.JSONEncodeError):
        orjson.dumps(doc, default=wire_server._listed, option=wire_server._ORJSON)
    assert _alike(doc) == wire_server.encode_json(doc)


def test_an_enum_member_goes_as_its_value_by_either_encoding():
    doc = {"mode": _Mode.ON, "nan": math.nan}
    assert wire_server.encode_json(doc) == b'{"mode":"on","nan":null}'
    assert _alike({"mode": _Mode.ON}) == b'{"mode":"on"}'


@pytest.mark.parametrize(("data", "want"), [
    (b'{"a":[NaN,Infinity,-Infinity]}', {"a": [math.nan, math.inf, -math.inf]}),
    (b'[1e400]', [math.inf]),
    (b'18446744073709551616', 2**64),
    (b'[-9223372036854775809]', [-(2**63) - 1]),
    (b'{"id":"12345678901234567890"}', {"id": "12345678901234567890"}),
    (b'"\\ud800"', "\ud800"),
    (b'\xef\xbb\xbf{"a":1}', {"a": 1}),
    ('{"a":1}'.encode("utf-16"), {"a": 1}),
    ('{"a":"é","b":18446744073709551616}', {"a": "é", "b": 2**64}),
])
def test_what_orjson_reads_otherwise_is_read_by_the_standard_library(data, want):
    got = wire_server.decode(data)
    assert repr(got) == repr(json.loads(data)) == repr(want)


@pytest.mark.parametrize("data", [
    b'{"a":0.1,"b":[1,2,3],"c":"x","d":null,"e":true}',
    b'[0.012345678901234567, 922337203685477580, -1.2345678901234567e+300]',
    '{"a":"é"}',
])
def test_a_message_orjson_reads_as_json_does_is_read_by_orjson(data, monkeypatch):
    def refused(_):
        raise AssertionError("read by the standard library")
    monkeypatch.setattr(wire_server, "json", SimpleNamespace(loads=refused))
    assert json.dumps(wire_server.decode(data)) == json.dumps(orjson.loads(data))


@pytest.mark.parametrize("data", [b'{"a":1} x', b'"\xff"', b'{"a":', b'"\x00"'])
def test_a_message_that_is_no_json_is_refused_as_the_standard_library_refuses_it(data):
    with pytest.raises(ValueError) as ours:
        wire_server.decode(data)
    with pytest.raises(ValueError) as theirs:
        json.loads(data)
    assert type(ours.value) is type(theirs.value) and str(ours.value) == str(theirs.value)
