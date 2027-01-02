"""The engine's side of the control API: the clients that said hello, and a
batch landed whole or refused whole.

`Surface.land(batch, by)` lands a batch for the session `by` that sent it:
the transport hands over the session its connection said hello as, never one
the message names, so no client can act in another's role. It checks every
command first, against the client's role (`clients.Client.may`,
`may_write`), the param's kind and the value's form, compare-and-set and the
graph epoch of the client's deck (`epoch_of`). One refusal refuses the batch, in the
engine's words, and nothing is written. Otherwise one undo step is pushed,
named by the batch's label and its client, before the first write, on each
stack the batch touches (the client's deck's, the meta controller's); then
every command lands, in order, through `Param.set*`, the one path a base is
written by, and the step closes (`undo.landed`): undo is per command, and a
person's change after it is a step of its own. `dry` stops after the checks.

A command is an instant change or a ramp, a change interpolated towards over
many frames. A ramp's step holds the before and the target and closes when
its batch lands like any other; its glide (`glide.Glide`) registers on the
stack that watches its param, which reads the param at the target while the
glide runs (`undo.Undo.glide`). `step` moves the glides once a frame, in the
scene-setter slot (`device.ClientsDevice`). An undo of the ramp's step, run
or running, puts the before back and ends the glide; a redo lands the target
at once; a batch sent while it runs is a step of its own. Only a gesture
(``begin`` to ``end``) holds a step open (`glide.Hold`).

A client writes **bases** only. A param a performer owns has its base
written, and the reply says who owns it in `Router.describe`'s words: the
performer rides on the new base. Nothing here calls `modulate` or feeds a
lane.

Each client lands on the deck its pointer is on (`pointer.Pointer`): a new
client's starts on the deck the panel is on (`MetaController.panel`). With no
meta controller (a test, a headless tool) every client lands on the one
deck. The reply names the deck as the panel says it.

The surface names no transport: a transport hands it `Batch` objects and
moves its `Reply` back."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import Any

from .. import cropquads, graphview, undo, writes
from .. import graph as rgraph
from ..params import Kind, Param, is_meta_id
from ..pointer import Pointer
from ..routing import Binding, is_macro
from ..sources import Hub
from . import (
    actions,
    analyzers,
    blob,
    cables,
    costs,
    desks,
    displays,
    effects,
    gamepads,
    graphread,
    hands,
    kinects,
    learns,
    listens,
    media,
    nodemodes,
    nodes,
    onair,
    outputs,
    patching,
    picks,
    pictures,
    players,
    playlists,
    projection,
    rows,
    seen,
    status,
    streams,
)
from . import library as libverbs
from . import seq as bank
from . import source as sound_source
from . import tempo as clock_api
from .clients import CONTROLLER, PANEL, PERFORMER, ROLES, Client
from .commands import (
    ALONE,
    BANK_VERBS,
    BLOB_VERBS,
    CABLE_VERBS,
    DECK_VERBS,
    DEVICE_VERBS,
    DISPLAY_VERBS,
    FILE_VERBS,
    GRAPH_VERBS,
    GROUP_VERBS,
    HANDS_VERBS,
    KINECT_VERBS,
    LEARN_VERBS,
    LIBRARY_VERBS,
    MEDIA_VERBS,
    NO_ID,
    NODE_MODE_VERBS,
    NODE_VERBS,
    PLAYER_VERBS,
    PLAYLIST_VERBS,
    SOURCE_VERBS,
    SURFACE_VERBS,
    TABLE_VERBS,
    UNITS,
    Batch,
    Command,
    Reply,
    finite,
)
from .glide import Glide, Hold
from .questions import Asked, read_sides, removal_question, spawn_detail, spawn_question, standing
from .read import (
    Watch,
    decks_of,
    describe,
    described,
    feel,
    key_chords,
    key_fires,
    learning,
    matching,
    movers,
    real,
    shape,
    shape_graph,
    shape_menu,
    snapshot,
    spectra_watched,
    subscribe,
    values,
    wires,
)
from .refusal import (
    ANSWERED,
    BAD_COMMAND,
    BAD_VALUE,
    BUSY,
    FAILED,
    KIND,
    META,
    MOVED,
    NO_CHOICE,
    NO_CLIENT,
    NO_GESTURE,
    NO_NODE,
    NO_PARAM,
    NO_QUESTION,
    NOT_YOURS,
    NOTHING,
    REFUSED,
    ROLE,
    STALE_EPOCH,
    STALE_WORDS,
    WOULD_ASK,
    Refusal,
)

# what landing one checked command does: writes, and says what it landed on
Landing = Callable[[], dict[str, Any]]

MAX_OVER = 3600       # the longest ramp, in its unit: an hour, or that many beats or bars
SNAPSHOT_S = 0.25     # a client's snapshots are at least this far apart, in frame time
DESCRIBE_S = 2.0      # …and its descriptions, which are larger and change with the graph
DESCRIBED_MAX = 256   # the most params a client other than a panel asks to have described at once
RIBBON_WAVE = 24      # the points of an LFO's cycle the automators read gives
LFO_SAMPLES = 1024    # the most points an LFO read samples its shape at
STACKS = ("deck", "meta")
# the graph's nodes the meta controller owns: only the panel's role wires them
META_KINDS = ("output", rgraph.ALL_OUTPUTS, rgraph.CANVAS)
DEVICE = "device:"    # a listed device's node, as the edit layer names it
# the edit layer's words for a node or a wire the graph lacks (`graphview`)
NOT_IN_GRAPH = "is not in the patch's graph"
NO_WIRE = ": no such wire"
PRESS_LAST = "a press lands last in its batch (it may load a patch); send what follows it in a batch of its own"

NOT_KIND = {
    Kind.CONTINUOUS: "a norm or a value",
    Kind.ENUM: "a norm or a choice",
    Kind.TOGGLE: "a norm or on",
}


# the verbs that land no undo step on any stack: a panel's batch of these alone
# leaves the undo focus where it is
NO_STEP = ("select", "rematch", "disarm", "dismiss", "rename", "retap", "open_band", "save_band_patch", "pick", "surface_editor",
           "crossfade", "point", "patch_out", "keep_layout", "actions", "computers", *FILE_VERBS, *SOURCE_VERBS)


def _computers(other: Any, cmd: Command) -> Landing | Refusal:
    """``computers`` checked (`computers.Computers`): what it does is done as it lands."""
    do, key = cmd.args["do"], cmd.args.get("key", "")
    if do not in ("pair", "stop", "forget"):
        return Refusal(BAD_VALUE, f"computers takes do as pair, stop or forget, not {do!r}")
    if other is None:
        return Refusal(REFUSED, "this engine pairs with no other computer")

    def land() -> dict[str, Any]:
        why = other.pair() if do == "pair" else other.forget(key) if do == "forget" else other.stop()
        if why:
            other.error = why
        return {"verb": "computers", "id": "", "do": do, "error": why or ""}
    return land


class Surface:
    """The control API's engine side. `meta`: the meta controller, whose
    decks the clients' pointers move between; `deck`: the one deck, when
    there is no meta controller; `audio`: the audio engine, whose analyzers'
    spectra a feed carries (`streams`), or None."""

    audio: Any = None

    # the frame's time, as the scene-setter slot last stepped it (`step`): when a
    # ramp landed this frame starts
    now: float = 0.0
    # the device registry a removal question asks over and lands on
    # (`devices.DeviceRegistry`, its store the meta controller's analyzers), and
    # the analyzers' band patches it forgets (`control.Control`); a Kinect's verbs
    # reach the device through it too; the app hands both over, None: no registry
    devices: Any = None
    control: Any = None
    # the displays' rows and the windows open on them (`displays.Running`) the
    # display verbs read and edit; the app hands them over, None: no rows
    display_rows: Any = None
    # what the media verbs and reads reach besides (`media`): the app's media
    # folder, outputs, recorder and home; None: the one deck's own
    folder: Any = None
    outputs: Any = None
    recorder: Any = None
    home: Any = None
    # the render window's overlay (`overlay.Overlay`) the OUTPUT page reads
    # (`outputs`); the app hands it over, None: the one deck's own
    output: Any = None
    # the SYSTEM page's watchers (`status`): the hot reloader, the stall log
    # (`watchdog.Watchdog`), the control loop's frame times
    # (`frametimes.FrameTimes`) and the two decks' fade; the app hands them over,
    # None: the one deck's own
    reloader: Any = None
    watchdog: Any = None
    frames: Any = None
    fade: Any = None
    # the GPU layer's frame accounting (`gpu.Gpu`): `probe stages` and the
    # panels' pressure feed (`streams.PRESSURE`); the app hands it over
    gpu: Any = None
    # the panel window's two GRAPH pictures (`outputs.Preview`): what lies behind
    # the canvas, and what is on air for the inset (`pictures`, ``canvas``); the
    # app hands them over, None: the one deck's own
    preview: Any = None
    monitor: Any = None
    # the pictures handed to clients in other processes (`media.shared.Shared`,
    # `pictures.share`); the app hands it over where it can publish them, None: none
    shared: Any = None
    # `panel:graph` as the engine reads it (`media.panel.PanelSource`): with a
    # ``remote``, read from a panel in another process, which `pictures.share`
    # tells while it is wanted; the host hands it over, None: none
    panel_graph: Any = None
    # the render window's health (`watchdog.RenderWatch`): the red banner's lines
    # (`alerts`) and their ``dismiss``; the app hands it over, None: the one deck's own
    render_watch: Any = None
    # the panel's process, supervised (`panelwatch.Watch`): the SYSTEM page's
    # panel line (`status`) and the wire's ``panel`` op; the app hands it over,
    # None: no panel this engine supervises or places
    panels: Any = None
    # the programs that read this computer's hardware, supervised (`sourcewatch.Watches`): their
    # lines on the SYSTEM page
    source_watch: Any = None
    # the other computers paired with this one (`computers.Computers`); the app hands it over,
    # None: none can be
    computers: Any = None
    # what this engine's launch found that a panel shows (`launch`): the config's
    # ``config_error`` and ``config_notes``, ``dream_error`` and ``start_screen``
    # (does this Mac's launch open the start screen); the app hands it over,
    # None: nothing to say
    launch_facts: dict[str, Any] | None = None
    # the session the start screen is for: the first to read `launch`
    launch_first: str = ""
    def __init__(self, *, meta: Any = None, deck: Any = None, audio: Any = None):
        if meta is None and deck is None:
            raise ValueError("a surface needs a meta controller or a deck")
        self.meta, self.deck, self.audio = meta, deck, audio
        self.clients: dict[str, Client] = {}
        self.glides: list[Glide] = []

    # ---- sessions ----

    def hello(self, name: str, role: str = PERFORMER, *, pointer: Pointer | None = None,
              refuse_questions: bool = False, **said: Any) -> Client | Refusal:
        """A client arrives as `name` in `role`: its session, under an id no
        client of this surface has had (`name`, else `name.2`, `name.3` …), so
        a step labelled with an id is that session's alone. `pointer`:
        the deck pointer it lands through (a panel's is
        `MetaController.panel_pointer`); None: a new one on the panel's deck."""
        if role not in (*ROLES, CONTROLLER):
            return Refusal(BAD_COMMAND, f"no role {role!r}: the roles are {', '.join(ROLES)}")
        if not name or not isinstance(name, str) or ":" in name:
            return Refusal(BAD_COMMAND, "a hello names its client, in a name with no colon")
        given = self.__dict__.setdefault("given", set())
        cid, n = name, 1
        while cid in self.clients or cid in given:
            n += 1
            cid = f"{name}.{n}"
        given.add(cid)
        if pointer is None and self.meta is not None:
            pointer = Pointer(self.meta.panel)
        c = Client(cid, role, pointer, refuse_questions, dict(said))
        self.clients[cid] = c
        self.watched.say({"kind": "client", "id": cid, "role": role, "here": True})
        return c

    def bye(self, cid: str) -> None:
        """The client `cid` has gone: its session ends."""
        c = self.clients.pop(cid, None)
        self.__dict__.get("drops", {}).pop(cid, None)
        self.__dict__.get("windows", {}).pop(cid, None)
        if self.shared is not None:
            self.shared.forget(cid)
        self._end_gestures(cid)
        self._let_claims_go(cid)
        if c is not None:
            self.watched.say({"kind": "client", "id": cid, "role": c.role, "here": False})

    def dropped(self, paths: list[str]) -> str | None:
        """Files dropped on an output window: kept for the first panel session
        that draws a window (`draws`), whose intake puts them in (`ui_media`)
        once it takes them (`take_dropped`), and a ``dropped`` event says to
        whom, never what; the id of that session, or None with no panel
        window here."""
        to = next((cid for cid in self.__dict__.get("windows", {})
                   if cid in self.clients and self.clients[cid].role == PANEL), None)
        if to is not None:
            self.__dict__.setdefault("drops", {}).setdefault(to, []).extend(str(p) for p in paths)
            self.watched.say({"kind": "dropped", "to": to})
        return to

    def draws(self, by: Client) -> None:
        """Session `by` draws a panel window: a panel process, once it sends
        its window's keys (`ClientsDevice.keys`). A command-line session, or a
        panel that never sends any, is none."""
        self.__dict__.setdefault("windows", {}).setdefault(by.id, True)

    def take_dropped(self, by: Client) -> list[str]:
        """The paths dropped on an output window kept for `by` (`dropped`)
        since its last take; taken."""
        return self.__dict__.get("drops", {}).pop(by.id, [])

    # ---- reading ----

    @property
    def watched(self) -> Watch:
        """The event feed (`read.Watch`), made on first use, so a surface
        from before a hot reload has one too."""
        got = self.__dict__.get("watch")
        if got is None:
            got = self.__dict__["watch"] = Watch()
        return got

    def snapshot(self, by: Client) -> dict[str, Any] | Refusal:
        """`by`'s deck as it stands, built now (`read.snapshot`), with its
        loaded patch as a client draws it (``loaded``: `blob.loaded`); at
        most one a client every `SNAPSHOT_S` of frame time, else refused
        `busy`: a snapshot is built on the frame thread."""
        if (why := self._paced("snapshot_at", SNAPSHOT_S, by, "a snapshot")) is not None:
            return why
        return {**snapshot(self, by), "loaded": blob.loaded(self, self.deck_of(by))}

    def describe(self, by: Client, ids: Any = None) -> dict[str, Any] | Refusal:
        """Every param of `by`'s deck as the parameter surface describes it
        (`read.describe`); at most one a client every `DESCRIBE_S` of frame
        time, else refused `busy`. With `ids`, a list of param ids, only
        those, with what a control drawing each needs (`read.described`),
        unpaced for a panel, which asks for the few it draws; any other role
        at most `DESCRIBED_MAX` ids, once every `SNAPSHOT_S`."""
        if ids is not None:
            if not isinstance(ids, (list, tuple)) or not all(isinstance(i, str) for i in ids):
                return Refusal(BAD_COMMAND, "a description is asked for by a list of param ids")
            if by.role != PANEL:
                if len(ids) > DESCRIBED_MAX:
                    return Refusal(BAD_VALUE, f"{len(ids)} params asked to be described at once; "
                                              f"{DESCRIBED_MAX} at most, or the whole description")
                if (why := self._paced("described_at", SNAPSHOT_S, by, "descriptions")) is not None:
                    return why
            return described(self, by, ids)
        return self._paced("describe_at", DESCRIBE_S, by, "the descriptions") or describe(self, by)

    def _paced(self, key: str, every: float, by: Client, what: str) -> Refusal | None:
        """A refusal when `by` asked for `what` less than `every` seconds of
        frame time ago; else None, and the ask is noted."""
        last = self.__dict__.setdefault(key, {})
        at = last.get(by.id)
        if at is not None and self.now - at < every:
            return Refusal(BUSY, f"{by.id} read {what} {self.now - at:.2f} s ago; once every "
                                 f"{every} s at most, and the events say what changed since")
        last[by.id] = self.now
        return None

    def library(self, by: Client, group: str, *, dirty: bool = True) -> dict[str, Any] | Refusal:
        """Group `group` of `by`'s deck as a strip shows it (`library.read`):
        its current patch, whether it has moved off it (not asked without
        `dirty`), whether that patch has a file, its default. Cheap enough to
        read a frame."""
        return libverbs.read(self, by, group, dirty=dirty)

    def listing(self, by: Client, group: str) -> list[str] | Refusal:
        """Group `group`'s patches by name on `by`'s deck (`library.listing`).
        It lists a folder: asked on a poll."""
        return libverbs.listing(self, by, group)

    def trash(self, by: Client) -> list[dict[str, str]] | Refusal:
        """The files the trash holds, newest first, each with its group's word
        (`library.trash`). It lists a folder: asked on a poll."""
        return libverbs.trash(self, by)

    def lines(self, by: Client, *, dirty: bool = True) -> dict[str, Any] | Refusal:
        """The library's warning, error and status lines on `by`'s deck, and
        the meta controller's as the panel shows it (`library.lines`), with
        `dirty` whether it has changes not yet saved. Cheap enough to read a
        frame."""
        if not isinstance(dirty, bool):
            return Refusal(BAD_VALUE, f"lines takes dirty as true or false, not {dirty!r}")
        return libverbs.lines(self, by, dirty=dirty)

    def playlist(self, by: Client) -> dict[str, Any] | Refusal:
        """The list the meta controller plays, as the panel shows it
        (`playlists.read`): its name, whether it plays, where it has got to,
        its entries. Cheap enough to read a frame."""
        return playlists.read(self)

    def files(self, by: Client, group: str, *, off_air: bool = False,
              at: str | None = None) -> dict[str, Any] | Refusal:
        """Group `group`'s files as a file dialog opens on them (`library.files`):
        its folder, the folder of its current patch's file, its patches, the
        name a new save would take, and with `at` the name a file is listed by.
        It reads the disk: asked when a dialog opens or answers."""
        return libverbs.files(self, by, group, off_air=off_air, at=at)

    def folders(self, by: Client) -> list[str] | Refusal:
        """Every folder under the loadable patches', empty ones too
        (`library.folders`). It walks the folders: asked on a poll."""
        return libverbs.folders(self, by)

    def recent(self, by: Client) -> list[str] | Refusal:
        """This Mac's recent loadable patches, the newest first
        (`library.recent`). It reads the disk: asked when a start screen opens."""
        return libverbs.recent(self, by)

    def key_fires(self, by: Client, key: Any, held: Any, beside: Any = ()) -> bool | Refusal:
        """Does `by`'s deck's live table fire on key `key` (a GLFW name, "O")
        pressed with the modifiers `held`, the chord settled with the modifiers
        `beside` the client's own rows on the key name (`routing.keys_fire`)?
        A client's own key asks it, and stands down where a row takes the press."""
        if not isinstance(key, str) or not key:
            return Refusal(BAD_COMMAND, f"a key is a key's name, not {key!r}")
        for what, names in (("held", held), ("beside", beside)):
            if not isinstance(names, (list, tuple, set, frozenset)) or \
                    not all(isinstance(m, str) for m in names):
                return Refusal(BAD_COMMAND, f"the modifiers {what} are a list of names")
        return key_fires(self, by, key, held, beside)

    def key_chords(self, by: Client) -> list[list[Any]]:
        """`by`'s deck's key rows as [key name, [modifiers]] (`read.key_chords`):
        what a client's own key rows settle a chord with."""
        return key_chords(self, by)

    def picture(self, by: Client, kind: str, pid: str,
                at: float | None = None) -> dict[str, Any] | None | Refusal:
        """Picture `pid` of `kind` by name (`pictures.picture`): its texture's
        handle on the render context and its cell; None while not made yet."""
        return pictures.picture(self, by, kind, pid, at)

    def share_picture(self, by: Client, kind: Any, pid: Any = "",
                      ids: Any = None, page: Any = 0) -> dict[str, Any] | Refusal:
        """A picture published for `by` in another process while it asks
        (`pictures.share`), an atlas's page `page`: the server's name, its
        size and frame count."""
        return pictures.share(self, by, kind, pid, ids, page)

    def ask_pictures(self, by: Client, kind: str, ids: Any, play: str | None = None) -> Refusal | None:
        """`by` shows these pictures this frame, and plays `play`'s loop (`pictures.ask`)."""
        if isinstance(ids, dict):
            if kind != pictures.NODE:
                return Refusal(BAD_COMMAND, f"a {kind} picture ask is a list of ids")
            if not all(isinstance(k, str) and isinstance(v, str) for k, v in ids.items()):
                return Refusal(BAD_COMMAND, "a picture ask's mapping is of ids to words")
        elif not isinstance(ids, (list, tuple)) or not all(isinstance(i, str) for i in ids):
            return Refusal(BAD_COMMAND, "a picture ask is a list of ids, or a mapping of them")
        return pictures.ask(self, by, kind, ids, play)

    def thumbnails(self, by: Client) -> dict[str, int] | None | Refusal:
        """What `by`'s deck's GRAPH thumbnails cost the last frame
        (`pictures.thumbnails`); None with none. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the thumbnails")
        return pictures.thumbnails(self, by)

    def costs(self, by: Client, watch: bool = False) -> dict[str, Any] | None | Refusal:
        """What each render node of `by`'s deck cost on the GPU, as its
        renderer's last frame left it (`costs.read`); with `watch`, the client
        draws the costs this frame, so the renderer says what each node made
        on its next. None with no renderer. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the GPU costs")
        return costs.read(self.deck_of(by), watch)

    def effect_errors(self, by: Client) -> dict[str, str]:
        """Each effect node of `by`'s deck whose file does not load or compile,
        by its name, and why (`effects.errors`)."""
        return effects.errors(self.deck_of(by))

    def effects(self, by: Client, query: str = "") -> dict[str, Any] | Refusal:
        """The effect files `by`'s deck can add, by family, answering `query`
        (`pictures.effects`)."""
        return pictures.effects(self, by, query)

    def render_error(self, by: Client, part: str) -> str | Refusal:
        """Why `part` of `by`'s deck's renderer draws its last good version
        (`pictures.render_error`); "" while nothing is wrong."""
        return pictures.render_error(self, by, part)

    def rows(self, by: Client, ids: Any) -> dict[str, dict[str, Any]] | Refusal:
        """What drives each param of `ids`, a list of param ids, on `by`'s deck:
        its routes, desk and meta rows and macros, in the panel's words (`rows.rows`)."""
        if not isinstance(ids, (list, tuple)) or not all(isinstance(i, str) for i in ids):
            return Refusal(BAD_COMMAND, "a rows read is a list of param ids")
        return rows.rows(self, by, ids)

    def routing(self, by: Client) -> dict[str, Any]:
        """`by`'s deck's routes, macros, modifiers and sinks as the panel
        page draws them, read now (`rows.routing`)."""
        return rows.routing(self, by)

    def gates(self, by: Client, scheme: Any) -> list[dict[str, str]] | Refusal:
        """The switches a row from `scheme` may be gated by on `by`'s deck
        (`rows.gates`)."""
        return rows.gates(self, by, scheme)

    def hands(self, by: Client, axis: Any = None) -> dict[str, Any] | None | Refusal:
        """The hands setup and what the tracker sees, with axis `axis`'s
        transfer (`hands.read`); None with no hands setup. The ``panel``
        role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the hands")
        return hands.read(self._devices(self.deck_of(by)), axis)

    def _devices(self, deck: Any) -> Any:
        """The device registry the app handed over, else `deck`'s own."""
        return self.devices if self.devices is not None else getattr(deck, "devices", None)

    def source(self, by: Client, source: str | None = None,
               lane: int | None = None) -> dict[str, Any] | None | Refusal:
        """Source `source`, or `lane` of the analyzer the desk controls, on
        `by`'s deck: its address and its name; None while the deck has no such
        lane (`rows.source`)."""
        return rows.source(self, by, source, lane)

    def matching(self, by: Client, pattern: Any) -> list[str] | Refusal:
        """The ids of `by`'s deck's params that `pattern`, a regular
        expression, matches whole (`read.matching`)."""
        if not isinstance(pattern, str):
            return Refusal(BAD_COMMAND, "a match is a regular expression in words")
        try:
            return matching(self, by, pattern)
        except re.error as e:
            return Refusal(BAD_COMMAND, f"{pattern!r} is no regular expression: {e}")

    def feel(self, by: Client, scheme: Any) -> dict[str, Any] | None | Refusal:
        """Lane scheme `scheme`'s own feel on `by`'s deck, a `Motion`'s fields
        (`read.feel`); None with no router."""
        if not isinstance(scheme, str) or not scheme:
            return Refusal(BAD_COMMAND, "a feel is read by its lane scheme's name")
        return feel(self, by, scheme)

    def movers(self, by: Client, kinds: Any, held: Any = "") -> list[dict[str, str]] | Refusal:
        """The nodes of `kinds` (node kinds' words) a mover on `by`'s deck may
        target, each its id and label, `held` first where the graph has it
        not (`read.movers`)."""
        if not isinstance(kinds, (list, tuple)) or not all(isinstance(k, str) for k in kinds):
            return Refusal(BAD_COMMAND, "a movers read names node kinds, a list of words")
        if not isinstance(held, str):
            return Refusal(BAD_COMMAND, "a movers read's held node is its id in words")
        return movers(self, by, kinds, held)

    def graph(self, by: Client, opened: Any = ()) -> graphview.View | None | Refusal:
        """`by`'s deck's graph as GRAPH draws it, as values (`graphread.read`:
        a `graphmodel.View` whose nodes and cables name what they stand for
        by `graphmodel` values, its `epoch` the graph epoch its ids are good
        for), built again only when what it is made of moves, its readings
        this frame's. `opened`: the node ids the client has expanded, read
        whole (a collapsed node only what its lines show), an interface's
        with its analyzers drawn. None while the deck has no router. The
        ``panel`` role's alone; the copy is the engine's, read and never
        written."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the graph")
        if not isinstance(opened, (list, tuple, set, frozenset)) or not all(
                isinstance(i, str) for i in opened):
            return Refusal(BAD_COMMAND, "a graph read's opened nodes are a list of node ids")
        return graphread.read(self, by, self.deck_of(by), opened)

    def graph_json(self, by: Client, opened: Any = (), since: Any = None) -> dict[str, Any] | None | Refusal:
        """`graph` as JSON, for a client in another process
        (`graphread.read_json`): the whole view when `since` (the [shape,
        serial] its `graphmodel.Held` holds) is not this view's shape, else
        only the readings that moved since, else nothing but the shape and
        serial. None while the deck has no router. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the graph")
        if not isinstance(opened, (list, tuple, set, frozenset)) or not all(
                isinstance(i, str) for i in opened):
            return Refusal(BAD_COMMAND, "a graph read's opened nodes are a list of node ids")
        if since is not None and not (isinstance(since, list) and len(since) == 2 and all(
                isinstance(i, int) and not isinstance(i, bool) for i in since)):
            return Refusal(BAD_COMMAND, "a graph read's since is [shape, serial], or null")
        return graphread.read_json(self, by, self.deck_of(by), opened, since)

    def holds(self, by: Client, nid: Any) -> bool | Refusal:
        """Does `by`'s deck's loadable patch as it stands hold canvas node `nid`
        (`graphview.holds`): a frame node its graph names, a modifier its table
        holds; any other node is not the patch's, and is held."""
        if not isinstance(nid, str):
            return Refusal(BAD_COMMAND, "a node is named by its canvas id")
        deck = self.deck_of(by)
        spec = getattr(getattr(getattr(deck, "loaded_patch", None), "graph", None), "spec", None)
        return graphview.holds(spec, getattr(getattr(deck, "router", None), "table", None), nid)

    def node_lines(self, by: Client, nid: Any) -> list[str] | None | Refusal:
        """The lines canvas node `nid` shows under its title, collapsed
        (`graphread.lines`), as `by`'s last graph read holds it; None for none.
        The ``panel`` role's alone, as the graph read is."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the graph")
        return graphread.lines(self, by, nid)

    def graph_epoch(self, by: Client) -> int:
        """The graph epoch of `by`'s deck (`epoch_of`): it moves with every
        landing of its graph, a load and a new among them."""
        return self.epoch_of(self.deck_of(by))

    def land_choices(self, by: Client, fixed: Any, node: Any) -> list[list[Any]] | Refusal:
        """The pins of node `node` a drag from pin `fixed` could land on, each
        with why ``connect`` would refuse it (`cables.land_choices`). The
        ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the graph")
        if not isinstance(fixed, str) or not isinstance(node, str):
            return Refusal(BAD_COMMAND, "a land read names a pin and a node, in words")
        return [list(x) for x in cables.land_choices(self, by, self.deck_of(by), fixed, node)]

    def node_menu(self, by: Client, nid: Any) -> dict[str, Any] | Refusal:
        """What node `nid`'s menu offers on `by`'s deck (`nodes.node_menu`):
        a render node's settings, whether the removal sheet takes it, why its
        delete would be refused. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read a node's menu")
        if not isinstance(nid, str) or not nid:
            return Refusal(BAD_COMMAND, "a node menu read names a node")
        return nodes.node_menu(self, by, self.deck_of(by), nid)

    def modulators(self, by: Client, pid: Any = None) -> dict[str, Any] | Refusal:
        """`by`'s deck's banks' voices and the macros, as a picker lists
        them, each marked where it lands on param `pid` (`nodes.modulators`)."""
        if pid is not None and not isinstance(pid, str):
            return Refusal(BAD_COMMAND, "a modulators read names a param, or none")
        return nodes.modulators(self.deck_of(by), pid)

    def lfo(self, by: Client, nid: Any, samples: Any = 64) -> dict[str, Any] | None | Refusal:
        """LFO node `nid` of `by`'s deck as its scope draws it, its shape at
        `samples` points of a cycle (`nodes.lfo`); None for no LFO there."""
        if not isinstance(nid, str) or not nid:
            return Refusal(BAD_COMMAND, "an LFO read names an LFO node")
        if isinstance(samples, bool) or not isinstance(samples, int) or not 1 <= samples <= LFO_SAMPLES:
            return Refusal(BAD_COMMAND, f"an LFO read samples 1 to {LFO_SAMPLES} points, "
                                        f"not {samples!r}")
        return nodes.lfo(self.deck_of(by), nid, samples)

    def onto_refusals(self, by: Client) -> dict[str, str] | Refusal:
        """Why no node may go onto each picture cable of `by`'s graph, by
        cable id (`nodes.onto_refusals`). The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the graph")
        return nodes.onto_refusals(self, by, self.deck_of(by))

    @staticmethod
    def inlets(kind: Any) -> list[str]:
        """The inlets a node of `kind` takes a cable's picture into (`nodes.inlets`)."""
        return nodes.inlets(kind) if isinstance(kind, str) else []

    def group(self, by: Client, gid: Any) -> dict[str, Any] | None | Refusal:
        """Group `gid` of `by`'s deck's graph as values (`graphread.group`:
        what it waits for, its boundary in words, a spawn's renames and open
        pins); None: no such group. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the graph")
        if not isinstance(gid, str) or not gid:
            return Refusal(BAD_COMMAND, "a group read names a group")
        return graphread.group(self, by, self.deck_of(by), gid)

    def take_over(self, by: Client, gid: Any) -> dict[str, Any] | None | Refusal:
        """What group `gid`'s take-over chip would do, as values
        (`graphread.take_over`: its lines, its tip, the cuts and wires a
        ``take_over`` hands back); None: no chip. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the graph")
        if not isinstance(gid, str) or not gid:
            return Refusal(BAD_COMMAND, "a take-over read names a group")
        return graphread.take_over(self, by, self.deck_of(by), gid)
    def dive(self, by: Client, name: Any) -> dict[str, Any] | None | Refusal:
        """Where the view of shape node `name` on `by`'s deck is inside its
        fractal (`graphread.dive`); None for none. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read a dive")
        if not isinstance(name, str) or not name:
            return Refusal(BAD_COMMAND, "a dive read names a shape node")
        return graphread.dive(self, by, name)

    def wires(self, by: Client, node: Any) -> list[dict[str, str]] | Refusal:
        """Where node `node`'s picture is wired in `by`'s deck's loaded patch (`read.wires`)."""
        if not isinstance(node, str) or not node:
            return Refusal(BAD_COMMAND, "a wires read names a node")
        return wires(self, by, node)

    def media_channels(self, by: Client) -> dict[str, Any] | Refusal:
        """`by`'s deck's media channels as a channel's editor shows them
        (`media.channels`): each bin, slot, status, playhead and missing ids."""
        return media.channels(self, by)

    def outputs_page(self, by: Client) -> dict[str, Any] | Refusal:
        """The render outputs as the OUTPUT page draws them (`outputs.read`).
        The ``panel`` role's alone."""
        return outputs.read(self, by)

    def black_outputs(self, by: Client) -> list[int] | Refusal:
        """The drawn outputs black for a reason other than the master dim
        (`outputs.black`), cheap enough to read a frame. The ``panel`` role's alone."""
        return outputs.black(self, by)

    def picture_choices(self, by: Client, port: Any) -> dict[str, Any] | Refusal:
        """What picture port `port` shows now and may show, each pick by name
        and in words (`outputs.choices`). The ``panel`` role's alone."""
        return outputs.choices(self, by, port)

    def audio_source(self, by: Client) -> dict[str, Any] | None:
        """The audio engine's source as the AUDIO page shows it (`source.read`);
        None with no audio engine. Cheap enough to read a frame."""
        return sound_source.read(self._audio(self.deck_of(by)))

    def media_sound(self, by: Client) -> dict[str, Any] | None:
        """The media mixer's line and whether it warns (`media.sound`)."""
        return media.sound(self, by)

    def media_files(self, by: Client, since: Any = None) -> dict[str, Any] | Refusal:
        """The media folder's stills and clips, unless its scan's key is
        `since` (`media.files`); the ``panel`` role's alone."""
        return media.files(self, by, since)

    def media_feeds(self, by: Client) -> dict[str, Any] | Refusal:
        """The live feeds and whether this Mac looks for NDI senders
        (`media.feeds`); the ``panel`` role's alone."""
        return media.feeds(self, by)

    def media_outputs(self, by: Client) -> list[dict[str, Any]] | Refusal:
        """The outputs this Mac may send over NDI (`media.outputs`); the
        ``panel`` role's alone."""
        return media.outputs(self, by)

    def recorder_read(self, by: Client) -> dict[str, Any] | None | Refusal:
        """The recorder as the panel shows it (`media.recorder`); the ``panel``
        role's alone."""
        return media.recorder(self, by)

    def take_copy(self, by: Client) -> dict[str, Any] | None:
        """`by`'s copy to the shared folder: running, or once landed or
        failed (`media.take_copy`)."""
        return media.take_copy(self, by)

    def events(self, since: int, run: str | None = None) -> dict[str, Any]:
        """The events after sequence number `since` in the log named `run`
        (`read.Watch.since`; the snapshot gives both)."""
        return self.watched.since(since, run)

    def kinect(self, by: Client, role: str) -> dict[str, Any] | None | Refusal:
        """Kinect `role` as its pane draws it, the device asked to measure
        (`kinects.read`); None: no listed Kinect has the role. The ``panel``
        role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read a Kinect")
        return kinects.read(self._devices(self.deck_of(by)), role)

    def kinect_ask(self, by: Client, role: str, what: str) -> bool | Refusal:
        """Kinect `role`'s ``body`` or ``people`` asked for (`kinects.ask`),
        for as long as the client goes on reading this. The ``panel`` role's
        alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read a Kinect")
        return kinects.ask(self._devices(self.deck_of(by)), role, what)

    def cloud_crop(self, by: Client, role: str) -> dict[str, Any] | None:
        """The crop of the first cloud node naming device `role` in `by`'s
        deck's patch (`kinects.cloud_crop`): its ``cloud`` and its ``quads``
        as tables; None: no cloud node names it."""
        return kinects.cloud_crop(self.deck_of(by), role)

    def subscribe(self, by: Client, ids: Any) -> dict[str, Any] | Refusal:
        """`by`'s fast feed watches `ids`, a list of param and stream ids
        (`read.subscribe`, `streams`)."""
        if not isinstance(ids, (list, tuple)) or not all(isinstance(i, str) for i in ids):
            return Refusal(BAD_COMMAND, "a subscription is a list of param and stream ids")
        got = subscribe(self, by, ids)
        streams.keep_spectra(self, spectra_watched(self))
        return got

    def values(self, by: Client, ids: Any) -> dict[str, dict[str, Any]] | Refusal:
        """What `by`'s fast feed would say of `ids`, a list of param ids, now
        (`read.values`): its first read of an id, before its feed has sent it."""
        if not isinstance(ids, (list, tuple)) or not all(isinstance(i, str) for i in ids):
            return Refusal(BAD_COMMAND, "a read is a list of param ids")
        return values(self, by, ids)

    def open_questions(self) -> list[dict[str, Any]]:
        """The questions open now, oldest first, as the snapshot lists them
        (`questions.Question.to_json`): what a panel draws each frame."""
        return [q.to_json(self.words(q.deck)) for q in self.asked.open.values()]

    def learning(self, by: Client) -> str | None:
        """The id a Learn is armed on, on `by`'s deck (`read.learning`); None:
        none is. What marks a control the feed does not watch (a trigger)."""
        return learning(self, by)

    def learn_state(self, by: Client) -> dict[str, Any] | None | Refusal:
        """`by`'s deck's Learn as the panel's lines and menu say it
        (`learns.reading`): what is armed, what the last verb said, what can
        complete a learn here; None: the deck has no Learn. The ``panel``
        role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the learn")
        deck = self.deck_of(by)
        return learns.reading(deck, self._devices(deck))

    def undo_said(self, by: Client) -> dict[str, Any] | Refusal:
        """What the undo stack that spoke last said, of `by`'s deck's and the
        meta controller's: ``status`` its words ("undid Brightness 1.20× →
        0.85×", "nothing to undo"), ``at`` the frame clock when it said
        them, which tells the same words said twice apart, and ``standing``
        whether every stack's history is as it was then (no step pushed,
        undone, redone or cleared on any stack since, `undo.moves`). The
        ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the undo's line")
        deck = self.deck_of(by)
        stacks = [x for x in (self._stack(deck, "deck"), self._stack(deck, "meta")) if x is not None]
        u = max(stacks, key=lambda x: getattr(x, "said_at", 0.0), default=None)
        standing = u is not None and getattr(u, "said_over", None) == undo.moves()
        return {"status": getattr(u, "status", "") or "", "at": getattr(u, "said_at", 0.0),
                "standing": standing}

    def shape_menu(self, by: Client) -> list[dict[str, Any]]:
        """The catalog as a shape node's form menu groups it (`read.shape_menu`):
        the build's, so every role may read it."""
        return shape_menu()

    def shape_graph(self, by: Client) -> dict[str, Any]:
        """The catalog as one graph (`read.shape_graph`): sections of families
        of shapes, and the descent and kin links between shapes."""
        return shape_graph()

    def desk(self, by: Client) -> dict[str, Any] | Refusal:
        """`by`'s deck's first desk as the on-screen diagram draws it
        (`desks.read`): the layer up, the lit rows and what each shows now;
        with no table, only the deck's words. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the desk")
        deck = self.deck_of(by)
        return desks.read(self, deck, *self._held(deck))

    def desk_device(self, by: Client, role: Any) -> dict[str, Any] | None | Refusal:
        """What the FLX4 in `role` drives on `by`'s deck (`desks.device_rows`);
        None: the deck has no table. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the desk")
        if not isinstance(role, str):
            return Refusal(BAD_COMMAND, f"a desk is named by its role, not {role!r}")
        return desks.device_rows(self.deck_of(by), role)

    def desk_control(self, by: Client, source: Any = None) -> dict[str, Any] | None | Refusal:
        """What a click on desk control `source` would do on `by`'s deck, the
        picked control's with none (`desks.control`); None: the deck has no
        Learn. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the desk")
        if source is not None and not isinstance(source, str):
            return Refusal(BAD_COMMAND, f"a desk control is named by its source, not {source!r}")
        return desks.control(self.deck_of(by), source)

    def desk_offer(self, by: Client) -> dict[str, Any] | None | Refusal:
        """The params a picked desk control is offered on `by`'s deck, ranked
        (`desks.offer`); None: the deck has no table. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the desk")
        return desks.offer(self, self.deck_of(by))

    def desk_lines(self, by: Client) -> dict[str, Any] | None | Refusal:
        """`by`'s deck's MIDI rows as the panel lists them, a line each, with the
        picked control's marked (`desks.lines`); None: the deck has no table.
        The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the desk")
        deck = self.deck_of(by)
        return desks.lines(self, deck, *self._held(deck))

    def picker(self, by: Client) -> list[dict[str, Any]] | Refusal:
        """The right-click picker's render items on `by`'s deck, each its kind,
        file, label and group (`patching.picker`). The ``panel`` role's alone."""
        return patching.picker(self, by)

    def patches(self, by: Client) -> list[dict[str, Any]] | Refusal:
        """The library's patches as GRAPH's browser lists them, each its name,
        slug, title, note, boundary in words and open pins
        (`patching.patches_of`). It reads the patches' folder: asked on a poll.
        The ``panel`` role's alone."""
        return patching.patches_of(self, by)

    def params(self, by: Client, rule: Any, **args: Any) -> list[dict[str, Any]] | Refusal:
        """`by`'s deck's params that picker rule `rule` keeps, each as a picker
        draws it, narrowed by ``ids`` and less ``but`` (`picks.params`). The
        ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the pickers")
        return picks.params(self, self.deck_of(by), rule, args)

    def ids(self, by: Client) -> list[str]:
        """The id of every param of `by`'s deck, sorted: what a panel in its
        own process reads ahead by (`wire.remote`)."""
        return sorted(p.id for p in self.deck_of(by).reg)

    def shape(self, by: Client, i: Any) -> dict[str, Any] | Refusal:
        """Shape `i` of the catalog, by the index a shape node's form holds
        (`read.shape`): its names, cells, dimension, family, symmetry,
        corners and edges, and whether it is a fractal. The catalog is the
        build's, so every role may read it. An index no shape has is refused."""
        got = shape(i)
        if got is None:
            return Refusal(BAD_VALUE, f"no shape of the catalog has the index {i!r}")
        return got

    def players(self, by: Client) -> dict[str, Any] | None | Refusal:
        """Who holds what, and where each is (`players.players`); None with no
        meta controller. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the players")
        return players.players(*self._held(self.deck_of(by)))

    def status(self, by: Client) -> dict[str, Any] | Refusal:
        """The SYSTEM page's status lines on `by`'s deck: the hot reloader's,
        the stall log's, the frame times, the GPU blocks, the devices, the outputs published
        out and the desk log (`status.read`). The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the status lines")
        return status.read(self, self.deck_of(by))

    def probe(self, by: Client, parts: Any = seen.PARTS) -> dict[str, Any] | Refusal:
        """The `parts` of what a person reads off the screen (`seen.read`): the
        frame times, the GPU cost of each node and the state of the decks, the
        devices, the desk, the undo stacks, the people and the analyzers. Copies
        of what the app keeps, read when asked. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the probe")
        if isinstance(parts, str) or not isinstance(parts, (list, tuple)):
            return Refusal(BAD_VALUE, f"probe takes a list of parts, not {parts!r}")
        try:
            return seen.read(self, by, parts)
        except ValueError as e:
            return Refusal(BAD_VALUE, str(e))

    def wants(self, by: Client) -> dict[str, Any] | Refusal:
        """What `by`'s deck's loaded patch wants that this Mac lacks:
        devices and output windows (`status.wants`). The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the devices")
        return status.wants(self, self.deck_of(by))

    def alerts(self, by: Client) -> dict[str, Any] | Refusal:
        """The red banner's lines on `by`'s deck and whether a dismiss lets
        any go (`status.alerts`). The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the render watch")
        return status.alerts(self, self.deck_of(by))

    def dream_rate(self, by: Client) -> float | Refusal:
        """The steps a second the dream worker on `by`'s deck finishes
        (`status.dream_rate`). The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the dream worker")
        return status.dream_rate(self.deck_of(by))

    def lane_planes(self, by: Client, scheme: Any, index: Any) -> list[str] | Refusal:
        """The rotation planes lane `index` of `scheme` drives on `by`'s deck
        (`analyzers.lane_planes`). The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the routes")
        if not isinstance(scheme, str) or isinstance(index, bool) or not isinstance(index, int):
            return Refusal(BAD_VALUE, f"a lane is a scheme and an index, not {scheme!r} {index!r}")
        return analyzers.lane_planes(self.deck_of(by), scheme, index)

    def pad(self, by: Client) -> dict[str, Any] | Refusal:
        """The pad the panel draws and what each of its controls does on
        `by`'s deck (`gamepads.read`). The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the pad window")
        return gamepads.read(self, self.deck_of(by))

    def pad_feel(self, by: Client) -> dict[str, Any] | None | Refusal:
        """The `axis` lanes as the pad reads them and after the feel, and
        their names, on `by`'s deck (`gamepads.pad_feel`); None with no
        router. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the pad window")
        return gamepads.pad_feel(self, self.deck_of(by))

    def launch(self, by: Client) -> dict[str, Any] | Refusal:
        """What the engine's launch found, for `by`'s pages: ``config_error``,
        ``config_notes`` (as they are now: later ones join), ``dream_error``
        and ``start_screen``, true for the first session to ask and no other,
        so a panel that is restarted does not open it again. The ``panel``
        role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the launch")
        facts = self.launch_facts or {}
        self.launch_first = self.launch_first or by.id
        return {"config_error": str(facts.get("config_error", "")),
                "config_notes": [str(n) for n in facts.get("config_notes", ())],
                "dream_error": str(facts.get("dream_error", "")),
                "start_screen": bool(facts.get("start_screen")) and by.id == self.launch_first}

    def decks(self, by: Client) -> dict[str, Any] | None | Refusal:
        """The two decks as `by` sees them: which is on air, which is its own,
        whether a timed fade runs and why a copy may not (`onair.decks`); None
        with no meta controller. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the decks")
        return onair.decks(self, by)

    def node_mode(self, by: Client, node: Any) -> dict[str, Any] | None | Refusal:
        """Node mode on `node` of `by`'s deck's patch: the controllers that can
        point at it, each where it is, why it may not enter and its map there
        (`nodemodes.read`); None on a deck with no node desk. The ``panel``
        role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read node mode")
        if not isinstance(node, str) or not node:
            return Refusal(BAD_VALUE, f"node mode is read of a node, named by words, not {node!r}")
        return nodemodes.read(self.deck_of(by), node)

    def _held(self, deck: Any) -> tuple[Any, Any]:
        """The meta controller and the device registry: the ones the app handed
        over, else, on a surface of one deck and no meta controller, that deck's own."""
        if self.meta is None:
            return (getattr(deck, "meta", None),
                    self.devices if self.devices is not None else getattr(deck, "devices", None))
        return self.meta, self.devices

    def interface(self, by: Client, role: str) -> dict[str, Any] | Refusal:
        """Interface `role` and the meta controller's analyzers that tap
        it (`analyzers.interface`); the ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the devices")
        return analyzers.interface(*self._listed(self.deck_of(by)), role)

    def editable(self, by: Client) -> bool | Refusal:
        """Has this Mac analyzers a client may edit (`analyzers.editable`);
        the ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the devices")
        return analyzers.editable(self._listed(self.deck_of(by))[0])

    def band_patch(self, by: Client, role: str) -> dict[str, Any] | None | Refusal:
        """The band patch analyzer `role` is on (`analyzers.band_patch`); the
        ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the band patches")
        return analyzers.band_patch(self._listed(self.deck_of(by))[1], role)

    def analyzers(self, by: Client) -> list[dict[str, Any]] | None | Refusal:
        """Every analyzer the audio engine lists, by id and label
        (`analyzers.listed`); None with no audio engine. The ``panel`` role's
        alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the analyzers")
        return analyzers.listed(self._audio(self.deck_of(by)))

    def analyzer(self, by: Client, role: str) -> dict[str, Any] | None | Refusal:
        """Analyzer `role` as its pane draws it (`analyzers.analyzer`); None
        while no such analyzer runs. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the analyzers")
        deck = self.deck_of(by)
        return analyzers.analyzer(self._audio(deck), self._listed(deck)[1], role)

    def automators(self, by: Client) -> dict[str, Any] | None | Refusal:
        """Everything `by`'s deck has to drive a param with, and what drives
        each now (`listens.automators`); None with no table. The ``panel``
        role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the automators")
        deck = self.deck_of(by)
        table = rows.table_of(deck)
        if table is None:
            return None
        return listens.automators(table, self._audio(deck), getattr(deck, "router", None),
                                  nodes.lfos(deck, RIBBON_WAVE))

    def band_patches(self, by: Client) -> list[str] | None | Refusal:
        """The library's band patches by name (`analyzers.band_patches`);
        None with none to open. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the band patches")
        return analyzers.band_patches(self._listed(self.deck_of(by))[1])

    def _audio(self, deck: Any) -> Any:
        """The audio engine: the one the app handed over, else, on a surface
        of one deck and no meta controller, that deck's own."""
        if self.audio is None and self.meta is None:
            return getattr(deck, "audio", None)
        return self.audio

    def _listed(self, deck: Any) -> tuple[Any, Any]:
        """The device registry and the band patches' control: the ones the app
        handed over, else, on a surface of one deck and no meta controller,
        that deck's own."""
        if self.meta is None:
            return (self.devices if self.devices is not None else getattr(deck, "devices", None),
                    self.control if self.control is not None else getattr(deck, "control", None))
        return self.devices, self.control

    def displays(self, by: Client) -> dict[str, Any] | None | Refusal:
        """The displays' rows and the windows open on them (`displays.read`);
        None with no rows on this Mac. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the displays' rows")
        run = self._rows(self.deck_of(by))
        return displays.read(run) if run is not None else None

    def projection(self, by: Client, tag: Any) -> dict[str, Any] | None | Refusal:
        """Display `tag`'s surface and the editor on it (`projection.read`); None
        with no surfaces on this Mac. The ``panel`` role's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read a display's surface")
        if not isinstance(tag, str):
            return Refusal(BAD_VALUE, f"a display is named by words, not {tag!r}")
        return projection.read(self._rows(self.deck_of(by)), tag)

    def _rows(self, deck: Any) -> Any:
        """The displays' rows: the ones the app handed over, else, on a
        surface of one deck and no meta controller, that deck's own."""
        if self.meta is None and self.display_rows is None:
            return getattr(deck, "displays", None)
        return self.display_rows

    def tempo(self, by: Client) -> dict[str, Any] | None:
        """The clock `by`'s deck runs on, as it stands at the frame's time
        (`tempo.reading`); None: the deck has none."""
        return clock_api.reading(getattr(self.deck_of(by), "clock", None))

    def effect(self, by: Client, name: Any) -> dict[str, Any] | Refusal:
        """Effect node `name` of `by`'s deck (`effects.effect`): its file,
        label, tip, params, pads, its file's error, and whether the faces
        draw. Refused with no renderer, or no such node."""
        return effects.effect(self.deck_of(by), name)

    def effect_ends(self, by: Client) -> list[list[Any]]:
        """Where the effects of `by`'s deck's loaded graph end
        (`effects.ends`): ``[title, [effect ids]]`` in the strip's order."""
        return effects.ends(self.deck_of(by))

    def sequencer(self, by: Client) -> dict[str, Any] | None:
        """`by`'s deck's step sequencer and envelope bank as they stand
        (`seq.reading`); None: the deck has no sequencer or no envelopes."""
        return bank.reading(self.deck_of(by))

    def take_feed(self, by: Client) -> dict[str, dict[str, Any]]:
        """What changed of `by`'s watched ids since it last took them."""
        feed = getattr(by, "feed", None)
        return feed.take() if feed is not None else {}

    def observe(self) -> None:
        """Once a frame, in the scene-setter slot: the events, and every fast feed read."""
        seq = self.watched.seq
        self.watched.observe(self)
        self.asked.observe(self, decks_of(self))
        if any(e.get("kind") in ("graph", "table", "patch") for e in self.watched.log
               if e["seq"] > seq):
            self._let_go()
        for c in list(self.clients.values()):
            feed = getattr(c, "feed", None)
            if feed is not None:
                feed.read(self.deck_of(c), self)
        streams.keep_spectra(self, spectra_watched(self))

    # ---- where a client lands ----

    def follow_daw(self, daw: Any) -> None:
        """Every deck's clock follows `daw` (`tempo.Daw`) while it has no link."""
        for deck in getattr(self.meta, "decks", None) or (self.deck,):
            clock = getattr(deck, "clock", None)
            if clock is not None:
                clock.daw = daw

    def deck_of(self, c: Client) -> Any:
        return c.pointer.deck if c.pointer is not None else self.deck

    def deck_number(self, by: Client) -> int:
        """Which deck `by` is on: its place among the meta controller's decks
        from 1, 1 with one deck alone."""
        deck = self.deck_of(by)
        decks = list(getattr(self.meta, "decks", None) or ())
        return next((k for k, d in enumerate(decks, 1) if d is deck), 1)

    def deck_id(self, by: Client) -> int:
        """Which deck `by` is on, as a number no other deck has while this one
        lives (its `id`): what a client keeps to see it moved decks, whether
        or not a meta controller lists them."""
        return id(self.deck_of(by))

    def words(self, deck: Any) -> str:
        """`deck` as the panel says it ("deck 1 · on air")."""
        return self.meta.words(deck) if self.meta is not None else "the deck"

    @staticmethod
    def epoch_of(deck: Any) -> int:
        """The graph epoch `deck`'s ids are good for: its graph section's
        (`GraphSection.epoch`); 0 before any landed."""
        lp = getattr(deck, "loaded_patch", None)
        return int(getattr(getattr(lp, "graph", None), "epoch", 0))

    # ---- a batch ----

    def _hub(self) -> Hub:
        """The programs that read hardware, by the device registry; none of them without one."""
        return getattr(getattr(self.devices, "ctx", None), "sources", None) or Hub()

    def land(self, batch: Batch, by: Client) -> Reply:
        """`batch` from session `by`, landed whole, or refused whole with
        nothing written. A batch that names another client, or a session that
        has said bye, is refused."""
        if self.clients.get(by.id) is not by:
            return self._refused(Refusal(NO_CLIENT, f"no client {by.id} has said hello"))
        c = by
        if batch.client != c.id:
            return self._refused(Refusal(NO_CLIENT, f"this connection said hello as {c.id}, not {batch.client}"))
        deck = self.deck_of(c)
        if batch.epoch is not None and batch.epoch != self.epoch_of(deck):
            return self._refused(Refusal(STALE_EPOCH, STALE_WORDS), deck)
        gesture = self._gesture_of(c, batch)
        if isinstance(gesture, Refusal):
            return self._refused(gesture, deck)

        def refused(r: Refusal) -> Reply:
            if batch.phase == "end" and isinstance(gesture, Hold):   # an end refused still ends it
                self.__dict__.get("gestures", {}).pop((c.id, batch.gesture), None)
                gesture.close()
            return self._refused(r, deck)

        alone = [x.verb for x in batch.commands
                 if x.verb in (*ALONE, *GRAPH_VERBS, *CABLE_VERBS, *LIBRARY_VERBS,
                                *PLAYLIST_VERBS, *BANK_VERBS, "actions")]
        media_too = [x.verb for x in batch.commands if x.verb in media.BIN_VERBS]
        if media_too and batch.gesture is not None:
            return refused(Refusal(BAD_COMMAND, f"{media_too[0]} lands in no gesture"))
        if alone and (len(batch.commands) > 1 or batch.gesture is not None):
            return refused(Refusal(BAD_COMMAND, f"{alone[0]} is a batch of its own, in no gesture"))
        landings: list[Landing] = []
        stacks: set[str] = set()
        for i, cmd in enumerate(batch.commands):
            if cmd.verb == "press" and i < len(batch.commands) - 1:
                # a press may load a patch, and what follows was checked against the old
                # graph: it would land after the load or not at all, never whole
                return self._refused(Refusal(BAD_COMMAND, PRESS_LAST, i), deck)
            got = self._check(c, deck, cmd)
            if isinstance(got, Refusal):
                return refused(got.placed(i))
            landings.append(got)
            if getattr(got, "asks", False):
                if len(batch.commands) > 1 or batch.gesture is not None:
                    return refused(Refusal(BAD_COMMAND, f"{cmd.verb} {cmd.id} asks a question "
                                                        "first: a batch of its own, in no "
                                                        "gesture", i))
                continue
            if cmd.verb in GRAPH_VERBS or cmd.verb in ("remove_voice", "remove_modifier"):
                stacks.add("graph")     # (a step that carries the library's marks)
            elif cmd.verb in CABLE_VERBS:   # a picture cable's carries them; a value cable's not
                stacks.add(getattr(got, "stack", "graph"))
            elif cmd.verb in media.BIN_VERBS:
                stacks.add("bins")
            elif cmd.verb in NODE_MODE_VERBS or cmd.verb == "patch_in":   # an edit or a load: a load step
                stacks.add("graph")
            elif cmd.verb == "rematch":     # what the inputs fill themselves with is no edit
                continue
            elif cmd.verb in TABLE_VERBS or cmd.verb in BANK_VERBS:   # the deck's stack
                stacks.add(getattr(got, "stack", "deck"))     # a sink's: the meta controller's
            elif cmd.verb == "surface":     # the surfaces are the meta controller's
                stacks.add("meta")
            elif (cmd.verb not in NO_ID and cmd.verb not in LIBRARY_VERBS
                  and cmd.verb not in (*LEARN_VERBS, *PLAYLIST_VERBS, *KINECT_VERBS, *PLAYER_VERBS,
                                       *DEVICE_VERBS, *DISPLAY_VERBS, *SURFACE_VERBS, *MEDIA_VERBS,
                                       *HANDS_VERBS, *DECK_VERBS, *NODE_MODE_VERBS)
                  and _watched(deck, cmd.id)):
                stacks.add("meta" if is_meta_id(cmd.id) else "deck")
        if batch.dry:
            return self._reply(deck, dry=True,
                               results=[{"id": cmd.id, "verb": cmd.verb} for cmd in batch.commands])
        named = getattr(landings[0], "label", "") if len(landings) == 1 else ""
        label = (f"{c.id}: {batch.label or named}" if batch.label or named
                 else f"{c.id}: {_summary(batch)}" if batch.commands else f"{c.id}: {batch.gesture}")
        pushed: list[Any] = []
        # a panel's change is the person's: what its batch, its landing and this
        # frame's ticks push takes the undo focus (`undo.by_hand`); any other
        # batch lands as no one's, and the panel's hand is put back after it
        mine = c.role == PANEL and any(x.verb not in NO_STEP for x in batch.commands)
        hand = undo.hand_kept()
        # a controller's writes are undo's to gather into steps, as any hand's are, and
        # leave the focus where it is
        apart = c.role == CONTROLLER
        if batch.phase in ("", "begin") and not apart:
            undo.by_hand(mine)
            try:
                pushed = self._push(deck, batch, label, stacks, gesture)
            except BaseException:
                if not mine:
                    undo.keep_hand(hand)
                raise
        if batch.phase == "begin" and gesture is not None:
            self.__dict__.setdefault("gestures", {})[(c.id, batch.gesture)] = gesture
        results = []
        take = self._logged(c, deck, batch)
        try:
            for i, landing in enumerate(landings):
                try:
                    results.append(landing())
                except Exception as e:  # noqa: BLE001 — a write that raises is said, never the frame's end
                    words = (f"{batch.commands[i].id or batch.commands[i].verb} raised "
                             f"{type(e).__name__}: {e}; what landed "
                             "before it stays, in one undo step")
                    if i:
                        self._written(c, deck, batch.commands[:i])
                    return self._reply(deck, ok=False, refusal=Refusal(FAILED, words, i),
                                       results=results)
        finally:
            if take is not None:
                try:
                    take.done(failed=len(results) < len(landings))
                except Exception as e:  # noqa: BLE001 — the log never stops a batch
                    actions.fail(self, e)
            if not mine and not apart:
                undo.keep_hand(hand)
            for stack in pushed:                    # landed whole: its step is complete
                undo.landed(stack)
            if batch.phase == "end" and isinstance(gesture, Hold):
                self.__dict__.get("gestures", {}).pop((c.id, batch.gesture), None)
                gesture.close()
        self._written(c, deck, [x for x, r in zip(batch.commands, results) if "question" not in r])
        return self._reply(deck, results=results)

    def _logged(self, c: Client, deck: Any, batch: Batch) -> Any:
        """The batch as the action log takes it, before its writes; None with
        no log running, or nothing of it to log."""
        rec = actions.of(self)
        if rec is None:
            return None
        try:
            return rec.take(self, deck, batch, c.role, c.id)
        except Exception as e:  # noqa: BLE001 — the log never stops a batch
            actions.fail(self, e)
            return None

    def actions(self, by: Client) -> dict[str, Any] | Refusal:
        """The action log as it stands (`actions.status`), the person's alone."""
        if by.role != PANEL:
            return Refusal(ROLE, f"a {by.role} client may not read the action log")
        return actions.status(self)

    def _push(self, deck: Any, batch: Batch, label: str, stacks: set[str],
              gesture: Hold | None) -> list[Any]:
        """The batch's undo step, before its first write, on each stack it
        touches. A gesture's ``begin`` holds its step open (`gesture`) unless
        it lands the graph (a step that carries the section, which nothing
        holds); a step a held control or another gesture keeps open is left
        to it, the batch landing in it. A batch that lands the graph or a bin
        pushes a load, whose marks carry the section and the bins. Returns the
        stacks whose step closes when the batch has landed."""
        graph = "graph" in stacks or "bins" in stacks
        pushed = []
        for part in sorted({"meta" if p == "meta" else "deck" for p in stacks}):
            stack = self._stack(deck, part)
            if stack is None or stack.keeping:      # DEBT: client-batch-joins-held-step
                continue
            load = graph and part == "deck"
            if batch.phase == "begin" and gesture is not None and not load:
                gesture.stacks.append(stack)
                undo.keep_open(label, stack, on_end=lambda u=stack: gesture.ended(u), opens=True)
                continue
            if part == "deck":
                undo.push_on(deck.reg, label, load=load, own=True)
            else:
                undo.push_meta(label, own=True)
            pushed.append(stack)
        return pushed

    @staticmethod
    def _stack(deck: Any, part: str) -> Any:
        """The undo stack of `part` ("deck" or "meta") for a client on `deck`."""
        if part == "deck":
            return getattr(deck, "undo", None) or undo.watching(deck.reg)
        return undo.meta_stack()

    def _gesture_of(self, c: Client, batch: Batch) -> Hold | Refusal | None:
        """The hold a gesture's batch lands under: a new one for ``begin``,
        the begun one for ``perform`` and ``end``; None for no gesture."""
        if batch.gesture is None:
            return None
        key = (c.id, batch.gesture)
        held = self.__dict__.setdefault("gestures", {})
        if batch.phase == "begin":
            if key in held:
                return Refusal(BAD_COMMAND, f"{c.id} has a gesture {batch.gesture} begun already; "
                                            "end it first")
            return Hold()
        got = held.get(key)
        if got is None:
            return Refusal(NO_GESTURE, f"{c.id} began no gesture {batch.gesture}")
        return got

    def _end_gestures(self, cid: str) -> None:
        """A client gone: the steps its gestures held close."""
        held = self.__dict__.get("gestures", {})
        for key in [k for k in held if k[0] == cid]:
            held.pop(key).close()

    def _written(self, c: Client, deck: Any, commands: Any) -> None:
        """A `written` event for the params and nodes `commands` wrote (a
        select, an undo, a redo, an answer, a Learn verb, a table verb, a bank verb, a `light`,
        a `claim`, a playlist verb, a media verb, a deck verb or the hands' verb writes no base of its own: none for those; a
        table they change is a `table` event, a voice added or removed a `params` event; a display verb, or
        a surface verb, names a display, not
        a param: a tick's window switch, an ``output`` meta setting, is told by
        the `serial` event and the fast feed), a `library` event for each library
        verb, its verb and group: a load writes the group's values, which a
        reader reads again; a `playlist` event for each playlist verb, its verb;
        and a `media` event for each media verb, its verb and id. None for a
        ``controller``'s (`clients`)."""
        if c.role == CONTROLLER:
            return
        ids = list(dict.fromkeys(x.id for x in commands
                                 if x.verb not in (*NO_ID, "answer", "spawn", "add_node", "save_patch", "light", "claim",
                                                   *LIBRARY_VERBS, *LEARN_VERBS, *PLAYLIST_VERBS,
                                                   *KINECT_VERBS, *PLAYER_VERBS, *TABLE_VERBS,
                                                   *DEVICE_VERBS, *DISPLAY_VERBS, *SURFACE_VERBS,
                                                   *MEDIA_VERBS, *BANK_VERBS, *HANDS_VERBS,
                                                   *CABLE_VERBS, *DECK_VERBS, *NODE_MODE_VERBS)))
        if ids:
            self.watched.say({"kind": "written", "by": c.id, "deck": self.words(deck), "ids": ids})
        for x in commands:
            if x.verb in LIBRARY_VERBS:
                self.watched.say({"kind": "library", "by": c.id, "deck": self.words(deck),
                                  "verb": x.verb, "group": x.id})
            elif x.verb in PLAYLIST_VERBS:
                self.watched.say({"kind": "playlist", "by": c.id, "verb": x.verb})
            elif x.verb in MEDIA_VERBS:
                self.watched.say({"kind": "media", "by": c.id, "deck": self.words(deck),
                                  "verb": x.verb, "id": x.id})

    # ---- the glides, once a frame ----

    def step(self, now: float) -> str:
        """The scene-setter slot: every glide moved one frame, the ended ones
        dropped. A glide that raises ends there, and the others go on; the
        first such raise is returned in words ("" when none raised)."""
        self.now = now
        glides = self.__dict__.setdefault("glides", [])     # (a surface from before a hot reload)
        said, kept = "", []
        for g in glides:
            try:
                over = g.step(now)
            except Exception as e:  # noqa: BLE001 — one glide never stops the others
                g.end(settle=True)
                over = True
                said = said or f"{g.client}'s ramp on {g.param.id} raised {type(e).__name__}: {e}"
            if not over:
                kept.append(g)
            else:
                self.watched.say({"kind": "ramp", "id": g.param.id, "by": g.client,
                                "deck": self.words(g.deck), "landed": getattr(g, "landed", False)})
        self.glides = kept
        return said

    def _glide(self, c: Client, deck: Any, p: Param, args: Any) -> Landing | Refusal:
        over, unit = args["over"], args.get("unit", "s")
        if not finite(over) or not 0 < over <= MAX_OVER:
            return Refusal(BAD_VALUE, f"{p.id} takes a ramp over a time above 0 and at most "
                                      f"{MAX_OVER}, not {over!r}")
        if unit not in UNITS:
            return Refusal(BAD_VALUE, f"a ramp's unit is {', '.join(UNITS)}, not {unit!r}")
        clock = getattr(deck, "clock", None)
        if unit != "s" and clock is None:
            return Refusal(BAD_VALUE, f"{self.words(deck)} has no clock to ramp in {unit} by; "
                                      "ramp in seconds")
        target = {k: v for k, v in args.items() if k not in ("over", "unit")}
        final = _set(p, target, deck)
        if isinstance(final, Refusal):
            return final
        value = _target(p, target)
        goal = p._norm_of(value)

        def start() -> dict[str, Any]:
            self._cancel(p)
            beats = unit != "s"
            length = float(over) * (clock.beats_per_bar if unit == "bars" and clock is not None else 1)
            g = Glide(p, deck, c.id, p.norm, goal, length, "beats" if beats else "s",
                      lambda: final(), value)
            g.begin(self.now)
            stack = self._stack(deck, "meta" if is_meta_id(p.id) else "deck") if undo.watched(p) else None
            if stack is not None:
                g.stacks.append(stack)
                stack.glide(g)
            self.__dict__.setdefault("glides", []).append(g)
            out = _result(p, deck)
            out["ramp"] = {"over": float(over), "unit": unit}
            return out
        return start

    def _cancel(self, p: Param) -> int:
        """End the glides on `p` where they are; how many ended. A param both
        decks share is one param, whichever deck the glide began on."""
        n = 0
        for g in self.__dict__.get("glides", []):
            if g.param is p and not g.ended:
                g.end()
                n += 1
        return n

    def superseded(self, by: Client) -> Reply:
        """The reply to a gesture's perform that a newer one took the place of."""
        return self._reply(self.deck_of(by), results=[{"superseded": True}])

    def _reply(self, deck: Any, *, ok: bool = True, refusal: Refusal | None = None,
               results: list[dict[str, Any]] | None = None, dry: bool = False) -> Reply:
        return Reply(ok, refusal, list(results or []), self.words(deck) if deck is not None else "",
                     self.epoch_of(deck) if deck is not None else 0, writes.serial(), dry)

    def _refused(self, r: Refusal, deck: Any = None) -> Reply:
        return self._reply(deck, ok=False, refusal=r)

    # ---- one command, checked ----

    def _check(self, c: Client, deck: Any, cmd: Command) -> Landing | Refusal:
        if (why := c.may(cmd.verb)) is not None:
            return why
        if cmd.verb == "actions":
            return actions.check(self, deck, cmd)
        if cmd.verb == "computers":
            return _computers(self.computers, cmd)
        if cmd.verb == "select":
            return self._select(c, deck, cmd)
        if cmd.verb == "answer":
            return self._answer(c, cmd)
        if cmd.verb in LEARN_VERBS:
            return learns.check(deck, cmd, self.words(deck), self._held(deck)[1])
        if cmd.verb in KINECT_VERBS:
            regs = self.devices if self.devices is not None else getattr(deck, "devices", None)
            return kinects.check_command(regs, cmd)
        if cmd.verb in PLAYER_VERBS:
            return players.check(*self._held(deck), cmd)
        if cmd.verb in DEVICE_VERBS:
            return analyzers.check(*self._listed(deck), cmd)
        if cmd.verb in DISPLAY_VERBS:
            return displays.check(self._rows(deck), deck.reg, cmd)
        if cmd.verb in SURFACE_VERBS:
            return projection.check(self._rows(deck), cmd)
        if cmd.verb == "link":
            return clock_api.check(deck, cmd, self.words(deck), self._hub())
        if cmd.verb in MEDIA_VERBS:
            return media.check(self, c, deck, cmd)
        if cmd.verb in HANDS_VERBS:
            return hands.check_command(self._devices(deck), cmd)
        if cmd.verb in SOURCE_VERBS:
            return sound_source.check(self._audio(deck), cmd)
        if cmd.verb in DECK_VERBS:
            return onair.check(self, c, cmd)
        if cmd.verb in NODE_MODE_VERBS:
            return nodemodes.check(deck, cmd, self.words(deck))
        if cmd.verb in BLOB_VERBS:
            return blob.check(self, deck, cmd)
        if cmd.verb in ALONE:
            return self._undo(c, deck, cmd)
        if cmd.verb in NODE_VERBS or nodes.is_value_drop(cmd):
            return nodes.check(self, c, deck, cmd)
        if cmd.verb == "drop" and cmd.id.startswith(DEVICE):
            return self._removal(c, deck, cmd)
        if cmd.verb == "spawn":
            return self._spawn(c, deck, cmd)
        if cmd.verb in GROUP_VERBS:
            return self._group(deck, cmd)
        if cmd.verb == "save_patch":
            return patching.save(self, deck, cmd)
        if cmd.verb == "keep_layout":
            return patching.keep_layout(self, deck, cmd)
        if cmd.verb in GRAPH_VERBS:
            return self._graph(c, deck, cmd)
        if cmd.verb in CABLE_VERBS:
            return cables.check(self, c, deck, cmd)
        if cmd.verb in LIBRARY_VERBS:
            return libverbs.check(self, deck, cmd)
        if cmd.verb == "light":
            return self._light(deck, cmd)
        if cmd.verb == "dismiss":
            return status.dismiss(self, deck)
        if cmd.verb == "claim":
            return self._claim(c, deck, cmd)
        if cmd.verb in PLAYLIST_VERBS:
            return playlists.check(self, cmd)
        if cmd.verb in TABLE_VERBS:
            return rows.check(self, c, deck, cmd, self.words(deck))
        if cmd.verb in BANK_VERBS:
            stack = self._stack(deck, "deck")
            return bank.check(deck, cmd, self.words(deck), bool(getattr(stack, "keeping", False)))
        p = deck.reg.get(cmd.id)
        if p is None:
            return Refusal(NO_PARAM, f"there is no param {cmd.id} on {self.words(deck)}")
        if (why := c.may_write(p)) is not None:
            return why
        p = real(deck.reg, p)       # an alias writes the base of the param it stands for
        if cmd.verb in ("set", "nudge"):
            got = (_set if cmd.verb == "set" else _nudge)(p, cmd.args, deck)
            if isinstance(got, Refusal):
                return got
            return lambda: (self._cancel(p), got())[1]    # a write ends a ramp on the param
        if cmd.verb == "ramp":
            return self._glide(c, deck, p, cmd.args)
        if cmd.verb == "cancel":
            def cancel() -> dict[str, Any]:
                out = _result(p, deck)
                out["cancelled"] = self._cancel(p)
                return out
            return cancel
        if cmd.verb == "press":
            if p.kind is not Kind.TRIGGER:
                return Refusal(KIND, f"{p.id} is {_kind(p)}, not a trigger: set it")
            return lambda: {"done": p.fire() is not False, **_result(p, deck)}
        if cmd.verb == "touch":
            u = cmd.args["norm"]
            if (why := _norm_arg(p, u, "a norm")) is not None:
                return why
            return lambda: {"id": p.id, "taken": p.touched is not None and bool(p.touched(float(u)))}
        if cmd.verb == "keep_live":
            return _keep_live(p, cmd.args)
        return Refusal(BAD_COMMAND, f"no verb {cmd.verb!r}")


    def _light(self, deck: Any, cmd: Command) -> Landing | Refusal:
        """A desk note's LED at a velocity (`MetaTable.lights`), drawn by
        the desk's adapter where none of its rows draws the control."""
        v = cmd.args["velocity"]
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 127:
            return Refusal(BAD_VALUE, f"light {cmd.id} takes a velocity from 0 to 127, not {v!r}")
        try:
            kind = Binding(cmd.id, "", "toggle").kind
        except (ValueError, TypeError):
            kind = None
        if kind != "note":
            return Refusal(BAD_COMMAND, f"{cmd.id} is no desk note: only a note has a light to set")
        meta = getattr(getattr(deck, "table", None), "meta_table", None)
        if meta is None:
            return Refusal(BAD_COMMAND, f"{self.words(deck)} has no desk to light")

        def land() -> dict[str, Any]:
            meta.lights[cmd.id] = v
            return {"verb": "light", "id": cmd.id, "velocity": v}
        return land

    def _claim(self, c: Client, deck: Any, cmd: Command) -> Landing | Refusal:
        """A desk or pad control the client's own rows hold (`MetaTable.claims`),
        refused to a Learn in the client's words; empty words let it go."""
        words = cmd.args["words"]
        if not isinstance(words, str):
            return Refusal(BAD_VALUE, f"claim {cmd.id} takes its words as text, not {words!r}")
        try:
            b = Binding(cmd.id, "", "toggle")
        except (ValueError, TypeError):
            b = None
        if b is None or not (b.is_midi or b.scheme in ("pad", "hat")):
            return Refusal(BAD_COMMAND, f"{cmd.id} is no desk or pad control: only those are learned")
        meta = getattr(getattr(deck, "table", None), "meta_table", None)
        if meta is None:
            return Refusal(BAD_COMMAND, f"{self.words(deck)} has no desk to claim on")
        held = meta.claims.get(cmd.id)
        if held is not None and held[0] != c.id and held[0] in self.clients:
            return Refusal(BAD_COMMAND, f"{cmd.id} is {held[0]}'s: {held[1]}")

        def land() -> dict[str, Any]:
            if words:
                meta.claims[cmd.id] = (c.id, words)
            else:
                meta.claims.pop(cmd.id, None)
            return {"verb": "claim", "id": cmd.id, "words": words}
        return land

    def _let_claims_go(self, cid: str) -> None:
        """Client `cid` has gone: what it claimed is free."""
        tables = {id(t): t for d in decks_of(self)
                  if (t := getattr(getattr(d, "table", None), "meta_table", None)) is not None}
        for t in tables.values():
            claims = t.__dict__.get("client_claims") or {}
            for source in [s for s, (who, _w) in claims.items() if who == cid]:
                del claims[source]

    # ---- questions ----

    @property
    def asked(self) -> Asked:
        """The questions the engine holds (`questions.Asked`), made on first use."""
        got = self.__dict__.get("questions")
        if got is None:
            got = self.__dict__["questions"] = Asked()
        return got

    def _removal(self, c: Client, deck: Any, cmd: Command) -> Landing | Refusal:
        """``drop`` on a listed device's node: the removal question asked
        (`questions.removal_question`), nothing removed until it is answered.
        One already open asks again for both, and is withdrawn."""
        if c.role != PANEL:
            return Refusal(META, f"{cmd.id} is the meta controller's; "
                                 f"a {c.role}'s command may not remove it")
        listed = list(getattr(self.devices, "devices", ()) or ())
        store = getattr(self.devices, "store", None)
        was = self.asked.of_kind("removal")
        ids = [*(f"{DEVICE}{r}" for r in (was.cause.roles if was is not None else ())), cmd.id]
        rows = getattr(getattr(deck, "table", None), "bindings", ())
        resting = [str(d.role) for d in listed if store is not None and not store.is_on(str(d.role))]
        removal = graphview.device_removal(listed, ids, rows, resting)
        if removal is None or graphview.device_removal(listed, cmd.id) is None:
            return Refusal(NO_NODE, f"{cmd.id} is no interface or analyzer the device registry holds")
        if store is None:
            return Refusal(REFUSED, graphview.NO_REMOVE)
        if c.refuse_questions:
            return Refusal(WOULD_ASK, f"removing {cmd.id[len(DEVICE):]} from the meta controller asks "
                                      "a person first; this client asked to be refused instead")

        def land() -> dict[str, Any]:
            if was is not None and was.id in self.asked.open:
                self.asked.close(self, was, None, None)
            names = graphview.removal_names(listed, removal)
            q = self.asked.ask(self, lambda qid: removal_question(qid, deck, removal, names, c.id))
            return {"verb": "drop", "id": cmd.id, "question": q.id, "said": ""}
        land.asks = True    # type: ignore[attr-defined]
        return land

    def _answer(self, c: Client, cmd: Command) -> Landing | Refusal:
        q = self.asked.open.get(cmd.id)
        if q is not None and not standing(q):         # what it asked about went since
            self.asked.close(self, q, None, None)
            q = None
        if q is None:
            done = self.asked.closed.get(cmd.id)
            if done is not None and done.answer is not None:
                return Refusal(ANSWERED, f"already answered: {done.answer}"
                                         + (f", by {done.by}" if done.by else ""))
            if done is not None:
                return Refusal(NO_QUESTION, f"{cmd.id} was withdrawn: what it asked about changed")
            return Refusal(NO_QUESTION, f"no question {cmd.id} is open")
        choice = cmd.args["choice"]
        if choice not in q.choices:
            return Refusal(BAD_VALUE, f"{cmd.id} is answered with {', '.join(q.choices)}, "
                                      f"not {choice!r}")
        sides = read_sides(q, cmd.args.get("sides"))
        if isinstance(sides, str):
            return Refusal(BAD_VALUE, sides)
        if q.kind == "spawn" and choice == q.destructive:
            stack = getattr(q.deck, "undo", None) or undo.watching(q.deck.reg)
            if stack is not None and stack.keeping:
                return Refusal(BUSY, f"a change is held on {self.words(q.deck)} (a drag, a ramp, a "
                                     "chase); a spawn waits until it is let go")
            e = self.spawn_edit(q.deck)
            e.dry = True
            why = e.spawn(q.cause.landing, {k: v for k, v in sides.items() if isinstance(k, int)},
                          splice=q.cause.splice)
            if why:
                return Refusal(REFUSED, why)

        def land() -> dict[str, Any]:
            got = self.asked.settle(self, q, choice, c.id, f"{c.id}: {choice}", sides)
            return {"verb": "answer", "id": q.id, "choice": choice, **got}
        return land

    # ---- the spawn ----

    def spawn_edit(self, deck: Any, push: Callable[[str], None] | None = None) -> Any:
        """The edit layer's `Edit` a spawn on `deck` lands through: its table,
        registry, router and loaded patch, the desk's names where its table is
        the APC40's; `push` the undo step it pushes (None: the batch's)."""
        lp = getattr(deck, "loaded_patch", None)
        table = getattr(deck, "table", None)
        profile = None
        if getattr(table, "profile", None) == "apc40":
            from .. import apc40 as profile
        e = graphview.Edit(table, deck.reg, getattr(deck, "router", None), profile=profile,
                           graph=getattr(lp, "graph", None), push=push)
        e.loaded_patch = lp
        e.show = getattr(getattr(lp, "lib", None), "meta_state", None)
        store = getattr(self.devices, "store", None)
        e.device_entries = (lambda: list(store.raw)) if store is not None else (lambda: ())
        return e

    def _spawn(self, c: Client, deck: Any, cmd: Command) -> Landing | Refusal:
        """``spawn``: the patch read and laid over the loadable patch
        (`graphview.spawn_plan`), landed at once (`graphview.land_spawn`, the
        batch's undo step), or, where it collides, its question asked."""
        at, into = cmd.args.get("at", (0.0, 0.0)), cmd.args.get("into")
        if (not isinstance(at, (list, tuple)) or len(at) != 2
                or not all(finite(x) for x in at)):
            return Refusal(BAD_VALUE, f"spawn {cmd.id} takes at as [x, y], not {at!r}")
        if into is not None and (not isinstance(into, (list, tuple)) or len(into) != 2
                                 or not all(isinstance(x, str) and x for x in into)):
            return Refusal(BAD_VALUE, f"spawn {cmd.id} takes into as [from, to], not {into!r}")
        if getattr(getattr(deck, "loaded_patch", None), "graph", None) is None:
            return Refusal(REFUSED, "no patch is loaded")
        stack = getattr(deck, "undo", None) or undo.watching(deck.reg)
        if stack is not None and stack.keeping:
            return Refusal(BUSY, f"a change is held on {self.words(deck)} (a drag, a ramp, a "
                                 "chase); the graph's verbs wait until it is let go")
        e = self.spawn_edit(deck)
        plan = graphview.spawn_plan(e, cmd.id, (float(at[0]), float(at[1])), into,
                                    getattr(self.devices, "store", None))
        if isinstance(plan, str):
            return Refusal(REFUSED, plan)
        if plan.asks:
            if c.refuse_questions:
                return Refusal(WOULD_ASK, f"spawning {plan.name} asks a person first: "
                                          f"{plan.up_words()}; this client asked to be refused instead")

            def ask() -> dict[str, Any]:
                detail = spawn_detail(plan, deck, self.devices)
                q = self.asked.ask(self, lambda qid: spawn_question(qid, deck, plan, detail, c.id))
                return {"verb": "spawn", "id": cmd.id, "question": q.id, "said": plan.up_words()}
            ask.asks = True     # type: ignore[attr-defined]
            return ask
        e.dry = True
        why = e.spawn(plan.landing, {}, splice=plan.splice)
        if why:
            return Refusal(REFUSED, why)

        def land() -> dict[str, Any]:
            e = self.spawn_edit(deck)
            why = graphview.land_spawn(e, self.devices, plan, {})
            if why:
                raise RuntimeError(why)
            return {"verb": "spawn", "id": cmd.id, "said": e.said,
                    "nodes": graphview.spawn_nodes(plan), "epoch": self.epoch_of(deck)}
        return land

    # ---- the selection ----

    def selection(self, cid: str) -> str | None:
        """The node client `cid` has selected, or None: what node mode and a
        language client's ``selected`` read, the holder's own."""
        c = self.clients.get(cid)
        return getattr(c, "selected", None) if c is not None else None

    def _select(self, c: Client, deck: Any, cmd: Command) -> Landing | Refusal:
        """A canvas node, as the edit layer names it (`render:acid.2`, `mod.3`,
        `lfo.1`); a frame node by its bare name (`acid.2`) is taken as its
        canvas id. One the patch does not hold, or a param's id (but a macro's,
        whose node has its knob's id), is refused."""
        nid = cmd.id or None
        gs = getattr(getattr(deck, "loaded_patch", None), "graph", None)
        spec = getattr(gs, "spec", None)
        if nid is not None and spec is not None and nid in graphview.frame_names(spec):
            nid = f"render:{nid}"
        if nid is not None and deck.reg.get(nid) is not None and not is_macro(nid):
            return Refusal(NO_NODE, f"{nid} is a param, not a node: select the node it is of")
        if nid is not None and spec is not None and not graphview.holds(
                spec, getattr(deck, "table", None), nid):
            return Refusal(NO_NODE, f"{nid} is not in the patch's graph")

        def land() -> dict[str, Any]:
            self._selects(c, deck, nid)
            return {"verb": "select", "id": nid}
        return land

    def _selects(self, c: Client, deck: Any, nid: str | None) -> None:
        if getattr(c, "selected", None) != nid:
            c.selected = nid
            self.watched.say({"kind": "selection", "by": c.id, "deck": self.words(deck), "node": nid})

    def _let_go(self) -> None:
        """A client's selection whose node its deck no longer holds is let go,
        said as any selection is; asked only when a deck's graph or table moved."""
        for c in list(self.clients.values()):
            nid = getattr(c, "selected", None)
            if nid is None:
                continue
            deck = self.deck_of(c)
            gs = getattr(getattr(deck, "loaded_patch", None), "graph", None)
            spec = getattr(gs, "spec", None)
            if spec is not None and not graphview.holds(spec, getattr(deck, "table", None), nid):
                self._selects(c, deck, None)

    # ---- undo and the graph ----

    def _undo(self, c: Client, deck: Any, cmd: Command) -> Landing | Refusal:
        which = cmd.args.get("stack", "deck")
        if which not in STACKS:
            return Refusal(BAD_VALUE, f"a stack is {' or '.join(STACKS)}, not {which!r}")
        stack = (getattr(deck, "undo", None) or undo.watching(deck.reg) if which == "deck"
                 else undo.meta_stack())
        where = self.words(deck) if which == "deck" else "the meta controller"
        if stack is None:
            return Refusal(NOTHING, f"{where} keeps no undo stack")
        back = cmd.verb == "undo"
        mine = c.role == PANEL
        if not mine:
            undo.look(stack)                        # a change the tick has not seen is on top
        steps, other = (stack.stack, stack.redos) if back else (stack.redos, stack.stack)
        top = steps[-1] if steps else None
        if top is None and not mine:
            return Refusal(NOTHING, f"nothing to {cmd.verb} on {where}")
        if top is not None and not mine and not str(top.label).startswith(f"{c.id}: "):
            what = (f"a change still being made ({top.label})" if top.label else
                    "a change still being made") if top is getattr(stack, "_open", None) else (
                    repr(top.label or "a change"))
            return Refusal(NOT_YOURS, f"the last step on {where} is {what}, "
                                      f"not one of {c.id}'s; a {c.role} {cmd.verb}s only its own")
        if top is not None and not mine and top is getattr(stack, "_kept", None):
            return Refusal(REFUSED, f"{top.label!r} is a gesture still held; end it, then {cmd.verb}")

        def land() -> dict[str, Any]:
            had = len(steps)
            ok = stack.undo() if back else stack.redo()
            # a stack takes the newest step with something to put back: one passed over
            # was not this client's to take, so what it took is put back
            if not mine and ok and len(steps) != had - 1:
                stack.redo() if back else stack.undo()
                raise RuntimeError(f"{getattr(top, 'label', '')!r} has nothing left to {cmd.verb}")
            took = other[-1] if ok and other else None
            return {"verb": cmd.verb, "stack": which, "step": took.label if took else None,
                    "done": bool(ok), "said": getattr(stack, "status", "")}
        return land

    def _graph(self, c: Client, deck: Any, cmd: Command) -> Landing | Refusal:
        """A graph verb through the edit layer, asked dry first (`Edit.dry`):
        its refusal in the edit layer's words, nothing changed. A role other
        than the panel's never reaches an output, All outputs or the canvas
        (the meta controller's), and a graph verb waits while a step is held
        on the deck: its own step must carry the section."""
        lp = getattr(deck, "loaded_patch", None)
        gs = getattr(lp, "graph", None)
        if gs is None:
            return Refusal(REFUSED, "no patch is loaded")
        if c.role != PANEL:
            ends = [cmd.id, str(cmd.args.get("from", ""))]
            for node in {n for name in ends for n in _nodes_named(name)}:
                if graphview.kind_of(node) in META_KINDS:
                    return Refusal(META, f"{node} is the meta controller's; a {c.role}'s command "
                                         "may not wire, unwire or delete it")
        stack = getattr(deck, "undo", None) or undo.watching(deck.reg)
        if stack is not None and stack.keeping:
            return Refusal(BUSY, f"a change is held on {self.words(deck)} (a drag, a chase); "
                                 "the graph's verbs wait until it is let go")

        def edit(dry: bool) -> Any:
            e = graphview.Edit(graph=gs)
            e.loaded_patch, e.dry, e.slots = lp, dry, slots
            return e

        if cmd.verb == "picture" and (why := outputs.check(
                gs.spec, deck.reg, cmd.id, cmd.args.get("show"),
                rgraph.bus_cuts_of(lp), rgraph.overlay_composites(lp))) is not None:
            return why
        slots = media.handle(self, deck, "outputs") or ()

        quads: tuple[Any, ...] = ()
        if cmd.verb == "crop":
            try:
                quads = cropquads.read(cmd.args["quads"])
            except ValueError as e:
                return Refusal(BAD_VALUE, str(e))

        def run(e: Any) -> str | None:
            if cmd.verb == "crop":
                return graphview.set_cloud_crop(e, cmd.id, quads)
            if cmd.verb == "picture":
                return graphview.set_picture(e, cmd.id, cmd.args["show"])
            if cmd.verb == "cloud_device":
                return graphview.set_cloud_device(e, cmd.id, cmd.args["device"])
            if cmd.verb == "switch_channels":
                return e.switch_channels(cmd.id)
            if cmd.verb == "wire":
                return e.wire(str(cmd.args["from"]), cmd.id)
            if cmd.verb == "unwire":
                return e.unwire(cmd.args.get("from", cmd.id), cmd.id if "from" in cmd.args else None)
            return e.drop_node(cmd.id)

        why = run(edit(True))
        if why:
            missing = (why.startswith("no node") or why.endswith((NOT_IN_GRAPH, NO_WIRE))
                       or why == graphview.CLOUD_NO_SUCH.format(cloud=cmd.id))
            return Refusal(NO_NODE if missing else REFUSED, why)

        def land() -> dict[str, Any]:
            e = edit(False)
            why = run(e)
            if why:
                raise RuntimeError(why)
            got = {"verb": cmd.verb, "id": cmd.id, "said": e.said, "epoch": self.epoch_of(deck)}
            if cmd.verb == "switch_channels":
                got["added"] = e.added
            return got
        return land


    def _group(self, deck: Any, cmd: Command) -> Landing | Refusal:
        """A group verb (`graphview.group_verb`) on the loaded patch's groups,
        asked dry first on a copy of them: its refusal in the edit layer's
        words, nothing changed. Its step is named in the edit layer's words
        ("ungroup pair") unless the batch names it, and waits while a step is
        held on the deck, as every graph verb's."""
        lp = getattr(deck, "loaded_patch", None)
        if getattr(lp, "graph", None) is None:
            return Refusal(REFUSED, "no patch is loaded")
        stack = getattr(deck, "undo", None) or undo.watching(deck.reg)
        if stack is not None and stack.keeping:
            return Refusal(BUSY, f"a change is held on {self.words(deck)} (a drag, a chase); "
                                 "the graph's verbs wait until it is let go")
        slots = media.handle(self, deck, "outputs") or ()

        def edit() -> Any:
            e = self.spawn_edit(deck)
            e.slots = slots
            return e

        steps: list[str] = []
        e = graphview.dry_groups(edit())
        e.push = steps.append
        got = graphview.group_verb(e, cmd.verb, cmd.id, cmd.args)
        if isinstance(got, str):
            missing = got.startswith(graphview.NO_GROUP.format(gid=""))
            return Refusal(NO_NODE if missing else REFUSED, got)

        def land() -> dict[str, Any]:
            e = edit()
            got = graphview.group_verb(e, cmd.verb, cmd.id, cmd.args)
            if isinstance(got, str):
                raise RuntimeError(got)  # noqa: TRY004 — a refusal in words, as every landing's
            return {"verb": cmd.verb, "id": cmd.id, "said": e.said, **got,
                    "epoch": self.epoch_of(deck)}
        land.label = steps[0] if steps else ""     # type: ignore[attr-defined]
        return land


