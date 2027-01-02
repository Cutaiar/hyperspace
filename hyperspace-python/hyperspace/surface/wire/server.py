"""The control API's server: ZeroMQ on one machine, read on the frame thread.

The server is the app's own device ``control`` (`detected.OWN`), on by
default. Its entry is this Mac's device settings for ``control`` (the
``devices`` namespace of ``machine.json``, `devicesettings.over`) over
``{"role": "control", "kind": "control"}``; each key has a default:

    "transport": "ipc"                    Unix sockets in `dir`; "tcp": 127.0.0.1, ports picked at open
    "dir": "~/.hyperspace/control"        the endpoints and the token, readable by this user alone
    "roles": ["performer", "plugin"]      the roles a client may say hello as over the wire
    "owner": false                        true: an owner's token too, in `owner.json` (the per-user engine's)

An engine with it switched off (``"enabled": false``) opens no socket and
imports no `zmq`. The entry opens three sockets (DECISIONS, "The transport
is ZeroMQ"), and a fourth for what clients feed:

- **ROUTER** for the requests and their answers: `hello`, `snapshot`,
  `describe` (with ``ids``, a list of param ids: only those, with what a
  control drawing each needs, `Surface.describe`), `subscribe`, `picture`, `batch`, `ping`, `bye`,
  the panel's `read`, the owner's `quit`, and a ``panel`` session's `panel`: how the
  panel process the engine supervises is (`panelwatch.Watch.read`), with
  ``"do": "restart"`` started again first (`Watch.restart`), refused in words
  when the engine supervises none (`Surface.panels`). `panel_frames` with
  ``frames`` is a panel process's report of its own loop
  (`frametimes.PanelFrames.report`), kept with its session and not answered;
  without, it is answered with every other panel session's last one and how
  long ago it came. A ``picture``
  (``kind``, ``id``, and for a node atlas ``ids``) is answered with where
  the client reads it from the GPU (`Surface.share_picture`), never a
  texture of this process; asked again before its ``hold`` runs out, it
  stays published. A client's DEALER sends one JSON object a message, with
  an ``op`` and an ``ask`` it picks; the answer carries the same ``ask``.
  ROUTER_MANDATORY with NOBLOCK makes an answer to a peer whose queue is
  full, or that has gone, fail at once: it is counted (`Server.drops`),
  never waited on, and a peer gone ends its session.
- **PUB** for the events (topic ``E``): each event the surface's log holds
  (`read.Watch`), once, in order, with its ``seq`` and the log's ``run``. A
  client that sees a ``seq`` that is not its last plus one, or another
  ``run``, has missed some and reads a snapshot.
- **XPUB** for the fast feeds: topic the session's own, so a client receives
  only its own; each message is every id it watches as last read, so its
  conflating SUB, which keeps only the newest message, loses nothing. A
  PUB drops what it sends to a topic no subscription has reached yet, and a
  SUB's subscription travels on its own after the `hello` that named the
  topic; the XPUB hands the server each subscription as it arrives, so a
  session's feed is held until its subscriber has joined and sent whole
  at each subscription. XPUB_VERBOSE passes a subscription the socket
  already holds: a conflating SUB's pipe keeps only its newest message, so
  a leave and a rejoin can reach the server as the rejoin alone, and a
  reconnect's subscription can arrive before its old connection's goes.
  XPUB_NODROP refuses a message a full pipe (a subscriber that has stopped
  reading) would drop unsaid: the feed says a value once, as it changes, so
  the session is told its feed whole again, as last read, each frame until
  its pipe takes it.
- **PULL** for **ingest**: a performer's input as fast as its source moves
  it (a DAW's host lanes at 60–120 Hz, an XY pad under a finger), never a
  command. It writes no base: each value goes to a lane of
  `ingest.Lanes`, ``control:<client>.<lane>`` (`ingest.SCHEME`, reserved:
  no device's role may be ``control``), which this
  device publishes in the feed slot; a routing row on that lane makes it a
  performer of a param as an OSC or a MIDI lane is, so a param keeps one
  performer. The surface itself feeds nothing. A
  message is the session's ingest key (`KEY_LEN` bytes) followed by one
  JSON object, ``{"lanes": {<lane>: value | [value, at]}}`` (at most
  `MAX_LANES` entries; one with more is dropped whole): each value on 0–1
  (clamped; one that is not a finite number is dropped) or null, which lets
  the lane go (its rows stop acting until its next value), `at` the sender's
  monotonic clock in seconds when it read the value. A lane is made by its
  first value (a name of `LANE` form, at most `MAX_LANES` a client); it
  holds its last value, as an OSC axis does, and goes when its session
  ends. ``<client>`` is the welcome's ``prefix``. A hello may say an
  ``instance`` (`LANE` form; a plugin keeps it in its DAW project): the
  prefix is then ``<name>-<instance>``, the same at every run, so two
  plugins named alike never swap, and a newer session of that instance
  ends an older one still held, unless its hello says ``"wait": true``:
  then it is refused (``held``) while a live session has the instance, and
  ends nothing. Without one it is the name the session
  said hello with, so a client that connects again feeds the lanes its
  rows name, unless another live session holds that name: then it is the
  session's id (`ingest-lanes-by-session-id`). Latest wins per
  lane: of the values read for a lane, the last read stands, except that
  one whose `at` is older than the newest `at` the lane has had never
  replaces it (a value with no `at` stands and leaves that `at` as it was). The key is minted at each hello and handed only in
  its `welcome` (a feed topic is no secret: any SUB of the feed XPUB may
  read every topic), so a client feeds its own lanes and nobody else's;
  a message under no live session's key is dropped and counted
  (`Server.unkeyed`). Only `INGEST_ROLES` are given a key.

  Why PULL with no CONFLATE: CONFLATE keeps one message per socket, every
  peer's together, so the server's socket would drop one client's values
  for another's. Latest-wins is kept at both ends instead: the Python
  client's PUSH conflates (one message waits, the newest) and each message
  carries every lane it feeds, so nothing it dropped is lost; the server's
  PULL holds at most `INGEST_HWM` messages a client, and the frame reads at
  most `MAX_INGEST` of them, every client's together, for at most
  `INGEST_MS`, keeping the newest per lane. A sender faster than that costs
  the frame no more: what it sent waits in the socket for the next frame.

  A ``batch`` request may carry ``lanes`` of its own, read as an ingest
  message's are, before its batch is queued: two sockets keep no order
  between them, so a patch handed in beside a message that lets its lanes go
  could land first and meet the old patch's values. Its values want an `at`,
  or one sent earlier on the ingest socket and read later replaces them.

  A message may also say a ``transport`` (a ``plugin``'s, `tempo.Daw`) or a
  ``tempo`` (`tempo.Said`), taken from the client named
  `sourcewatch.REKORDBOX_NAME` alone: the source the engine runs while a
  clock is linked to Rekordbox (`ControlDevice._run_source`).

**Who may connect.** `dir` is the user's alone (mode 0700; one readable by
others is refused), and in it `control.json` (mode 0600) names the protocol,
the endpoints and a token made at each open. A `hello` must carry the
protocol's name and version as this engine speaks it, that token, and a
role from `roles`; the panel's role is not admitted over the wire unless the
entry lists it.

**The panel.** A hello in the ``panel`` role (admitted by the owner's
token, or by `control.json`'s when the entry lists ``panel``) makes the
panel's session on this side, on the meta controller's panel pointer
(`MetaController.panel_pointer`), so every panel moves the same deck. Its welcome names the reads it may ask (`READS`).
A ``read`` is a list of named `Surface` reads, each ``[name, args,
kwargs]`` with JSON arguments, asked of the session's client (but the
names in `UNASKED`, which take none) and answered together, one answer a
read, in order: ``{"v": value}``; ``{"t": type, "v": doc}`` for an answer
with a ``to_json`` (`Refusal`, `Reply`, any type that has one), which the
panel reads back with that type's ``from_json``; or ``{"r": refusal}``.
A name not in `READS` is refused in words, as is an answer JSON has no
form for (an object with no ``to_json``). A read request holds at most
`MAX_READS` reads, and its reading stops once it has spent `READS_MS`:
the reads not reached are answered ``busy``, and the panel keeps what it
had and asks again. The first read is always answered. The server keeps
each read's last cost (`_cost_key`), and a later read whose last cost is
more than the time left is answered ``busy`` without being read, the reads
behind it still tried. So a request costs the frame about the larger of
`READS_MS` and its first read, never the two added; a panel sends one a
frame, its oldest reads first (`remote.RemoteSurface`), so a read dearer
than `READS_MS` waits for its turn at the front and stops no other.

**The owner.** With ``owner = true`` the server makes a second token at each
open and writes it, with the pid and the command endpoint, to `owner.json`
(mode 0600), which only the engine's own command line reads (`daemon`). A
hello carrying it is admitted in any role, ``panel`` included, and its
session is the owner's: the one that may send ``quit``, answered
``quitting`` before the host's door out (`devices.Context.quit`) is asked
to close. A session is keyed by its ROUTER identity: the engine hands
`Surface.land` the session its connection said hello as, never one the
message names. A session ends on `bye`, or when its peer has gone: every
`PROBE_S` each session is sent a ``here``, which ROUTER_MANDATORY refuses at
once for a peer no longer connected (libzmq's heartbeats find a TCP peer
that went silently). A client that is idle but connected keeps its session
however long it says nothing.

**The frame.** `ControlDevice.poll` runs at its place in the scene-setter
slot, before the registry's `ClientsDevice`: it publishes the events and
feeds the slot read the frame before, then reads requests, each answered at
once but a batch, which it queues (`ClientsDevice.send`) to land in this
same frame, whose answer is sent as it lands. It reads at most
`MAX_MESSAGES` a frame, every client's together, and stops once it has
spent `READ_MS` reading (at least one is read a frame); then what clients
fed, within its own bounds (above), into `ingest.Lanes`, which the
device's `feed` publishes under ``control`` in the feed slot and an
armed Learn may take (`Lanes.learn`); ZeroMQ's ROUTER
takes them from each peer in turn. A message over `MAX_BYTES` drops its
peer (ZeroMQ's MAXMSGSIZE). From a peer that is not a ``panel`` session, a
message over `MAX_REQUEST` is refused in words unread, under the ``ask``
found at either end of it (`_ask_of`), and a batch holds at
most `MAX_COMMANDS` commands, one with more refused whole in words, so no
one request costs the reading or the landing more than a few ms.
Nothing here blocks or starts a thread: libzmq's I/O thread moves the bytes.

**Hot reload.** The sockets, the sessions and the token live on the
`Server` this device holds (its `targets`), never in this module's globals,
so a reload re-classes them and every client stays connected."""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import secrets
import stat
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

