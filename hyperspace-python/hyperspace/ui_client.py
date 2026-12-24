"""The panel as a client of the control API: its session, the commands it
sends, the gestures its drags are, and the mirror its widgets read.

A page moved onto the API reaches the engine through `PanelClient` alone:

- **Reading** (`base`, `entry`): a widget asks for an id's value as the
  mirror holds it. The mirror is fed by the client's fast feed, latest-wins,
  and watches exactly the ids asked for in the frame before: an id asked for
  the first time is read at once (`Surface.values`), and one nobody asked for
  is let go. So the panel's reads cost only what it shows.
- **Describing** (`describe`, `view`): what a param is (its kind, label,
  tip, range, taper, choices, fader marks) as the engine describes it,
  asked for by id and kept until an event says it may have changed (and
  `shape`, what the shape catalog says of a shape node's form); a
  `ParamView` is that description and the mirror's entry under the names a
  `Param` gives them, so a widget's drawing reads either. An effect node's
  file and where the effects end are read the same way (`effect`,
  `effect_ends`).
- **The clock** (`tempo`): the one clock as it stands, its tempo, beat, tap
  burst and Link, read once a frame.
- **The sequencer** (`sequencer`): the step grid, its playhead and the
  envelope bank as they stand, read once a frame.
- **The routing** (`routing`): the deck's routes, macros, modifiers and
  sinks with their live readings, as ROUTING draws them, read once a frame.
- **Writing** (`send`): commands, landed whole by the engine as one undo step
  labelled ``panel: <label>`` (none for a param undo does not keep, a panel
  setting), in the scene-setter slot after the panel's frame: the write shows
  in the next frame's picture. Until it lands, what the frame wrote is what
  `base` and `entry` read, so a handle follows the hand.
- **The library** (`library`, `files`, `listing`, `folders`, `recent`, `trash`,
  `lines`): a group as its strip shows it, its files as a dialog opens on
  them, its patches by name, this Mac's recent ones, the trash, and the
  library's lines and the meta controller's.
- **The analyzers** (`interface`, `editable`, `band_patch`): an
  interface and the meta controller's analyzers that tap it, whether this Mac
  has analyzers to edit, and the band patch each is on, read at once.
- **The media** (`media`, `media_sound`, `media_files`, `media_feeds`,
  `media_outputs`, `recorder`, `take_copy`): the deck's channels and bins,
  the folder, the live feeds, NDI out and the recorder, read at once.
- **Asking and answering** (`ask`, `would`, `questions`): a command whose
  reply the page acts on (a device's ``drop`` or a ``spawn``, which may ask
  a question, an ``answer``, GRAPH's node, cable and group verbs) is queued
  for the scene-setter slot as every command is, and handed back as an
  `Asked`: what the page does with the reply runs at the panel's frame after
  it lands (`frame`), so a sheet opens, or closes, when the engine says its
  question did. `would` asks a batch ``dry`` as a read, latest-wins: what
  it says of a batch is its answer once that has come back, a frame or two
  after it is first asked, and nothing until then. `questions` are the engine's open
  questions, which the panel's modal draws.
- **GRAPH's pictures and costs** (`picture`, `ask_pictures`, `share`, `thumbnails`,
  `costs`, `effect_errors`, `wants`, `holds`, `graph_epoch`, `node_lines`): a node's
  thumbnail, the canvas's backdrop and inset by name (in a panel process
  through the host's `pictures`, a `media.remote.Pictures`, which reads
  what the engine publishes into the panel's own context), what each render node
  costs on the GPU, the effects that do not compile, what the patch wants
  that is not here, whether it holds a node and its graph's epoch, read at
  once (`wants` once a frame).
- **The decks** (`decks`): which is on air, which is the panel's, whether a
  fade runs and why a copy may not, read once a frame; the crossfader's verbs
  are sent as any command (`crossfade`, `copy_on_air`, `point`).
- **The players** (`players`, `loose`): who holds what and where each is,
  read at once, and what the Mac sees that no entry reads, which looks at
  the hardware.
- **The pad window** (`pad`): the pad the panel draws, read now, and what
  each of its controls does on the deck, read once a frame.
- **The displays' rows** (`displays`): what each connected display shows
  and the windows open on it, read at once; and one display's surface and
  the editor on it (`projection`), read at once, which keeps the editor open.
- **The analyzers** (`analyzers`, `analyzer`, `band_patches`): every
  analyzer the audio engine runs, one as its pane draws it, and the
  library's band patches, read at once.
- **The desk** (`desk`, `desk_control`, `desk_offer`): the first desk as its
  diagram draws it and the picked control, read once a frame; what a click
  on another control would do and what a picked control is offered, read
  at once.
- **The render watch and the meters** (`alerts`, `dream_rate`,
  `lane_planes`): the red banner's lines and whether a ``dismiss`` lets any
  go, the dream worker's rate, and the planes an analyzer's lane drives,
  read at once.
- **Dragging** (`drag`): a gesture. The first write of a drag begins it,
  each later one performs it (latest-wins: at most one lands a frame), and
  it ends once no button is down and `linger` seconds have passed with no
  write (a trackpad's scroll holds no button), so a drag is one undo step
  however long it runs.

`frame(panel)` runs once a panel frame, first: what the feed sent goes into
the mirror, the event feed's presses are kept for the panel's own rows
(`take_presses`, `ui_nav`), the subscription follows what was asked for, an ended drag ends
its gesture. A panel its host gave no client (a tool's screenshot, a test of
one page) makes one over its own registry the first time a page asks (`of`).

The latest reply's refusal is kept as `said` (a reply that lands clears it),
the panel's to show.

**The panel's own layout** (`Layout`, `PanelClient.layout`): where this panel
has put GRAPH's nodes. A drag writes only here: no command, no undo step,
nothing another panel sees. The engine's maps (a loaded patch's `layout`, the
meta controller's) are the starting positions, and the place the engine suggests for a
node any client adds; this panel's own entries sit over them. A load gives
every panel the file's layout: the engine moves the map's `layout_serial`,
and the panel's entries over that map are put by; an undo of the load moves
the serial back, and they are the panel's again. A save of the loadable
patches carries this panel's entries over the loaded patch's map (`send`,
`saved_layout`), as GRAPH's save as patch carries the group's; and once
they change over either map the panel tells the engine (``keep_layout``,
`_keep_layout`), for the saves no client asks for and the meta
controller's own.

A page's own warning (a dialog that would not open, a
refusal it was told of) is `warn`'s: the footer shows it, in the warning
colour, as it shows the library's; a page's own news (a player moved) is
`note`'s, which the footer shows as it shows the library's status.

Imports the control API (`surface`) and, of the rest of
the engine, only the pure leaves `paramspec`'s words (`Kind`, `Widget`, `RAW_STEPS`)
and `libraryspec`'s `LOADABLE`."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from imgui_bundle import imgui

from .libraryspec import LOADABLE
from .paramspec import RAW_STEPS, Kind, Widget
from .surface import PANEL, Batch, ClientsDevice, Command, Refusal, Reply, Surface
from .surface.refusal import NOT_YET
from .surface.streams import PRESSURE

# the events after which a description read before may be out of date
STALE = ("graph", "params", "patch", "gap")
KINDS = {k.value: k for k in Kind}          # a description's kind, by its word


def not_yet(got: Any) -> bool:
    """Is `got` a read a panel in its own process has asked and not yet
    heard (`surface.wire.remote`), so nothing to draw for a frame or two?"""
    return isinstance(got, Refusal) and got.code == NOT_YET


# what a placeholder view holds (`PanelClient.view`): nothing, at the bottom of its range
EMPTY: dict[str, Any] = {"norm": 0.0, "value": 0.0, "eff": 0.0, "text": ""}


def placeholder(pid: str) -> dict[str, Any]:
    """What `PanelClient.describe` answers for `pid` while its description
    is on its way: a continuous param with no label, marked ``placeholder``,
    which a control draws empty and never writes (`ParamView.placeholder`):
    its value the bottom of its range, its one choice no word."""
    return {"id": pid, "pattern": pid, "node": None, "node_kind": pid.split(".", 1)[0],
            "kind": Kind.CONTINUOUS.value, "group": "", "part": None, "label": "", "tip": "",
            "persist": False, "modulatable": False, "alias": False, "lo": 0.0, "hi": 1.0,
            "steps": 0, "curve": "linear", "integer": False, "wrap": False, "taper": None,
            "readout": {"lo": None, "hi": None}, "choices": [""], "placeholder": True}

# the library's verbs that save the loadable patches, each carrying the saver's layout
SAVES = ("save", "save_as", "save_new")

# where a node sits, in GRAPH's layout units: [x, y], whole numbers
Spot = list[int]


# how many of a panel's arrangements it keeps, one per map per load, so an
# undone load brings back the arrangement it replaced
KEPT_LAYOUTS = 64


class Layout:
    """One panel's own GRAPH layout, over the engine's maps. A map
    (`graphmodel.LayoutMap`, as the graph read carries it: `View.layouts`)
    is named by its owner's `token` and the `serial` of the load that gave
    it its places; a load moves the serial and an undo of the load moves it
    back. Per token and serial this keeps, for each node this panel placed,
    where it put it ([x, y]) or that it forgot it (None: the tidy, laid out
    by the flow layout) — with the engine's position it was placed over.
    When the engine gives that node another position (a spawn making the id
    again), the engine's is taken."""

    def __init__(self) -> None:
        self._own: dict[tuple[int, int], dict[str, tuple[Spot | None, Any]]] = {}
        self.changes = 0            # entries set, ever: moved by each put and forget

    def _entries(self, m: Any) -> dict[str, tuple[Spot | None, Any]]:
        key = (m.token, m.serial)
        got = self._own.get(key)
        if got is None:
            got = self._own[key] = {}
            while len(self._own) > KEPT_LAYOUTS:
                del self._own[next(iter(self._own))]
        return got

    def mine(self, m: Any) -> dict[str, Spot | None]:
        """This panel's entries over map `m` as it stands: none from
        another load, none the engine has placed anew since."""
        got = self._entries(m)
        for k in [k for k, (_xy, over) in got.items() if m.places.get(k) != over]:
            del got[k]
        return {k: xy for k, (xy, _over) in got.items()}

    def placed(self, m: Any) -> dict[str, Spot]:
        """Map `m` as this panel has it: the engine's positions with this
        panel's over them, a forgotten node in neither. What a save from
        this panel writes."""
        if m is None:
            return {}
        own = self.mine(m)
        out = {k: list(v) for k, v in m.places.items() if k not in own}
        out.update({k: list(v) for k, v in own.items() if v is not None})
        return out

    def _set(self, m: Any, nid: str, xy: Spot | None) -> None:
        over = m.places.get(nid)
        self._entries(m)[nid] = (xy, None if over is None else list(over))
        self.changes = self.__dict__.get("changes", 0) + 1

    def put(self, m: Any, nid: str, xy: Any) -> None:
        """Node `nid` put at `xy` (layout units) on this panel, over map `m`."""
        self._set(m, nid, [round(float(xy[0])), round(float(xy[1]))])

    def forget(self, m: Any, ids: Any) -> bool:
        """Every position of `ids` forgotten on this panel over map `m`, the
        engine's among them; True when one was held."""
        own = self.mine(m)
        held = [k for k in ids if own.get(k) is not None or (k in m.places and k not in own)]
        for k in held:
            self._set(m, k, None)
        return bool(held)


