"""The protocol `hyperspace.control/1` as the spike needs it: messages, codec, discovery.

Nothing here names a transport. A message is a dict with an `op`; the codec
turns it into bytes and back. Each transport module moves those bytes.

Messages:

- `hello` {proto, token, role} -> `welcome` {session, ...} or `refusal` {words}
- `subscribe` {ids}: the fast feed's id set for this session
- `batch` {id, cmds: [{verb, pid, value}]} -> `reply` {id, ok, serial}
- `event` {seq, kind, ids, by}: broadcast, in order, a gap is detectable by seq
- `feed` {frame, t_ns, ids, v}: latest-wins, droppable
"""

from __future__ import annotations

import json
import os
import secrets
import stat
from pathlib import Path

PROTO = "hyperspace.control/1"
FEED_IDS = 200
MAX_MESSAGES = 256          # read per frame at most, so a flood cannot stall the frame


def encode(msg: dict) -> bytes:
    return json.dumps(msg, separators=(",", ":")).encode()


def decode(data: bytes) -> dict:
    return json.loads(data)


def feed_ids(n: int = FEED_IDS) -> list[str]:
    return [f"p.{i:04d}" for i in range(n)]


def new_token() -> str:
    return secrets.token_hex(16)


def write_discovery(path: Path, endpoint: dict, token: str) -> None:
    """The per-user file a client reads: endpoints and token, mode 0600."""
    data = json.dumps({"proto": PROTO, "token": token, **endpoint}).encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def read_discovery(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def check_hello(msg: dict, token: str) -> str | None:
    """Refusal words for a bad `hello`, or None when it is accepted."""
    if msg.get("op") != "hello":
        return "say hello first"
    if msg.get("proto") != PROTO:
        return f"this engine speaks {PROTO}, not {msg.get('proto')}"
    if not secrets.compare_digest(str(msg.get("token", "")), token):
        return "the token does not match"
    return None