import orjson

from ... import __version__, machinestore
from ...daemon import alive
from ...devices import Base, Port
from ...graphmodel import View
from ...ingest import LANE, MAX_LANES, SCHEME, Lanes, unpublish
from ...lights import rig
from ...sourcewatch import LIGHTS, LIGHTS_NAME, REKORDBOX, REKORDBOX_NAME, Source
from ...tempo import Daw, Said
from ..clients import PANEL, PERFORMER, PLUGIN, ROLES, VERBS_OF
from ..commands import PROTOCOL, VERBS, Batch, Reply
from ..refusal import (
    BAD_COMMAND,
    BAD_TOKEN,
    BAD_VALUE,
    BUSY,
    HELD,
    NO_CLIENT,
    REFUSED,
    ROLE,
    UNFIT,
    WRONG_PROTOCOL,
    Refusal,
)

DIR = "~/.hyperspace/control"
DISCOVERY = "control.json"
OWNER = "owner.json"
TRANSPORTS = ("ipc", "tcp")
LOOPBACK = "127.0.0.1"
MAX_MESSAGES = 64          # requests read a frame, every client's together
READ_MS = 2.0              # the reading's time a frame; one request is always read
MAX_BYTES = 1 << 20        # a request's largest; a peer that sends more is dropped
MAX_REQUEST = 1 << 16      # a request's largest but a panel's; more is refused unread
MAX_COMMANDS = 64          # a batch's commands over the wire, but a panel's
EVENT_HWM = 10_000         # events queued a subscriber before it loses the oldest
FEED_HWM = 4
EVENT_TOPIC = b"E"
PROBE_S = 1.0              # how often each session's peer is asked whether it is still there
HEARTBEAT_MS = (1000, 5000)   # libzmq's heartbeat on the ROUTER: its interval, and silence that drops a peer
IPC_MAX = 100              # an ipc:// path's longest, in bytes (macOS's sun_path is 104)
RIG_LOOK_S = 1.0     # how often the lighting rig is looked for
INGEST_ROLES = (PERFORMER, PLUGIN)  # the roles given an ingest key
MAX_INGEST = 256           # ingest messages read a frame, every client's together
INGEST_MS = 1.0            # the ingest's time a frame; one message is always read
INGEST_HWM = 16            # ingest messages queued from one client before it waits
KEY_LEN = 32               # an ingest key's length, in bytes (hex)
OPS = ("hello", "snapshot", "describe", "subscribe", "picture", "batch", "keys", "ping", "bye",
       "read", "quit", "panel", "panel_frames")
