"""Listening tags: a param says what kind of thing it listens to, and this
Mac says what that is.

A route names a source by its address (``lane@analyzer:1``), so it holds only
where that analyzer and that band are. A **tag** (`Tag`) names a *kind* of
performer instead, in the words of `INPUTS`:

- ``audio:bass`` … one named audio input; ``audio``, any of them;
- ``audio:bass@Kick``, that input as the analyzer named Kick hears it; on a
  Mac with no analyzer of that name, ``audio:bass``;
- ``tempo:beat`` / ``tempo:bar``, one named tempo input; ``tempo``, any.

The tags are the loaded patch's: saved in it (`KEY`), carried by its groups,
undone on its deck. What each input *is* on this Mac is the meta controller's
list (`Inputs`): it fills itself from the analyzer the desk controls, and an
input a person points at a source of their own stays there, for every patch.
`metastore` keeps only what a person pointed.

**The match** (`match`) is a fixed rule, never a guess: a named tag gets its
input; the "any" tags of a kind are dealt that kind's inputs round in `DEAL`'s
order, the first tag the first input. A tag keeps its place in the deal
whether or not a route holds its param, so pinning one moves no other.

Which source an input fills itself with is settled when a patch loads, or when
a person asks (`Bindings.rematch`), per deck: an analyzer that comes or goes
between moves nothing, and a load on one deck moves nothing on the other. An
input with nothing yet takes the first analyzer that comes.

What a match becomes is a row the router runs (`routing.Bindings.heard`):
derived, in no file and no list of rows, and waiting under any route a person
made on the same param.

A leaf but for `bands`, `modspec`, `motion` and `writes`: no table, no
registry, no audio engine.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from . import writes
from .bands import BANDS
from .modspec import CLOCK_SCHEME
from .motion import Motion

KEY = "listens"              # the patch's section: a list of tags, in the order they deal
AUDIO, TEMPO = "audio", "tempo"


@dataclass(frozen=True)
class Input:
    """One named input: its `id`, its `kind` (`AUDIO`, `TEMPO`), its `label`,
    and what it fills itself with: the band nearest `centre` (Hz), or `source`."""

    id: str
    kind: str
    label: str
    centre: float = 0.0
    source: str = ""


def _audio(ident: str, label: str, band: str) -> Input:
    b = next(b for b in BANDS if b.id == band)
    return Input(ident, AUDIO, label, centre=math.sqrt(b.lo * b.hi))


# the named inputs, in the order a page lists them. An id is written in
# patches and in machine.json, so it never changes; a label may
INPUTS = (_audio("sub", "sub", "sub"), _audio("bass", "bass", "bass"),
          _audio("lowmid", "low mid", "midb"), _audio("mid", "mid", "mid"),
          _audio("upper", "upper", "upr"), _audio("air", "air", "air"),
          Input("beat", TEMPO, "beat", source=f"{CLOCK_SCHEME}:beat"),
          Input("bar", TEMPO, "bar", source=f"{CLOCK_SCHEME}:bar"))
BY_ID = {i.id: i for i in INPUTS}
KINDS = (AUDIO, TEMPO)
# the order each kind's inputs are dealt to its "any" tags: the ones that
# move most in most music first
DEAL: dict[str, tuple[str, ...]] = {AUDIO: ("bass", "mid", "upper", "sub", "lowmid", "air"),
                                    TEMPO: ("beat", "bar")}


def parts(to: str) -> tuple[str, str, str]:
    """(the kind, the input's id, the analyzer's name) of what a tag listens
    to, "" for what it does not say."""
    kind, _, rest = to.partition(":")
    name, _, at = rest.partition("@")
    return kind, name, at


def at_key(ident: str, analyzer: str) -> str:
    """Input `ident` of the analyzer named `analyzer`, as `Inputs.fill` keys
    it: a name is the same in any case."""
    return f"{ident}@{analyzer.strip().casefold()}"


def words(to: str) -> str:
    """What a tag listens to, as the panel says it: ``audio: bass``, ``audio: any``."""
    kind, name, at = parts(to)
    said = f"{kind}: {BY_ID[name].label if name in BY_ID else name or 'any'}"
    return f"{said} · {at}" if at else said


def choices() -> list[tuple[str, str]]:
    """Every (what a tag may listen to, its words), each kind's "any" first."""
    out = []
    for kind in KINDS:
        out.append((kind, words(kind)))
        out += [(f"{kind}:{i.id}", words(f"{kind}:{i.id}")) for i in INPUTS if i.kind == kind]
    return out