class PanelClient:
    """`api` the engine's `surface.Surface`, `device` its
    `surface.ClientsDevice`; `pointer` the deck pointer the panel lands
    through (`MetaController.panel_pointer`). `held()` says whether a mouse
    button is down (a drag goes on). `lands`: no frame polls the device (a
    test of the panel, a tool), so the client's own frame does, first, as
    step 2 would: what it sent lands at the start of its next frame."""

    described: dict[str, dict[str, Any]]
    _live: set[str]
    _fresh: set[str]
    _seen: tuple[Any, int, str | None]
    _missing: set[str]
    _armed: tuple[str | None, ...]
    _playlist: tuple[dict[str, Any] | None, ...]
    _subscribed: tuple[str, ...] | None
    _clock: tuple[dict[str, Any] | None, ...]
    warning: str
    warned: int
    _seq: tuple[dict[str, Any] | None, ...]
    _desk: tuple[dict[str, Any] | None, ...]
    _picked: tuple[dict[str, Any] | None, ...]
    _pad: tuple[dict[str, Any] | None, ...]
    _routing: tuple[dict[str, Any] | None, ...]
    _graph: tuple[tuple[frozenset[str], Any], ...]
    _status: tuple[dict[str, Any] | None, ...]
    _decks: tuple[dict[str, Any] | None, ...]
    _wants: tuple[dict[str, Any], ...]
    _groups: dict[tuple[str, str], dict[str, Any] | None]
    _waiting: set[str]
    _fed: set[str]
    _asking: bool
    answers: list[tuple[Asked, Callable[[Reply], Any] | None, Reply]]
    _dry: Dry

    def __init__(self, api: Any, device: Any, pointer: Any = None, *,
                 held: Callable[[], bool] | None = None, lands: bool = False,
                 seconds: Callable[[], float] = time.monotonic, pictures: Any = None):
        self.api, self.device = api, device
        got = api.hello("panel", role=PANEL, pointer=pointer)
        if not hasattr(got, "id"):
            raise RuntimeError(f"the panel's hello was refused: {got}")
        self.me = got
        self.held, self.lands = held, lands
        self._ticks = 0.0                       # the frames' time, when the client lands its own
        self.mirror: dict[str, dict[str, Any]] = {}
        self.asked: set[str] = set()            # ids read this frame
        self.watching: tuple[str, ...] = ()     # ids the feed watches
        self.drags: dict[str, tuple[str, float, float]] = {}   # key → (gesture, last write, linger)
        self.pending: dict[str, dict[str, Any]] = {}      # what this frame wrote, until it lands
        self.said = ""                          # the latest refusal's words
        self.seconds = seconds                  # the time a drag lingers by
        self._n = 0
        self.layout = Layout()                  # GRAPH's node positions, this panel's own
        now = api.events(-1)                    # the feed's place now: a gap, its sequence number
        self.seq, self.run = now["seq"], now["run"]
        self.presses: list[tuple[str, str | None]] = []   # heard, until `take_presses`
        self.pictures = pictures                # the panel process's pictures, None in the engine's
        if pictures is not None:
            pictures.attach(self.share)
        self._kept()

    def _kept(self) -> None:
        """The descriptions' state, made where a client from before a hot reload lacks it."""
        d = self.__dict__
        d.setdefault("described", {})           # id → its description, kept
        d.setdefault("_live", set())            # described ids whose choices move
        d.setdefault("_fresh", set())           # …of those, the ones asked again this frame
        d.setdefault("_seen", (None, -1, None))  # (deck id, event seq, run) the frame last saw
        d.setdefault("_missing", set())         # ids the deck lacked, until an event says again
        d.setdefault("_waiting", set())         # ids whose values are on their way (`entry`)
        d.setdefault("_fed", set())             # ids watched, or asked to be, whose value the feed has said
        d.setdefault("_asking", False)          # a `subscribe` sent whose answer is not taken yet
        d.setdefault("_armed", ())              # (the id a Learn is armed on,) once read this frame
        d.setdefault("_playlist", ())           # (the playlist's read,) once read this frame
        d.setdefault("_clock", ())              # (the clock's reading,) once read this frame
        d.setdefault("warning", "")             # a page's warning (`warn`), the footer's
        d.setdefault("warned", 0)               # …counted, so the same words twice show twice
        d.setdefault("noted", "")               # a page's news (`note`), the footer's
        d.setdefault("noted_n", 0)              # …counted, as the warnings are
        d.setdefault("_seq", ())                # (the sequencer's reading,) once read this frame
        d.setdefault("_desk", ())               # (the desk as its diagram draws it,) …
        d.setdefault("_picked", ())             # (the picked desk control,) …
        d.setdefault("_pad", ())                # (the pad window's read,) once read this frame
        d.setdefault("_status", ())             # (the SYSTEM page's status lines,) once read this frame
        d.setdefault("_graph", ())              # ((what it was asked with, GRAPH's view),) …
        d.setdefault("_decks", ())              # (the decks as this client sees them,) …
        d.setdefault("_wants", ())              # (what the loaded patch wants and lacks,) …
        d.setdefault("_groups", {})             # (read, group id) → a group read, this frame
        d.setdefault("graph_refused", "")       # why the last graph read was refused, in the engine's words
        d.setdefault("answers", [])             # (asked, its follow-up, the reply) landed, not yet heard
        d.setdefault("_dry", Dry())             # `would`'s batches and their answers

    @property
    def remote(self) -> bool:
        """Is this the client of a panel in a process of its own (`surface.wire.remote`),
        which can hold no device object and no texture of the engine's?"""
        return getattr(self.api, "remote", False) is True

    # ---- the frame ----

    def _to_watch(self, ids: tuple[str, ...]) -> bool:
        """Must the feed be asked to watch `ids`? Not when it watches them,
        or was asked just them, unless a later ask is on its way: the engine
        takes that one up whatever this client asks since, so `ids` are
        asked again, though they are the ones `watching` names."""
        return self._asking or (ids != self.watching and ids != self.__dict__.get("_subscribed"))

    def frame(self) -> None:
        self._kept()
        ahead = getattr(self.api, "ask_subscription", None)
        want = tuple(sorted(self.asked))
        if ahead is not None and self._to_watch(want):
            ahead(want)                         # sent before the landing poll: answered within it
            self._asking = True
        if self.lands:
            self._ticks += 1 / 60
            self.device.poll(1 / 60, self._ticks)
        pics = self.__dict__.get("pictures")
        if pics is not None:
            pics.frame()
        for pid, e in self.api.take_feed(self.me).items():
            self.mirror[pid] = e
            if pid in self.asked or pid in self.watching:   # else a watch that has ended said it, late
                self._fed.add(pid)
        got = self.api.events(self.__dict__.get("seq", -1), self.__dict__.get("run"))
        self.seq, self.run = got["seq"], got["run"]
        self._read_events(got["events"])
        self.pending = {}
        self._keep_layout()
        self._armed = self._playlist = ()
        self._clock = ()
        self._seq = ()
        self._desk = self._picked = ()
        self._pad = ()
        self._routing = ()
        self._status = ()
        self._graph = ()
        self._decks = self._wants = ()
        self._groups = {}
        self._stale(got["events"])
        asked, self.asked = tuple(sorted(self.asked)), set()
        if self._to_watch(asked):
            got = self.api.subscribe(self.me, list(asked))
            self._asking = not_yet(got)         # asked again at the next frame
            if not self._asking:
                self._subscribed = asked        # an id it could not watch is not asked for again
                fresh = [p for p in (got.get("ids", ()) if isinstance(got, dict) else ())
                         if p not in self.watching and p not in self._fed]
                self.watching = tuple(got.get("ids", ())) if isinstance(got, dict) else ()
                for pid in [p for p in self.mirror if p not in asked]:
                    del self.mirror[pid]
                self._fed.intersection_update(self.watching)
                # until the feed's first word on them, as they stand now: never over that word,
                # which can come before the answer (another socket) and is not said twice, while
                # a panel process's read is answered from a mirror a frame or more old
                if fresh:
                    read = self.api.values(self.me, fresh)
                    self.mirror.update(read if isinstance(read, dict) else {})
        down = self.held() if self.held is not None else False
        now = self.seconds()
        for key, (gid, at, linger) in list(self.drags.items()):
            if not down and now - at >= linger:
                del self.drags[key]
                self.send_batch(Batch(self.me.id, (), gesture=gid, phase="end"))
        self._dry.frame()
        self.hear()

    def hear(self) -> None:
        """What the page asked to do with each reply that has landed since
        the last frame (`ask`), in the order they landed. One that raises
        leaves the rest to run, and is raised once they have."""
        got, self.answers = self.answers, []
        failed: Exception | None = None
        for asked, then, reply in got:
            try:
                asked.settle(reply if then is None else then(reply))
            except Exception as e:  # noqa: BLE001 — one page's follow-up never loses the others'
                failed = failed or e
        if failed is not None:
            raise failed

    def _read_events(self, events: list[dict[str, Any]]) -> None:
        """The frame's events (read once a frame from the panel's one place in
        the feed, `seq` and `run`): the presses kept for the panel's own rows
        (`take_presses`), and whether the engine kept files dropped on an
        output window for this panel (`take_dropped`). A gap loses only those."""
        presses = self.__dict__.setdefault("presses", [])
        presses += [(e["source"], e.get("layer")) for e in events if e.get("kind") == "pressed"]
        if any(e.get("kind") == "dropped" and e.get("to") == self.me.id for e in events):
            self.__dict__["dropped"] = True

    def take_dropped(self) -> list[str]:
        """The paths of the files dropped on an output window that the engine
        kept for this panel (`Surface.take_dropped`), asked only once an event
        said there are some, for the panel's own intake (`ui_media`). An ask
        not answered (busy, timed out) is asked again at the next frame: the
        engine keeps the paths until they are taken."""
        if not self.__dict__.get("dropped", False):
            return []
        got = self.api.take_dropped(self.me)
        if not isinstance(got, list):
            return []
        self.__dict__.pop("dropped", None)
        return [str(p) for p in got]

    def keys(self, keys: dict[str, Any]) -> Refusal | None:
        """The panel window's keys this frame (`surface.keys`, a ``keys``
        message), the engine's next frame's to read ahead of its key rows
        (`ClientsDevice.keys`). Why not, or None."""
        got = self.device.keys(self.me, keys)
        return got if isinstance(got, Refusal) else None

    def take_presses(self) -> list[tuple[str, str | None]]:
        """The desk notes and pad buttons pressed since the last take, as
        (source, the layer up at the press): the ``pressed`` events (`ui_nav`)."""
        got, self.presses = self.__dict__.get("presses", []), []
        return got

    # ---- reading ----

    def pressure(self) -> float:
        """How pressed the engine's frame is (`surface.streams.PRESSURE`: its
        work over its budget, smoothed); 0 when the engine does not say."""
        got = self.entry(PRESSURE) or {}
        try:
            v = float(got.get("pressure") or 0.0)
        except (TypeError, ValueError):
            return 0.0
        return v if math.isfinite(v) else 0.0

    def entry(self, pid: str) -> dict[str, Any] | None:
        """What the mirror holds of `pid` (its norm, value, effective norm,
        owner and learn marks, readout), read at once the first time; None
        while that read is on its way to a panel in its own process. A
        stream's id (`surface.streams`: a lane, an analyzer's spectrum) reads
        what its feed says of it."""
        self.asked.add(pid)
        got = self.mirror.get(pid)
        # the feed's word stands over a read, whose answer can be older (`frame`)
        if got is None or (pid not in self.watching and pid not in self._fed and pid not in self.pending):
            read = self.api.values(self.me, [pid])
            if not_yet(read):
                self._waiting.add(pid)  # on its way to a panel in its own process
                return None
            got = read.get(pid) if isinstance(read, dict) else None
            if got is not None:
                self.mirror[pid] = got
        wrote = self.pending.get(pid)
        return got if wrote is None or got is None else {**got, **wrote}

    def base(self, pid: str, *, act: bool = False) -> Any:
        """`pid`'s base in its own units, as the mirror holds it (None: no
        such param, or not heard yet); `act`: an act decides by it, which
        waits for a base not heard yet (`_acted`)."""
        e = self.entry(pid)
        if e is None and act and self.remote:
            got = self._acted("values", [pid])
            e = got.get(pid) if isinstance(got, dict) else None
        return None if e is None else e["value"]

    def _read(self, name: str, *args: Any, now: bool = False, **kwargs: Any) -> Any:
        """The engine's read `name` (`Surface.<name>`) by this panel; `now`:
        asked at once, past the mirror a panel in its own process answers
        reads from (`RemoteSurface.read_now`). A form asks so the values it
        copies into the fields the user edits."""
        if now and self.remote:
            return self.api.read_now(name, self.me, *args, **kwargs)
        return getattr(self.api, name)(self.me, *args, **kwargs)

    def _acted(self, name: str, *args: Any, by: bool = True) -> Any:
        """The engine's read `name` that an act decides by (a click, a key
        press, a drop, a Delete): the mirror's answer, or, where a panel in
        its own process has none yet, asked at once (`_read`'s `now`), so the
        act waits for it rather than take "not yet" for an answer. `by`
        False: a read that takes no client (`server.UNASKED`)."""
        got = getattr(self.api, name)(self.me, *args) if by else getattr(self.api, name)(*args)
        return self._read(name, *args, now=True) if not_yet(got) else got

    def library(self, group: str, *, dirty: bool = True, now: bool = False) -> dict[str, Any] | None:
        """Library group `group` as a strip shows it (`Surface.library`), whether
        it has moved off its patch only with `dirty`; `now`: asked at once
        (`_read`). None: refused."""
        got = self._read("library", group, dirty=dirty, now=now)
        return got if isinstance(got, dict) else None

    def files(self, group: str, *, off_air: bool = False,
              at: str | None = None) -> dict[str, Any] | None:
        """Group `group`'s files as a file dialog opens on them (`Surface.files`),
        the deck off air's with `off_air`; with `at`, the name that file is
        listed by. It reads the disk: asked when a dialog opens or answers.
        None: refused."""
        got = self.api.files(self.me, group, off_air=off_air, at=at)
        return got if isinstance(got, dict) else None

    def listing(self, group: str) -> list[str] | None:
        """Group `group`'s patches by name
        (`Surface.listing`). It lists a folder: asked on a poll. None: refused."""
        got = self.api.listing(self.me, group)
        return got if isinstance(got, list) else None

    def folders(self) -> list[str] | None:
        """Every folder under the loadable patches', empty ones too
        (`Surface.folders`). It walks the folders: asked on a poll. None: refused."""
        got = self.api.folders(self.me)
        return got if isinstance(got, list) else None

    def recent(self, *, opened: bool = False) -> list[str] | None:
        """This Mac's recent loadable patches, the newest first
        (`Surface.recent`), none when refused. It reads the disk: asked when
        a start screen opens; `opened`, as the palette opens (`_acted`).
        None: not heard yet by a panel in its own process."""
        got = self._acted("recent") if opened else self.api.recent(self.me)
        if not_yet(got):
            return None
        return got if isinstance(got, list) else []

    def trash(self) -> list[dict[str, str]] | None:
        """The files the trash holds, newest first (`Surface.trash`). It lists a
        folder: asked on a poll. None: refused."""
        got = self.api.trash(self.me)
        return got if isinstance(got, list) else None

    def lines(self, *, dirty: bool = True) -> dict[str, Any] | None:
        """The library's warning, error and status lines, how many times each
        was said, and the meta controller's (`Surface.lines`), with `dirty`
        whether it has changes not yet saved; None: refused."""
        got = self.api.lines(self.me, dirty=dirty)
        return got if isinstance(got, dict) else None

    def key_fires(self, key: str, held: frozenset[str], beside: frozenset[str] = frozenset()) -> bool:
        """Does the live table fire on `key` pressed with the modifiers `held`,
        settled with the modifiers `beside` the panel's own rows on the key name
        (`Surface.key_fires`)? Asked as the key is pressed (`_acted`). A
        refused ask fires nothing."""
        return self._acted("key_fires", key, sorted(held), sorted(beside)) is True

    def key_chords(self) -> list[tuple[str, frozenset[str]]]:
        """The live table's key rows as (key name, modifiers) (`Surface.key_chords`)."""
        got = self.api.key_chords(self.me)
        return [(k, frozenset(m)) for k, m in got] if isinstance(got, list) else []

    def warn(self, words: str) -> None:
        """A page's warning, for the footer (`ui.Panel._message`)."""
        self.warning = words
        self.warned += 1

    def note(self, words: str) -> None:
        """A page's news, for the footer (`ui.Panel._message`), not in the warning colour."""
        self.noted = words
        self.noted_n += 1

    def effects(self, query: str = "") -> dict[str, Any] | None:
        """The effect files the deck can add, by family (`Surface.effects`); None: refused."""
        got = self.api.effects(self.me, query)
        return got if isinstance(got, dict) else None

    def picker(self) -> list[dict[str, Any]]:
        """The right-click picker's render items, in their groups' order
        (`Surface.picker`), read at once; none when refused."""
        got = self.api.picker(self.me)
        return got if isinstance(got, list) else []

    def patches(self, *, now: bool = False) -> list[dict[str, Any]] | None:
        """The library's patches as GRAPH's browser lists them (`Surface.patches`),
        read at once: it reads their folder, so a page asks it on a poll;
        `now`: asked at once (`_read`). None: refused."""
        got = self._read("patches", now=now)
        return got if isinstance(got, list) else None

    def picture(self, kind: str, pid: str, at: float | None = None) -> dict[str, Any] | None:
        """Picture `pid` of `kind`: its texture handle and cell (`Surface.picture`);
        None while it is not made, or refused. In a panel process a texture
        is its own context's, read from what the engine publishes (`pictures`)."""
        pics = self.__dict__.get("pictures")
        if pics is not None and pics.owns(kind):
            return pics.picture(kind, pid, at)
        got = self.api.picture(self.me, kind, pid, at)
        return got if isinstance(got, dict) else None

    def ask_pictures(self, kind: str, ids: list[str] | dict[str, str], play: str | None = None) -> None:
        """These pictures are shown this frame, and `play`'s loop plays
        (`Surface.ask_pictures`); a ``node`` ask may map each to how it is found."""
        pics = self.__dict__.get("pictures")
        if pics is not None and pics.owns(kind):
            pics.ask(kind, ids, play)
            return
        self.api.ask_pictures(self.me, kind, ids, play)

    def share(self, kind: str, pid: str = "", ids: Any = None, page: int = 0) -> dict[str, Any] | Refusal | None:
        """A picture published for this panel in another process while it
        asks, an atlas's page `page` (`Surface.share_picture`): where to read
        it, its size and frame. None: asked, its answer not come yet."""
        got = (self.api.share_picture(self.me, kind, pid, ids, page) if page
               else self.api.share_picture(self.me, kind, pid, ids))
        return None if not_yet(got) else got

    def thumbnails(self) -> dict[str, int] | None:
        """What GRAPH's thumbnails cost the last frame (`Surface.thumbnails`); None: none."""
        got = self.api.thumbnails(self.me)
        return got if isinstance(got, dict) else None

    def costs(self, watch: bool = False) -> dict[str, Any] | None:
        """Each render node's GPU time as the last frame left it, and with
        `watch` what each made on the next (`Surface.costs`); None: no renderer."""
        got = self.api.costs(self.me, watch)
        return got if isinstance(got, dict) else None

    def effect_errors(self) -> dict[str, str]:
        """Each effect node whose file does not load or compile, and why (`Surface.effect_errors`)."""
        got = self.api.effect_errors(self.me)
        return got if isinstance(got, dict) else {}

    def decks(self) -> dict[str, Any] | None:
        """The two decks as this panel sees them (`Surface.decks`), read once a
        frame; None with no meta controller."""
        if not self._decks:
            got = self.api.decks(self.me)
            self._decks = (got if isinstance(got, dict) else None,)
        return self._decks[0]

    def wants(self, fresh: bool = False) -> dict[str, Any]:
        """What the loaded patch wants that this Mac lacks (`Surface.wants`),
        read once a frame; `fresh`: read now."""
        if not self._wants or fresh:
            got = self.api.wants(self.me)
            self._wants = (got if isinstance(got, dict) else {"chip": None, "lines": [], "windows": []},)
        return self._wants[0]

    def holds(self, nid: str) -> bool | None:
        """Does the loadable patch hold canvas node `nid` (`Surface.holds`),
        read at once? None: not heard yet by a panel in its own process,
        which is no answer either way."""
        got = self.api.holds(self.me, nid)
        return None if not_yet(got) else got is True

    def node_lines(self, nid: str) -> list[str]:
        """The lines canvas node `nid` shows under its title, collapsed
        (`Surface.node_lines`), read at once; [] for none."""
        got = self.api.node_lines(self.me, nid)
        return got if isinstance(got, list) else []

    def graph_epoch(self) -> int:
        """The deck's graph epoch (`Surface.graph_epoch`), read at once: it
        moves with every landing. -1 until a panel in its own process has heard it."""
        got = self.api.graph_epoch(self.me)
        return int(got) if isinstance(got, int) else -1

    def owner(self, pid: str) -> str | None:
        """Who performs `pid` now, in `Router.describe`'s words (None: no
        performer), read at once: what a tooltip says, asked on hover."""
        read = self.api.values(self.me, [pid])
        got = read.get(pid) if isinstance(read, dict) else None
        return None if got is None else got.get("owner")

    def describe(self, pid: str) -> dict[str, Any] | None:
        """`pid` as the engine describes it (`Surface.describe`): its kind,
        label, tip, range, taper, choices and fader marks. Kept until the
        graph lands, a param comes or goes, a patch loads or the panel moves
        to another deck; an enum whose choices move is asked again each
        frame. None: the deck has no such param."""
        got = self.described.get(pid)
        if got is None and pid in self._missing:
            return None
        if got is None or (pid in self._live and pid not in self._fresh):
            deck = self.api.deck_id(self.me) if self._seen[0] is None else None
            if deck is not None and not not_yet(deck):   # the first description: the events from here on
                self._seen = (deck, self.seq, self.run)
            read = self.api.describe(self.me, [pid])
            if not_yet(read):
                return placeholder(pid)     # its description on its way: drawn empty, not kept
            got = read.get(pid) if isinstance(read, dict) else None
            if got is not None and got.get("provisional"):
                return got                  # the last answer while a fresh one is asked: not kept
            if got is None:
                self.described.pop(pid, None)
                self._missing.add(pid)
                return None
            self.described[pid] = got
            if got.get("choices_live"):
                self._live.add(pid)
                self._fresh.add(pid)
        return got

    def target(self, pid: str) -> str | None:
        """The param alias `pid` currently stands for (`Surface.describe`'s ``target``),
        read at once: a description is kept, and an alias's target moves with
        the band selected. `pid` itself for a param that is no alias; None: the
        deck has no such param."""
        read = self.api.describe(self.me, [pid])
        got = read.get(pid) if isinstance(read, dict) else None
        return None if got is None else got.get("target", pid)

    def ready(self, pids: list[str]) -> None:
        """The descriptions and values of `pids`, which an act is about to
        copy or compare (`view`'s and `base`'s `act`), asked at once in one
        request where a panel in its own process lacks any, so the act waits
        one round trip whatever their number, and none for what the client
        holds itself (a description it keeps, a value the fast feed says).
        In the engine's process, nothing."""
        lacking = getattr(self.api, "lacking_now", None)
        if lacking is None:
            return
        reads = [("describe", [[pid]]) for pid in pids if pid not in self.described]
        reads += [("values", [[pid]]) for pid in pids
                  if not (pid in self.watching and pid in self.mirror)]   # the feed's word stands
        lacking(reads)

    def view(self, pid: str, *, act: bool = False) -> ParamView | None:
        """`pid` as a control reads it (`ParamView`): its description and what
        the mirror holds of it; a placeholder (`ParamView.placeholder`) while
        either is on its way to a panel in its own process, but with `act`
        (an act copies or decides by it, `_acted`), which waits for both.
        None: the deck has no such param."""
        got = self._view(pid)
        if not act or got is None or not got.placeholder:
            return got
        rec = self._acted("describe", [pid])
        rec = rec.get(pid) if isinstance(rec, dict) else None
        if rec is None:
            return None
        if rec["kind"] == "trigger":
            return ParamView(rec, None, armed=self.armed() == pid)
        e = self._acted("values", [pid])
        e = e.get(pid) if isinstance(e, dict) else None
        return ParamView(rec, e) if e is not None else None

    def _view(self, pid: str) -> ParamView | None:
        rec = self.describe(pid)
        if rec is None:
            return None
        if rec["kind"] == "trigger" and not rec.get("placeholder"):
            return ParamView(rec, None, armed=self.armed() == pid)   # nothing the feed watches: its Learn mark alone
        self._waiting.discard(pid)
        e = self.entry(pid)             # asked with its description, if that is on its way
        if rec.get("placeholder") or pid in self._waiting:
            return ParamView(placeholder(pid), EMPTY)
        return ParamView(rec, e)

    def shape(self, i: int) -> dict[str, Any] | None:
        """Shape `i` of the catalog (`Surface.shape`): its names, cells,
        dimension, family, symmetry, corners and edges, and whether it is a
        fractal. None: no shape has that index."""
        got = self.api.shape(self.me, i)
        return got if isinstance(got, dict) else None

    def shape_menu(self) -> list[dict[str, Any]]:
        """The shape catalog as a form's menu groups it (`Surface.shape_menu`):
        each family's section, name and shapes by index and name."""
        got = self.api.shape_menu(self.me)
        return got if isinstance(got, list) else []

    def shape_graph(self) -> dict[str, Any] | None:
        """The shape catalog as one graph (`Surface.shape_graph`): sections of
        families of shapes, and the descent and kin links between shapes.
        None: not heard yet, or refused."""
        got = self.api.shape_graph(self.me)
        return got if isinstance(got, dict) else None

    def cloud_crop(self, role: str) -> dict[str, Any] | None:
        """The crop of the patch's first cloud node naming device `role`
        (`Surface.cloud_crop`); None: no cloud node names it; empty: not heard
        yet by a panel in its own process."""
        got = self.api.cloud_crop(self.me, role)
        if not_yet(got):
            return {}
        return got if isinstance(got, dict) else None

    def kinect(self, role: str) -> dict[str, Any] | None:
        """Kinect `role` as its pane draws it (`Surface.kinect`), the device
        asked to measure by being read; None: no listed Kinect has the role;
        empty: not heard yet by a panel in its own process."""
        got = self.api.kinect(self.me, role)
        if not_yet(got):
            return {}
        return got if isinstance(got, dict) else None

    def kinect_ask(self, role: str, what: str) -> None:
        """Ask Kinect `role` for its ``body`` or ``people``
        (`Surface.kinect_ask`): asked while this is called each frame."""
        self.api.kinect_ask(self.me, role, what)

    def node_mode(self, node: str) -> dict[str, Any] | None:
        """Node mode on `node` of the deck's patch (`Surface.node_mode`): the
        controllers that can point at it, where each is, why it may not
        enter and its map there; read at once. None on a deck with no node
        desk."""
        got = self.api.node_mode(self.me, node)
        return got if isinstance(got, dict) else None

    def players(self) -> dict[str, Any] | None:
        """Who holds what and where each is (`Surface.players`), read at once;
        None with no meta controller."""
        got = self.api.players(self.me)
        return got if isinstance(got, dict) else None

    def pad(self) -> dict[str, Any] | None:
        """The pad the panel draws and what each of its controls does on the
        deck (`Surface.pad`), read once a frame; None: refused."""
        if not self._pad:
            got = self.api.pad(self.me)
            self._pad = (got if isinstance(got, dict) else None,)
        return self._pad[0]

    def status(self) -> dict[str, Any] | None:
        """The SYSTEM page's status lines (`Surface.status`), read once a
        frame; None: refused."""
        if not self._status:
            got = self.api.status(self.me)
            self._status = (got if isinstance(got, dict) else None,)
        return self._status[0]

    def pad_feel(self) -> dict[str, Any] | None:
        """The pad's `axis` lanes as heard and after the feel, and their names
        (`Surface.pad_feel`); None: refused."""
        got = self.api.pad_feel(self.me)
        return got if isinstance(got, dict) else None

    def interface(self, role: str) -> dict[str, Any] | None:
        """Interface `role` and the meta controller's analyzers that tap it
        (`Surface.interface`), read at once; None when refused."""
        got = self.api.interface(self.me, role)
        return got if isinstance(got, dict) else None

    def editable(self) -> bool:
        """Has this Mac analyzers to edit (`Surface.editable`), read at once."""
        return self.api.editable(self.me) is True

    def band_patch(self, role: str, *, now: bool = False) -> dict[str, Any] | None:
        """The band patch analyzer `role` is on (`Surface.band_patch`), read
        at once; `now`: asked at once (`_read`). None with no band patches to open."""
        got = self._read("band_patch", role, now=now)
        return got if isinstance(got, dict) else None

    def displays(self) -> dict[str, Any] | None:
        """The displays' rows and the windows open on them (`Surface.displays`),
        read at once; None with no rows on this Mac."""
        got = self.api.displays(self.me)
        return got if isinstance(got, dict) else None

    def projection(self, tag: str) -> dict[str, Any] | None:
        """Display `tag`'s surface and the editor on it (`Surface.projection`),
        read at once; None with no surfaces on this Mac."""
        got = self.api.projection(self.me, tag)
        return got if isinstance(got, dict) else None

    def effect(self, name: str) -> dict[str, Any] | str:
        """Effect node `name` as its strip reads it (`Surface.effect`): its
        file, label, tip, params, pads, its file's error and whether the
        faces draw; or the refusal's words (no renderer, no such node), ""
        while it is on its way to a panel in its own process."""
        got = self.api.effect(self.me, name)
        if not_yet(got):
            return ""
        return got if isinstance(got, dict) else getattr(got, "words", str(got))

    def effect_ends(self) -> list[list[Any]]:
        """Where the effects of the loaded graph end (`Surface.effect_ends`):
        ``[title, [effect ids]]``, in the order the strip says them."""
        got = self.api.effect_ends(self.me)
        return got if isinstance(got, list) else []

    def analyzers(self) -> list[dict[str, Any]] | None:
        """Every analyzer the audio engine lists, by id and label
        (`Surface.analyzers`), read at once; None with no audio engine."""
        got = self.api.analyzers(self.me)
        return got if isinstance(got, list) else None

    def analyzer(self, role: str) -> dict[str, Any] | None:
        """Analyzer `role` as its pane draws it (`Surface.analyzer`), read at
        once; None while no such analyzer runs."""
        got = self.api.analyzer(self.me, role)
        return got if isinstance(got, dict) else None

    def band_patches(self) -> list[str] | None:
        """The library's band patches by name (`Surface.band_patches`), read
        at once; None with none to open."""
        got = self.api.band_patches(self.me)
        return got if isinstance(got, list) else None

    def armed(self) -> str | None:
        """The id a Learn is armed on (`Surface.learning`), read once a frame;
        None: none armed, or refused."""
        if not self._armed:
            got = self.api.learning(self.me)
            self._armed = (got if isinstance(got, str) else None,)
        return self._armed[0]

    def learn_state(self) -> dict[str, Any] | None:
        """The deck's Learn as the panel says it (`Surface.learn_state`: what is
        armed and for what, what the last verb said, what can complete a learn
        here), read at once. None: the deck has no Learn."""
        got = self.api.learn_state(self.me)
        return got if isinstance(got, dict) else None

    def undo_said(self) -> dict[str, Any]:
        """What the undo stack that spoke last said (`Surface.undo_said`: its
        ``status``, ``at`` and ``standing``); nothing said when refused."""
        got = self.api.undo_said(self.me)
        return got if isinstance(got, dict) else {"status": "", "at": 0.0, "standing": False}

    def tempo(self) -> dict[str, Any] | None:
        """The clock as it stands (`Surface.tempo`: its tempo, where the beat
        is in the bar, the tap burst, the Link), read once a frame. None: the
        deck has no clock, or the read was refused."""
        if not self._clock:
            got = self.api.tempo(self.me)
            self._clock = (got if isinstance(got, dict) else None,)
        return self._clock[0]

    def sequencer(self) -> dict[str, Any] | None:
        """The step sequencer and its envelopes as they stand (`Surface.sequencer`:
        the grid, the playhead, the bank and each envelope's knobs and level),
        read once a frame. None: the deck has no sequencer, or the read was refused."""
        if not self._seq:
            got = self.api.sequencer(self.me)
            self._seq = (got if isinstance(got, dict) else None,)
        return self._seq[0]

    def desk(self) -> dict[str, Any] | None:
        """The first desk as its diagram draws it (`Surface.desk`: the layer up,
        the lit rows and what each shows; ``table`` false, the deck's words
        alone), read once a frame. None: refused."""
        if not self._desk:
            got = self.api.desk(self.me)
            self._desk = (got if isinstance(got, dict) else None,)
        return self._desk[0]

    def desk_control(self, source: str | None = None, *, clicked: bool = False) -> dict[str, Any] | None:
        """What a click on desk control `source` would do (`Surface.desk_control`),
        read at once; `clicked`: as the click lands (`_acted`). With none, the
        picked control's, read once a frame. None: no Learn."""
        if source is not None:
            got = self._acted("desk_control", source) if clicked else self.api.desk_control(self.me, source)
            return got if isinstance(got, dict) else None
        if not self._picked:
            got = self.api.desk_control(self.me)
            self._picked = (got if isinstance(got, dict) else None,)
        return self._picked[0]

    def desk_offer(self) -> dict[str, Any] | None:
        """The params a picked desk control is offered, ranked (`Surface.desk_offer`),
        read at once. None: no table."""
        got = self.api.desk_offer(self.me)
        return got if isinstance(got, dict) else None

    def desk_lines(self) -> dict[str, Any] | None:
        """The table's MIDI rows as ROUTING lists them, a line each, the picked
        control's marked (`Surface.desk_lines`), read at once. None: no table."""
        got = self.api.desk_lines(self.me)
        return got if isinstance(got, dict) else None

    def params(self, rule: str, **args: Any) -> list[dict[str, Any]]:
        """The params picker rule `rule` keeps, each as a picker draws it
        (`Surface.params`: ``ids`` narrows them, ``but`` leaves one out), read
        at once; none when refused."""
        got = self.api.params(self.me, rule, **args)
        return got if isinstance(got, list) else []
    def routing(self, fresh: bool = False) -> dict[str, Any] | None:
        """The deck's routes, macros, modifiers and sinks as ROUTING draws
        them (`Surface.routing`), read once a frame, or again when `fresh`;
        None: the read was refused."""
        if fresh or not self.__dict__.get("_routing"):   # (the read,) once read this frame
            got = self.api.routing(self.me)
            self._routing = (got if isinstance(got, dict) else None,)
        return self._routing[0]

    def graph(self, opened: frozenset[str] = frozenset()) -> Any:
        """The deck's graph as GRAPH draws it, as values (`Surface.graph`: a
        `graphmodel.View`, its `epoch` the graph epoch its ids are good for),
        its nodes `opened` expanded; read once a frame for the same `opened`.
        None: no router, or refused. The view is the engine's copy: read it, never
        write into it."""
        asked = frozenset(opened)
        held = self.__dict__.get("_graph")
        if not held or held[0][0] != asked:
            got = self.api.graph(self.me, sorted(asked))
            self._graph = ((asked, None if isinstance(got, Refusal) else got),)
            self.graph_refused = got.words if isinstance(got, Refusal) and not not_yet(got) else ""
        return self._graph[0][1]

    def node_menu(self, nid: str, *, act: bool = False) -> dict[str, Any] | None:
        """What node `nid`'s menu offers (`Surface.node_menu`), read at once;
        `act`: an act decides by it (`_acted`). None when refused, or while
        a menu drawn has not heard it yet."""
        got = self._acted("node_menu", nid) if act else self.api.node_menu(self.me, nid)
        return got if isinstance(got, dict) else None

    def modulators(self, pid: str | None = None) -> dict[str, Any] | None:
        """The banks' voices and the macros as a picker lists them, marked
        where they land on `pid` (`Surface.modulators`), read at once; None
        when refused."""
        got = self.api.modulators(self.me, pid)
        return got if isinstance(got, dict) else None

    def lfo(self, nid: str, samples: int) -> dict[str, Any] | None:
        """LFO node `nid` as its scope draws it (`Surface.lfo`), its shape at
        `samples` points of a cycle, read at once; None for no LFO there."""
        got = self.api.lfo(self.me, nid, samples)
        return got if isinstance(got, dict) else None

    def onto_refusals(self) -> dict[str, str] | None:
        """Why no node may go onto each picture cable of the graph, by cable
        id (`Surface.onto_refusals`), read at once; none when refused. None:
        not heard yet by a panel in its own process."""
        got = self.api.onto_refusals(self.me)
        if not_yet(got):
            return None
        return got if isinstance(got, dict) else {}

    def inlets(self, kind: str) -> list[str]:
        """The inlets a node of `kind` takes a cable's picture into
        (`Surface.inlets`), asked as a node is put on a cable (`_acted`)."""
        got = self._acted("inlets", kind, by=False)
        return list(got) if isinstance(got, (list, tuple)) else []

    def group(self, gid: str) -> dict[str, Any] | None:
        """Group `gid` of the deck's graph as values (`Surface.group`: what it
        waits for, its boundary in words, a spawn's renames and open pins),
        read once a frame; None: no such group, or refused."""
        return self._group_read("group", gid)

    def take_over(self, gid: str) -> dict[str, Any] | None:
        """What group `gid`'s take-over chip would do (`Surface.take_over`),
        read once a frame; None: no chip."""
        return self._group_read("take_over", gid)

    def _group_read(self, read: str, gid: str) -> dict[str, Any] | None:
        key = (read, gid)
        if key not in self._groups:
            got = getattr(self.api, read)(self.me, gid)
            self._groups[key] = None if isinstance(got, Refusal) else got
        return self._groups[key]

    def deck_number(self) -> int:
        """Which deck the panel is on (`Surface.deck_number`), from 1; 0 until
        a panel in its own process has heard it."""
        got = self.api.deck_number(self.me)
        return got if isinstance(got, int) else 0

    def dive(self, name: str) -> dict[str, Any] | None:
        """Where the view of shape node `name` is inside its fractal
        (`Surface.dive`: its ``path`` and whether it is ``inside``), read at
        once; None for none, or refused."""
        got = self.api.dive(self.me, name)
        return got if isinstance(got, dict) else None

    def forget_graph(self) -> None:
        """Read the graph again at the next `graph`: the deck moved by a write
        that did not come through this client, in place."""
        self._graph = ()
        self._groups = {}

    def _stale(self, events: list[dict[str, Any]]) -> None:
        """Forget the descriptions this frame's events may have changed, or
        all of them when the panel is on another deck."""
        self._fresh = set()
        deck = self.api.deck_id(self.me)
        if not_yet(deck):
            deck = self._seen[0]                # not heard yet: the deck it last saw
        if deck != self._seen[0] or any(e.get("kind") in STALE for e in events):
            self.described.clear()
            self._live.clear()
            self._missing.clear()
            self._subscribed = None             # an id it could not watch may be there now
        self._seen = (deck, self.seq, self.run)

    def playlist(self) -> dict[str, Any] | None:
        """The list the meta controller plays, as the panel shows it
        (`Surface.playlist`), read once a frame; None: there is none here."""
        if not self._playlist:
            got = self.api.playlist(self.me)
            self._playlist = (got if isinstance(got, dict) else None,)
        return self._playlist[0]

    def render_error(self, part: str) -> str:
        """Why `part` of the renderer draws its last good version (`Surface.render_error`);
        "" while nothing is wrong."""
        got = self.api.render_error(self.me, part)
        return got if isinstance(got, str) else ""

    def rows(self, pid: str) -> dict[str, Any]:
        """What drives `pid`: its routes, desk and meta rows, macros and sinks
        (`Surface.rows`), read at once; each empty when refused."""
        got = self.api.rows(self.me, [pid])
        empty: dict[str, Any] = {"routes": [], "desk": [], "meta": [], "macros": [], "sinks": []}
        return got.get(pid, empty) if isinstance(got, dict) else empty

    def gates(self, scheme: str) -> list[dict[str, str]]:
        """The switches a row from `scheme` may be gated by, each its address
        and name (`Surface.gates`); none when refused."""
        got = self.api.gates(self.me, scheme)
        return got if isinstance(got, list) else []

    def lane_planes(self, scheme: str, index: int) -> list[str]:
        """The rotation planes lane `index` of `scheme` drives (`Surface.lane_planes`),
        read at once: a meter's tooltip, asked on hover. Empty when refused."""
        got = self.api.lane_planes(self.me, scheme, index)
        return got if isinstance(got, list) else []

    def alerts(self) -> dict[str, Any]:
        """The red banner's lines and whether a ``dismiss`` lets any go
        (`Surface.alerts`), read at once; nothing when refused."""
        got = self.api.alerts(self.me)
        return got if isinstance(got, dict) else {"lines": [], "dismissible": False}

    def dream_rate(self) -> float:
        """The dream worker's steps a second (`Surface.dream_rate`), read at
        once; 0.0 with none, or refused."""
        got = self.api.dream_rate(self.me)
        return float(got) if isinstance(got, (int, float)) else 0.0

    def hands(self, axis: int | None = None) -> dict[str, Any] | None:
        """The hands setup and what the tracker sees now, with axis `axis`'s
        transfer (`Surface.hands`); None with no hands setup, or refused."""
        got = self.api.hands(self.me, axis)
        return got if isinstance(got, dict) else None

    def source(self, source: str | None = None, lane: int | None = None) -> dict[str, Any] | None:
        """A source on the deck, its address and name (`Surface.source`); None:
        the deck has no such lane, or refused."""
        got = self.api.source(self.me, source, lane)
        return got if isinstance(got, dict) else None

    def matching(self, pattern: str) -> list[str]:
        """The deck's param ids `pattern` matches whole (`Surface.matching`); none when refused."""
        got = self.api.matching(self.me, pattern)
        return got if isinstance(got, list) else []

    def feel(self, scheme: str) -> dict[str, Any] | None:
        """Lane scheme `scheme`'s own feel, a `Motion`'s fields (`Surface.feel`);
        None with no router, or refused."""
        got = self.api.feel(self.me, scheme)
        return got if isinstance(got, dict) else None

    def movers(self, kinds: tuple[str, ...], held: str = "") -> list[dict[str, str]]:
        """The nodes of `kinds` a mover on the deck may target, each its ``id``
        and ``label``, `held` first where the graph has it not
        (`Surface.movers`); none when refused."""
        got = self.api.movers(self.me, list(kinds), held)
        return got if isinstance(got, list) else []

    def wires(self, node: str) -> list[dict[str, str]]:
        """Where node `node`'s picture is wired, each its node and port (`Surface.wires`)."""
        got = self.api.wires(self.me, node)
        return got if isinstance(got, list) else []

    def media(self) -> dict[str, Any] | None:
        """The deck's media channels (`Surface.media_channels`): each bin,
        slot, status, playhead and missing ids; None: refused."""
        got = self.api.media_channels(self.me)
        return got if isinstance(got, dict) else None

    def outputs(self) -> dict[str, Any] | None:
        """The render outputs as the OUTPUT page draws them (`Surface.outputs_page`);
        None refused."""
        got = self.api.outputs_page(self.me)
        return got if isinstance(got, dict) else None

    def black_outputs(self) -> list[int]:
        """The drawn outputs black for a reason other than the master dim
        (`Surface.black_outputs`); [] refused."""
        got = self.api.black_outputs(self.me)
        return got if isinstance(got, list) else []

    def picture_choices(self, port: str) -> dict[str, Any] | None:
        """What picture port `port` shows now (``now``) and may show
        (``choices``, ``[name, words]`` each: `Surface.picture_choices`); None refused."""
        got = self.api.picture_choices(self.me, port)
        return got if isinstance(got, dict) else None

    def audio_source(self) -> dict[str, Any] | None:
        """The audio engine's source as the AUDIO page shows it (`Surface.audio_source`);
        None: none, or not heard yet."""
        got = self.api.audio_source(self.me)
        return got if isinstance(got, dict) else None

    def media_sound(self) -> dict[str, Any] | None:
        """The media mixer's line and whether it warns (`Surface.media_sound`)."""
        got = self.api.media_sound(self.me)
        return got if isinstance(got, dict) else None

    def media_files(self, since: Any = None) -> dict[str, Any] | None:
        """The media folder's stills and clips, none while its scan's key is
        `since` (`Surface.media_files`); None: refused."""
        got = self.api.media_files(self.me, since)
        return got if isinstance(got, dict) else None

    def media_feeds(self) -> dict[str, Any] | None:
        """The live feeds and whether this Mac looks for NDI senders
        (`Surface.media_feeds`); None: refused."""
        got = self.api.media_feeds(self.me)
        return got if isinstance(got, dict) else None

    def media_outputs(self) -> list[dict[str, Any]]:
        """The outputs this Mac may send over NDI (`Surface.media_outputs`)."""
        got = self.api.media_outputs(self.me)
        return got if isinstance(got, list) else []

    def recorder(self) -> dict[str, Any] | None:
        """The recorder as the head's block shows it (`Surface.recorder_read`); None: none."""
        got = self.api.recorder_read(self.me)
        return got if isinstance(got, dict) else None

    def take_copy(self) -> dict[str, Any] | None:
        """The panel's copy to the shared folder (`Surface.take_copy`): running,
        or once landed or failed."""
        return self.api.take_copy(self.me)

    # ---- writing ----

    def send(self, *commands: Command, label: str = "",
             heard: Callable[[Reply], object] | None = None) -> bool:
        """`commands` as one batch: one undo step, landed in the next scene-setter
        slot; `heard` is handed its reply then, after the client has read it.
        False when the engine would not queue it (`busy`). A save of the
        loadable patches (`SAVES`) carries this panel's own layout
        (`saved_layout`), unless it names one."""
        commands = tuple(Command(c.verb, c.id, {**c.args, **self.saved_layout()})
                         if c.verb in SAVES and c.id == LOADABLE and "layout" not in c.args
                         else c for c in commands)
        self._wrote(commands)
        self._playlist = ()
        return self.send_batch(Batch(self.me.id, tuple(commands), label), heard)

    def drag(self, key: str, *commands: Command, label: str = "", linger: float = 0.0,
             heard: Callable[[Reply], object] | None = None) -> None:
        """`commands` as this frame's write of drag `key`: its gesture begun
        by the first, performed by each later one, ended once no button is
        down and `linger` seconds have passed with no write. `heard` is handed
        the write's reply (a newer perform's taking its place says so:
        ``superseded`` in its results)."""
        self._wrote(commands)
        now = self.seconds()
        got = self.drags.get(key)
        if got is None:
            self._n += 1
            gid = f"{key}#{self._n}"
            self.drags[key] = (gid, now, linger)
            self.send_batch(Batch(self.me.id, tuple(commands), label, gesture=gid, phase="begin"),
                            heard)
        else:
            self.drags[key] = (got[0], now, linger)
            self.send_batch(Batch(self.me.id, tuple(commands), label, gesture=got[0],
                                  phase="perform"), heard)

    def _wrote(self, commands: tuple[Command, ...]) -> None:
        """What a `set` by value, by norm, on or by text writes, read back by
        `base` and `entry` until it lands."""
        for c in commands:
            if c.verb != "set":
                continue
            for k in ("value", "norm"):
                if k in c.args:
                    self.pending[c.id] = {**self.pending.get(c.id, {}), k: c.args[k]}
            if "on" in c.args:
                self.pending[c.id] = {"value": bool(c.args["on"]), "norm": float(bool(c.args["on"]))}
            if "text" in c.args:
                self.pending[c.id] = {"value": c.args["text"], "text": c.args["text"]}

    def ask(self, *commands: Command, label: str = "", epoch: int | None = None,
            dry: bool = False, heard: Callable[[Reply], Any] | None = None) -> Asked:
        """`commands` as one batch queued for the next scene-setter slot (a
        question asked or answered, a graph verb whose nodes the page places),
        and what comes of it: an `Asked` settled at the panel's frame after
        it lands with `heard(reply)` (the reply itself with no `heard`).
        `epoch`: the graph epoch its ids were read under (refused when the
        graph has moved since); `dry`: checked, nothing written."""
        asked = Asked()

        def landed(reply: Reply) -> None:
            self.answers.append((asked, heard, reply))
        busy = self.device.send(self.me, Batch(self.me.id, tuple(commands), label, epoch, dry),
                                lambda r: (self._heard(r), landed(r)))
        if busy is not None:
            self.said = busy.words
            landed(Reply(False, busy))
        return asked

    def would(self, *commands: Command, epoch: int | None = None) -> str | None:
        """Why `commands` as one batch would be refused, asked ``dry`` as a
        read: nothing is written. Latest-wins (`Dry`): the answer to these
        very commands once it has come back, a frame or two after they are
        first asked. None when it would land (or ask), or until its answer
        has come back."""
        return self._dry.ask(self, tuple(commands), epoch)

    def land_choices(self, fixed: str, node: str) -> list[tuple[str, str, str, str | None]]:
        """The pins of `node` a drag from pin `fixed` could land on, each
        with why it would be refused (`Surface.land_choices`), asked as the
        drag lets go or its new node comes (`_acted`)."""
        got = self._acted("land_choices", fixed, node)
        return [tuple(x) for x in got] if isinstance(got, list) else []

    def questions(self) -> list[dict[str, Any]]:
        """The engine's open questions (`Surface.open_questions`), oldest
        first; none while the read is refused."""
        got = self.api.open_questions()
        return got if isinstance(got, list) else []

    def saved_layout(self) -> dict[str, Any]:
        """What a save carries of this panel's layout, as its arguments: its
        own positions over its deck's loaded patch's layout map as this
        frame's graph read carries it (`Layout.mine`, a forgotten node null),
        ``layout``, and that map's ``token`` and ``serial``, so a save that
        lands after another load writes none of them (`layout_over`). With
        no graph read (no router), no layout: the save writes the engine's."""
        held = self.__dict__.get("_graph")
        view = held[0][1] if held else self.graph()
        return layout_over(self.layout, view.layouts[0] if view is not None else None)

    def _keep_layout(self) -> None:
        """Once a frame, first: where this panel's layout over a map its last
        graph read carried has changed since it last said (a node put or
        forgotten, another load's map), it says so (``keep_layout``), so a
        save no client asks for, and the meta controller's own, writes it.
        What it last told is one (serial, layout) per map's owner, the
        engine keeping one: an undo of a load, which puts the serial back,
        has it tell its layout over that map again. Over a map it did not
        last tell of it says nothing until it has an entry of its own there:
        a panel that only looks never takes the place of the layout another
        panel kept."""
        held = self.__dict__.get("_graph")
        view = held[0][1] if held else None
        lay = self.__dict__.get("layout")
        if view is None or lay is None:
            return
        maps = [m for m in view.layouts if m is not None]
        key = (lay.__dict__.get("changes", 0), tuple((m.token, m.serial) for m in maps))
        if key == self.__dict__.get("_layout_key"):
            return
        self._layout_key = key
        told = self.__dict__.setdefault("_layout_told", {})
        for m in maps:
            mine = lay.mine(m)
            now = (m.serial, mine)
            last = told.get(m.token)
            if last == now:
                continue
            # none of its own over a map it did not last tell of: another
            # panel's kept layout stands
            if not mine and (last is None or last[0] != m.serial):
                continue
            told[m.token] = now
            cmd = Command("keep_layout", "", {"token": m.token, "serial": m.serial,
                                              "layout": mine})
            self.send_batch(Batch(self.me.id, (cmd,), "keep layout"))

    def send_batch(self, batch: Batch, heard: Callable[[Reply], object] | None = None) -> bool:
        """`batch` queued for the next scene-setter slot, `heard` handed its
        reply after the client has read it; False when refused `busy`."""
        answer = self._heard if heard is None else (lambda r: (self._heard(r), heard(r)))
        busy = self.device.send(self.me, batch, answer)
        if busy is not None:
            self.said = busy.words
        return busy is None

    def _heard(self, reply: Reply) -> None:
        self.said = reply.refusal.words if not reply.ok and reply.refusal is not None else ""

    def targets(self) -> list[tuple]:
        """The hot reloader's swap targets: this client and its GRAPH layout."""
        layout = self.__dict__.get("layout")
        return [(self, "ui_client", "PanelClient"),
                *([(layout, "ui_client", "Layout")] if layout is not None else [])]