def _watched(deck: Any, pid: str) -> bool:
    """Does undo keep `pid`'s base (`undo.watched`), or, for an alias, the
    base of the param it stands for? A panel setting or a trigger takes no
    step: a batch of them pushes none."""
    p = real(deck.reg, deck.reg.get(pid))
    return p is not None and undo.watched(p)


def _nodes_named(name: str) -> list[str]:
    """The nodes a graph verb's end `name` may reach, in every form the edit
    layer reads it (a section name, a canvas pin `rin:`/`rout:`/`render:`,
    a knob's pin), so a role check sees the node whichever form names it."""
    forms = [name]
    for pin in (graphview.knob_pin(name), name):
        got = graphview.spec_name(pin)[0] if pin else None
        if got:
            forms.append(got)
    return [f if graphview.kind_of(f) is not None else f.rpartition(".")[0] for f in forms]


def _kind(p: Param) -> str:
    return {Kind.CONTINUOUS: "continuous", Kind.ENUM: "a choice", Kind.TOGGLE: "on or off",
            Kind.TRIGGER: "a trigger", Kind.TEXT: "text"}[p.kind]


def _norm_arg(p: Param, u: Any, what: str) -> Refusal | None:
    if not finite(u) or not 0.0 <= u <= 1.0:
        return Refusal(BAD_VALUE, f"{p.id} takes {what} as a number from 0 to 1, not {u!r}")
    return None


