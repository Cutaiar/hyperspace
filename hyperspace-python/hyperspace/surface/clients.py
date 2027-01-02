"""Who a client is and what it may do: its id, its role, and the show-safety
allowlist the engine enforces for each role.

A **role** grants verbs and params (DECISIONS, "The control API"):

- ``panel``: every verb, every param a person may set from the control
  window, the meta controller's included.
- ``performer`` (a language client such as Telephone): the performance part
  only, the params a loadable patch holds (`params.part_of` is ``"patch"``),
  less the knobs that can cost a frame (`COST_KNOBS`). The meta controller's
  params (the outputs, the dim and the crossfade, tempo, the desk, the
  analyzers, the bank, the panel's own), files, devices and outputs are
  refused in words.
  Its undo and redo reach only a step it made itself.
- ``plugin`` (the DAW plugin): as ``performer``, less the graph's verbs,
  and with the loaded patch as one blob, out and back in (``patch_out``,
  ``patch_in``: `blob`), and the routes from its own lanes, made and taken
  out (``route``, ``unroute``: `own_lane`), into any param a route may drive,
  a cost knob among them, as a person's route from the panel may.

The allowlist lives here, in the engine, so no client's copy of it can drift:
a client's grammar may mirror it, never stand in for it.

- ``controller``: a person's hand on a desk, whose mapping the engine keeps
  (`midi.MidiIO`). It is no role a hello over the wire may say. It writes
  what a person may, the meta controller's params included, by the verbs a
  control's row needs. **Its commands are no undo steps of their own**: a knob
  turned is many, and undo makes one step of a turn as it does of any other
  hand's (`undo`). No ``written`` event names them either, one for each move of
  a knob being more than any client wants; the feed and the ``serial`` say it.

A client may ask to be refused rather than asked (`Client.refuse_questions`):
where a command would open a question, the engine refuses it instead.

Imports `params`, `devicecatalog` (the lanes' scheme) and the package's `refusal`."""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass, field
from typing import Any

from ..devicecatalog import CONTROL
from ..params import Kind, Param, is_meta_id, part_of
from .refusal import ALIAS, COST, META, OUTSIDE, ROLE, Refusal

PANEL, PERFORMER, PLUGIN = "panel", "performer", "plugin"
ROLES = (PANEL, PERFORMER, PLUGIN)      # what a hello over the wire may say
CONTROLLER = "controller"               # …and what the engine alone makes

# role → the verbs it may send (None: every verb)
VERBS_OF: dict[str, frozenset[str] | None] = {
    PANEL: None,
    CONTROLLER: frozenset({"set", "nudge", "press", "touch", "keep_live", "complete"}),
    PERFORMER: frozenset({"set", "nudge", "press", "ramp", "cancel", "undo", "redo",
                          "wire", "unwire", "drop", "picture", "select"}),
    PLUGIN: frozenset({"set", "nudge", "press", "ramp", "cancel", "undo", "redo", "select",
                       "patch_out", "patch_in", "route", "unroute"}),
}

# the knobs that can cost a frame, by id: taps, iterations, copy counts,
# frames held in GPU memory, resolution, the dream's layer, the style's size, what a transfer prepares again. DEBT: cost-knobs-by-pattern
COST_KNOBS = re.compile(r"""^(?:
      (?:bloom|prism|zoomblur)\.\d+\.taps
    | mandel\.\d+\.(?:iters|size|interior|tier|skip|dive_at|dive_snap|dive_next)
    | instances\.\d+\.count
    | doublevision\.\d+\.copies
    | octaves\.\d+\.octaves
    | shape\.\d+\.frac_(?:detail|far)
    | delay\.\d+\.depth
    | resize\.\d+\.size
    | segment\.\d+\.quality
    | dream\.\d+\.(?:layer|steps|octaves)
    | style\.\d+\.quality
    | transfer\.\d+\.(?:freedom|quality|prepare)
    | flow\.\d+\.(?:size|levels|window|steps|spread)
)$""", re.VERBOSE)