PANEL_OPS = ("read", "keys", "panel", "panel_frames")  # the ops a panel's session alone may send
MAX_READS = 512            # the reads one ``read`` request names
READS_MS = 4.0             # a read request's time; the reads not reached are answered ``busy``
MAX_COSTS = 4096           # the reads whose last cost is remembered (`_cost_key`) before all are forgotten
# the `Surface` reads a panel may name in a ``read``: the ones `ui_client.PanelClient` calls.
# Each is asked of the session's client but those in `UNASKED`, which take none (a
# selection names its client by id).
READS = frozenset({
    "actions", "alerts", "analyzer", "analyzers", "ask_pictures", "audio_source", "automators", "band_patch",
    "band_patches", "black_outputs", "cloud_crop", "costs", "deck_id", "deck_number", "decks",
    "describe", "desk", "desk_control", "desk_lines", "desk_offer", "displays", "dive",
    "dream_rate", "editable", "effect", "effect_ends", "effect_errors", "effects", "events",
    "feel", "files", "folders", "gates", "graph", "graph_epoch", "graph_json", "group", "hands",
    "holds", "ids", "inlets", "interface", "key_chords", "kinect", "kinect_ask", "key_fires", "land_choices", "lane_planes",
    "launch", "learn_state", "learning", "lfo", "library", "lines", "listing", "matching",
    "media_channels", "media_feeds", "media_files", "media_outputs", "media_sound",
    "modulators", "movers", "node_lines", "node_menu", "node_mode", "onto_refusals",
    "open_questions", "outputs_page", "pad", "pad_feel", "params", "patches", "picker",
    "picture", "picture_choices", "players", "playlist", "probe", "projection", "recent",
    "recorder_read", "render_error", "routing", "rows", "selection", "sequencer", "shape",
    "shape_graph", "shape_menu", "source", "status", "take_copy", "take_dropped", "take_over",
    "tempo", "thumbnails", "trash", "undo_said", "values", "wants", "wires",
})
UNASKED = frozenset({"events", "open_questions", "inlets", "selection"})

PROTOCOL_WORDS = "this engine speaks {ours}, not {theirs!r}; update the client"
TOKEN_WORDS = "the token is not this engine's; read it again from {path}"
ROLE_WORDS = "this engine admits {roles} over the wire, not {role!r}"
COMMANDS_WORDS = "a batch holds at most {most} commands over the wire, not {n}; send them as more batches"
REQUEST_WORDS = "a request holds at most {most} bytes over the wire, not {n}; send less in each"
HELLO_FIRST = "say hello first"
HELD_WORDS = "another client is connected as {prefix}, and this one waits for it to leave"
INSTANCE_WORDS = "an instance is 1 to 32 letters, digits, '_' or '-', not {instance!r}"
QUIT_OWNER = "only the engine's owner may stop it: `hyperspace engine stop`"
QUIT_NONE = "this engine is not stopped over the wire: quit it where it runs"
READ_ROLE = "only a panel reads by name; a {role} reads the snapshot and its feed"
READ_FORM = "a read is a list of [name, args, kwargs], at most {most} of them"
READ_NAME = "{name!r} is no read a panel may ask over the wire: the reads are the welcome's"
READ_UNFIT = "{name}'s answer cannot cross the wire: JSON has no form for {what}"
READ_BUSY = "the frame's reading time ran out before this read; ask again"
PANEL_ROLE = "a {role} client may not ask after the panel"
PANEL_NONE = "this engine supervises no panel process"
PANEL_FRAMES = "a panel's frames are one object, not {what}"
PANEL_DO = "a panel op does nothing or \"restart\", not {do!r}"


@dataclass
class Session:
    """One connection that said hello: its ROUTER identity, its surface
    `client`, its feed topic, its feed's ids as last read (`feed`), sent
    whole, whether it said hello with the owner's token, its ingest `key`
    (empty: its role may not ingest), the `prefix` its lanes are named
    under, whether its subscriber has joined the topic (`joined`),
    whether it has been sent `feed` as it is now since it joined (`told`),
    and a panel process's last report of its own frames (`frames`) and when
    it came."""

    ident: bytes
    client: Any
    topic: bytes
    feed: dict[str, Any] = field(default_factory=dict)
    owner: bool = False
    key: bytes = b""
    prefix: str = ""
    joined: bool = False
    told: bool = False
    frames: dict[str, Any] | None = None
    frames_at: float = 0.0


def _number(x: Any) -> float | None:
    """`x` as a finite float, or None (a bool is no number)."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    x = float(x)
    return x if math.isfinite(x) else None


_clock = time.perf_counter
_ASK = re.compile(rb'"ask"\s*:\s*(-?\d{1,18}|"[^"\\]{0,64}"|null)')
EDGE = 256                 # the bytes at each end of a request too large to read where its ask is looked for


def _ask_of(data: bytes) -> Any:
    """The ``ask`` of a request too large to read, found in its last
    `EDGE` bytes or else its first, so its refusal reaches the asker; None
    when neither holds one."""
    tail, head = _ASK.findall(data[-EDGE:]), _ASK.findall(data[:EDGE])
    if tail:
        return json.loads(tail[-1])
    return json.loads(head[0]) if head else None


def _folder(raw: Any) -> Path:
    if not isinstance(raw, str) or not raw:
        raise ValueError(f"dir = {raw!r} is not a folder")
    return Path(raw).expanduser()


def _private(folder: Path) -> None:
    """`folder` made if missing, mode 0700; refused when anyone else may read it."""
    if not folder.exists():
        folder.mkdir(parents=True, mode=0o700)
    st = folder.stat()
    if not stat.S_ISDIR(st.st_mode):
        raise ValueError(f"{folder} is not a folder")
    if st.st_uid != os.getuid():
        raise ValueError(f"{folder} is another user's")
    if st.st_mode & 0o077:
        raise ValueError(f"{folder} can be read by other users; give the control files a "
                         "folder of their own")


def _write_private(path: Path, text: str) -> None:
    """`text` into `path`, mode 0600, replaced whole."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    with contextlib.suppress(FileNotFoundError):
        tmp.unlink()
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


# ---- the wire's JSON ----
#
# `encode` is what the server sends: strict JSON, never raising. A float JSON
# cannot hold (NaN, ±inf) goes as null, an array (a stream's spectrum) as its
# list, and anything else JSON cannot hold as its words; a dict's keys go as
# words and a tuple as a list. `decode` reads it back. `unfit` names the
# first place in a message where JSON has no form for what is there (a set,
# a dataclass, an enum member, bytes, a callable, a live object, a key that
# is not words); NaN, ±inf, tuples and arrays are carried as `encode` says.
# None of these needs `zmq`: the panel suite's encoded mode reads them too.
#
# Both are orjson's, at C speed, and fall to the standard library's `json`
# for what orjson does not do as `json` does, so a message reads back the
# same through either (tests/surface/test_wire_json.py). `encode` writes NaN
# and ±inf as null itself; it hands `encode_json` what orjson refuses: an
# int past 64 bits, a dict key that is not words, a lone surrogate, a float
# subclass, and a dataclass or a datetime (passed on to `_listed`, which
# refuses them), as anything else `_listed` refuses. Its text differs from
# `encode_json`'s only in spelling: a character past ASCII as UTF-8 (``"é"``,
# not ``"\u00e9"``), DEL unescaped, and an exponent without a leading zero
# (``1e-7``, not ``1e-07``). An `Enum` member, which `unfit` names, goes as
# its value by both, as orjson writes it. `decode` hands `json.loads` what orjson cannot
# read (a NaN or ±inf literal, a number past a float, a byte-order mark, a
# lone surrogate, text that is not UTF-8) and a message with a run of 19 or
# more digits, since orjson reads an int past 64 bits as a float.