class Asked:
    """What comes of a batch the panel asked (`PanelClient.ask`): `done`
    once its reply has landed and the panel's frame has heard it, `value`
    then what the asker made of the reply. `then(fn)` is another `Asked`,
    settled with `fn(value)` when this one is; `Asked.now(value)` is one
    settled already (a verb the page answers itself, with no client)."""

    __slots__ = ("done", "next", "value")

    def __init__(self) -> None:
        self.done, self.value = False, None
        self.next: list[tuple[Asked, Callable[[Any], Any]]] = []

    @classmethod
    def now(cls, value: Any = None) -> Asked:
        got = cls()
        got.settle(value)
        return got

    def settle(self, value: Any) -> None:
        if isinstance(value, Asked):            # a follow-up that asked again: settled by that
            value.then(self.settle)
            return
        self.done, self.value = True, value
        waiting, self.next = self.next, []
        for got, fn in waiting:
            got.settle(fn(value))

    def then(self, fn: Callable[[Any], Any]) -> Asked:
        got = Asked()
        if self.done:
            got.settle(fn(self.value))
        else:
            self.next.append((got, fn))
        return got


class Dry:
    """`PanelClient.would`'s reads: one dry batch in flight at a time, the
    newest asked sent next (latest-wins), each answer kept by the batch it
    answers while the page goes on asking it. A frame in which nothing was
    asked lets every answer go (the engine may have moved by the next ask),
    and an answer to a batch asked before that comes to nothing."""

    def __init__(self) -> None:
        self.known: dict[str, str | None] = {}      # a batch's key → why it would be refused
        self.flying: str | None = None              # the key of the batch in flight
        self.wanted: tuple | None = None            # (key, commands, epoch) to send next
        self.asked = False                          # was anything asked this frame
        self.age = 0                                # moved each time the answers are let go

    def ask(self, client: PanelClient, commands: tuple[Command, ...], epoch: int | None) -> str | None:
        key = repr(([c.to_json() for c in commands], epoch))
        self.asked = True
        if key in self.known:
            return self.known[key]
        if self.flying is None:
            self._send(client, key, commands, epoch)
        elif self.flying != key:
            self.wanted = (key, commands, epoch)
        return None

    def _send(self, client: PanelClient, key: str, commands: tuple[Command, ...], epoch: int | None) -> None:
        self.flying, self.wanted, age = key, None, self.age

        def answered(reply: Reply) -> None:
            self.flying = None
            if age == self.age:
                self.known[key] = None if reply.ok else (
                    reply.refusal.words if reply.refusal is not None else "")
            if self.wanted is not None:
                self._send(client, *self.wanted)
        busy = client.device.send(client.me, Batch(client.me.id, commands, epoch=epoch, dry=True), answered)
        if busy is not None:
            self.flying = None

    def frame(self) -> None:
        if not self.asked and (self.known or self.wanted is not None):
            self.known.clear()
            self.wanted = None
            self.age += 1
        self.asked = False