def _moved(p: Param, now: float, read: float) -> bool:
    """Has `p`'s base moved from the norm a client `read`? A continuous param
    by more than a detent (the short way round on a wrapped range); a choice
    or a toggle by any detent at all."""
    steps = max(p.steps, 1)
    if p.kind is not Kind.CONTINUOUS:
        return round(now * steps) != round(read * steps)
    d = abs(now - read)
    d = min(d, 1.0 - d) if p.wrap else d
    return d > 1.0 / steps + 1e-9


def _set(p: Param, args: Any, deck: Any) -> Landing | Refusal:
    if p.kind is Kind.TRIGGER:
        return Refusal(KIND, f"{p.id} is a trigger: press it")
    if p.kind is Kind.TEXT:
        if "text" not in args or "if" in args:
            return Refusal(KIND, f"{p.id} is text: set it by text alone")
        words = args["text"]
        return lambda: (p.set(words), _result(p, deck))[1]
    if "text" in args:
        return Refusal(KIND, f"{p.id} is {_kind(p)}: set it by {NOT_KIND[p.kind]}")
    if "if" in args:
        if (why := _norm_arg(p, args["if"], "if")) is not None:
            return why
        now = p.norm
        if _moved(p, now, float(args["if"])):
            return Refusal(MOVED, f"{p.id} has moved since it was read: its base is {now:.3f} "
                                  f"({p.text()}), not {float(args['if']):.3f}; read it again")
    if "norm" in args:
        if (why := _norm_arg(p, args["norm"], "a norm")) is not None:
            return why
        u = float(args["norm"])
        if args.get("between") is True and p.kind is Kind.CONTINUOUS:
            return lambda: (p.set(p._value_of_norm(u)), _result(p, deck))[1]
        return lambda: (p.set_norm(u), _result(p, deck))[1]
    if "at" in args:
        if (why := _place(p, args["at"])) is not None:
            return why
        return lambda: (p.set(args["at"]), _result(p, deck))[1]
    if "value" in args:
        if p.kind is not Kind.CONTINUOUS:
            return Refusal(KIND, f"{p.id} is {_kind(p)}: set it by {NOT_KIND[p.kind]}")
        v = args["value"]
        if not finite(v):
            return Refusal(BAD_VALUE, f"{p.id} takes a value in its own units, not {v!r}")
        return lambda: (p.set_value(float(v)), _result(p, deck))[1]
    if "choice" in args:
        if p.kind is not Kind.ENUM:
            return Refusal(KIND, f"{p.id} is {_kind(p)}: set it by {NOT_KIND[p.kind]}")
        names = list(p.names)
        name = args["choice"]
        if name not in names:
            return Refusal(NO_CHOICE, f"{p.id} has no choice {name!r}: its choices are "
                                      f"{', '.join(map(str, names)) or 'none'}")
        i = names.index(name)
        return lambda: (p.set(i), _result(p, deck))[1]
    on = args["on"]
    if p.kind is not Kind.TOGGLE:
        return Refusal(KIND, f"{p.id} is {_kind(p)}: set it by {NOT_KIND[p.kind]}")
    if not isinstance(on, bool):
        return Refusal(BAD_VALUE, f"{p.id} takes on as true or false, not {on!r}")
    return lambda: (p.set(on), _result(p, deck))[1]