SEPARATORS = (",", ":")
_ORJSON = orjson.OPT_PASSTHROUGH_DATACLASS | orjson.OPT_PASSTHROUGH_DATETIME
# every digit as "0", every other byte as " ": a run of `_LONG` in a message
# so mapped is a run of that many digits in it
_DIGITS = bytes(0x30 if 0x30 <= b <= 0x39 else 0x20 for b in range(256))
_LONG = b"0" * 19
_LONG_TEXT = re.compile(r"\d{19}", re.ASCII)


def _finite(x: Any) -> Any:
    """`x` with every float JSON cannot hold (NaN, ±inf) as None, an array
    (a stream's spectrum) as its list, an `Enum` member as its value, and
    anything else it cannot hold as its words."""
    if hasattr(x, "tolist"):
        return _finite(x.tolist())
    if isinstance(x, View):
        return _finite(x.to_json())
    if isinstance(x, Enum):
        return _finite(x.value)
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
    """An array (a stream's spectrum) as its list, at C speed; GRAPH's view
    as its JSON (`graphmodel.View.to_json`); anything else JSON cannot hold
    refused."""
    if hasattr(x, "tolist"):
        return x.tolist()
    if isinstance(x, View):
        return x.to_json()
    raise TypeError(type(x).__name__)


def encode_json(doc: Any) -> bytes:
    """`doc` as strict JSON by the standard library's `json`, ASCII only;
    never raises: what JSON cannot hold is made so (`_finite`)."""
    try:  # DEBT: wire-spectrum-whole
        return json.dumps(doc, separators=SEPARATORS, allow_nan=False, default=_listed).encode()
    except (ValueError, TypeError):
        return json.dumps(_finite(doc), separators=SEPARATORS, allow_nan=False).encode()


def encode(doc: Any) -> bytes:
    """`doc` as strict JSON, UTF-8; never raises: what JSON cannot hold is
    made so (`_finite`). Read back, it equals `encode_json`'s."""
    try:
        return orjson.dumps(doc, default=_listed, option=_ORJSON)
    except orjson.JSONEncodeError:
        return encode_json(doc)


def decode(data: bytes | str) -> Any:
    """A message `encode` wrote, read back as `json.loads` reads it; raises
    ValueError on one that is not JSON."""
    long = (_LONG_TEXT.search(data) is not None if isinstance(data, str)
            else _LONG in data.translate(_DIGITS))
    if not long:
        try:
            return orjson.loads(data)
        except orjson.JSONDecodeError:
            pass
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
    if isinstance(x, View):
        return None
    return f"{at or 'the value'}: {type(x).__name__}"


def _cost_key(one: Any) -> tuple[str, str | None]:
    """What a read's cost is remembered by: its name, and its first argument
    when that is a word (a group, a kind), which is what makes
    ``library("loadable")`` dearer than ``library("patches")``."""
    if not isinstance(one, list) or not one or not isinstance(one[0], str):
        return ("", None)
    args = one[1] if len(one) > 1 and isinstance(one[1], list) else []
    return (one[0], args[0] if args and isinstance(args[0], str) else None)