META_WORDS = "{pid} is the meta controller's, set by a person at the desk or before the show; a {role}'s command may not write it"
COST_WORDS = "{pid} can cost a frame; a {role}'s command may not move it"
ALIAS_WORDS = "{pid} is a view onto another param; write that one"
OUTSIDE_WORDS = "{pid} is no part of a patch; a {role}'s command may not write it"
ROLE_WORDS = "a {role} client may not {verb}"
LANE_WORDS = "a {role} routes its own lanes alone (control:{prefix}.…), not {source}"
TEXT_WORDS = "{pid} is text, which only a panel sets; a {role}'s command may not write it"


@functools.lru_cache(maxsize=8192)
def _meta(pid: str) -> bool:
    """`is_meta_id`, kept by id: an id's part never changes, and a snapshot asks of every param."""
    return is_meta_id(pid)


@dataclass
class Client:
    """One connection: its `id` (unique while it is connected), its `role`,
    and the `pointer` to the deck its commands land on (`pointer.Pointer`;
    None: the surface's one deck); `prefix` is what the lanes it feeds are
    named under (empty: it feeds none)."""

    id: str
    role: str
    pointer: Any = None
    refuse_questions: bool = False
    said: dict[str, Any] = field(default_factory=dict)    # what its hello carried
    feed: Any = None                                      # its fast feed (`read.Feed`), if it watches
    selected: str | None = None                           # the node it has selected (`select`)
    prefix: str = ""

    def may(self, verb: str) -> Refusal | None:
        """Why this client may not send `verb`, or None."""
        verbs = VERBS_OF.get(self.role, frozenset())
        if verbs is None or verb in verbs:
            return None
        return Refusal(ROLE, ROLE_WORDS.format(role=self.role, verb=verb))

    def own_lane(self, source: Any) -> Refusal | None:
        """Why this client may not make or take out a route from `source`, or
        None: a ``plugin`` has only the lanes it feeds itself."""
        if self.role != PLUGIN:
            return None
        prefix = self.__dict__.get("prefix", "")      # (a session from before a hot reload has none)
        if prefix and isinstance(source, str) and source.startswith(f"{CONTROL}:{prefix}."):
            return None
        return Refusal(ROLE, LANE_WORDS.format(role=self.role, prefix=prefix, source=source))

    def owns(self, source: Any) -> bool:
        """Is `source` a lane this ``plugin`` feeds: it may move a param from
        one of its own to another with nobody to ask."""
        return self.role == PLUGIN and self.own_lane(source) is None

    def can_write(self, p: Param) -> bool:
        """Has this client a command that writes `p`: the allowlist lets it,
        `p` is no text unless the client is a panel (a ``set`` by ``text`` is
        the panel's alone), and its role has the verb `p` takes (`press` for a
        trigger, `set` for the rest)."""
        if (p.kind is Kind.TEXT and self.role != PANEL) or self.may_write(p) is not None:
            return False
        return self.may("press" if p.kind is Kind.TRIGGER else "set") is None

    def may_write(self, p: Param) -> Refusal | None:
        """Why this client may not write `p`'s base, or None: the allowlist."""
        if self.role in (PANEL, CONTROLLER):
            return None
        if p.kind is Kind.TEXT:
            return Refusal(OUTSIDE, TEXT_WORDS.format(pid=p.id, role=self.role))
        if p.alias:
            return Refusal(ALIAS, ALIAS_WORDS.format(pid=p.id))
        if _meta(p.id):
            return Refusal(META, META_WORDS.format(pid=p.id, role=self.role))
        if part_of(p) != "patch":
            return Refusal(OUTSIDE, OUTSIDE_WORDS.format(pid=p.id, role=self.role))
        if COST_KNOBS.match(p.id):
            return Refusal(COST, COST_WORDS.format(pid=p.id, role=self.role))
        return None