class Detents:
    """A taper as a control reads it: its detents' values (`describe`'s
    ``detents``), the map between a position and a value both ways."""

    __slots__ = ("log", "steps", "unity", "values")

    def __init__(self, rec: dict[str, Any], values: list[Any]):
        self.steps, self.unity, self.log = int(rec["steps"]), rec.get("unity"), bool(rec["log"])
        self.values = [float(v) for v in values]    # (JSON says an infinite end in words)

    def map(self, pos: float) -> float:
        """The value at position `pos`, between detents along the line between them."""
        n = self.steps
        pos = min(max(float(pos), 0.0), float(n))
        i = min(int(pos), n - 1) if n else 0
        if not n:
            return float(self.values[0])
        a, b = self.values[i], self.values[i + 1]
        f = pos - i
        return a if f == 0 else b if f == 1 else a + (b - a) * f

    def position(self, v: float) -> float:
        """The position of value `v` as a float, between the detents it lies
        between (the values rise or fall with the position, never both)."""
        vals, n = self.values, self.steps
        up = vals[-1] >= vals[0]
        if (v <= vals[0]) if up else (v >= vals[0]):
            return 0.0
        if (v >= vals[-1]) if up else (v <= vals[-1]):
            return float(n)
        lo, hi = 0, n
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if (vals[mid] <= v) if up else (vals[mid] >= v):
                lo = mid
            else:
                hi = mid
        a, b = float(vals[lo]), float(vals[hi])
        return float(lo) if b == a else lo + (v - a) / (b - a)