def _place(p: Param, i: Any) -> Refusal | None:
    if p.kind is not Kind.ENUM:
        return Refusal(KIND, f"{p.id} is {_kind(p)}: set it by {NOT_KIND[p.kind]}")
    if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(p.names):
        return Refusal(NO_CHOICE, f"{p.id} has {len(p.names)} choices, from 0: none at {i!r}")
    return None


def _keep_live(p: Param, args: Any) -> Landing | Refusal:
    keep = p.save_into if args.get("over") is True else p.held
    if keep is None:
        return Refusal(KIND, f"{p.id} keeps nothing in its choices")
    if (why := _place(p, args["at"])) is not None:
        return why
    return lambda: {"id": p.id, "done": keep(args["at"]) is not False}


def _nudge(p: Param, args: Any, deck: Any) -> Landing | Refusal:
    if p.kind is not Kind.CONTINUOUS:
        return Refusal(KIND, f"{p.id} is {_kind(p)}: a nudge moves only a continuous param; set it")
    if "norm" in args:
        d = args["norm"]
        if not finite(d) or not -1.0 <= d <= 1.0:
            return Refusal(BAD_VALUE, f"{p.id} takes a nudge as a norm from -1 to 1, not {d!r}")

        def by_norm() -> dict[str, Any]:
            u = p.norm + float(d)
            p.set(p._value_of_norm(u % 1.0 if p.wrap else min(max(u, 0.0), 1.0)))
            return _result(p, deck)
        return by_norm
    d = args["value"]
    if not finite(d):
        return Refusal(BAD_VALUE, f"{p.id} takes a nudge in its own units, not {d!r}")
    return lambda: (p.nudge(float(d)), _result(p, deck))[1]