_CHOICES = frozenset(to for to, _ in choices())


def known(to: object) -> bool:
    """May a tag listen to `to`: one of `choices`, or a named audio input of
    an analyzer by name (``audio:bass@Kick``)?"""
    if not isinstance(to, str):
        return False
    kind, name, at = parts(to)
    if "@" in to:
        return kind == AUDIO and bool(name) and bool(at.strip()) and f"{kind}:{name}" in _CHOICES
    return to in _CHOICES


@dataclass(frozen=True)
class Tag:
    """`param` listens to `to` (`choices`), acting as a route would: `op`
    (``push`` or ``position``) at `depth`, travelling with `motion` (None: its
    source's own feel). Raises `ValueError` for one that says none of that."""

    param: str
    to: str
    op: str = "push"
    depth: float = 1.0
    motion: Motion | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.param, str) or not self.param:
            raise ValueError("a listening tag names no param")
        if not known(self.to):
            raise ValueError(f"{self.param} listens to {self.to!r}, which is nothing "
                             "this build knows")
        if self.op not in ("push", "position"):
            raise ValueError(f"{self.param} listens by {self.op!r}, not push or position")
        if (isinstance(self.depth, bool) or not isinstance(self.depth, (int, float))
                or not math.isfinite(self.depth)):
            raise ValueError(f"{self.param} listens at depth {self.depth!r}, which is no number")

    @property
    def kind(self) -> str:
        return self.to.partition(":")[0]

    @property
    def name(self) -> str:
        """The input it names; "" for any of its kind."""
        return parts(self.to)[1]

    @property
    def at(self) -> str:
        """The analyzer it names; "" for whichever the input reads."""
        return parts(self.to)[2]

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"param": self.param, "to": self.to, "op": self.op,
                               "depth": self.depth}
        if self.motion is not None:
            out["motion"] = self.motion.to_json()
        return out

    @classmethod
    def from_json(cls, doc: Any) -> Tag:
        if not isinstance(doc, Mapping):
            raise TypeError("a listening tag that is no object")
        return cls(doc.get("param", ""), doc.get("to", ""), doc.get("op", "push"),
                   doc.get("depth", 1.0), Motion.from_json(doc.get("motion")))


def read(doc: Any) -> tuple[tuple[Tag, ...], list[str]]:
    """(the tags of a patch's `KEY` section, a note for each entry left out):
    one that does not read, or a second on a param."""
    if doc is None:
        return (), []
    if not isinstance(doc, list):
        return (), [f"dropped {KEY}: not a list"]
    out: dict[str, Tag] = {}
    notes = []
    for d in doc:
        try:
            tag = Tag.from_json(d)
        except (ValueError, TypeError, AttributeError) as e:
            notes.append(f"dropped a listening tag: {e}")
            continue
        if tag.param in out:
            notes.append(f"dropped a second listening tag on {tag.param}")
            continue
        out[tag.param] = tag
    return tuple(out.values()), notes


def with_tag(tags: Iterable[Tag], tag: Tag) -> tuple[Tag, ...]:
    """`tags` with `tag` on its param: in the place of the one there, else last."""
    tags = tuple(tags)
    if any(t.param == tag.param for t in tags):
        return tuple(tag if t.param == tag.param else t for t in tags)
    return (*tags, tag)


def without(tags: Iterable[Tag], param: str) -> tuple[Tag, ...]:
    return tuple(t for t in tags if t.param != param)