class ParamView:
    """One param as a control reads it: its description (`PanelClient.describe`)
    and what the mirror holds of it (`PanelClient.entry`), under the names a
    `Param` gives the same things, so a widget's drawing reads either. It is
    a reading: a control writes through the client's commands, never here."""

    __slots__ = ("armed", "e", "kind", "rec", "taper")

    def __init__(self, rec: dict[str, Any], e: dict[str, Any] | None, *, armed: bool = False):
        self.rec, self.e, self.armed = rec, e, armed
        self.kind = KINDS[rec["kind"]]
        t = rec.get("taper")
        self.taper = Detents(t, rec["detents"]) if t is not None and rec.get("detents") else None

    # ---- what it is ----

    @property
    def id(self) -> str:
        return self.rec["id"]

    @property
    def label(self) -> str:
        return self.rec["label"]

    @property
    def placeholder(self) -> bool:
        """Is this a stand-in drawn while its description is on its way
        (`placeholder`)? A control draws it empty and writes nothing through it."""
        return bool(self.rec.get("placeholder", False))

    @property
    def tip(self) -> str:
        return self.rec["tip"]

    @property
    def group(self) -> str:
        return self.rec["group"]

    @property
    def _part(self) -> str | None:
        return self.rec["part"]

    @property
    def persist(self) -> bool:
        return self.rec["persist"]

    @property
    def watched(self) -> bool:
        """Does the undo history keep this param's base (`undo.watched`)?"""
        return bool(self.rec.get("watched", False))

    @property
    def modulatable(self) -> bool:
        return self.rec["modulatable"]

    @property
    def alias(self) -> bool:
        return self.rec["alias"]

    @property
    def widget(self) -> Widget:
        return Widget.KNOB if self.rec.get("widget") == "knob" else Widget.SLIDER

    @property
    def lo(self) -> float:
        return float(self.rec.get("lo", 0.0))

    @property
    def hi(self) -> float:
        return float(self.rec.get("hi", 1.0))

    @property
    def log(self) -> bool:
        return self.rec.get("curve") == "log"

    @property
    def integer(self) -> bool:
        return bool(self.rec.get("integer", False))

    @property
    def wrap(self) -> bool:
        return bool(self.rec.get("wrap", False))

    @property
    def names(self) -> list[str]:
        return list(self.rec.get("choices") or ())

    @property
    def steps(self) -> int:
        """Detents across the throw, as `Param.steps` counts them."""
        if self.kind is Kind.CONTINUOUS:
            if self.taper is not None:
                return self.taper.steps
            return round(self.hi - self.lo) if self.integer else RAW_STEPS
        if self.kind is Kind.ENUM:
            return max(len(self.names) - 1, 0)
        return 1

    @property
    def marks(self) -> dict[str, Any] | None:
        """A continuous param's fader marks (`surface.schema.fader_marks`)."""
        return self.rec.get("marks")

    @property
    def ends(self) -> list[str | None]:
        """Its readouts at the ends it was declared with."""
        return self.rec.get("ends") or [None, None]

    @property
    def widest(self) -> str | None:
        """Its longest readout anywhere in its range (over every detent of a
        tapered one), or None where the engine said none."""
        return self.rec.get("widest")

    # ---- what it holds ----

    @property
    def norm(self) -> float:
        return float(self.e["norm"]) if self.e is not None else 0.0

    @property
    def base(self) -> Any:
        return None if self.e is None else self.e["value"]

    @property
    def eff_norm(self) -> float:
        return float(self.e["eff"]) if self.e is not None else 0.0

    @property
    def value(self) -> Any:
        """The effective value in its own units, as `Param.value` gives it:
        the base, or while a source rides it the effective norm mapped back
        (to the feed's six places of the norm), the effective norm as the feed
        last said it, so a write this frame shows there once the feed has it.
        None: no entry."""
        if self.e is None:
            return None
        return self._value_of_norm(self.eff_norm) if self.modulated else self.base

    @property
    def modulated(self) -> bool:
        return bool(self.e is not None and self.e.get("modulated"))

    @property
    def learning(self) -> bool:
        """Is a Learn armed on it: the feed's mark, or for a param the feed
        does not watch (a trigger) what the client read this frame."""
        return bool(self.e.get("learning")) if self.e is not None else self.armed

    def text(self) -> str:
        return "" if self.e is None else self.e["text"]

    def eff_text(self) -> str:
        """The effective value's readout, while a source rides it; else the base's."""
        if self.e is None:
            return ""
        return self.e.get("eff_text", self.e["text"])

    def position(self) -> int:
        """The detent the base is on, 0..steps."""
        return round(self.norm * self.steps)

    # ---- norm and value, both ways, as `Param` maps them ----

    def _norm_of(self, v: float) -> float:
        if self.kind is Kind.CONTINUOUS:
            if self.taper is not None:
                return self.taper.position(float(v)) / self.taper.steps
            if self.log:
                lo, hi = math.log2(self.lo), math.log2(self.hi)
                u = (math.log2(max(float(v), 1e-9)) - lo) / (hi - lo)
            else:
                u = (float(v) - self.lo) / ((self.hi - self.lo) or 1.0)
            return min(max(u, 0.0), 1.0)
        if self.kind is Kind.ENUM:
            n = self.steps
            return 0.0 if n == 0 else min(max(int(v) / n, 0.0), 1.0)
        if self.kind is Kind.TOGGLE:
            return 1.0 if v else 0.0
        return 0.0

    def _value_of_norm(self, u: float) -> Any:
        if self.kind is Kind.CONTINUOUS:
            if self.taper is not None:
                return self.taper.map(u * self.taper.steps)
            u = min(max(float(u), 0.0), 1.0)
            if self.log:
                lo, hi = math.log2(self.lo), math.log2(self.hi)
                v = 2.0 ** (lo + u * (hi - lo))
            else:
                v = self.lo + u * (self.hi - self.lo)
            return round(v) if self.integer else v
        if self.kind is Kind.ENUM:
            return round(u * self.steps)
        if self.kind is Kind.TOGGLE:
            return u >= 0.5
        return None