class Server:
    """The sockets, the sessions and the token (see the module). Made by
    `ControlDevice.open`; `serve` once a frame; `close` once. A server made
    by a build without ingest and re-classed by a hot reload reads these
    class defaults: no PULL, no lanes, no keys, so it serves on as it did."""

    pull: Any = None
    lanes: Lanes | None = None
    keys: dict[bytes, Session] = {}     # noqa: RUF012 — never written on the class: a server with a PULL has its own
    ingested = 0
    ingest_cost = 0.0
    daw = None
    unkeyed = unread = 0
    read_cost = 0.0                 # the last frame's ``read`` requests, in ms
    reads_answered = 0              # …and the reads they answered

    def __init__(self, folder: Path, transport: str = "ipc", roles: tuple[str, ...] = (PERFORMER, PLUGIN),
                 owner: bool = False, quit: Callable[[], None] | None = None):
        import zmq

        self.zmq = zmq
        self.folder, self.transport, self.roles = folder, transport, tuple(roles)
        self.path = folder / DISCOVERY
        self.owner_path = folder / OWNER if owner else None
        self.owner_token: str | None = None
        self.quit = quit
        _private(folder)
        try:
            other = json.loads(self.path.read_text()).get("pid")
        except (OSError, ValueError, AttributeError):
            other = None
        if other == os.getpid():
            raise ValueError(f"this engine already serves control from {folder}")
        if alive(other):
            raise ValueError(f"another engine (pid {other}) serves control from {folder}; if none "
                             f"runs, remove {self.path}")
        self.ctx = zmq.Context(io_threads=1)
        self.router = self._socket(zmq.ROUTER, ROUTER_MANDATORY=1, MAXMSGSIZE=MAX_BYTES,
                                   HEARTBEAT_IVL=HEARTBEAT_MS[0], HEARTBEAT_TIMEOUT=HEARTBEAT_MS[1])
        self.events = self._socket(zmq.PUB, SNDHWM=EVENT_HWM)
        self.feeds = self._socket(zmq.XPUB, SNDHWM=FEED_HWM, XPUB_VERBOSE=1, XPUB_NODROP=1)
        self.pull = self._socket(zmq.PULL, RCVHWM=INGEST_HWM, MAXMSGSIZE=MAX_REQUEST)
        self.addr: dict[str, str] = {}
        try:
            for name, sock in (("cmd", self.router), ("events", self.events), ("feed", self.feeds),
                               ("ingest", self.pull)):
                if transport == "ipc":
                    addr = f"ipc://{folder / name}.sock"
                    if len(addr.encode()) - len("ipc://") > IPC_MAX:
                        raise ValueError(f"{folder} is too long a path for a Unix socket; "
                                         "give `dir` a shorter one, or transport = \"tcp\"")
                    sock.bind(addr)
                else:
                    addr = f"tcp://{LOOPBACK}:{sock.bind_to_random_port(f'tcp://{LOOPBACK}')}"
                self.addr[name] = addr
            self.token = secrets.token_hex(16)
            if self.owner_path is not None:
                self.owner_token = secrets.token_hex(16)
                _write_private(self.owner_path, json.dumps({
                    "proto": PROTOCOL, "pid": os.getpid(), "token": self.owner_token,
                    "cmd": self.addr["cmd"]}, indent=1) + "\n")
            _write_private(self.path, json.dumps({
                "proto": PROTOCOL, "pid": os.getpid(), "token": self.token,
                "roles": list(self.roles), **self.addr}, indent=1) + "\n")
        except Exception:
            self.ctx.destroy(linger=0)
            raise
        self.sessions: dict[bytes, Session] = {}
        self.sent: int | None = None        # the last event seq published
        self.probed = 0.0
        self.drops = 0                      # answers a full or gone peer could not take
        self.gone: list[str] = []           # clients whose peer went while answered, ended next frame
        self.cost = 0.0                     # the last frame's serve, in ms
        self.reads = 0                      # the last frame's requests read
        self.keys = {}                      # ingest key → its session
        self.lanes = Lanes()          # the lanes clients feed, each session's under its ident
        self.daw = Daw()              # the transport a plugin sends, for the clocks to follow
        self.said = Said()            # the tempo the Rekordbox source says, for a linked clock
        self.ingested = 0                   # the last frame's ingest messages read
        self.ingest_cost = 0.0              # the last frame's ingest, in ms
        self.unkeyed = 0                    # ingest messages under no live session's key
        self.unread = 0                     # ingest messages or values that could not be read

    def _socket(self, kind: int, **opts: int) -> Any:
        s = self.ctx.socket(kind)
        s.setsockopt(self.zmq.LINGER, 0)
        for k, v in opts.items():
            s.setsockopt(getattr(self.zmq, k), v)
        return s

    @property
    def endpoint(self) -> str:
        return self.addr.get("cmd", "")

    # ---- the frame ----

    def serve(self, clients: Any, now: float) -> None:
        """One frame: the events and feeds published, then the requests read."""
        t0 = time.perf_counter()
        surface = clients.surface
        self._publish(surface)
        zmq = self.zmq
        self.reads = 0
        self.read_cost, self.reads_answered = 0.0, 0
        start = _clock()
        for n in range(MAX_MESSAGES):
            if n and (_clock() - start) * 1000.0 >= READ_MS:
                break
            try:
                frames = self.router.recv_multipart(zmq.NOBLOCK)
            except zmq.Again:
                break
            self.reads += 1
            if len(frames) != 2:
                continue                     # not a DEALER's one-part message
            ident, data = frames
            if len(data) > MAX_REQUEST:
                s = self.sessions.get(ident)
                if s is None or s.client.role != PANEL:
                    self._refuse(ident, _ask_of(data), Refusal(BAD_COMMAND, REQUEST_WORDS.format(
                        most=MAX_REQUEST, n=len(data))))
                    continue
            self._handle(ident, data, clients, surface)
        if self.pull is not None and self.lanes is not None:
            self.ingest(self.lanes)
        if now - self.probed >= PROBE_S or now < self.probed:
            self.probed = now
            for s in list(self.sessions.values()):
                self.send(s.ident, {"op": "here"})
            self.settle(surface)
        self.cost = (time.perf_counter() - t0) * 1000.0

    def _publish(self, surface: Any) -> None:
        w = surface.watched
        if self.sent is None:
            self.sent = w.seq                # what was said before the server opened is the snapshot's
        if w.seq > self.sent:
            new = []
            for e in reversed(w.log):
                if e["seq"] <= self.sent:
                    break
                new.append(e)
            run = w.run
            for e in reversed(new):
                self._pub(self.events, EVENT_TOPIC + encode({"run": run, **e}))
            self.sent = w.seq
        self._joins()
        for s in self.sessions.values():
            if getattr(s.client, "feed", None) is None:
                continue
            got = surface.take_feed(s.client)
            if got:
                s.feed.update(got)
                s.told = False
            if s.joined and s.feed and not s.told:
                s.told = self._feed(s)

    def _feed(self, s: Session) -> bool:
        """`s`'s feed sent whole; False when its subscriber's pipe is full."""
        try:
            self.feeds.send(s.topic + encode({"ids": s.feed}), self.zmq.NOBLOCK)
        except self.zmq.Again:
            return False
        return True

    def _joins(self) -> None:
        """The feed subscriptions that arrived, at most `MAX_MESSAGES`: a
        session whose topic is subscribed, even again, has joined and is
        told its feed whole; one unsubscribed (its last subscriber gone)
        has left."""
        zmq = self.zmq
        if self.feeds.type != zmq.XPUB:      # a PUB opened before a reload: subscriptions unseen
            for s in self.sessions.values():
                s.joined = True
            return
        by_topic = None
        for _ in range(MAX_MESSAGES):
            try:
                msg = self.feeds.recv(zmq.NOBLOCK)
            except zmq.Again:
                return
            if by_topic is None:
                by_topic = {s.topic: s for s in self.sessions.values()}
            s = by_topic.get(msg[1:])
            if s is not None and msg[:1] in (b"\x00", b"\x01"):
                s.joined = msg[:1] == b"\x01"
                s.told = False

    # ---- ingest ----

    def ingest(self, lanes: Lanes) -> None:
        """What clients fed since the last frame, within `MAX_INGEST`
        messages and `INGEST_MS`, into `lanes` (see the module)."""
        t0 = _clock()
        zmq, recv, keys = self.zmq, self.pull.recv, self.keys
        lanes.begin()
        n = 0
        while n < MAX_INGEST:
            if n and (_clock() - t0) * 1000.0 >= INGEST_MS:
                break
            try:
                data = recv(zmq.NOBLOCK)
            except zmq.Again:
                break
            n += 1
            s = keys.get(data[:KEY_LEN])
            if s is None:
                self.unkeyed += 1
                continue
            self._fed(s, data[KEY_LEN:], lanes)
        self.ingested = n
        self.ingest_cost = (_clock() - t0) * 1000.0

    def _fed(self, s: Session, body: bytes, lanes: Lanes) -> None:
        try:
            msg = decode(body)
            got, transport, tempo = msg.get("lanes"), msg.get("transport"), msg.get("tempo")
        except (ValueError, AttributeError, RecursionError):
            got = transport = tempo = None
        if tempo is not None and (s.client.id.split(".")[0] != REKORDBOX_NAME or self.said is None
                                  or not self.said.hear(tempo, s.ident)):
            self.unread += 1
        if transport is not None and (s.client.role != PLUGIN or self.daw is None
                                      or not self.daw.hear(transport, s.ident)):
            self.unread += 1
        self._put(s, got, lanes)

    def _put(self, s: Session, got: Any, lanes: Lanes) -> None:
        """Session `s`'s ``lanes``, as a message says them, into `lanes`."""
        if not isinstance(got, dict) or len(got) > MAX_LANES:
            self.unread += 1
            return
        for name, said in got.items():
            go = said is None or (isinstance(said, list) and len(said) == 2 and said[0] is None)
            if isinstance(said, list) and len(said) == 2:
                v, at = _number(said[0]), said[1]
                if at is not None:
                    at = _number(at)
                    if at is None:
                        v, go = None, False
            else:
                v, at = _number(said), None
            # DEBT: ingest-lanes-by-session-id
            if (v is None and not go) or not lanes.put(s.ident, s.prefix, name, v, at):
                self.unread += 1

    def _pub(self, sock: Any, data: bytes) -> None:
        try:
            sock.send(data, self.zmq.NOBLOCK)
        except self.zmq.Again:
            self.drops += 1

    # ---- one request ----

    def _handle(self, ident: bytes, data: bytes, clients: Any, surface: Any) -> None:
        try:
            msg = decode(data)
        except ValueError as e:
            self._refuse(ident, None, Refusal(BAD_COMMAND, f"a message is one JSON object: {e}"))
            return
        if not isinstance(msg, dict):
            self._refuse(ident, None, Refusal(BAD_COMMAND, "a message is one JSON object"))
            return
        op, ask = msg.get("op"), msg.get("ask")
        if op == "hello":
            self._hello(ident, ask, msg, surface)
            return
        s = self.sessions.get(ident)
        if s is None:
            self._refuse(ident, ask, Refusal(NO_CLIENT, HELLO_FIRST))
            return
        c = s.client
        if op == "snapshot":
            self._answer(ident, ask, "snapshot", surface.snapshot(c))
        elif op == "describe":
            self._answer(ident, ask, "describe", surface.describe(c, msg.get("ids")))
        elif op == "subscribe":
            got = surface.subscribe(c, msg.get("ids"))
            if not isinstance(got, Refusal):
                s.feed = {}
            self._answer(ident, ask, "subscribed", got)
        elif op == "picture":
            self._answer(ident, ask, "picture",
                         surface.share_picture(c, msg.get("kind"), msg.get("id", ""), msg.get("ids"),
                                               msg.get("page", 0)))
        elif op == "batch":
            if "lanes" in msg and s.key and self.lanes is not None:
                self._put(s, msg["lanes"], self.lanes)
            self._batch(s, ask, msg.get("batch"), clients)
        elif op == "keys":    # DEBT: panel-keys-read-in-step-2
            why = clients.keys(c, msg.get("keys"))
            if why is not None:
                self._refuse(ident, ask, why)
        elif op == "ping":
            self.send(ident, {"op": "pong", "ask": ask})
        elif op == "bye":
            self._end(s, surface)
            self.send(ident, {"op": "bye", "ask": ask})
        elif op == "quit":
            self._quit(s, ask)
        elif op == "read":
            self._read(s, ask, msg.get("reads"), surface)
        elif op == "panel":
            self._panel(s, ask, msg.get("do"), surface)
        elif op == "panel_frames":
            self._panel_frames(s, ask, msg.get("frames"))
        else:
            self._refuse(ident, ask, Refusal(BAD_COMMAND, f"no op {op!r}: the ops are {', '.join(OPS)}"))

    def _hello(self, ident: bytes, ask: Any, msg: dict[str, Any], surface: Any) -> None:
        # DEBT: control-token-names-no-role
        proto = msg.get("proto")
        if proto != PROTOCOL:
            self._refuse(ident, ask, Refusal(WRONG_PROTOCOL, PROTOCOL_WORDS.format(ours=PROTOCOL, theirs=proto)))
            return
        token = str(msg.get("token", "")).encode()
        mine = getattr(self, "owner_token", None)          # (a server from before a hot reload has none)
        owner = mine is not None and secrets.compare_digest(token, mine.encode())
        if not owner and not secrets.compare_digest(token, self.token.encode()):
            self._refuse(ident, ask, Refusal(BAD_TOKEN, TOKEN_WORDS.format(path=self.path)))
            return
        instance = msg.get("instance")
        if instance is not None and (not isinstance(instance, str) or not LANE.fullmatch(instance)):
            self._refuse(ident, ask, Refusal(BAD_VALUE, INSTANCE_WORDS.format(instance=instance)))
            return
        role = msg.get("role", PERFORMER)
        if role not in (ROLES if owner else self.roles):
            self._refuse(ident, ask, Refusal(ROLE, ROLE_WORDS.format(roles=", ".join(self.roles), role=role)))
            return
        if instance is not None and msg.get("wait") is True:
            prefix = f"{msg.get('name', '')}-{instance}"
            for o in [o for o in self.sessions.values() if o.prefix == prefix and o.ident != ident]:
                self.send(o.ident, {"op": "here"})     # one whose peer has gone ends here
                if o.ident in self.sessions:
                    self._refuse(ident, ask, Refusal(HELD, HELD_WORDS.format(prefix=prefix)))
                    return
        old = self.sessions.get(ident)
        if old is not None:
            self._end(old, surface)
        build = msg.get("build")
        # a panel's session lands through the meta controller's panel pointer, the
        # lights program's through the on-air one, any other's through its own
        meta = getattr(surface, "meta", None)
        pointer = getattr(meta, "panel_pointer", None) if role == PANEL else None
        if msg.get("name") == LIGHTS_NAME:      # the lights show what is on air, through every crossfade
            pointer = getattr(meta, "on_air_pointer", None)
        got = surface.hello(msg.get("name", ""), role, pointer=pointer,
                            refuse_questions=msg.get("refuse_questions") is True,
                            build=build if isinstance(build, str) else None)
        if isinstance(got, Refusal):
            self._refuse(ident, ask, got)
            return
        topic = secrets.token_hex(6).encode()
        s = self.sessions[ident] = Session(ident, got, topic, owner=owner)
        verbs = VERBS_OF.get(got.role)
        welcome = {"op": "welcome", "ask": ask, "proto": PROTOCOL, "build": __version__,
                   "client": got.id, "role": got.role, "topic": topic.decode(),
                   "events": self.addr["events"], "feed": self.addr["feed"],
                   "ops": [o for o in OPS if (owner or o != "quit")
                           and (got.role == PANEL or o not in PANEL_OPS)],
                   "verbs": sorted(VERBS if verbs is None else verbs),
                   "max_bytes": MAX_BYTES if got.role == PANEL else MAX_REQUEST,
                   "max_commands": None if got.role == PANEL else MAX_COMMANDS}
        if got.role == PANEL:
            welcome.update(reads=sorted(READS), max_reads=MAX_READS)
        lanes = self.lanes
        if got.role in INGEST_ROLES and self.pull is not None and lanes is not None:
            s.key = secrets.token_hex(KEY_LEN // 2).encode()
            self.keys[s.key] = s
            name = msg.get("name", "")
            if instance is not None:
                s.prefix = f"{name}-{instance}"
                for o in [o for o in self.sessions.values() if o is not s and o.prefix == s.prefix]:
                    self._end(o, surface)          # the same instance again: the newer session has it
            else:
                held = {o.prefix for o in self.sessions.values() if o is not s}
                s.prefix = name if name not in held else got.id
            got.prefix = s.prefix
            welcome.update(ingest=self.addr["ingest"], ingest_key=s.key.decode(), scheme=lanes.scheme,
                           prefix=s.prefix, max_lanes=MAX_LANES, clock=time.monotonic())
            if got.role == PLUGIN:
                lanes.fader(ident)
        self.send(ident, welcome)

    def _batch(self, s: Session, ask: Any, doc: Any, clients: Any) -> None:
        got = Batch.from_json(doc)
        if not isinstance(got, Refusal) and s.client.role != PANEL and len(got.commands) > MAX_COMMANDS:
            got = Refusal(BAD_COMMAND, COMMANDS_WORDS.format(most=MAX_COMMANDS, n=len(got.commands)))
        if isinstance(got, Refusal):
            self.send(s.ident, {"op": "reply", "ask": ask, "reply": Reply(False, got).to_json()})
            return
        why = clients.send(s.client, got, self._replier(s.ident, ask))
        if why is not None:
            self.send(s.ident, {"op": "reply", "ask": ask, "reply": Reply(False, why).to_json()})

    def _read(self, s: Session, ask: Any, reads: Any, surface: Any) -> None:
        """A panel's reads, answered together (see the module)."""
        role = s.client.role
        if role != PANEL:
            self._refuse(s.ident, ask, Refusal(ROLE, READ_ROLE.format(role=role)))
            return
        if not isinstance(reads, list) or len(reads) > MAX_READS:
            self._refuse(s.ident, ask, Refusal(BAD_COMMAND, READ_FORM.format(most=MAX_READS)))
            return
        costs = self.__dict__.setdefault("read_costs", {})   # (a server from before a reload)
        if len(costs) > MAX_COSTS:
            costs.clear()
        t0 = _clock()
        out: list[dict[str, Any]] = []
        busy = {"r": Refusal(BUSY, READ_BUSY).to_json()}
        for n, one in enumerate(reads):
            spent = (_clock() - t0) * 1000.0
            if n and spent >= READS_MS:
                out.extend(busy for _ in range(len(reads) - n))
                break
            key = _cost_key(one)
            if n and costs.get(key, 0.0) > READS_MS - spent:
                out.append(busy)            # it would not fit: a read behind it may
                continue
            t1 = _clock()
            out.append(self._one_read(s.client, one, surface))
            costs[key] = (_clock() - t1) * 1000.0
        self.read_cost += (_clock() - t0) * 1000.0
        self.reads_answered += len(reads)
        self.send(s.ident, {"op": "read", "ask": ask, "read": out})

    @staticmethod
    def _one_read(client: Any, one: Any, surface: Any) -> dict[str, Any]:
        """One read's answer: ``{"v": …}``, ``{"t": type, "v": …}`` or ``{"r": refusal}``."""
        if (not isinstance(one, list) or len(one) != 3 or not isinstance(one[0], str)
                or not isinstance(one[1], list) or not isinstance(one[2], dict)):
            return {"r": Refusal(BAD_COMMAND, READ_FORM.format(most=MAX_READS)).to_json()}
        name, args, kwargs = one
        if name not in READS:
            return {"r": Refusal(BAD_COMMAND, READ_NAME.format(name=name)).to_json()}
        fn = getattr(surface, name, None)
        if fn is None:
            return {"r": Refusal(BAD_COMMAND, READ_NAME.format(name=name)).to_json()}
        try:
            got = fn(*args, **kwargs) if name in UNASKED else fn(client, *args, **kwargs)
        except TypeError as e:
            return {"r": Refusal(BAD_COMMAND, f"{name}: {e}").to_json()}
        except Exception as e:  # noqa: BLE001 — one read that raises never stops the frame's serving
            return {"r": Refusal(REFUSED, f"{name} raised {type(e).__name__}: {e}").to_json()}
        if isinstance(got, Refusal):
            return {"r": got.to_json()}
        if got is None or isinstance(got, (dict, list, tuple, str, int, float, bool)):
            return {"v": got}
        to_json = getattr(got, "to_json", None)
        if callable(to_json):
            return {"t": type(got).__name__, "v": to_json()}
        return {"r": Refusal(UNFIT, READ_UNFIT.format(name=name, what=type(got).__name__)).to_json()}

    def _quit(self, s: Session, ask: Any) -> None:
        if not getattr(s, "owner", False):
            self._refuse(s.ident, ask, Refusal(ROLE, QUIT_OWNER))
            return
        door = getattr(self, "quit", None)
        if door is None:
            self._refuse(s.ident, ask, Refusal(REFUSED, QUIT_NONE))
            return
        self.send(s.ident, {"op": "quitting", "ask": ask, "pid": os.getpid()})
        door()

    def _panel(self, s: Session, ask: Any, do: Any, surface: Any) -> None:
        if s.client.role != PANEL:
            self._refuse(s.ident, ask, Refusal(ROLE, PANEL_ROLE.format(role=s.client.role)))
            return
        if do not in (None, "restart"):
            self._refuse(s.ident, ask, Refusal(BAD_COMMAND, PANEL_DO.format(do=do)))
            return
        watch = getattr(surface, "panels", None)
        if watch is None:
            self._refuse(s.ident, ask, Refusal(REFUSED, PANEL_NONE))
            return
        why = watch.restart() if do == "restart" else None
        if why is not None:
            self._refuse(s.ident, ask, Refusal(REFUSED, why))
            return
        self._answer(s.ident, ask, "panel", watch.read())

    def _panel_frames(self, s: Session, ask: Any, frames: Any) -> None:
        """A panel's report of its own frames kept, or with none given every
        other panel session's: ``client``, ``said`` (its last report, None
        for none) and ``heard_s``, its age."""
        if s.client.role != PANEL:
            self._refuse(s.ident, ask, Refusal(ROLE, PANEL_ROLE.format(role=s.client.role)))
        elif frames is None:
            now = time.monotonic()
            self._answer(s.ident, ask, "panel_frames", [
                {"client": o.client.id, "said": o.frames,
                 "heard_s": None if o.frames is None else now - o.frames_at}
                for o in self.sessions.values() if o is not s and o.client.role == PANEL])
        elif isinstance(frames, dict):
            s.frames, s.frames_at = frames, time.monotonic()
        else:
            self._refuse(s.ident, ask, Refusal(BAD_COMMAND, PANEL_FRAMES.format(what=type(frames).__name__)))

    def _replier(self, ident: bytes, ask: Any) -> Callable[[Reply], None]:
        return lambda reply: self.send(ident, {"op": "reply", "ask": ask, "reply": reply.to_json()})

    def _answer(self, ident: bytes, ask: Any, op: str, got: Any) -> None:
        if isinstance(got, Refusal):
            self._refuse(ident, ask, got)
        else:
            self.send(ident, {"op": op, "ask": ask, op: got})

    def _refuse(self, ident: bytes, ask: Any, r: Refusal) -> None:
        self.send(ident, {"op": "refusal", "ask": ask, "refusal": r.to_json()})

    def send(self, ident: bytes, doc: dict[str, Any]) -> None:
        """`doc` to the peer `ident`, now or never: a full peer's answer is
        counted, a gone peer's session ended."""
        data = encode(doc)
        zmq = self.zmq
        try:
            self.router.send_multipart([ident, data], zmq.NOBLOCK)
        except zmq.Again:
            self.drops += 1
        except zmq.ZMQError:                 # EHOSTUNREACH: the peer has gone
            self.drops += 1
            s = self.sessions.get(ident)
            if s is not None:
                self._forget(s)
                self.gone.append(s.client.id)

    def _forget(self, s: Session) -> None:
        """Session `s` gone from the server: its key and its lanes with it."""
        self.sessions.pop(s.ident, None)
        self.keys.pop(s.key, None)
        if self.lanes is not None:
            self.lanes.drop(s.ident)
        if self.daw is not None:
            self.daw.drop(s.ident)
        if self.said is not None:
            self.said.drop(s.ident)

    def _end(self, s: Session, surface: Any) -> None:
        self._forget(s)
        surface.bye(s.client.id)

    def settle(self, surface: Any) -> None:
        """Sessions whose peer went while being answered end on `surface`."""
        gone, self.gone = self.gone, []
        for cid in gone:
            surface.bye(cid)

    def close(self, surface: Any = None) -> None:
        """Every session ended, the sockets closed and the files removed."""
        if surface is not None:
            self.settle(surface)
            for s in list(self.sessions.values()):
                self._end(s, surface)
        self.sessions.clear()
        if self.pull is not None:
            self.keys.clear()
        self.ctx.destroy(linger=0)
        try:
            mine = json.loads(self.path.read_text()).get("token") == self.token
        except (OSError, ValueError, AttributeError):
            mine = False
        if mine:
            with contextlib.suppress(OSError):
                self.path.unlink()
        owner_path = getattr(self, "owner_path", None)
        if owner_path is not None:
            try:
                ours = json.loads(owner_path.read_text()).get("token") == self.owner_token
            except (OSError, ValueError, AttributeError):
                ours = False
            if ours:
                with contextlib.suppress(OSError):
                    owner_path.unlink()
        if mine and self.transport == "ipc":
            for addr in self.addr.values():
                with contextlib.suppress(OSError):
                    Path(addr.removeprefix("ipc://")).unlink()


class ControlDevice(Base):
    """The server as the app's own ``control`` device (see the module). It
    delivers no row: what its clients send lands through the registry's
    `ClientsDevice`, after every listed device. It feeds the lanes its clients
    ingest under ``control`` (`ingest.SCHEME`), every deck's alike (it is no
    controller a player holds), so a Learn may be armed for it."""

    kind = "control"
    controller = False

    def __init__(self, role: str, entry: dict | None = None, ctx: Any = None, *, io: Any = None):
        super().__init__(role, entry, ctx, io=io)
        self.schemes, self.feeds, _ = self.publishes(role, self.entry)

    @classmethod
    def publishes(cls, role: str, entry: dict | None = None
                  ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        """Its clients' lanes are fed under ``control``, whatever the role; no rows."""
        return (SCHEME,), (SCHEME,), ()

    def _clients(self) -> Any:
        return getattr(getattr(self.ctx, "devices", None), "clients", None)

    def open(self) -> None:
        transport = self.entry.get("transport", "ipc")
        if transport not in TRANSPORTS:
            raise ValueError(f"transport = {transport!r}: one of {', '.join(TRANSPORTS)}")
        roles = self.entry.get("roles", [PERFORMER, PLUGIN])
        if not isinstance(roles, list) or not roles or any(r not in ROLES for r in roles):
            raise ValueError(f"roles = {roles!r}: a list of {', '.join(ROLES)}")
        owner = self.entry.get("owner", False)
        if not isinstance(owner, bool):
            raise TypeError(f"owner = {owner!r}: true or false")
        # the owner's ``quit`` asks the host's door out (`devices.Context.quit`)
        self.io = Server(_folder(self.entry.get("dir", DIR)), transport, tuple(roles), owner=owner,
                         quit=getattr(self.ctx, "quit", None) if owner else None)

    def poll(self, dt: float, now: float) -> None:
        io, clients = self.io, self._clients()
        if io is None:
            return
        if clients is None:
            raise RuntimeError("this engine has no control API to serve")
        io.settle(clients.surface)
        io.serve(clients, now)
        if io.daw is not None:
            clients.surface.follow_daw(io.daw)
        if io.said is not None:
            self._run_source(io, clients.surface.hand_links(io.said))
        self._run_lights(io, now)

    def _run_source(self, io: Server, wanted: bool) -> None:
        """The Rekordbox source's process, running while a clock is linked to it."""
        source = self.__dict__.get("_source")
        if source is None:
            if not wanted:
                return
            source = self.__dict__["_source"] = Source(REKORDBOX, io.folder)
        source.tick(wanted)
        if not wanted:
            io.said.drop()

    def _run_lights(self, io: Server, now: float) -> None:
        """The lights program's process, running while this Mac has a rig; the
        file is looked at every `RIG_LOOK_S`."""
        home = getattr(self.ctx, "home", None)
        if home is None or now - self.__dict__.get("_rig_at", float("-inf")) < RIG_LOOK_S:
            return
        self.__dict__["_rig_at"] = now
        stamp = machinestore.stamp(home)
        if stamp != self.__dict__.get("_rig_stamp", ()):
            self.__dict__["_rig_stamp"] = stamp
            self.__dict__["_rig"] = bool(rig.read(home))
        wanted = self.__dict__.get("_rig", False)
        source = self.__dict__.get("_lights")
        if source is None:
            if not wanted:
                return
            source = self.__dict__["_lights"] = Source(LIGHTS, io.folder)
        source.tick(wanted)

    def learn(self, learn) -> bool:
        """An armed Learn a lane its clients feed may complete (`Lanes.learn`)."""
        lanes = self.io.lanes if self.io is not None else None
        if lanes is not None:
            lanes.learn(learn)
        return False

    def feed(self, sources) -> None:
        lanes = self.io.lanes if self.io is not None else None
        self.__dict__["_sources"] = sources     # told on close that the lanes are gone
        if lanes is not None:
            lanes.publish(sources)

    @property
    def sources(self) -> tuple[Port, ...]:
        lanes = self.io.lanes if self.io is not None else None
        return lanes.ports if lanes is not None else ()

    def lane_stale(self, address: str) -> bool | None:
        """Whether the lane `address` names (``control:<prefix>.<lane>``) has
        no client feeding it now (`ingest.Lanes.stale`); None for an address
        of another scheme."""
        scheme, _, full = address.partition(":")
        if scheme != SCHEME:
            return None
        lanes = self.io.lanes if self.io is not None else None
        return lanes is None or lanes.stale(full)

    def close(self) -> None:
        for held in ("_source", "_lights"):
            source = self.__dict__.pop(held, None)
            if source is not None:
                source.close()
        io, self.io = self.io, None
        if io is not None:
            clients = self._clients()
            io.close(clients.surface if clients is not None else None)
        sources = self.__dict__.pop("_sources", None)
        if sources is not None:
            unpublish(sources, SCHEME)

    @property
    def last(self) -> str:
        io = self.io
        if io is None:
            return ""
        n = len(io.sessions)
        out = f"{n} client{'' if n == 1 else 's'}  ·  {io.endpoint}  ·  {io.cost:.2f} ms"
        n = len(io.lanes.order) if io.lanes is not None else 0
        if n:
            out += f"  ·  {n} lane{'' if n == 1 else 's'} fed"
        return out + (f"  ·  {io.drops} not sent" if io.drops else "")

    def targets(self) -> list[tuple]:
        io = self.io
        if io is None:
            return []
        return [(io, "surface.wire.server", "Server")] + ([(io.lanes, "ingest", "Lanes")] if io.lanes else [])
