"""The wire's JSON: how a message is put into bytes and read back.

`encode` is what the server sends: strict JSON, never raising. A float JSON
cannot hold (NaN, ±inf) goes as null, an array (a stream's spectrum) as its
list, and anything else JSON cannot hold as its words. `decode` reads it
back. A dict's keys go as words and a tuple as a list, as JSON has them.

`unfit` names the first place in a message where JSON would carry something
other than what was given: a value of a type JSON has no form for (a set, a
dataclass, an enum member, bytes, a callable, a live object), or a dict key
that is not words. NaN, ±inf, tuples and arrays are carried as `encode`
says, and are not named.

Imports no transport: the server and anything that checks what it would
send read the same rules here."""

from __future__ import annotations

import json
import math
from typing import Any

SEPARATORS = (",", ":")


def _finite(x: Any) -> Any:
    """`x` with every float JSON cannot hold (NaN, ±inf) as None, an array
    (a stream's spectrum) as its list, and anything else it cannot hold as
    its words."""
    if hasattr(x, "tolist"):
        return _finite(x.tolist())
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {str(k): _finite(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_finite(v) for v in x]
    if x is None or isinstance(x, (str, int)):
        return x
    return str(x)


def _listed(x: Any) -> Any:
    """An array (a stream's spectrum) as its list, at C speed; anything else JSON cannot hold refused."""
    if hasattr(x, "tolist"):
        return x.tolist()
    raise TypeError(type(x).__name__)


def encode(doc: Any) -> bytes:
    """`doc` as strict JSON; never raises: what JSON cannot hold is made so (`_finite`)."""
    try:  # DEBT: wire-spectrum-whole
        return json.dumps(doc, separators=SEPARATORS, allow_nan=False, default=_listed).encode()
    except (ValueError, TypeError):
        return json.dumps(_finite(doc), separators=SEPARATORS, allow_nan=False).encode()


def decode(data: bytes | str) -> Any:
    """A message `encode` wrote, read back; raises ValueError on one that is not JSON."""
    return json.loads(data)


def unfit(x: Any, at: str = "") -> str | None:
    """Where in `x` JSON has no form for what is there, and what it is
    (``answer.rows[2].kind: Kind``); None when `encode` carries all of it
    (see the module for what it changes on the way)."""
    if x is None or isinstance(x, (str, bool, int, float)):
        return None
    if isinstance(x, dict):
        for k, v in x.items():
            if not isinstance(k, str):
                return f"{at}[{k!r}]: a {type(k).__name__} key"
            got = unfit(v, f"{at}.{k}" if at else k)
            if got is not None:
                return got
        return None
    if isinstance(x, (list, tuple)):
        for i, v in enumerate(x):
            got = unfit(v, f"{at}[{i}]")
            if got is not None:
                return got
        return None
    if hasattr(x, "tolist") and hasattr(x, "dtype"):
        return None
    return f"{at or 'the value'}: {type(x).__name__}"