def of(panel: Any) -> PanelClient | None:
    """The panel's client: the one its host gave it (`app.main`, a test rig),
    else one over its own handles (`_local`); None for a panel with no registry."""
    got = panel.__dict__.get("client")
    return got if got is not None else _local(panel)


def _local(panel: Any) -> PanelClient | None:
    """A client for a panel no host gave one (a tool's screenshot, a test of one
    page): over its own registry, landing what it sent at its next frame.
    DEBT: panel-local-client"""
    reg = getattr(panel, "reg", None)
    if reg is None:
        return None
    api = Surface(deck=_PanelDeck(panel, reg))
    got = panel.__dict__["client"] = PanelClient(
        api, ClientsDevice(api), lands=True,
        held=_buttons_down)
    return got


def _buttons_down() -> bool:
    """Is a mouse button down in the panel's imgui? None is without a context."""
    return imgui.get_current_context() is not None and any(
        imgui.is_mouse_down(b) for b in (0, 1, 2))


class _PanelDeck:
    """The deck a panel's own client lands on: the registry the panel was
    built with (`Panel.reg`); the router (its lanes), Learn, renderer, view,
    sequencer and envelopes its host set on the panel as plain attributes,
    which `ui.Panel` declares none of; and the playlist, the clock, the meta
    controller, the device registry (`HeldDevices` when it holds none), the band
    patches' control, the displays' rows, the pad and the loaded patch the
    panel holds, the hot reloader, stall log, fade
    and desk the SYSTEM page reads, and the render watch the banner reads; no table, so no performer. The media verbs
    and reads reach the panel's media folder and channels, device registry,
    outputs, recorder, audio engine and home; the OUTPUT page's read, its
    render window's overlay; GRAPH's canvas pictures, the panel's two
    `Preview`s."""

    table = None

    def __init__(self, panel: Any, reg: Any):
        self.panel, self.reg = panel, reg

    @property
    def router(self) -> Any:
        return getattr(self.panel, "router", None)

    @property
    def learn(self) -> Any:
        return getattr(self.panel, "learn", None)

    @property
    def playing(self) -> Any:
        return getattr(self.panel, "playing", None)

    @property
    def pad(self) -> Any:
        return getattr(self.panel, "pad", None)

    @property
    def meta(self) -> Any:
        return getattr(self.panel, "meta", None)

    @property
    def devices(self) -> Any:
        got = getattr(self.panel, "devices", None)
        return got if got is not None else HeldDevices(self.panel)

    @property
    def device_list(self) -> Any:
        """The device registry the panel holds, None for none: what GRAPH draws a node per device of."""
        return getattr(self.panel, "devices", None)

    @property
    def control(self) -> Any:
        return getattr(self.panel, "control", None)

    @property
    def displays(self) -> Any:
        return getattr(self.panel, "displays", None)

    @property
    def clock(self) -> Any:
        return getattr(self.panel, "clock", None)

    @property
    def renderer(self) -> Any:
        return getattr(self.panel, "renderer", None)

    @property
    def view(self) -> Any:
        return getattr(self.panel, "view", None)

    @property
    def loaded_patch(self) -> Any:
        return getattr(getattr(self.panel, "library", None), "loaded_patch", None)

    @property
    def media(self) -> Any:
        return getattr(getattr(self.panel, "media", None), "state", None)

    @property
    def folder(self) -> Any:
        return getattr(getattr(self.panel, "media", None), "folder", None)

    @property
    def outputs(self) -> Any:
        return getattr(self.panel, "outputs", None)

    @property
    def recorder(self) -> Any:
        return getattr(self.panel, "recorder", None)

    @property
    def preview(self) -> Any:
        return getattr(self.panel, "preview", None)

    @property
    def monitor(self) -> Any:
        return getattr(self.panel, "monitor", None)

    @property
    def output(self) -> Any:
        return getattr(self.panel, "output", None)

    @property
    def audio(self) -> Any:
        return getattr(self.panel, "audio", None)

    @property
    def home(self) -> Any:
        return getattr(self.panel, "publish_home", None)

    @property
    def seq(self) -> Any:
        return getattr(self.panel, "seq", None)

    @property
    def envs(self) -> Any:
        return getattr(self.panel, "envs", None)

    @property
    def reloader(self) -> Any:
        return getattr(self.panel, "reloader", None)

    @property
    def watchdog(self) -> Any:
        return getattr(self.panel, "watchdog", None)

    @property
    def render_watch(self) -> Any:
        return getattr(self.panel, "render_watch", None)

    @property
    def fade(self) -> Any:
        return getattr(self.panel, "fade", None)

    @property
    def midi(self) -> Any:
        return getattr(self.panel, "midi", None)