def _target(p: Param, target: Any) -> Any:
    """What a ramp's target in `set`'s forms lands: the value `Param.set` is
    handed, as `set` would write it."""
    if "norm" in target:
        return p.value_at_norm(float(target["norm"]))
    if "value" in target:
        return p.value_in_range(float(target["value"]))
    if "choice" in target:
        return list(p.names).index(target["choice"])
    if "at" in target:
        return target["at"]
    return bool(target.get("on"))


def _json_value(p: Param) -> Any:
    v: Any = p.base
    if p.kind is Kind.TOGGLE:
        return bool(v)
    if p.kind is Kind.ENUM:
        return int(v)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v) if math.isfinite(v) else None
    return None


def _result(p: Param, deck: Any) -> dict[str, Any]:
    """What `p` landed on, in the three forms, and who owns it."""
    out: dict[str, Any] = {"id": p.id, "text": p.text()}
    if p.kind is not Kind.TRIGGER:
        out["norm"] = round(p.norm, 6)
        out["value"] = _json_value(p)
    if p.kind is Kind.CONTINUOUS:
        out["detent"] = p.position()
    elif p.kind is Kind.ENUM:
        names = list(p.names)
        i = int(_json_value(p))
        out["choice"] = names[i] if 0 <= i < len(names) else None
    table = getattr(deck, "table", None)
    b = (table.owner(p.id) or table.listener(p.id)) if table is not None else None
    if b is not None and getattr(deck, "router", None) is not None:
        out["owner"] = (f"{deck.router.describe(b)}: the base is {p.text()}; "
                        "the performer rides on it")
    return out


def _summary(batch: Batch) -> str:
    """The undo step's name for a batch with no label: what it set."""
    ids = list(dict.fromkeys(c.id for c in batch.commands))
    head = ", ".join(ids[:3])
    return f"{batch.commands[0].verb} {head}" + (f" and {len(ids) - 3} more" if len(ids) > 3 else "")
