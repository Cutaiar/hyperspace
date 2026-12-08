"""Patches — a group of nodes and its boundary, as data.

A **patch** is a loadable patch fragment with a boundary: the nodes of a region of
the GRAPH page, their values, the wires among them, the routes, desk rows,
modifiers, voices and macro subscribers among them — and every cable that
crosses the region's edge. Its file is ``<library>/patches/<slug>.json``,
``hyperspace.patch/6``, in the loadable patch's own keys plus one, ``ports``::

    {"schema": "hyperspace.patch/16", "name": "acid wash", "note": "…",
     "nodes":  [{"kind": "effect", "file": "acid"}, {"kind": "delay"}, …],
     "wires":  [{"from": "acid.1", "to": "wobble.1.image"}, …],
     "values": {"acid.1.speed": 0.4, …},
     "modifiers": [{"id": "mod.1", "kind": "smooth", "in": ["hand:right.y"], …}],
     "routes": [{"source": "mod:1", "target": "wobble.1.amount", "op": "push", …}],
     "desk":   [{"source": "cc:0:48", "target": "acid.1.speed", "op": "abs", …}],
     "macros": {}, "lfos": [], "envs": [],
     "ports":  [{"id": "in", "type": "image", "to": "acid.1.image", "was": "scene"},
                {"id": "out", "type": "image", "from": "delay", "was": "output.all.image"}],
     "layout": {"render:acid.1": [0, 0], …}}

Its ids are its own, the lowest as if it were alone (`acid.1`, `mod.1`,
`lfo.1`; an envelope from 6, the lane envelopes 1–5 being every loadable patch's;
a macro keeps its number, there are eight); its layout is relative to its
own origin. ``ports`` holds only the picture / geometry / mask cables that
cross the edge (an inlet's ``was`` the source it came from, an outlet's
the port it went into). **The rest of the boundary is classified at read,
not stored twice** (`read`):

- a **control row** — a route or desk row whose source is not the patch's own
  (anything but a ``mod:`` / ``lfo:`` / ``env:`` lane of an id it holds,
  or a macro it holds): a knob, a hand axis, an audio band, a pad stick,
  an OSC fader — kept verbatim, the absolute address it is;
- a **host port** — every ``ports`` entry, and, derived from the rows: a
  route from a patch lane onto a param the patch does not hold, a route
  from a lane of the host's (a ``lfo:0`` of an LFO the patch does not
  hold) onto one it does, a member macro's base subscriber onto a host
  param, a modifier input read from a host lane.

A patch **drives** a host param through a port, it never
**sets** one — ``values`` holds only its members' params.

Four functions: `check` (the refusals in words), `read` (the fragment and
its boundary), `lift` (cut a patch out of a loaded patch's parts: the
pure half of *save as patch*) and `spawn` (what landing it in another
loadable patch would add: the pure half of *spawn*, landed through the
GRAPH page's doors as one undo step). A leaf: pure data in, pure
data out — it imports `graph`'s names and helpers, `routing`'s `Binding`
and scheme split and the modifiers' id rule, and nothing of the app.
`library` imports it (for `check`), never the reverse.

**One format**: a patch, a group and a loadable patch are one document
format (`reading_of`). A *loadable patch* is a patch that fills the whole frame — no
``ports``, every part replaced when it opens (``hyperspace.loadable/15``);
a *group* is a patch not yet saved (its members and its boundary pins:
`groupable` is the canvas's rule, `select` the save's); a *patch* is
``hyperspace.patch/6``, with the optional ``group`` key: a **patch of one
param group**
(``{"group": "transform", "values": {…}}``, no canvas part) is what a module
loadable patch was, kept under ``<library>/patches/<group>/`` and opened from that
group's strip as a spawn that replaces the group's values (`spawn`'s
`Landing.replaces`). Every fragment comes in through `forward`, which
reads the current schema only: an older patch or a ``hyperspace.preset/1``
module preset is refused in words naming tools/migrate_library.py, whose
ladder (`tools/migration/fragments.py`) lifts it.

**Frame kinds**: a patch holds any render node a loadable patch file
holds but the meta controller's own — the scene, a camera, the shape,
the pattern, a hands node, its layer and
its guide as well as what `MAY_HOLD` always named — so a "dream + fx +
composite" patch exists (the dream is an effect, renamed as
any is; a second is said by its hook as it runs). The file's keys are the
same as ever; an older build's `check` refuses such a file in words. A patch owns of a
frame kind only that kind's params (`_param_rows`); an id-rule node's
params, the shape's among them, and any keyed node's black is clear, are
read off their ids (`graph.node_owner`). What can be made
twice is renamed as ever (`hands.1` lands as `hands.2` where the host has
`hands.1`, `switch.1` as `switch.2`, `shape.1` as `shape.2`). Nothing is
replaced: every kind a host can hold a second of is numbered instead.

**Analyzer nodes** (`graph.AnalyzerAt`): a member by its analyzer id, on the
canvas as ``analyzer:<id>``, owning its params ``band.<id>.*`` and its lanes
``lane@<id>:<i>`` — so a row from its lane onto a host param is an outlet, and
a host's analyzer lane onto it a control row. It is a node of the patch, never
a device member: a spawn lands it in the section, under a free id when the
host holds one of its id.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import Any

from . import envelope as envmod
from . import graph as G
from . import lfo as lfomod
from . import modbank
from . import modifiers as modmod
from . import schema as schemawords
from .groupwords import group_word
from .media import ids as media_ids
from .routing import Binding, Macro, base_scheme, is_continuous, is_macro, meta_refusal
from .routing_sources import nsew

KIND = "hyperspace.patch"
# `/16` is what every save writes and the one version a load reads: a `/15`
# still names an effect's first picture by its node (`acid.1`, `acid.1.image`)
# and not its slot 1 (`acid.1.slot.1`), a placed node's turn `yaw` and `pitch`
# and a cloud's place `pan.*` (a route's ends, a value), a `/14`
# still names the analyzer the engine ran itself by bare ids (`lane:3`,
# `band.2.atk`, `master.gain`), a `/13` still names an output's picture mute `output.<n>.scene` (a route's `scale`), a `/12`
# still names a hand mask's camera choice `handmask.<n>.eye`, an `/11`
# still holds the copies on the shape and the clouds (`view.instances`,
# `cloud.<n>.inst_*`) and no instancing node, a `/10` still holds a scene's
# eye (`eye.2.fov`) and no camera node, a `/9` names
# the faces pattern `pattern`, an `/8`
# still names the shape `shape` and its params under `view`, `rot`,
# `camera` and `fx` (`view.bright`, `camera.zoom`), a `/7`
# names a first hands node bare (`hands`) and its params and a
# channel's under `ghost` and `media`, a `/6` a first effect node bare, a
# `/5` a first node of an id-rule kind (`switch`), a `/4` could hold a
# backdrop, and a `/3` the retired Hue cycle, look-back or dream, so each
# is lifted by tools/migrate_library.py (`tools/migration/fragments.py`),
# as is every older patch and module preset
VERSION = 16
SCHEMA = f"{KIND}/{VERSION}"
READS = (VERSION,)
# a module preset — `hyperspace.preset/1` with a `group`: refused, in
# words naming the tool, never written
MODULE_KIND, MODULE_VERSION = "hyperspace.preset", 1
# a whole loadable patch's kind since `/11` (`schema.LOADABLE_KIND`, restated)
LOADABLE_KIND = "hyperspace.loadable"
# the key that makes a patch one param group's, its value the
# registry group (``"transform"``; a `dream` one is retired, left on
# disk and never opened — `RETIRED_GROUPS`). Such a patch holds `values` — and, for a
# group that lays out its own params (the analyzer's bands, `Library.extra`),
# that group's `layout`: a group patch has no canvas, so the key is the
# group's — and nothing of the canvas, the rows or the voices
GROUP_KEY = "group"
GROUP_KEYS = ("schema", "name", "note", GROUP_KEY, "values", "layout", "units")
# the one document format's three readings (`reading_of`)
LOADABLE_READING, PATCH_READING, GROUP_READING = "loadable", "patch", "group"
NEWER_WORDS = "{schema} is newer than this build ({newest})"
OLDER_WORDS = ("{schema} is older than the one patch schema this build reads ({newest}): "
               f"run {schemawords.MIGRATE_TOOL}. The file is untouched")
NOT_FRAGMENT_WORDS = "schema {schema!r} is not a {kind}"
GROUP_EMPTY_WORDS = "group is {value!r}: the key names no param group"
GROUP_ONLY_WORDS = ("{key}: a patch of one group ({group}) holds values only — no canvas, "
                    "rows or voices")
# the marker that a patch's depths are measured along the effect tapers,
# as a loadable patch's `units` is — `params.UNITS_KEY`, `DEPTH_UNIT`
# and `DEPTH_TAPER`, spelled here a second time because this module is a
# leaf (tests/library/test_lift_and_spawn.py holds the two spellings equal). A file
# without it is the migration tool's to convert (tools/migration/retaper.py):
# `read` and `spawn` are pure
UNITS_KEY = "units"
UNITS = {"fx.depth": "taper"}
# the file's keys, in the order a lift writes them
KEYS = ("schema", "name", "note", "nodes", "wires", "values", "modifiers", "routes", "desk",
        "macros", "lfos", "envs", "ports", "layout", UNITS_KEY)
# a fragment's members keyed (black is clear) — the loadable patch's
# graph `"keys"` cut to the members, written last and only when one is (so not
# among `KEYS`, the keys every fragment writes, in order)
KEYED = "keys"
# a fragment's member channels' bins — the loadable patch's `media` section
# (`loadable.MEDIA_KEY`) cut to the members, `{"channels": {"a": [...]}}`,
# written only when a member's bin holds anything; a bin is sixteen ids at
# most (`media.channels.BIN`, restated: a leaf)
MEDIA = "media"
BIN = 16
# a fragment's device members: entries of the environment's device list
# (``{"role", "kind", …}``, as `devices.json` holds them), written only when
# it has any. A spawn lands them in the environment, never in the patch
# (`Landing.devices`, `device_plan`): an interface and its analyzers
DEVICES = "devices"
# the device kinds a group may carry (restated: a leaf): an interface and its
# analyzers, entries that stand alone. A controller's entry is each Mac's
# (pinned joysticks, ports, who holds it) and is adopted from the tray instead
DEVICE_KINDS = ("audio-in", "analyzer")
# (a patch of one group's keys are `GROUP_KEYS`: `check` reads it apart)

# what a patch may hold of the render graph: the kinds a loadable patch's section
# declares (`graph.wire_node_kind(…)`), and the
# frame's too. Not here: the meta controller's (`FIXTURE_KINDS`), and
# what is a name but no node of a wired frame (`fx`, `frame`)
MAY_HOLD = ("effect", "composite", "switch", "delay", "resize", "matte", "cut",
            "segment", "hands", "layer", "guide", "scene", "shape", "pattern",
            "cloud", "handmask", "bodymask", "channel", "camera", "instances")
# the modulation banks a patch carries voices of, and the canvas ids
LFO, ENV, MOD, MACRO = "lfo", "env", modmod.SCHEME, "macro"
# an analyzer node (`graph.AnalyzerAt`): a member by its analyzer id, its canvas
# id ``analyzer:<id>``; it owns its params ``band.<id>.*`` and its lanes
# ``lane@<id>:<i>``. A member like any node, landed in the patch, never in the
# environment's device list
ANALYZER = G.ANALYZER_KIND
ANALYZER_CANVAS = f"{ANALYZER}:"
VOICES = (LFO, ENV)
# the sequencer's lane envelopes (`envelope.LANE_ENVS`): every loadable patch's, so a
# patch never carries one by identity — its envelopes are 6 and up
LANE_ENVS = envmod.LANE_ENVS
FIRST_ENV = max(LANE_ENVS) + 1
MACROS = 8                     # macro.1 … macro.8, the meta controller's eight knobs
# the control-side sources one control drives one param from (the Learn rule:
# "one axis, one param") — a patch row on one of these that
# the host already sends somewhere else is a conflict (the conflict sheet). A desk
# control is judged by `Binding.overlaps` instead; every other scheme (an
# audio band, an LFO, an OSC fader) may drive any number of params
ONE_OWNER = ("hand", "axis")

# the refusals' words: name the thing and why
WINDOW_WORDS = "{name} is the meta controller's window; left out — a patch's picture leaves by a port"
FIXTURE_WORDS = "{name} is the meta controller's; left out"
NO_LETTER_WORDS = ("{name} not spawned: this loadable patch has a channel at every letter — "
                   "delete one first; nothing landed")
NOT_HELD_WORDS = "{name} is no node a patch holds; left out"
SEQ_WORDS = "the sequencer is the look's one, never a patch's; left out"
LANE_ENV_WORDS = ("{name} is a sequencer lane's envelope; left out (a patch's envelope "
                  "spawns as {first} or more)")
NO_NODE_WORDS = "{name}: no such node; left out"
# (at a save only: a file an older build saved with a layer alone still reads)
LAYER_WORDS = "{name} draws {of}: take {of} with it; left out"
HOST_MACRO_WORDS = ("{mid} is not in the patch: its subscriber on {pid} stays the loadable patch's "
                    "(take {mid} with it)")
NO_MACRO_NOTE = "{mid}: no free macro — its subscribers not spawned"
NO_VOICE_NOTE = "{vid}: {why} — not spawned, nor its routes"
NO_INPUT_NOTE = "{mid}: its input {k} read {vid}, which did not spawn — left empty"
CROSSES_WORDS = "wire {wire} crosses the edge: a port says it"
# a copy entry in a `/3` (a `/2`'s is moved by the ladder, `_slots_step`)
COPY_GONE_WORDS = ("{name} is gone: an effect draws on another picture by a slot "
                   "of its own; left out")
# a node entry of a kind that is no node a section declares but names a
# thing a patch may not hold (`check`): said as that thing
_KIND_WORDS = {"output": WINDOW_WORDS, "copy": COPY_GONE_WORDS}


def slug(name: str) -> str:
    """A patch's file stem from its name — `library.slug`'s rule, restated
    (library imports this module, not the reverse; the tests hold the two
    equal)."""
    s = re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")
    return s or "untitled"


# ---------------------------------------------------------------- one format

def _schema(doc: Mapping) -> tuple[str, int | None]:
    """A document's schema as (kind, version); version None when the
    string is no ``<kind>/<n>``."""
    schema = doc.get("schema") if isinstance(doc, Mapping) else None
    if not isinstance(schema, str):
        return "", None
    k, _, v = schema.rpartition("/")
    return k, int(v) if v.isdigit() else None


def forward(doc: Mapping) -> dict:
    """A fragment (a patch, or a patch of one group) as this build reads
    it: a ``patch/6``, a copy — the input is never changed. Anything else is
    a ValueError, in words: an older patch or a module preset names the tool
    that lifts it (`schema.old_words`), a newer one says so, and a whole
    loadable patch is no fragment."""
    kind, version = _schema(doc)
    got = doc.get("schema") if isinstance(doc, Mapping) else None
    if kind == KIND and version == VERSION:
        return dict(doc)
    if kind == KIND and version is not None and version > VERSION:
        raise ValueError(NEWER_WORDS.format(schema=got, newest=SCHEMA))
    if (kind == KIND and version is not None) or (
            kind == MODULE_KIND and version == MODULE_VERSION):
        raise ValueError(OLDER_WORDS.format(schema=got, newest=SCHEMA))
    if kind == MODULE_KIND and version is not None and version > MODULE_VERSION and isinstance(
            doc.get(GROUP_KEY), str):
        # (one group's values under a later module schema: a newer build's)
        raise ValueError(NEWER_WORDS.format(schema=got, newest=SCHEMA))
    raise ValueError(NOT_FRAGMENT_WORDS.format(schema=got, kind=KIND))


def reading_of(doc: Mapping) -> str:
    """Which reading of the one document format `doc` is:
    `LOADABLE_READING` — a whole loadable patch, a patch that fills the frame (no
    ports, its parts replace the open loadable patch's when it opens); `GROUP_READING`
    — a patch of one param group (its `group` key: what a module preset
    was; it replaces that group's values); `PATCH_READING` — a fragment of
    the canvas with its boundary, spawned into the open loadable patch under fresh
    ids. By the schema's kind, then the `group` key — its presence, as
    `check` reads it (a `group` that is empty or not text is
    still a group patch's key, and `check` refuses it in one line,
    `GROUP_EMPTY_WORDS`)."""
    kind, version = _schema(doc)
    if kind == LOADABLE_KIND or (
            kind == MODULE_KIND and version is not None and version > MODULE_VERSION):
        return LOADABLE_READING
    if GROUP_KEY in doc:
        return GROUP_READING
    return PATCH_READING


def names_group(doc: Mapping) -> bool:
    """Does `doc` name a param group: a `group` key that is non-empty text?"""
    return isinstance(doc.get(GROUP_KEY), str) and bool(doc.get(GROUP_KEY))


def group_doc(group: str, name: str, values: Mapping[str, Any], *, note: str = "",
              extra: Mapping[str, Any] | None = None) -> dict:
    """A patch of one param group (what a module preset was):
    ``{"schema": "hyperspace.patch/6", "name", ["note",] "group", "values",
    …extra}`` — `extra` the group's own keys beside the values (the
    analyzer's `layout`, the camera's `units`)."""
    doc: dict[str, Any] = {"schema": SCHEMA, "name": name}
    if note:
        doc["note"] = note
    doc[GROUP_KEY] = group
    doc["values"] = dict(values)
    doc.update(extra or {})
    return doc


def _check_group(doc: Mapping) -> list[str]:
    """`check` for a patch of one group: its keys (`GROUP_KEYS`), a group
    named, values a map. Which ids are the group's is the registry's
    (`Library.resolved` lands only those): not asked here."""
    if not names_group(doc):            # one line, whatever else the file holds
        return [GROUP_EMPTY_WORDS.format(value=doc.get(GROUP_KEY))]
    out: list[str] = []
    group = doc[GROUP_KEY]
    for key in sorted(set(doc) - set(GROUP_KEYS)):
        out.append(GROUP_ONLY_WORDS.format(key=key, group=group_word(group)))
    if not isinstance(doc.get("values", {}), dict):
        out.append("values is not a map")
    if not isinstance(doc.get("name", ""), str) or not isinstance(doc.get("note", ""), str):
        out.append("name and note are text")
    return out


# ---------------------------------------------------------------- names

def _kind(name: str) -> str | None:
    """A render node name's kind as the GRAPH page reads it
    (`graphview.kind_of`, restated): a wired frame's kinds, All outputs as
    an output (a cloud and a camera are wired kinds)."""
    if not isinstance(name, str):
        return None
    if name == G.ALL_OUTPUTS:
        return "output"
    return G.wire_node_kind(name)


def _node_of(src: str) -> str:
    """A wire's end → the node it is drawn on (a pin is its node:
    `segment.2.fg` → `segment.2`, `scene.depth` → `scene`; an
    effect's slot its effect, `acid.1.slot.2` → `acid.1`)."""
    return G.pin_node(src) or G.effect_of(src)


def _family(name: str) -> tuple[str, int, str]:
    """A render node name → (its base, its instance, a suffix): `acid.2` →
    ("acid", 2, ""), `hands.3.layer` → ("hands", 3, ".layer"). The base and
    instance are what a rename moves — a hands node, its layer and its
    guide move together; an effect's slot moves with its effect,
    `acid.1.slot.2` → ("acid", 1, ".slot.2")."""
    kind = _kind(name)
    if kind == "slot":
        effect, k = G.slot_parts(name)
        base, n, _ = _family(effect)
        return base, n, f".{G.SLOT_WORD}.{k}"
    if kind in ("layer", "guide"):
        base, n = G.split_instance(G.hands_of(name))
        return base, n, f".{kind}"
    if kind == "channel":                       # its letter's place: `channel.b` → 2
        return CHANNEL, G.MEDIA_CHANNELS.index(_letter(name)) + 1, ""
    head, _, tail = name.partition(".")
    if tail.isdecimal():
        return head, int(tail), ""
    return name, 1, ""


def _join(base: str, n: int, suffix: str = "") -> str:
    if base == CHANNEL:
        return G.channel_name(G.MEDIA_CHANNELS[n - 1]) + suffix
    if base in (*G.ID_RULE_KINDS, G.HANDS_KIND) or _kind(G.node_name(base, 1)) == "effect":
        return G.node_name(base, n) + suffix
    return (base if n == 1 else f"{base}.{n}") + suffix


CHANNEL = "channel"     # a media channel's family: its instance is its letter's place


def _letter(name: str) -> str:
    """A channel node's letter (`channel.b` → "b"); the first for a name that
    is no channel's, which no caller passes."""
    return G.channel_letter(name) or G.MEDIA_CHANNELS[0]


def held_words(name: str) -> str | None:
    """Why render node `name` may not be in a patch, in words — None when
    it may (`MAY_HOLD`, the frame's kinds too)."""
    kind = _kind(name)
    if kind == "output":
        return WINDOW_WORDS.format(name=name)
    if kind not in MAY_HOLD:
        return NOT_HELD_WORDS.format(name=name) if kind is not None else (
            NO_NODE_WORDS.format(name=name))
    return None


def entry_name(e: Mapping) -> str | None:
    """A graph section's node entry → the node's name (`{"kind": "effect",
    "file": "acid", "instance": 2}` → `acid.2`), or None for one that names
    nothing this build reads."""
    kind, n = e.get("kind"), e.get("instance", 1)
    if not isinstance(kind, str) or not isinstance(n, int) or isinstance(n, bool) or n < 1:
        return None
    if kind == ANALYZER:                # (no render node: `_Members.analyzers`)
        return None
    if kind == "effect":
        f = e.get("file")
        return G.instance_name(f, n) if isinstance(f, str) and f else None
    if kind == "hands":
        return G.wired_hands_name(n)
    if kind == "layer":
        return G.wired_layer_name(n)
    if kind == "guide":
        return G.wired_guide_name(n)
    if kind == CHANNEL:
        c = e.get(G.CHANNEL_KEY, G.MEDIA_CHANNELS[0])
        return G.channel_name(c) if isinstance(c, str) and len(c) == 1 \
            and c in G.MEDIA_CHANNELS else None
    return _join(kind, n)


def _entry_for(name: str) -> dict:
    """The minimal entry declaring render node `name` (an effect named only
    by its wires, a layer named only by a wire)."""
    kind = _kind(name)
    base, n, _ = _family(name)
    if kind == "effect":
        return {"kind": "effect", "file": base, **({"instance": n} if n != 1 else {})}
    if kind == CHANNEL:
        return G.ChannelAt(_letter(name)).to_json()
    return {"kind": kind, **({"instance": n} if n != 1 else {})}


def spec_names(spec: G.GraphSpec | None) -> frozenset[str]:
    """Every render node a loaded section has: its entries' and its wires'
    ends (a pin as its node)."""
    if spec is None:
        return frozenset()
    out = {name for e in spec.to_json().get("nodes", []) if (name := entry_name(e))}
    for w in spec.all_wires():
        out.add(_node_of(w.src))
        out.add(_node_of(w.node))
    out.discard(G.GROUND)
    return frozenset(out)


def _voice(cid: str) -> tuple[str, int] | None:
    """`lfo.3` → ("lfo", 3), `env.7` → ("env", 7), `mod.2` → ("mod", 2),
    `macro.4` → ("macro", 4); None for any other canvas id."""
    head, dot, n = cid.partition(".")
    if dot and n.isdecimal() and str(int(n)) == n and int(n) >= 1:
        if head in (LFO, ENV, MOD):
            return head, int(n)
        if head == MACRO and int(n) <= MACROS:
            return head, int(n)
    return None


def _lane(addr: str) -> tuple[str, int] | None:
    """A source address that is a modulation lane → (its bank or ``mod``,
    the voice id it is): ``lfo:0`` → ("lfo", 1), ``env:6`` → ("env", 7),
    ``mod:3`` → ("mod", 3). None for any other source (a meta controller's)."""
    if not isinstance(addr, str):
        return None
    head, _, tail = addr.partition(":")
    if head not in (LFO, ENV, MOD) or not tail.isdecimal():
        return None
    i = int(tail)
    if head == MOD:
        return (MOD, i) if i >= 1 else None
    return head, i + 1


def _lane_of(scheme: str, n: int) -> str:
    """The lane address of voice `n` of `scheme` (``lfo`` 1 → ``lfo:0``,
    ``mod`` 3 → ``mod:3``)."""
    return f"{scheme}:{n if scheme == MOD else n - 1}"


def analyzer_canvas(ident: str) -> str:
    """Analyzer node `ident`'s GRAPH canvas id: ``analyzer:bass``."""
    return f"{ANALYZER_CANVAS}{ident}"


def analyzer_of_param(pid: Any) -> str | None:
    """The analyzer whose own param `pid` is (``band.bass.0.atk`` → ``bass``),
    or None (`params.analyzer_id_of`'s rule, restated: an id never decimal and
    never one of the desk's words)."""
    if not isinstance(pid, str):
        return None
    head, _, rest = pid.partition(".")
    ident, dot, tail = rest.partition(".")
    if head != "band" or not dot or not tail or G.analyzer_id_refusal(ident) is not None:
        return None
    return ident


def analyzer_of_lane(addr: Any) -> str | None:
    """The analyzer whose lane `addr` is (``lane@bass:0`` → ``bass``), or None."""
    if not isinstance(addr, str):
        return None
    head, at, rest = addr.partition("@")
    ident = rest.partition(":")[0]
    return ident if head == "lane" and at and ident else None


def _analyzer_entries(entries: Iterable[Any]) -> list[Mapping]:
    return [e for e in entries if isinstance(e, Mapping) and e.get("kind") == ANALYZER]


# ---------------------------------------------------------------- the members

@dataclass(frozen=True)
class _Members:
    """A patch's members by kind: its render node names, and its modifier,
    LFO, envelope and macro numbers."""

    render: tuple[str, ...] = ()
    mods: tuple[int, ...] = ()
    lfos: tuple[int, ...] = ()
    envs: tuple[int, ...] = ()
    macros: tuple[int, ...] = ()
    # the analyzer nodes, by id
    analyzers: tuple[str, ...] = ()

    def ids(self, scheme: str) -> tuple[int, ...]:
        return {MOD: self.mods, LFO: self.lfos, ENV: self.envs, MACRO: self.macros}[scheme]

    @cached_property
    def param_rows(self) -> tuple[_ParamRow, ...]:
        """Which params the members own beside those read off the id
        (`_owner`): each ``(prefix, member, keys)`` (`lfo.3` `lfo.3`'s)."""
        out: list[_ParamRow] = []
        for name in self.render:
            # (an id-rule node's and an effect's are read off the id)
            if G.node_number(name) is None and _kind(name) not in ("effect", "slot"):
                out += [(pre, name, keys) for pre, keys in _param_rows(name)]
        for scheme in (MOD, LFO, ENV):
            for n in self.ids(scheme):
                out.append((f"{scheme}.{n}", f"{scheme}.{n}", _any_key))
        return tuple(out)

    def owns(self, pid: Any) -> bool:
        if analyzer_of_param(pid) in self.analyzers:
            return True
        node = G.node_owner(pid)
        if node is not None:                     # read off the id (a slot's: its effect's)
            return _node_of(node) in self.render
        return _owner(pid, self.param_rows, self.macros) is not None

    def own_lane(self, addr: Any) -> bool:
        if analyzer_of_lane(addr) in self.analyzers:
            return True
        hit = _lane(addr)
        return hit is not None and hit[1] in self.ids(hit[0])

    def canvas(self) -> list[str]:
        """The members as GRAPH canvas ids, in drawing order."""
        return ([f"render:{n}" for n in self.render]
                + [f"{MOD}.{n}" for n in self.mods] + [f"{LFO}.{n}" for n in self.lfos]
                + [f"{ENV}.{n}" for n in self.envs] + [f"{MACRO}.{n}" for n in self.macros]
                + [analyzer_canvas(a) for a in self.analyzers])


# one member's claim on some params: its id prefix, the member, which keys
# after the prefix
_ParamRow = tuple[str, str, Callable[[str], bool]]


def _any_key(_key: str) -> bool:
    return True


# DEBT: canvas-and-output-ownership-tables
def _param_rows(name: str) -> list[tuple[str, Callable[[str], bool]]]:
    """Render node `name`'s params as ``(prefix, keys)`` — what is its to
    carry and to rename — for a kind not under the id rule (an id-rule
    node's and an effect's params, and any keyed node's black is clear, are
    read off their ids: `graph.node_owner`; the shape's `shape.1.*`, the
    faces pattern's, a camera's and an instancing node's too). The canvas's
    owners where a frame kind's params are not under its own name
    (`graphview.OWNERS`, the app's, so restated here;
    tests/library/test_lift_and_spawn.py holds the two equal): none of a
    frame kind's. A scene has none: what it is seen through is the camera
    wired into it, what it draws the geometry wired into it."""
    kind = _kind(name)
    if kind == "scene":
        return []
    return [(G.param_prefix(name), _any_key)]


def _owning_row(pid: str, rows: Iterable[_ParamRow]) -> _ParamRow | None:
    """The row `pid` falls under, the longest prefix. A prefix owns
    ``<prefix>.<key>`` unless the key's first part is a number —
    ``lfo.2.rate`` is lfo.2's, never a first's."""
    best = None
    for row in rows:
        pre, _who, keys = row
        if pid.startswith(pre + ".") and (best is None or len(pre) > len(best[0])):
            rest = pid[len(pre) + 1:]
            if rest and not rest.split(".", 1)[0].isdecimal() and keys(rest):
                best = row
    return best


def _owner(pid: Any, rows: Iterable[_ParamRow], macros: Iterable[int]) -> str | None:
    """The member whose param `pid` is, or None."""
    if not isinstance(pid, str):
        return None
    if is_macro(pid) and int(pid.partition(".")[2]) in set(macros):
        return pid
    row = _owning_row(pid, rows)
    return row[1] if row is not None else None


def _members_of(doc: Mapping) -> _Members:
    render = []
    for e in doc.get("nodes") or ():
        if isinstance(e, Mapping) and (name := entry_name(e)) is not None:
            render.append(name)
    mods = [modmod.number(m.get("id")) for m in doc.get("modifiers") or ()
            if isinstance(m, Mapping)]
    macros = [int(k.partition(".")[2]) for k in (doc.get("macros") or {})
              if isinstance(k, str) and is_macro(k)]
    analyzers = [e["id"] for e in _analyzer_entries(doc.get("nodes") or ())
                 if G.analyzer_id_refusal(e.get("id")) is None]
    return _Members(tuple(render), tuple(n for n in mods if n),
                    tuple(_ints(doc.get("lfos"))), tuple(_ints(doc.get("envs"))),
                    tuple(sorted(n for n in macros if 1 <= n <= MACROS)),
                    tuple(dict.fromkeys(analyzers)))


def _ints(value: Any) -> list[int]:
    return [v for v in (value or ()) if isinstance(v, int) and not isinstance(v, bool)]


# ---------------------------------------------------------------- renaming

@dataclass
class _Renamer:
    """One rename of a patch's ids: render families ``(base, n) → n'`` and
    each bank's ``n → n'`` (a macro's ``N → N'``). Anything not a member is
    left as it is."""

    members: _Members
    render: dict[tuple[str, int], int] = field(default_factory=dict)
    voices: dict[str, dict[int, int]] = field(default_factory=dict)
    gone: dict[str, set[int]] = field(default_factory=dict)    # members that did not spawn
    analyzers: dict[str, str] = field(default_factory=dict)    # an analyzer node's id → its new

    def __post_init__(self) -> None:
        self._rows = self.members.param_rows
        self._families = {_family(name)[:2] for name in self.members.render}

    # names
    def name(self, name: str) -> str:
        """A render name renamed when it is a member's (a member hands' layer
        and guide with it); any other as it is."""
        base, n, suffix = _family(name)
        if (base, n) not in self._families:
            return name
        return _join(base, self.render.get((base, n), n), suffix)

    def src(self, src: str) -> str:
        node = _node_of(src)
        if node == src:
            return self.name(src)
        return self.name(node) + src[len(node):]

    def dst(self, dst: str) -> str:
        node, _, port = dst.rpartition(".")
        return f"{self.name(node)}.{port}"

    def voice(self, scheme: str, n: int) -> int:
        return self.voices.get(scheme, {}).get(n, n)

    def analyzer(self, ident: str) -> str:
        return self.analyzers.get(ident, ident) if ident in self.members.analyzers else ident

    def lane(self, addr: Any) -> Any:
        """A member's lane renamed; a lane of a member that did not spawn
        (`gone`: a full bank) resolves to nothing — None, never its old
        number, which would read the host's voice of that id."""
        aid = analyzer_of_lane(addr)
        if aid is not None and aid in self.members.analyzers:
            return addr.replace(f"lane@{aid}", f"lane@{self.analyzer(aid)}", 1)
        hit = _lane(addr)
        if hit is None or hit[1] not in self.members.ids(hit[0]):
            return addr
        if hit[1] in self.gone.get(hit[0], ()):
            return None
        return _lane_of(hit[0], self.voice(*hit))

    def param(self, pid: Any) -> Any:
        if not isinstance(pid, str):
            return pid
        aid = analyzer_of_param(pid)
        if aid is not None and aid in self.members.analyzers:
            return f"band.{self.analyzer(aid)}" + pid[len(f"band.{aid}"):]
        if is_macro(pid):
            n = int(pid.partition(".")[2])
            return f"{MACRO}.{self.voice(MACRO, n)}" if n in self.members.macros else pid
        node = G.node_owner(pid)
        if node is not None:                     # read off the id: its node's, renamed
            return self.src(node) + pid[len(node):] \
                if _node_of(node) in self.members.render else pid
        row = _owning_row(pid, self._rows)
        if row is None:
            return pid
        pre, who, _keys = row
        vo = _voice(who)
        if vo is not None:
            return f"{vo[0]}.{self.voice(*vo)}" + pid[len(pre):]
        moved = self.name(who)
        # (a member that keeps its name keeps its ids)
        if moved == who:
            return pid
        return G.param_prefix(moved) + pid[len(pre):]

    def canvas(self, cid: str) -> str:
        if cid.startswith(ANALYZER_CANVAS):
            return analyzer_canvas(self.analyzer(cid[len(ANALYZER_CANVAS):]))
        if cid.startswith("render:"):
            return "render:" + self.name(cid[len("render:"):])
        vo = _voice(cid)
        return cid if vo is None else f"{vo[0]}.{self.voice(*vo)}"

    # documents
    def entry(self, e: Mapping) -> dict:
        out = dict(e)
        if out.get("kind") == ANALYZER:
            if isinstance(out.get("id"), str):
                out["id"] = self.analyzer(out["id"])
            return out
        name = entry_name(e)
        if name is not None and _kind(name) == CHANNEL:
            out[G.CHANNEL_KEY] = G.channel_letter(self.name(name))
        elif name is not None:
            n = _family(self.name(name))[1]
            out.pop("instance", None)
            if n != 1:
                out["instance"] = n
        return out

    def wire(self, w: Mapping) -> dict:
        # (a wire's other keys — a knob's field's depth — kept)
        return {**w, "from": self.src(w["from"]), "to": self.dst(w["to"])}

    def row(self, r: Mapping) -> dict:
        out = dict(r)
        out["source"] = self.lane(out.get("source"))
        out["target"] = self.param(out.get("target"))
        if isinstance(out.get("when"), str):
            out["when"] = self.lane(out["when"])
        return out

    def modifier(self, m: Mapping) -> dict:
        out = dict(m)
        n = modmod.number(out.get("id"))
        if n is not None:
            out["id"] = f"{modmod.PREFIX}{self.voice(MOD, n)}"
        ins = out.get("in")
        if isinstance(ins, list):
            out["in"] = [self.lane(a) if a else a for a in ins]
        elif isinstance(ins, str):
            out["in"] = self.lane(ins)
        return out

    def macro(self, m: Mapping) -> dict:
        out = dict(m)
        subs = []
        for s in m.get("subs") or ():
            s = dict(s)
            if isinstance(s.get("base"), str):
                s["base"] = self.param(s["base"])
            dep = s.get("depth")
            if isinstance(dep, Mapping):
                s["depth"] = {"source": self.lane(dep.get("source")),
                              "target": self.param(dep.get("target"))}
            subs.append(s)
        out["subs"] = subs
        return out

    def port(self, p: Mapping) -> dict:
        out = dict(p)
        if isinstance(out.get("to"), str) and "." in out["to"]:
            out["to"] = self.dst(out["to"])
        if isinstance(out.get("from"), str):
            out["from"] = self.src(out["from"])
        if isinstance(out.get("before"), str):
            out["before"] = self.src(out["before"])
        return out


# ---------------------------------------------------------------- read

@dataclass(frozen=True)
class Patch:
    """A patch file, read (`read`): the fragment in the loadable patch's own keys,
    the file's `ports`, and the two classified boundary lists — `control_rows`
    (every route or desk row whose source is not the patch's own) and
    `host_ports` (every `ports` entry, then the value crossings derived
    from the rows: each ``{"id": "value.<k>", "type": "value",
    "to" | "from", "was", "row"?}``)."""

    name: str
    note: str
    nodes: tuple[dict, ...]
    wires: tuple[dict, ...]
    values: dict[str, Any]
    modifiers: tuple[dict, ...]
    routes: tuple[dict, ...]
    desk: tuple[dict, ...]
    macros: dict[str, dict]
    lfos: tuple[int, ...]
    envs: tuple[int, ...]
    layout: dict[str, list[float]]
    ports: tuple[dict, ...]
    control_rows: tuple[dict, ...]
    host_ports: tuple[dict, ...]
    # the param group a patch of one group is (`GROUP_KEY`), "" for
    # a canvas fragment
    group: str = ""
    # the members keyed (black is clear), by name
    keys: tuple[str, ...] = ()
    # the member channels' bins, by letter (`MEDIA`)
    bins: dict[str, list] = field(default_factory=dict)
    # the device members (`DEVICES`), the environment's entries
    devices: tuple[dict, ...] = ()

    @property
    def members(self) -> _Members:
        return _members_of({"nodes": self.nodes, "modifiers": self.modifiers,
                            "lfos": self.lfos, "envs": self.envs, "macros": self.macros})


def _wire_key(w: Mapping) -> tuple[str, str]:
    return (str(w.get("from")), str(w.get("to")))


def _port_order(p: Mapping) -> tuple[str, int, str]:
    """A port's place in `read`'s fixed order: `in`, `in.2`, `in.10`, `out` —
    by number, so a port's order is the order the wires crossed in."""
    pid = str(p.get("id"))
    head, dot, n = pid.rpartition(".")
    return (head, int(n), pid) if dot and n.isdecimal() else (pid, 1, pid)


def _in_order(wires: Iterable[dict]) -> tuple[dict, ...]:
    """A file's wires in `read`'s fixed order — except that the wires into a
    many-wire port (`graph.is_many_port`: a scene's geometry) keep theirs
    among themselves, it being the draw order (the scene in a
    patch)."""
    held = list(wires)
    out = sorted(held, key=_wire_key)
    # (each scene's geometry, `scene.2.geometry` too)
    for port in dict.fromkeys(w.get("to") for w in held if G.is_many_port(w.get("to"))):
        them = iter([w for w in held if w.get("to") == port])
        out = [next(them) if w.get("to") == port else w for w in out]
    return tuple(out)


def _entry(d: Mapping) -> dict:
    """A modifier's entry in full (every param, as a loadable patch writes it), so a
    file that leaves a default out reads as one that says it; one this build
    cannot read as it is (`check` refuses it)."""
    try:
        return modmod.Modifier.from_json(dict(d)).to_json()
    except (ValueError, TypeError):
        return dict(d)


def read(doc: Mapping) -> Patch:
    """A patch document → its `Patch`: the fragment as the file says it
    (nodes by name, wires and ports in a fixed order, so two equal patches
    read equal), and its boundary classified. Tolerant: a shape `check`
    would refuse reads as what it can; the library refuses before this.
    Its depths are along the effect tapers (a file from before is the
    migration tool's, tools/migration/retaper.py)."""
    nodes = tuple(sorted((dict(e) for e in doc.get("nodes") or () if isinstance(e, Mapping)),
                         key=lambda e: (entry_name(e) or "", str(e))))
    m = _members_of({**doc, "nodes": nodes})
    wires = _in_order(dict(w) for w in doc.get("wires") or () if isinstance(w, Mapping))
    # (a patch saved before bindings/4 says its pad sources in the old
    # words; `nsew` is idempotent, so every read takes them into the current words)
    routes = tuple({**r, "source": nsew(r["source"])} if isinstance(r.get("source"), str)
                   else dict(r) for r in doc.get("routes") or () if isinstance(r, Mapping))
    desk = tuple(dict(r) for r in doc.get("desk") or () if isinstance(r, Mapping))
    mods = tuple(sorted((_entry(x) for x in doc.get("modifiers") or () if isinstance(x, Mapping)),
                        key=lambda x: modmod.number(x.get("id")) or 0))
    macros = {k: dict(v) for k, v in sorted((doc.get("macros") or {}).items(),
                                           key=lambda kv: _macro_n(kv[0]))
              if isinstance(v, Mapping)}
    ports = tuple(sorted((dict(p) for p in doc.get("ports") or () if isinstance(p, Mapping)),
                         key=_port_order))
    control: list[dict] = []
    host: list[dict] = list(ports)
    k = 0

    def value_port(**kw) -> None:
        nonlocal k
        k += 1
        host.append({"id": f"value.{k}", "type": G.VALUE, **kw})

    for r in (*routes, *desk):
        src, tgt = r.get("source"), r.get("target")
        where = side(m, src, tgt)
        if where == CONTROL:
            control.append(r)                         # a knob, a hand, a band: verbatim
        elif where == INTO:
            value_port(to=tgt, was=src, row=r)    # a host lane onto a member
        elif where == OUT:
            value_port(**{"from": src}, was=tgt, row=r)   # a member lane onto a host param
    for mid, mac in macros.items():
        for s in mac.get("subs") or ():
            base = s.get("base") if isinstance(s, Mapping) else None
            if isinstance(base, str) and sub_side(m, mid, base) == OUT:
                value_port(**{"from": mid}, was=base)
    for mod in mods:
        ins = mod.get("in")
        ins = [ins] if isinstance(ins, str) else list(ins or ())
        for i, a in enumerate(ins):
            if a and input_side(m, mod.get("id"), a) == INTO:
                value_port(to=f"{mod.get('id')}.in{i + 1}", was=a)
    layout = {}
    # (a patch of one group has no canvas: its `layout` is the group's own)
    for cid, xy in ({} if doc.get(GROUP_KEY) else doc.get("layout") or {}).items():
        try:
            x, y = (float(v) for v in xy)
        except (TypeError, ValueError):
            continue
        layout[str(cid)] = [round(x), round(y)]
    return Patch(name=str(doc.get("name") or ""), note=str(doc.get("note") or ""),
                 nodes=nodes, wires=wires, values=dict(doc.get("values") or {}),
                 modifiers=mods, routes=routes, desk=desk, macros=macros,
                 lfos=tuple(sorted(m.lfos)), envs=tuple(sorted(m.envs)), layout=layout,
                 ports=ports, control_rows=tuple(control), host_ports=tuple(host),
                 group=str(doc.get(GROUP_KEY) or ""),
                 # (a member effect's slot may be keyed: it is the effect's)
                 keys=tuple(sorted(k for k in set(doc.get(KEYED) or ())
                                   if isinstance(k, str) and _node_of(k) in m.render)),
                 bins=_bins_of(doc, m.render),
                 devices=tuple(dict(e) for e in doc.get(DEVICES) or () if isinstance(e, Mapping)))


def _check_devices(entries: Iterable) -> list[str]:
    """A fragment's device members: each a table with a role (no ``:``, no
    ``@``, never twice) and a kind."""
    out: list[str] = []
    seen: set[str] = set()
    for e in entries:
        role = e.get("role") if isinstance(e, Mapping) else None
        if not isinstance(role, str) or not role or ":" in role or "@" in role:
            out.append(f"devices: {e!r} has no role (a name with no ':' or '@')"[:120])
            continue
        if not isinstance(e.get("kind"), str) or not e["kind"]:
            out.append(f"devices: {role} has no kind")
        elif e["kind"] not in DEVICE_KINDS:
            out.append(f"devices: {role} is a {e['kind']}: a group carries "
                       f"{' and '.join(DEVICE_KINDS)} devices only")
        if role in seen:
            out.append(f"devices: {role} is listed twice")
        seen.add(role)
    return out


def device_role(role: str, another: str) -> str:
    """A device member's role when the group lands a second time as another
    unit (`another`, ``"b"``): the suffix after the role's first part —
    ``scar-1`` → ``scar-b-1``, ``scarlett`` → ``scarlett-b``; "" keeps it."""
    if not another:
        return role
    head, dash, rest = role.partition("-")
    return f"{head}-{another}-{rest}" if dash else f"{role}-{another}"


def _renamed_lanes(addr: Any, roles: Mapping[str, str]) -> Any:
    """A row's source with a renamed device's qualifier renamed (``lane@scar-1:3``)."""
    if not isinstance(addr, str):
        return addr
    head, colon, rest = addr.partition(":")
    scheme, at, role = head.partition("@")
    if at and role in roles:
        return f"{scheme}@{roles[role]}{colon}{rest}"
    return addr


def _device_entries(entries: Iterable[Mapping], another: str) -> tuple[dict, ...]:
    """The device members as they land: roles suffixed for another unit, and
    every key that names one of them (an analyzer's `source`) with them."""
    entries = [dict(e) for e in entries]
    roles = {str(e["role"]): device_role(str(e["role"]), another) for e in entries}
    out = []
    for e in entries:
        e["role"] = roles[e["role"]]
        if isinstance(e.get("source"), str) and e["source"] in roles:
            e["source"] = roles[e["source"]]
        out.append(e)
    return tuple(out)


@dataclass(frozen=True)
class DevicePlan:
    """What landing a group's device members does to the environment
    (`device_plan`): the entries to `add` (no device of that role is
    listed), the roles listed already and set up `same`, and those set up
    differently (`differ`: role → (the environment's entry, the group's)),
    which keep the environment's unless the spawn takes the group's
    (`fields`)."""

    add: tuple[dict, ...]
    same: tuple[str, ...]
    differ: dict[str, tuple[dict, dict]]

    @property
    def offered(self) -> dict[str, tuple[dict, dict]]:
        """The differing roles the group's setup can be taken for: one of
        the fields `DeviceList.update` sets differs. The rest keep the
        environment's, with no question."""
        return {r: v for r, v in self.differ.items() if _changes(*v)[0]}

    def fields(self, role: str) -> dict:
        """The group's values of the fields of `role` that differ
        (`differing`), what `DeviceList.update` sets to take its setup."""
        return self.differing(role)[1]

    def differing(self, role: str) -> tuple[dict, dict]:
        """What of the differing `role`'s own fields (`DEVICE_FIELDS`, less
        the name) differs: (the environment's values, the group's), each only
        the keys the group's entry holds and the two disagree on."""
        have, mine = self.differ[role]
        keys = _changes(have, mine)[0]
        return ({k: have[k] for k in keys if k in have}, {k: mine[k] for k in keys})

    def words_for(self, taken: Iterable[str] = ()) -> str:
        """What the landing says of its devices, "" when nothing to say;
        `taken` the differing roles landed as the group has them."""
        taken = [r for r in self.differ if r in set(taken)]
        kept = [r for r in self.differ if r not in taken]
        parts = []
        if self.add:
            parts.append("added " + ", ".join(e["role"] for e in self.add))
        if self.same:
            parts.append("already here: " + ", ".join(self.same))
        if kept:
            parts.append(DIFFER_WORDS.format(roles=", ".join(kept)))
        if taken:
            parts.append(TAKEN_WORDS.format(roles=", ".join(taken)))
        return "; ".join(parts)

    @property
    def words(self) -> str:
        """What the landing says of its devices when it takes none of the group's."""
        return self.words_for()


DIFFER_WORDS = "{roles} set up differently here: kept as this environment has them"
TAKEN_WORDS = "{roles} set up differently here: now as the group has them"
# the entry's own fields `DeviceList.update` sets (restated: a leaf;
# `devicelist.EDITABLE`); a spawn takes the group's but the name, which is
# the environment's to give
DEVICE_FIELDS = ("name", "taps", "source", "device", "channels")


def _setup(e: Mapping) -> dict:
    """An entry less what is each Mac's (`enabled`) and its name on screen."""
    return {k: v for k, v in e.items() if k not in ("enabled", "name")}


def _changes(have: Mapping, mine: Mapping) -> tuple[list[str], list[str]]:
    """How the group's entry `mine` sets a listed one `have` up differently:
    (the own fields it holds that differ, the other keys that differ). A field
    the group's entry lacks is no difference."""
    a, b = _setup(have), _setup(mine)
    own = [k for k in DEVICE_FIELDS if k != "name" and k in b and a.get(k) != b[k]]
    rest = [k for k in dict.fromkeys([*a, *b]) if k not in DEVICE_FIELDS and a.get(k) != b.get(k)]
    return own, rest


def device_plan(devices: Iterable[Mapping], listed: Iterable[Mapping]) -> DevicePlan:
    """A group's device members (`Landing.devices`) against the environment's
    list (`listed`, its entries): each is landed once, by role. One whose role
    is listed is never copied — spawning the same group on both decks, or
    again tomorrow, leaves the running devices alone — and one set up
    differently is the spawn's to answer (`DevicePlan.differ`)."""
    have = {str(e.get("role", "")): e for e in listed}
    add, same, differ = [], [], {}
    for e in devices:
        role = str(e.get("role", ""))
        if role not in have:
            add.append(dict(e))
        elif not any(_changes(have[role], e)):
            same.append(role)
        else:
            differ[role] = (dict(have[role]), dict(e))
    return DevicePlan(tuple(add), tuple(same), differ)


def _bins_of(doc: Mapping, render: Iterable[str]) -> dict[str, list]:
    """A fragment's `media` section's bins of its member channels, by
    letter; anything else in it is not read (`check` says it)."""
    media = doc.get(MEDIA)
    chans = media.get("channels") if isinstance(media, Mapping) else None
    if not isinstance(chans, Mapping):
        return {}
    held = {G.channel_letter(n) for n in render} - {None}
    return {str(c): list(b)[:BIN] for c, b in sorted(chans.items())
            if c in held and isinstance(b, list)}


def _check_media(doc: Mapping, render: Iterable[str]) -> list[str]:
    """`check`'s words on a fragment's `media` section: a map of
    `channels`, each a member channel's letter to a bin of at most sixteen
    source ids (`media.ids.parse`'s) or nulls."""
    if MEDIA not in doc:
        return []
    media = doc[MEDIA]
    chans = media.get("channels") if isinstance(media, Mapping) else None
    if not isinstance(chans, Mapping) or set(media) - {"channels"}:
        return [f"{MEDIA} is not a map of channels"]
    held = {G.channel_letter(n) for n in render} - {None}
    out = []
    for c, b in chans.items():
        if c not in held:
            out.append(f"{MEDIA}: channel.{c} is no member")
        elif not isinstance(b, list) or len(b) > BIN or not all(
                x is None or isinstance(x, str) for x in b):
            out.append(f"{MEDIA}: channel.{c}'s bin is not {BIN} source ids at most")
        else:
            for i, sid in enumerate(b):
                if sid is None:
                    continue
                try:
                    media_ids.parse(sid)
                except ValueError:
                    out.append(f"{MEDIA}: channel.{c}[{i}] {sid!r} is not a source id")
    return out


def _macro_n(mid: Any) -> int:
    return int(mid.partition(".")[2]) if isinstance(mid, str) and is_macro(mid) else 0


# ---------------------------------------------------------------- check

def check(doc: Any) -> list[str]:
    """The reasons `doc` is no patch this build can spawn, in words — []
    when it is one. The schema and the shape of every key; a node a patch
    may not hold (an output, All outputs); a port of an unknown type or onto no
    member; a wire to a node the patch lacks that no port covers; a value
    of a param no member has; a lane envelope 1–5."""
    if not isinstance(doc, Mapping):
        return [f"a patch is a JSON object, not {type(doc).__name__}"]
    out: list[str] = []
    kind, version = _schema(doc)
    if kind != KIND or version not in READS:
        out.append(f"schema {doc.get('schema')!r} is not {SCHEMA}")
    if GROUP_KEY in doc:                  # a patch of one param group
        return out + _check_group(doc)
    extra = sorted(set(doc) - set(KEYS) - {KEYED, MEDIA, DEVICES})
    if extra:
        out.append(f"no key {', '.join(map(repr, extra))} in a patch")
    if not isinstance(doc.get("name", ""), str) or not isinstance(doc.get("note", ""), str):
        out.append("name and note are text")
    for key, typ in (("nodes", list), ("wires", list), ("values", dict), ("modifiers", list),
                     ("routes", list), ("desk", list), ("macros", dict), ("lfos", list),
                     ("envs", list), ("ports", list), ("layout", dict), (UNITS_KEY, dict),
                     (KEYED, list), (DEVICES, list)):
        if key in doc and not isinstance(doc[key], typ):
            out.append(f"{key} is not a {'list' if typ is list else 'map'}")
    if out:
        return out
    m = _members_of(doc)
    out += _check_media(doc, m.render)
    out += _check_devices(doc.get(DEVICES) or ())
    for e in _analyzer_entries(doc.get("nodes") or ()):
        try:
            G.NODE_KINDS[ANALYZER](dict(e))
        except ValueError as why:            # (a GraphError is one)
            out.append(str(why))
    named = [e.get("id") for e in _analyzer_entries(doc.get("nodes") or ())]
    if len(set(map(str, named))) != len(named):
        out.append("an analyzer node named twice")
    for e in doc.get("nodes") or ():
        if isinstance(e, Mapping) and e.get("kind") == ANALYZER:
            continue
        name = entry_name(e) if isinstance(e, Mapping) else None
        said = _KIND_WORDS.get(e.get("kind")) if isinstance(e, Mapping) else None
        if said is not None:
            out.append(said.format(name=e["kind"]))
            continue
        if name is None:
            out.append(f"a node this build cannot read: {e!r}"[:120])
            continue
        why = held_words(name)
        if why is not None:
            out.append(why)
    if len(set(m.render)) != len(m.render):
        out.append("a node named twice")
    for k in doc.get(KEYED) or ():
        # (a member effect's slot may be keyed: it is the effect's)
        if not isinstance(k, str) or _node_of(k) not in m.render:
            out.append(f"keys: {k!r} is not a node of the patch"[:120])
    held = set(m.render)
    ports = [p for p in doc.get("ports") or ()]
    seen: set[str] = set()
    for p in ports:
        if not isinstance(p, Mapping) or not isinstance(p.get("id"), str) or not p["id"]:
            out.append(f"a port with no id: {p!r}"[:120])
            continue
        pid = p["id"]
        if pid in seen:
            out.append(f"port {pid}: named twice")
        seen.add(pid)
        if p.get("type") not in G.PORT_TYPES:
            out.append(f"port {pid}: type {p.get('type')!r} is not one of "
                       f"{', '.join(G.PORT_TYPES)}")
        if ("to" in p) == ("from" in p):
            out.append(f"port {pid}: names one of to (an inlet) or from (an outlet)")
            continue
        end = p.get("to") if "to" in p else p.get("from")
        node = (_node_of(end.rpartition(".")[0]) if "to" in p else _node_of(end)) if isinstance(
            end, str) else None
        if node not in held:
            out.append(f"port {pid}: {end!r} is no node of the patch")
        if not isinstance(p.get("was"), str):
            out.append(f"port {pid}: was names what it was attached to")
    for w in doc.get("wires") or ():
        if not isinstance(w, Mapping) or not isinstance(w.get("from"), str) \
                or not isinstance(w.get("to"), str) or "." not in w["to"]:
            out.append(f"a wire that is not from a node into '<node>.<port>': {w!r}"[:120])
            continue
        src, dst = w["from"], w["to"]
        # a patch's wires are its own, both ends in it; a cable across the edge
        # is a port, never a wire — a wire would be landed by a spawn, an
        # attachment by its saved name (no hidden edge)
        for end in (_node_of(src), _node_of(dst.rpartition(".")[0])):
            if end in held:
                continue
            # (the meta controller's own ends said as such; any other end — the scene, a
            # host effect — is simply across the edge)
            why = held_words(end) if _kind(end) == "output" else None
            out.append(f"wire {src} → {dst}: {why}" if why is not None
                       else CROSSES_WORDS.format(wire=f"{src} → {dst}"))
            break
    for pid in doc.get("values") or {}:
        if str(pid).startswith(modmod.PREFIX):
            out.append(f"{pid} is a modifier's: set in its entry")
        elif not m.owns(pid):
            out.append(f"{pid} is the host's: a patch drives a host param, never sets it")
    ids: set[str] = set()
    for d in doc.get("modifiers") or ():
        try:
            mod = modmod.Modifier.from_json(d)
        except (ValueError, TypeError) as e:
            out.append(f"modifier {d.get('id') if isinstance(d, Mapping) else d!r}: {e}")
            continue
        if mod.id in ids:
            out.append(f"modifier {mod.id}: named twice")
        ids.add(mod.id)
    for key in ("routes", "desk"):
        for r in doc.get(key) or ():
            if not isinstance(r, Mapping) or not isinstance(r.get("source"), str) \
                    or not isinstance(r.get("target"), str):
                out.append(f"a {key} row with no source or target: {r!r}"[:120])
                continue
            b = Binding.from_json(r)
            if key == "desk" and not b.is_midi:
                out.append(f"desk row {b.source} → {b.target}: not a desk control")
            elif key == "routes" and not is_continuous(b.scheme):
                out.append(f"route {b.source} → {b.target}: not a performer row")
            if not (m.owns(b.target) or m.own_lane(b.source)):
                out.append(f"{key} row {b.source} → {b.target}: nothing of the patch's")
            elif (why := meta_refusal(b.target)) is not None:
                out.append(f"{key} row {b.source} → {b.target}: {why}")
    for mid, mac in (doc.get("macros") or {}).items():
        if not (isinstance(mid, str) and is_macro(mid) and 1 <= _macro_n(mid) <= MACROS):
            out.append(f"macros: {mid!r} is no macro (macro.1 … macro.{MACROS})")
        elif not isinstance(mac, Mapping) or not isinstance(mac.get("subs", []), list):
            out.append(f"{mid}: a macro is {{label, subs}}")
        else:
            try:
                out += [f"{mid}'s subscriber: {meta_refusal(pid)}"
                        for pid in Macro.from_json(mac).meta_subs()]
            except (KeyError, TypeError, ValueError, AttributeError) as e:
                out.append(f"{mid}: a subscriber this build cannot read: {e!r}"[:120])
    for key in ("lfos", "envs"):
        vals = doc.get(key) or []
        if len(_ints(vals)) != len(vals) or any(v < 1 for v in _ints(vals)):
            out.append(f"{key}: a list of voice ids")
        if len(set(_ints(vals))) != len(_ints(vals)):
            out.append(f"{key}: an id named twice")
    for n in _ints(doc.get("envs")):
        if n in LANE_ENVS:
            out.append(LANE_ENV_WORDS.format(name=f"env.{n}", first=FIRST_ENV))
    canvas = set(m.canvas())
    for cid in doc.get("layout") or {}:
        if cid not in canvas:
            out.append(f"layout: {cid} is not in the patch")
    return out


# ---------------------------------------------------------------- the boundary
#
# The one classifier of what crosses a region's edge. `lift`
# cuts a patch with it and `read` classifies a file's rows with it; the
# GRAPH page's group node (`graphview.VGroup`) draws a group's boundary
# with it — so a group folded on the canvas shows exactly the pins and
# rows a patch saved from it would have as ports and control rows.

# where a cable sits against a region: both ends inside; from the meta controller (a
# knob, a hand, a band) onto a member; from the host onto a member (a host
# lane, a host macro, a picture into a member's port); from a member out
# to the host
INSIDE, CONTROL, INTO, OUT = "inside", "control", "into", "out"
NESTED_WORDS = "{name} is a group: a group holds nodes, not groups; left out"
# the meta controller's own render kinds, always there — its windows (an output, All
# outputs; a media channel and a cloud are a patch's own nodes) — which no
# loadable patch file holds as a node; `graphview.FIXTURE_KINDS` is this
# list. No group holds one either, so a group can never carry what no patch can
FIXTURE_KINDS = ("output",)
NEVER_GROUPED = FIXTURE_KINDS


def select(spec: G.GraphSpec | None, table, node_ids: Iterable[str]
           ) -> tuple[_Members, list[str]]:
    """The members a region of GRAPH canvas ids may hold, and, in words,
    every id it may not (`lift`'s rule, and the GRAPH page's Group):
    an output, a media channel, a hands' layer or
    guide without its hands, the sequencer, a lane envelope, a node the section lacks, a modifier
    the table lacks, a group (no nesting),
    any other canvas id (a device, the analyzer: the meta controller's). Pure.

    This is the **save's** rule — `Edit.save_patch` asks it, and a
    group holding what it refuses is not saved, in its words. What a group
    may hold on the canvas is `groupable`'s, wider."""
    return _select(spec, table, node_ids, save=True)


def groupable(spec: G.GraphSpec | None, table, node_ids: Iterable[str]
              ) -> tuple[_Members, list[str]]:
    """The members a **group** may hold, and the words for the rest.
    A group is a patch not yet saved, so it holds any
    node the loadable patch file saves: every render node of its section — the
    frame's singletons, a hands node, a camera —
    its modifiers, its LFOs and envelopes (the lane envelopes too) and the
    macros. Refused here only what no loadable patch holds and what a group cannot:
    the meta controller's render kinds (`FIXTURE_KINDS`: a window, All outputs, a media
    channel), a device, the analyzer, the sequencer, a node or
    modifier the loadable patch lacks, a group (no nesting). Whether it can be saved
    as a patch is asked at the save (`select`). Pure."""
    return _select(spec, table, node_ids, save=False)


def _select(spec: G.GraphSpec | None, table, node_ids: Iterable[str], *, save: bool
            ) -> tuple[_Members, list[str]]:
    """`select` (`save`: the lift's rule) and `groupable` (the canvas's)."""
    refused: list[str] = []
    names = spec_names(spec)
    render: list[str] = []
    voices: dict[str, list[int]] = {MOD: [], LFO: [], ENV: [], MACRO: []}
    mods_held = {m.id for m in getattr(table, "modifiers", ())}
    have = {a.id for a in spec.analyzers} if spec is not None else set()
    analyzers: list[str] = []
    for nid in dict.fromkeys(node_ids):
        if nid.startswith(ANALYZER_CANVAS):
            ident = nid[len(ANALYZER_CANVAS):]
            if ident in have:
                analyzers.append(ident)
            else:
                refused.append(NO_NODE_WORDS.format(name=nid))
            continue
        if nid.startswith("render:"):
            name = nid[len("render:"):]
            why = held_words(name) if save or _kind(name) in NEVER_GROUPED else None
            if why is None and name not in names:
                why = NO_NODE_WORDS.format(name=name)
            if why is not None:
                refused.append(why)
            else:
                render.append(name)
            continue
        vo = _voice(nid)
        if nid == "seq" or nid.startswith("seq:"):
            refused.append(SEQ_WORDS)
        elif re.fullmatch(r"group\.\d+", nid):
            refused.append(NESTED_WORDS.format(name=nid))
        elif vo is None:
            refused.append(FIXTURE_WORDS.format(name=nid))
        elif save and vo[0] == ENV and vo[1] in LANE_ENVS:
            refused.append(LANE_ENV_WORDS.format(name=nid, first=FIRST_ENV))
        elif vo[0] == MOD and nid not in mods_held:
            refused.append(NO_NODE_WORDS.format(name=nid))
        else:
            voices[vo[0]].append(vo[1])
    for name in list(render) if save else ():
        if _kind(name) in ("layer", "guide") and G.hands_of(name) not in render:
            # (a hands' layer alone would land as a layer of a hands no one holds)
            refused.append(LAYER_WORDS.format(name=name, of=G.hands_of(name)))
            render.remove(name)
    return _Members(tuple(render), tuple(sorted(voices[MOD])), tuple(sorted(voices[LFO])),
                    tuple(sorted(voices[ENV])), tuple(sorted(voices[MACRO])),
                    tuple(analyzers)), refused


def crossing(spec: G.GraphSpec | None, render: Iterable[str]
             ) -> list[tuple[G.Wire, str]]:
    """Every wire of `spec` with an end on a node of `render`, and where it
    sits: `INSIDE` (both ends members: one of the patch's own wires),
    `INTO` (into a member's port from outside: an inlet port) or `OUT`
    (from a member into a port outside: an outlet port). A pin is its node
    (`segment.2.fg` is `segment.2`'s)."""
    held = set(render)
    out: list[tuple[G.Wire, str]] = []
    for w in (spec.all_wires() if spec is not None else ()):
        a, b = _node_of(w.src) in held, _node_of(w.node) in held
        if a and b:
            out.append((w, INSIDE))
        elif b:
            out.append((w, INTO))
        elif a:
            out.append((w, OUT))
    return out


def wire_type(w: G.Wire, where: str) -> str:
    """The type a crossing wire carries at the region's edge: an inlet's the
    member port's, an outlet's the member's make — by the same lookup the
    wire checks use (`graph.takes_of`, `graph.makes_of`), so a field crossing
    the edge is saved a field (an effect's or a slot's `field`, a field maker's out)."""
    if where == INTO:
        return G.takes_of(w.node, _kind(w.node)).get(w.port, G.IMAGE)
    return G.makes_of(w.src, _kind(w.src)) or G.IMAGE


def touches(members: _Members, source: Any, target: Any) -> bool:
    """Does a row from `source` onto `target` touch the region — land on a
    member's param, or leave a member's lane?"""
    return members.owns(target) or members.own_lane(source)


def side(members: _Members, source: Any, target: Any) -> str:
    """Where a route or desk row sits against the region (`read`'s rule):
    `CONTROL` — its source is no lane, the absolute address it is (a knob, a
    hand axis, an audio band); `INTO` — a lane the region does not hold
    (a host LFO) onto it; `OUT` — a member's lane onto a param the region
    does not hold; else `INSIDE`. Ask `touches` first: a row that touches
    nothing of the region is none of these."""
    own_src = members.own_lane(source)
    if not own_src and _lane(source) is None:
        return CONTROL
    if not own_src:
        return INTO
    if not members.owns(target):
        return OUT
    return INSIDE


def sub_side(members: _Members, mid: Any, pid: Any) -> str | None:
    """Where macro `mid`'s subscriber on param `pid` (a base's param, or
    the target of the route a depth scales) sits: `INSIDE`, `OUT` (a member
    macro onto a host param: a host port), `INTO` (a host macro onto a
    member: the loadable patch's, `HOST_MACRO_WORDS` at a lift); None when it
    touches nothing of the region."""
    own_m, own_p = _macro_n(mid) in members.macros, members.owns(pid)
    if own_m:
        return INSIDE if own_p else OUT
    return INTO if own_p else None


def input_side(members: _Members, mid: Any, addr: Any) -> str | None:
    """Where modifier `mid`'s input reading `addr` sits: a member
    modifier's input from its own lane `INSIDE`, from a control source `CONTROL`,
    from a host lane `INTO`; a host modifier reading a member's lane
    `OUT`; None when it touches nothing of the region."""
    own_m = modmod.number(mid) in members.mods
    own_lane = members.own_lane(addr)
    if own_m:
        return INSIDE if own_lane else CONTROL if _lane(addr) is None else INTO
    return OUT if own_lane else None


# ---------------------------------------------------------------- lift

def _snapshot_entry(m: modmod.Modifier, values: Mapping[str, Any]) -> dict:
    """A modifier's entry with its params at the bases in `values`."""
    bases = {s.key: float(values[modmod.param_id(m.id, s.key)])
             for s in modmod.PARAMS[m.kind] if modmod.param_id(m.id, s.key) in values}
    return m.to_json(bases)


def _desk_row(b: Binding) -> dict:
    d = b.to_json()
    d.pop("layer", None)
    return d


def lift(spec: G.GraphSpec | None, table, values: Mapping[str, Any],
         layout: Mapping[str, Any] | None, node_ids: Iterable[str],
         bins: Mapping[str, Any] | None = None) -> tuple[dict, list[str]]:
    """Cut a patch out of a loaded patch's parts — the pure half of *save
    as patch*. `spec` is the landed graph section, `table` the
    `routing.Bindings` (its routes, patch-layer desk, modifiers, macros),
    `values` the registry's snapshot of the patch params, `layout`
    the GRAPH page's positions, `node_ids` the canvas ids picked
    (``render:acid.2``, ``mod.3``, ``lfo.5``, ``env.7``, ``macro.2``),
    `bins` the loaded patch's channels' bins by letter (its `media`
    section's `channels`): a member channel's bin rides in `MEDIA`. A
    channel keeps its letter (a spawn gives it the host's next free one).

    Returns ``(doc, refused)``: the file's dict (``schema``, ``name`` and
    ``note`` empty, for the caller to fill) and, in words, every id it left
    out — an output,
    the sequencer, a lane envelope, a copy without its original, a hands'
    layer or guide without its hands,
    a host macro's subscriber on a member. The caller says them and saves
    the rest.

    The members are renamed to the lowest ids, as if the patch were alone
    (`acid.2` → `acid`, two acids `acid`, `acid.2` by instance; `mod.3` →
    `mod.1`; `lfo.5` → `lfo.1`; an envelope → `env.6`; a macro keeps its
    number), every id rewritten in the values, wires, rows, modifier
    inputs, subscribers and layout; the layout rebased so its top-left is
    ``(0, 0)``. Every cable crossing the edge is classified: a render wire
    into a member is an inlet port (``was`` its source), out of one an
    outlet (``was`` the port it went into); a row from a control source onto a
    member is kept verbatim; a row from a member lane onto a host param, or
    from a host lane onto a member, is kept with the host's end as it is
    (a host port, derived at `read`). `values` holds only the members'
    params."""
    members, refused = select(spec, table, node_ids)
    render = list(members.render)
    entries = {entry_name(e): e for e in (spec.to_json().get("nodes", []) if spec else [])}
    # the lowest ids, as if the patch were alone
    rn = _Renamer(members)
    by_base: dict[str, list[int]] = {}
    for name in render:
        base, n, _ = _family(name)
        if n not in by_base.setdefault(base, []):
            by_base[base].append(n)
    for base, ns in by_base.items():
        if base == CHANNEL:
            # a channel keeps its letter: a row or subscriber on a channel
            # outside the patch names its own letter, which a compacted
            # member's could take (a spawn gives each the host's next free)
            for n in ns:
                rn.render[(base, n)] = n
            continue
        # (a numbered scene never becomes the first, named apart: `scene`)
        # DEBT: first-scene-is-named-bare
        first = 2 if _kind(base) == "scene" and 1 not in ns else 1
        for k, n in enumerate(sorted(ns)):
            rn.render[(base, n)] = first + k
    rn.voices = {MOD: {n: k + 1 for k, n in enumerate(members.mods)},
                 LFO: {n: k + 1 for k, n in enumerate(members.lfos)},
                 ENV: {n: FIRST_ENV + k for k, n in enumerate(members.envs)},
                 MACRO: {n: n for n in members.macros}}
    # the render graph: entries, internal wires, crossing ports
    nodes = []
    for name in render:
        e = dict(entries.get(name) or _entry_for(name))
        if e.get("kind") == "hands":
            e.pop("laid", None)          # how the frame's one layer is laid: the host's
        nodes.append(rn.entry(e))
    nodes.sort(key=lambda e: entry_name(e) or "")
    # the analyzer nodes keep their ids: an id is a name, not a number
    rn.analyzers = {a: a for a in members.analyzers}
    nodes += [a.to_json() for a in (spec.analyzers if spec is not None else ())
              if a.id in members.analyzers]
    wires, ports = [], []
    ins = outs = 0
    crossed = crossing(spec, render)
    for k, (w, where) in enumerate(crossed):
        if where == INSIDE:
            wires.append(rn.wire(w.to_json()))
        elif where == INTO:
            ins += 1
            port: dict[str, Any] = {"id": _join("in", ins), "type": wire_type(w, where),
                                    "to": rn.dst(w.dst), "was": w.src}
            if w.depth != 1.0:      # a field into a knob keeps its depth
                port[G.WIRE_DEPTH] = w.depth
            # a many-wire port's order is the draw order: where this inlet
            # sits among the patch's own wires into it (absent: after them)
            nxt = next((x for x, at in crossed[k + 1:]
                        if at == INSIDE and x.dst == w.dst), None)
            if G.is_many_port(w.dst) and nxt is not None:
                port["before"] = rn.src(nxt.src)
            ports.append(port)
        else:
            outs += 1
            port = {"id": _join("out", outs), "type": wire_type(w, where),
                    "from": rn.src(w.src), "was": w.dst}
            if w.depth != 1.0:      # (an outlet into a host's knob too)
                port[G.WIRE_DEPTH] = w.depth
            ports.append(port)
    # the rows: every one that touches a member
    routes = [rn.row(b.to_json()) for b in table.routes()
              if touches(members, b.source, b.target)]
    desk = [rn.row(_desk_row(b)) for b in table.desk() if members.owns(b.target)]
    mods = [rn.modifier(_snapshot_entry(m, values)) for m in getattr(table, "modifiers", ())
            if modmod.number(m.id) in members.mods]
    mods.sort(key=lambda d: modmod.number(d["id"]) or 0)
    macros = {}
    for n in members.macros:
        mid = f"{MACRO}.{n}"
        mac = table.macros.get(mid)
        macros[mid] = rn.macro(mac.to_json() if mac is not None else {"subs": []})
    for mid, mac in sorted(table.macros.items(), key=lambda kv: _macro_n(kv[0])):
        if _macro_n(mid) in members.macros:
            continue
        for s in mac.subs:
            if s.base is not None and members.owns(s.base):
                refused.append(HOST_MACRO_WORDS.format(mid=mid, pid=s.base))
    vals = {rn.param(pid): v for pid, v in values.items()
            if members.owns(pid) and not pid.startswith(modmod.PREFIX)}
    # the layout: the members' own positions, rebased (none: none — no auto layout)
    lay = {}
    for cid in members.canvas():
        xy = (layout or {}).get(cid)
        if xy is not None:
            lay[rn.canvas(cid)] = [float(xy[0]), float(xy[1])]
    if lay:
        x0 = min(p[0] for p in lay.values())
        y0 = min(p[1] for p in lay.values())
        lay = {k: [round(p[0] - x0), round(p[1] - y0)] for k, p in sorted(lay.items())}
    doc = {"schema": SCHEMA, "name": "", "note": "", "nodes": nodes, "wires": wires,
           "values": dict(sorted(vals.items())), "modifiers": mods, "routes": routes,
           "desk": desk, "macros": macros,
           "lfos": sorted(rn.voice(LFO, n) for n in members.lfos),
           "envs": sorted(rn.voice(ENV, n) for n in members.envs),
           "ports": ports, "layout": lay, UNITS_KEY: dict(UNITS)}
    # (a member effect's keyed slot too, renamed with its effect)
    keyed = sorted(rn.name(n) for n in getattr(spec, "keys", ()) if _node_of(n) in render)
    if keyed:                                     # only when a member is keyed
        doc[KEYED] = keyed
    # a member channel's bin, under its new letter (only one that holds anything)
    held = {}
    for name in render:
        c = G.channel_letter(name)
        b = list((bins or {}).get(c) or ()) if c is not None else []
        while b and b[-1] is None:
            b.pop()
        if b:
            held[G.channel_letter(rn.name(name))] = b
    if held:
        doc[MEDIA] = {"channels": dict(sorted(held.items()))}
    return doc, refused


# ---------------------------------------------------------------- spawn

@dataclass(frozen=True)
class Host:
    """What `spawn` reads of the loadable patch a patch lands in — a small
    read-only view the caller builds (`Host.of` from the live parts):

    - `names`: every render node the host's section has: a spawned node takes
      none of them;
    - `modifiers`: the modifier ids held (a new one is one past the highest,
      `modifiers.next_id`);
    - `next_voice` / `room`: each bank's `next_id()` (its high-water rule)
      and how many voices it may still add (none once its next id is past
      `modbank.MAX_ID`, as `Bank.refusal` says);
    - `macros`: the macros in use — a label or a subscriber in the table, or
      a row whose target is the macro (a macro's value alone is no use: the
      eight knobs always have one);
    - `desk`: the patch layer's desk rows; `routes`: the performer rows
      (`Bindings.owner` for every param is the first enabled performer on it).

    (No registry ids: a route onto a param the host lacks lands dormant, as
    any route does, and is no conflict — nothing here needs to ask.)"""

    names: frozenset[str] = frozenset()
    modifiers: tuple[str, ...] = ()
    # the analyzer nodes the host holds, by id: a spawned one takes none of them
    analyzers: frozenset[str] = frozenset()
    next_voice: Mapping[str, int] = field(default_factory=dict)
    room: Mapping[str, int] = field(default_factory=dict)
    macros: frozenset[str] = frozenset()
    desk: tuple[Binding, ...] = ()
    routes: tuple[Binding, ...] = ()

    @classmethod
    def of(cls, spec: G.GraphSpec | None, table, banks: Mapping[str, Any] | None = None) -> Host:
        """The view of a live preset: its landed `spec`, its `table`
        (`routing.Bindings`), its banks by scheme (each with `next_id()`,
        `MAX` and a length). Reads
        only. A bank not handed in starts one past the highest voice id the
        table names (a lane on a row, a modifier input, a depth subscriber)
        and past its default membership (LFO 5, envelope 6) — never on an
        id the host may hold."""
        rows = [*table.routes(), *table.desk()]
        used = {mid for mid, m in table.macros.items() if not m.empty}
        used |= {b.target for b in rows if is_macro(b.target)}
        named: dict[str, int] = {LFO: max(lfomod.LFOs.DEFAULT), ENV: max(LANE_ENVS)}
        addrs = [b.source for b in rows] + [b.when for b in rows if b.when]
        addrs += [a for m in getattr(table, "modifiers", ()) for a in m.inputs if a]
        addrs += [s.depth[0] for m in table.macros.values() for s in m.subs if s.depth]
        for a in addrs:
            hit = _lane(a)
            if hit is not None and hit[0] in named:
                named[hit[0]] = max(named[hit[0]], hit[1])
        nxt = {s: n + 1 for s, n in named.items()}
        room = {s: modbank.MAX for s in named}
        for s, b in (banks or {}).items():
            nxt[s] = int(b.next_id())
            room[s] = (0 if nxt[s] > modbank.MAX_ID
                       else int(getattr(b, "MAX", modbank.MAX)) - len(b))
        return cls(names=spec_names(spec),
                   modifiers=tuple(m.id for m in getattr(table, "modifiers", ())),
                   analyzers=frozenset(a.id for a in getattr(spec, "analyzers", ())),
                   next_voice=nxt, room=room, macros=frozenset(used),
                   desk=tuple(replace(b) for b in table.desk()),
                   routes=tuple(replace(b) for b in table.routes()))

    def owner(self, pid: str) -> Binding | None:
        """`Bindings.owner`: the one performer on `pid`, or None."""
        return next((b for b in self.routes if b.is_performer and b.target == pid), None)


@dataclass(frozen=True)
class Conflict:
    """One collision between a patch's row and the host (the conflict sheet),
    with enough for a two-way choice in words:

    - ``"desk"``: a desk control the host's patch layer maps
      (`Binding.overlaps`) — `control_or_source` the control, `host_target`
      the param the host has on it, `patch_target` the patch's;
    - ``"source"``: a one-owner source (`ONE_OWNER`: a hand axis, a pad
      stick) the host already sends onto another param — the same three;
    - ``"target"``: a patch route onto a param another performer owns
      (`Host.owner`) — `control_or_source` the param, `host_target` the
      host's source on it, `patch_target` the patch's source.

    `row` is the patch's row as the `Landing` holds it (renamed), `host_row`
    the host's row it collides with."""

    kind: str
    control_or_source: str
    host_target: str
    patch_target: str
    row: dict
    host_row: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Landing:
    """What spawning a patch into a host adds (`spawn`), renamed and placed,
    for the GRAPH page to land through its doors as one undo step: the rename map
    (only the ids that moved: ``{"acid": "acid.2", "mod.1": "mod.7",
    "lfo.1": "lfo.6"}``), the render `nodes` and internal `wires` (to join
    the host's section), the `values`, the `modifiers` entries, the `routes`
    and `desk` rows (JSON, as a loadable patch holds them), the `macros` (each
    member macro's label and subscribers), the bank voices `lfos` / `envs`,
    the `layout` moved to the drop point, the `group` entry (
    ``{"name", "patch", "nodes", "open": false}`` — **no `id`**: the caller numbers
    groups, the caller adds ``"id": "group.<n>"``), the `ports` with their
    ends renamed (each an open pin: one whose `was` the host lacks is no
    note), the `conflicts` (the conflict sheet; empty: land at once), the `wants`
    (the control-side sources by scheme head — ``cc``, ``hand``, ``axis@p2`` —
    each with the rows and modifier inputs that read it, for the caller to word)
    and the `notes` (a macro with no free number, a bank with no room)."""

    renames: dict[str, str]
    nodes: tuple[dict, ...]
    wires: tuple[dict, ...]
    values: dict[str, Any]
    modifiers: tuple[dict, ...]
    routes: tuple[dict, ...]
    desk: tuple[dict, ...]
    macros: dict[str, dict]
    lfos: tuple[int, ...]
    envs: tuple[int, ...]
    layout: dict[str, list[float]]
    group: dict
    ports: tuple[dict, ...]
    conflicts: tuple[Conflict, ...]
    wants: dict[str, tuple[dict, ...]]
    notes: tuple[str, ...]
    # the param group a patch of one group replaces the values of
    # ("" for a canvas fragment): its `values` are the group's, landed over
    # the group's fresh values (`Library.resolved`), nothing else moves
    replaces: str = ""
    # the members keyed (black is clear), renamed — into the host's `keys`
    keys: tuple[str, ...] = ()
    # the member channels' bins, under their new letters — into the
    # host's channels
    bins: dict[str, list] = field(default_factory=dict)
    # the member channels no letter was left for. Not empty: this landing
    # does not land (`refusal`)
    full: tuple[str, ...] = ()
    # the device members, as they land in the environment (`device_plan`)
    devices: tuple[dict, ...] = ()

    @property
    def refusal(self) -> str | None:
        """Why this landing cannot land, in words, or None: what the loadable patch
        has to delete first (`NO_LETTER_WORDS`)."""
        if self.full:
            return NO_LETTER_WORDS.format(name=self.group.get("name") or "the patch")
        return None


def node_members(names: Iterable[str]) -> _Members:
    """Render nodes `names` as members, to ask whose a param is (`owns`)."""
    return _Members(tuple(names))


def _group_landing(p: Patch) -> Landing:
    """`spawn` of a patch of one param group (a module preset's
    load): no node, row or voice, so nothing is renamed and nothing can
    conflict — the group's values, to replace that group's."""
    return Landing(renames={}, nodes=(), wires=(), values=dict(p.values), modifiers=(),
                   routes=(), desk=(), macros={}, lfos=(), envs=(), layout={}, group={},
                   ports=(), conflicts=(), wants={}, notes=(), replaces=p.group)


def _taken(names: Iterable[str]) -> dict[str, set[int]]:
    out: dict[str, set[int]] = {}
    for name in names:
        base, n, _ = _family(name)
        out.setdefault(base, set()).add(n)
    return out


def _names_dropped(r: Mapping, gone: _Members) -> bool:
    """Does row `r` name a member that did not spawn (its lane, its param)?"""
    return gone.own_lane(r.get("source")) or gone.owns(r.get("target")) or (
        isinstance(r.get("when"), str) and gone.own_lane(r["when"]))


def _sub_dropped(s: Any, gone: _Members) -> bool:
    """Does macro subscriber `s` name a member that did not spawn — a base
    on its param, a depth on a route from its lane or onto its param?"""
    if not isinstance(s, Mapping):
        return True
    if gone.owns(s.get("base")):
        return True
    dep = s.get("depth")
    return isinstance(dep, Mapping) and (gone.own_lane(dep.get("source"))
                                         or gone.owns(dep.get("target")))


def spawn(doc: Mapping, host: Host, at: tuple[float, float] = (0.0, 0.0), *,
          patch: str | None = None, another: str = "") -> Landing:
    """What spawning patch `doc` into `host` at canvas point `at` would add
    — the pure half of *spawn*. Writes nothing.

    Renames, in the patch's order: a render node takes the lowest instance
    of its base the host does not hold (`graphview._new_instance`'s rule:
    `acid.1` → `acid.2` where the host has `acid.1`; a hands node and its
    layer and guide move together; a shape `shape.1` → `shape.2`); a
    modifier one past the highest the host
    holds (`modifiers.next_id`); an LFO or envelope the bank's next id (its
    high-water rule; an envelope 6 or more), none when the bank is full or
    its ids are used up (a note; its rows and the subscribers on its lane
    not spawned, a modifier input reading it left empty and said — never
    its old number, which would read the host's voice). The lowest free
    instance may be one a host's dormant rows still name (a removed
    `acid.2`'s): they wake with the spawn, as after an add on the canvas.
    An analyzer node keeps its id where the host holds none of it, else takes
    the lowest free ``<id><k>`` from 2 (`bass` → `bass2`), its params
    ``band.<id>.*`` and its lanes ``lane@<id>`` renamed with it.
    Only the patch's own wires land: a crossing is a port, an open pin.
    A value lands only for a member's param. A macro keeps its number when the host
    does not use it, else takes the lowest free of the eight, else is a
    note — ``"macro.2: no free macro — its subscribers not spawned"`` — and
    it, its value and every row onto it stay out, the rest spawned.

    Lists the conflicts (`Conflict`) and the wants; a spawn twice into one
    host has its second copy's control rows collide with the first's, row by
    row. `patch` is the group's provenance slug (default: the name's).

    The device members (`DEVICES`) are `Landing.devices`, for the
    environment (`device_plan`): their roles as saved, or, landing a second
    unit, suffixed by `another` (`device_role`), with every row on their
    lanes renamed alike. What they feed is no want.

    A patch of one param group (`GROUP_KEY`, what a module preset
    was) spawns as its values alone, `Landing.replaces` naming the group
    (`host` is not read: nothing of it can collide)."""
    p = read(doc)
    if p.group:
        return _group_landing(p)
    m = p.members
    rn = _Renamer(m)
    notes: list[str] = []
    gone = {MOD: [], LFO: [], ENV: [], MACRO: []}
    taken = _taken(host.names)
    letterless: list[str] = []
    for name in sorted(m.render, key=lambda x: (_family(x)[0], _family(x)[1])):
        base, n, _ = _family(name)
        if (base, n) in rn.render:
            continue
        hold = taken.setdefault(base, set())
        if _kind(name) == "scene" and n != 1:
            # (a numbered scene lands numbered, never as the first, named
            # apart: `scene`)
            hold.add(1)
        new = next(k for k in range(1, len(hold) + 2) if k not in hold)
        if base == CHANNEL and new > len(G.MEDIA_CHANNELS):
            letterless.append(name)          # no letter left: the landing is refused
            rn.render[(base, n)] = n
            continue
        hold.add(new)
        rn.render[(base, n)] = new
    # an analyzer node keeps its id where the host has none of it, else takes
    # the lowest `<id><k>` free (`bass` → `bass2`): its params and lanes with it
    held_ids = set(host.analyzers)
    for ident in m.analyzers:
        new, k = ident, 2
        while new in held_ids:
            new, k = f"{ident}{k}", k + 1
        held_ids.add(new)
        rn.analyzers[ident] = new
    nxt = modmod.number(modmod.next_id(host.modifiers)) or 1
    rn.voices[MOD] = {n: nxt + k for k, n in enumerate(m.mods)}
    for scheme in VOICES:
        start = int(host.next_voice.get(scheme, 1))
        if scheme == ENV:
            start = max(start, FIRST_ENV)
        room = host.room.get(scheme)
        out = {}
        for k, n in enumerate(m.ids(scheme)):
            why = (f"the {scheme} bank is full" if room is not None and k >= room
                   else f"{scheme} ids are used up ({modbank.MAX_ID} is the highest)"
                   if start + len(out) > modbank.MAX_ID else None)
            if why is not None:
                gone[scheme].append(n)
                notes.append(NO_VOICE_NOTE.format(vid=f"{scheme}.{n}", why=why))
                continue
            out[n] = start + len(out)
        rn.voices[scheme] = out
        rn.gone[scheme] = set(gone[scheme])
    used = set(host.macros)
    mac_map = {}
    for n in m.macros:
        mid = f"{MACRO}.{n}"
        if mid not in used:
            new = n
        else:
            new = next((k for k in range(1, MACROS + 1) if f"{MACRO}.{k}" not in used), None)
        if new is None:
            gone[MACRO].append(n)
            notes.append(NO_MACRO_NOTE.format(mid=mid))
            continue
        used.add(f"{MACRO}.{new}")
        mac_map[n] = new
    rn.voices[MACRO] = mac_map
    lost = _Members((), tuple(gone[MOD]), tuple(gone[LFO]), tuple(gone[ENV]),
                    tuple(gone[MACRO]))
    kept = _Members(m.render, m.mods, tuple(n for n in m.lfos if n not in gone[LFO]),
                    tuple(n for n in m.envs if n not in gone[ENV]),
                    tuple(n for n in m.macros if n not in gone[MACRO]), m.analyzers)
    # the rename map: what moved
    renames: dict[str, str] = {}
    for name in m.render:
        if rn.name(name) != name:
            renames[name] = rn.name(name)
    for scheme in (MOD, LFO, ENV, MACRO):
        for n, new in rn.voices[scheme].items():
            if new != n:
                renames[f"{scheme}.{n}"] = f"{scheme}.{new}"
    for ident, new in rn.analyzers.items():
        if new != ident:
            renames[analyzer_canvas(ident)] = analyzer_canvas(new)
    nodes = tuple(rn.entry(e) for e in p.nodes)
    # only the patch's own wires, both ends members: a crossing is a port, an
    # open pin — never a wire landed by its saved name, whatever the file
    held = set(m.render)
    wires = tuple(rn.wire(w) for w in p.wires
                  if isinstance(w.get("from"), str) and isinstance(w.get("to"), str)
                  and _node_of(w["from"]) in held
                  and _node_of(w["to"].rpartition(".")[0]) in held)
    # a patch never sets a host param, for any caller, not only one that ran `check`: a member's params only
    values = {rn.param(k): v for k, v in p.values.items() if m.owns(k) and not lost.owns(k)}
    mods = []
    for x in p.modifiers:
        y = rn.modifier(x)
        ins = x.get("in")
        for i, a in enumerate([ins] if isinstance(ins, str) else list(ins or ())):
            if a and lost.own_lane(a):
                hit = _lane(a)
                notes.append(NO_INPUT_NOTE.format(mid=y.get("id"), k=i + 1,
                                                  vid=f"{hit[0]}.{hit[1]}"))
        mods.append(y)
    mods = tuple(mods)
    devices = _device_entries(p.devices, another)
    dev_roles = {str(a["role"]): str(b["role"]) for a, b in zip(p.devices, devices)}
    routes = tuple({**r, "source": _renamed_lanes(r.get("source"), dev_roles)} if another
                   else r for r in (rn.row(r) for r in p.routes if not _names_dropped(r, lost)))
    desk = tuple(rn.row(r) for r in p.desk if not _names_dropped(r, lost))
    macros = {}
    for k, v in p.macros.items():
        if _macro_n(k) in gone[MACRO]:
            continue
        subs = [s for s in v.get("subs") or () if not _sub_dropped(s, lost)]
        macros[f"{MACRO}.{rn.voice(MACRO, _macro_n(k))}"] = rn.macro({**v, "subs": subs})
    lfos = tuple(rn.voice(LFO, n) for n in kept.lfos)
    envs = tuple(rn.voice(ENV, n) for n in kept.envs)
    ax, ay = float(at[0]), float(at[1])
    lay_ok = set(kept.canvas())
    layout = {rn.canvas(cid): [round(xy[0] + ax), round(xy[1] + ay)]
              for cid, xy in p.layout.items() if cid in lay_ok}
    canvas = [rn.canvas(cid) for cid in kept.canvas()]
    group = {"name": p.name, "patch": slug(p.name) if patch is None else patch,
             "nodes": canvas, "open": False}
    if devices:
        group[DEVICES] = [str(e["role"]) for e in devices]
    ports = tuple(rn.port(x) for x in p.ports)
    # the conflicts: against the host as it stands
    conflicts: list[Conflict] = []
    for r in desk:
        b = Binding.from_json({**r, "layer": "preset"})
        hit = next((h for h in host.desk if b.overlaps(h)), None)
        if hit is not None:
            conflicts.append(Conflict("desk", b.source, hit.target, b.target, dict(r),
                                      _desk_row(hit)))
    for r in routes:
        b = Binding.from_json(r)
        if not b.is_performer:
            continue
        if base_scheme(b.head) in ONE_OWNER:
            hit = next((h for h in host.routes if h.is_performer and h.source == b.source
                        and h.target != b.target), None)
            if hit is not None:
                conflicts.append(Conflict("source", b.source, hit.target, b.target, dict(r),
                                          hit.to_json()))
                continue
        owner = host.owner(b.target)
        if owner is not None:
            conflicts.append(Conflict("target", b.target, owner.source, b.source, dict(r),
                                      owner.to_json()))
    # the wants: every control-side source, by its scheme head (qualifier kept),
    # less what the patch's own devices feed
    wants: dict[str, list[dict]] = {}
    fed = {f"lane@{e['role']}" for e in devices}
    own = _Members(kept.render, tuple(rn.voice(MOD, n) for n in kept.mods), lfos, envs,
                   tuple(rn.voice(MACRO, n) for n in kept.macros),
                   tuple(rn.analyzer(a) for a in kept.analyzers))
    for r in (*routes, *desk):
        src = r.get("source")
        if isinstance(src, str) and _lane(src) is None and not own.own_lane(src):
            head = Binding.from_json(r).head
            if head not in fed:
                wants.setdefault(head, []).append(dict(r))
    for x in mods:
        ins = x.get("in")
        for a in ([ins] if isinstance(ins, str) else list(ins or ())):
            if a and _lane(a) is None:
                wants.setdefault(Binding(a, "").head, []).append(
                    {"source": a, "modifier": x.get("id")})
    return Landing(renames=renames, nodes=nodes, wires=wires, values=values, modifiers=mods,
                   routes=routes, desk=desk, macros=macros, lfos=lfos, envs=envs,
                   layout=layout, group=group, ports=ports, conflicts=tuple(conflicts),
                   wants={k: tuple(v) for k, v in wants.items()}, notes=tuple(notes),
                   full=tuple(letterless),
                   keys=tuple(sorted(rn.name(k) for k in p.keys
                                     if _node_of(k) in m.render)),
                   bins={_letter(rn.name(G.channel_name(c))): list(b)
                         for c, b in p.bins.items()},
                   devices=devices)


def is_control_source(addr: str) -> bool:
    """Is `addr` a control-side source — not a modulation lane (``mod:``,
    ``lfo:``, ``env:``)? Open-ended, as `routing.is_continuous` is: any
    other scheme, a ``cc:`` or an OSC role, qualified or not."""
    return _lane(addr) is None


__all__ = [
    "CONTROL",
    "DEVICE_FIELDS",
    "INSIDE",
    "INTO",
    "KIND",
    "OUT",
    "SCHEMA",
    "Conflict",
    "DevicePlan",
    "Host",
    "Landing",
    "Patch",
    "check",
    "crossing",
    "entry_name",
    "held_words",
    "input_side",
    "is_control_source",
    "lift",
    "read",
    "select",
    "side",
    "slug",
    "spawn",
    "spec_names",
    "sub_side",
    "touches",
    "wire_type",
]