class HeldDevices:
    """The devices as a deck over a panel reads them when the panel holds no
    registry: the hands tracker and setup the panel holds now, the tracker under
    the role ``hands``, as `app.main` points the panel at the registry's."""

    def __init__(self, panel: Any):
        self.panel = panel

    @property
    def devices(self) -> list[Any]:
        io = getattr(self.panel, "hands", None)
        return [] if io is None else [SimpleNamespace(kind="hands", role="hands", io=io)]

    @property
    def ctx(self) -> Any:
        return SimpleNamespace(hand_settings=getattr(self.panel, "hand_settings", None))

    def adapter(self, kind: str) -> Any:
        """The adapter of `kind` the panel holds now: its MIDI desk, tracker or pad."""
        return getattr(self.panel, {"midi": "midi", "hands": "hands", "gamepad": "pad"}.get(kind, ""),
                       None)


def layout_over(layout: Layout, m: Any) -> dict[str, Any]:
    """`layout`'s own positions over layout map `m` as a save's arguments:
    ``layout`` and the map it is over, ``token`` and ``serial``; for no map,
    an empty ``layout`` alone."""
    if m is None:
        return {"layout": {}}
    return {"layout": layout.mine(m), "token": m.token, "serial": m.serial}


def layout_of(panel: Any) -> Layout:
    """The panel's own GRAPH layout: its client's (`PanelClient.layout`), else
    one of its own for a panel with no client."""
    c = of(panel)
    holder = c.__dict__ if c is not None else panel.__dict__
    got = holder.get("layout" if c is not None else "graph_layout")
    if got is None:
        got = holder["layout" if c is not None else "graph_layout"] = Layout()
    return got


def frame(panel: Any) -> None:
    """Once a panel frame, first: the client's frame (`PanelClient.frame`), if
    the panel has one yet."""
    c = panel.__dict__.get("client")
    if c is not None:
        c.frame()
