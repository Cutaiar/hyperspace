"""The wire's JSON (`surface.wire.codec`): what it carries, what it changes
on the way, what it has no form for, and that the server sends with it."""

from __future__ import annotations

import enum
import math
from dataclasses import dataclass

import numpy as np
import pytest

from hyperspace.surface import Batch, Command, Refusal, Reply
from hyperspace.surface.wire import codec
from hyperspace.surface.wire import server as wire_server


class _Mode(enum.Enum):
    ON = "on"


@dataclass
class _Spot:
    x: int


def test_a_message_reads_back_with_tuples_as_lists_and_keys_as_words():
    got = codec.decode(codec.encode({"size": (160, 90), "cells": {"a": [1, 2.5, None, True]}}))
    assert got == {"size": [160, 90], "cells": {"a": [1, 2.5, None, True]}}


def test_what_json_cannot_hold_is_made_so_and_never_raises():
    doc = {"nan": math.nan, "inf": -math.inf, "spectrum": np.arange(3, dtype=np.float32),
           "mode": _Mode.ON, 3: "three"}
    got = codec.decode(codec.encode(doc))
    assert got == {"nan": None, "inf": None, "spectrum": [0.0, 1.0, 2.0], "mode": "_Mode.ON", "3": "three"}


@pytest.mark.parametrize(("doc", "named"), [
    ({"held": frozenset({"SUPER"})}, "held: frozenset"),
    ({"rows": [{"kind": _Mode.ON}]}, "rows[0].kind: _Mode"),
    ([_Spot(1)], "[0]: _Spot"),
    ({"by": {1: "one"}}, "by[1]: a int key"),
    ({"bytes": b"x"}, "bytes: bytes"),
    ({"call": len}, "call: builtin_function_or_method"),
    (Refusal("busy", "later"), "the value: Refusal"),
])
def test_unfit_names_where_json_has_no_form_for_what_is_there(doc, named):
    assert codec.unfit(doc) == named


def test_unfit_passes_what_encode_carries_as_it_says():
    assert codec.unfit({"a": (1, 2), "b": math.nan, "c": np.zeros(2), "d": np.float32(1.5),
                        "e": [None, True, "x", 3]}) is None


def test_a_reply_reads_back_as_the_engine_wrote_it():
    r = Reply(False, Refusal("stale", "the graph moved", at=1), [{"id": "x"}], "deck 1", 4, 9, True)
    assert Reply.from_json(codec.decode(codec.encode(r.to_json()))) == r
    ok = Reply(True, results=[{"id": "shape.1.bright", "norm": 0.4}], deck="deck 2", epoch=2, serial=3)
    assert Reply.from_json(codec.decode(codec.encode(ok.to_json()))) == ok


def test_a_batch_reads_back_as_it_was_sent():
    b = Batch("panel", (Command("set", "shape.1.bright", {"norm": 0.4}),), "bright", 3,
              gesture="knob#1", phase="begin")
    assert Batch.from_json(codec.decode(codec.encode(b.to_json()))) == b


def test_the_server_sends_and_reads_through_the_codec():
    assert wire_server.encode is codec.encode and wire_server.decode is codec.decode