def deal(tags: Iterable[Tag]) -> dict[str, str]:
    """Which input each tag gets: param → input id."""
    out: dict[str, str] = {}
    dealt: dict[str, int] = dict.fromkeys(KINDS, 0)
    for t in tags:
        if t.name:
            out[t.param] = t.name
            continue
        order = DEAL[t.kind]
        out[t.param] = order[dealt[t.kind] % len(order)]
        dealt[t.kind] += 1
    return out


def fill(analyzer: Any) -> dict[str, str]:
    """What the inputs fill themselves with: input id → source. An audio one
    the band of `analyzer` (an `audio.Listener`; None: no analyzer) whose centre is
    nearest its own by ear, the lower of two as near; a tempo one its clock lane."""
    out = {i.id: i.source for i in INPUTS if i.source}
    if analyzer is None or not len(analyzer.chain.spec):
        return out
    spec = list(analyzer.chain.spec)
    for i in INPUTS:
        if i.kind == AUDIO:
            k = min(range(len(spec)),
                    key=lambda k: (abs(math.log2(max(spec[k].f, 1e-6) / i.centre)), k))
            out[i.id] = f"lane@{analyzer.id}:{k}"
    return out


class Inputs:
    """The meta controller's list of named inputs, one for every deck.
    `pointed`: input id → the source a person pointed it at, replaced whole
    (`put`), so a reader compares it by identity. `controls` answers the
    analyzer the desk controls (`audio.AudioEngine.controls`), `listed` every
    analyzer there is (`audio.AudioEngine.listed`)."""

    def __init__(self, controls: Callable[[], Any] | None = None,
                 listed: Callable[[], Iterable[Any]] | None = None):
        self.controls = controls
        self.listed = listed
        self.pointed: dict[str, str] = {}

    def put(self, pointed: Any) -> None:
        """The list as `pointed` says it; an entry that names no input, or no
        source, is left out."""
        self.pointed = {i.id: s for i in INPUTS if isinstance(pointed, Mapping)
                        and isinstance(s := pointed.get(i.id), str) and ":" in s}
        writes.mark()

    def point(self, ident: str, source: str | None) -> None:
        """Input `ident` reads `source`; None: it fills itself again."""
        now = {k: v for k, v in self.pointed.items() if k != ident}
        self.put(now if source is None else {**now, ident: source})

    def fill(self) -> dict[str, str]:
        """What the inputs would fill themselves with now (`fill`)."""
        return fill(self.controls() if self.controls is not None else None)

    def fill_named(self, tags: Iterable[Tag]) -> dict[str, str]:
        """The inputs `tags` name an analyzer for, each under its `at_key`, of
        the analyzers there are now; one with no such analyzer is left out.
        Of two analyzers of one name, the first listed."""
        want = {at_key(t.name, t.at): t for t in tags if t.at}
        if not want or self.listed is None:
            return {}
        out: dict[str, str] = {}
        for lst in self.listed():
            keys = {k: t.name for k, t in want.items()
                    if k not in out and k == at_key(t.name, lst.label)}
            if keys:
                got = fill(lst)
                out.update({k: got[name] for k, name in keys.items() if name in got})
        return out


@dataclass(frozen=True)
class Match:
    """`tag` matched: the `input` it got and that input's `source`, None while
    the input has none."""

    tag: Tag
    input: str
    source: str | None


def match(tags: Iterable[Tag], sources: Mapping[str, str]) -> tuple[Match, ...]:
    """Each of `tags` with what it listens to, over `sources` (input id, or
    the `at_key` of one an analyzer is named for → source): the same tags and
    sources make the same matches."""
    tags = tuple(tags)
    dealt = deal(tags)

    def source(t: Tag) -> str | None:
        own = sources.get(at_key(t.name, t.at)) if t.at else None
        return sources.get(dealt[t.param]) if own is None else own
    return tuple(Match(t, dealt[t.param], source(t)) for t in tags)


def renamed(tag: Tag, param: str) -> Tag:
    """`tag` on another param."""
    return replace(tag, param=param)
