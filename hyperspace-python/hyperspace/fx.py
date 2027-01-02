"""Effects — fullscreen shader passes, each where the graph wires it.

An effect is one GLSL file in ``hyperspace/shaders/fx/``: a function
``vec4 effect(vec2 uv)`` plus the uniforms it reads, each annotated so the
registry can declare it. Nothing about an effect lives in Python — drop a
file in the folder and it can be added to the graph, each node of it
``<file>.<n>`` from 1 (``acid.1``, ``acid.2``) with its faders as ordinary
registry params (``<node id>.<uniform>``: ``acid.1.amount``): MIDI-learnable,
routable from an audio lane, saved by loadable patches and projects. Edit a file
while the app runs and it recompiles on save; a compile error keeps the
last good program and shows the message on the page.

The file format (see any file in the folder; ``_lib.glsl`` holds the
helpers every effect can call)::

    // @label  Trip warp            the name on the page
    // @order  20                   read only by the migration (below)
    // @blend  mix                  mix | add | screen | multiply — how its
                                    output lands on its input
    // @speed  1                    the default time rate
    // @mix    1                    the default wet/dry (0: starts as a no-op)
    // @tip    …                    one line for the tooltip
    // @family distort              the effect picker's group; none:
                                    the band its @order sits in (`previews`)
    // @hook   mandel               a Python half: `HOOKS` names the
                                    module that runs the pass and its drives
    // @pair   u_cx u_cy "Centre"   two params drawn as one XY pad
    // @volume u_cx u_cy u_amount "Burst"   …three as an XYZ volume
    // @section "Glow" amount radius    a titled group of the strip, by key; a
                                    `folded` before the keys starts it shut
    uniform float u_amount;  // @param 0 2 0.5 "Amount" tooltip text…
    uniform float u_scale;   // @param 0.5 12 3 log "Scale" …
    uniform int   u_count;   // @param 2 16 6 "Count" …    (int uniform → integer param)
    vec4 effect(vec2 uv) { return src(uv + …); }

``@param lo hi default [log] [wrap] [amount] [knob] [bipolar|unipolar] "Label" tip`` —
the uniform name without its ``u_`` is the id suffix. ``bipolar`` and
``unipolar`` say how the panel draws the fader, and nothing else:
bipolar fills from its zero with a detent there, unipolar from the left.
Neither said, the panel infers it (`ui_fields.marks_of`: a range across 0
with a 0 default is bipolar). ``amount`` marks a
param whose range is 0 … hi with a meaningful zero — how much of the
effect there is — and puts it on the zero-safe log taper
(`amount_taper`: position 0 is off, then ten doublings up to hi), so a
knob reaches 0.05 of the range as easily as 0.5; it needs ``lo`` 0, a
float uniform, and neither ``log`` nor ``wrap``. ``knob`` draws the param as a rotary
knob in the strip (`Param.widget`), side by side with its neighbours that
are knobs; storage, routes and saves are the same as a slider's. A discrete choice is
``uniform int u_mode; // @param choice [compress|gradient] 0 "Mode" tip``:
the names in brackets, ``|`` between them, then the default's index — an
enum param the strips draw as a picker (a combo), never a slider; the
uniform gets the index. Every effect also gets four params
of its own: ``on``, ``mix`` (wet/dry against its input), ``speed`` (the
rate its clock ``u_phase`` runs at — integrated here, so a lane riding
the speed never jumps the phase; on the signed exponential taper
`T_SPEED`, stop in the middle, ±8× at the ends) and ``blend``. There is
no bypass or mix over every effect: each runs at its own settings.

**No shader multiplies time by a param**: ``u_phase * u_drift`` shifts the
field by ``phase × Δdrift`` — whole screens, hours into a set — on one
knob step.
A rate-like param is integrated here and the shader reads the phase::

    // @clock u_drift_t drift          a second clock: u_drift_t += speed × drift × dt
    // @clock u_pulse_t pulse tau      …wrapped to 2π (any period > 0, or `tau`)
    // @clock u_cells_t drift*scale    a product of params: speed × drift × scale × dt

``@clock <uniform> <rate-param>[*<rate-param>…] [period]``: the uniform (``u_…``, one
the file does not declare — this module does, beside ``u_phase``) is a
phase this module integrates every frame, ``speed × <rate-param> × dt``
(the rate is one of the file's own ``@param`` keys, and the effect's
speed fader still scales it, as it scaled ``u_phase``), so while the knob
is still ``u_drift_t`` equals today's ``u_phase * u_drift``, and when the
knob moves only the rate changes, never where the field is. With a
period the phase is kept in ``[0, period)``, for a shader that reads it
through ``sin`` or ``fract``; without one it runs on like ``u_phase``
(a scrolled noise field has no period to wrap to). A rate may be a
product of the file's params (``drift*scale``, each once): warp counts
its scroll in noise cells, so the cells a second are drift × scale and a
scale step re-zooms the cells about the centre without sliding them.

    // @clock u_carry_t u_spin_t down u_dive_t     a phase carried down a zoom

A zoom that never ends draws levels: ``u_dive_t`` counts them, and level j
below its whole part turns by ``j * u_spin_t``. That alone jumps every time
the count passes a whole number and every j moves by one, and ``(j −
fract(u_dive_t)) * u_spin_t`` jumps when ``u_spin_t`` wraps. A carried
clock is the phase that closes both: the shader reads ``j * u_spin_t +
u_carry_t``, and each level turns at its depth × the source's rate, the
level the view stands on not at all (`ladder.carried_step`). Its source and its
ladder are plain clocks declared above it; it wraps at its source's period,
so the source has one.

The phases live on
``FxState.clocks`` and survive a hot reload of this module as the speed
phases do; ``tests/render/test_effect_clocks_and_tapers.py`` holds every shipped shader
to the rule.

An effect exists where the loadable patch's graph wires
it — the run ``frame → … → fx.image`` each pipeline draws, a branch onto
the faces (``shape.faces``), the pattern's layer, a composite, an output
or another effect's ``aux`` — and nowhere else. There is no stack: no
``order`` and no ``target`` param (an old loadable patch's are read as wires by
``graphmigrate``, which is all a file's ``@order`` is still for), and the
render graph runs each effect as a node (``graph.Effect``: one pass,
``FxChain.run_one``). With no effect wired the frame is bit-identical to
one without effects.

Colour stays premultiplied (overlay.py clears to see-through): after its
blend a pass lifts alpha to cover its own colour, so a generator painting
over a transparent ground shows on the desktop. On an opaque ground
(window and fullscreen, ``FxChain.opaque``, set by the renderer each
frame) every pass writes alpha 1, whatever its blend — a multiply or an
effect returning a low alpha never lets the desktop through.
"""

from __future__ import annotations

import functools
import math
import re
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, cast

import moderngl
import numpy as np

from . import (
    accumhook,
    dreamhook,
    filewatch,
    flowhook,
    gpu,
    mandel,
    stylehook,
    tapers,
    transferhook,
    writes,
)
from .glsl import COMMON_GLSL, QUAD_VS, common, common_mtime, gl_error
from .ladder import carried_step
from .lfo import declare_clock, synced_cycles
from .modspec import CLOCK_FREE, DIVISION_DEFAULT
from .view import GRAPH_WORDS, EffectState, node_name, note_effect_files

FX_DIR = Path(__file__).parent / "shaders" / "fx"
LIB_FILE = "_lib.glsl"          # helpers prepended to every effect; not an effect
BLENDS = ["mix", "add", "screen", "multiply"]
FACE_MAPS = ["per face", "screen"]   # shape.1.face_map's choices: how the faces show their picture
PER_FACE, SCREEN = 0, 1
# the per-effect params' names — and `order` / `target`, retired
# but still in old loadable patches as `fx.<file>.order`: a uniform of either
# name would read as the retired id, so neither is ever a key
RESERVED = {"on", "mix", "speed", "blend", "order", "target", "clock", "division", "lfo"}
SPEED_MAX = 8.0
# a knob on a linear −8 … +8 could not reach 0.05× (0.003 of its throw,
# under one MIDI step), so `speed` is on a signed exponential taper: 401 detents, the stop in the
# middle, 1× at 140 steps out (20 a doubling), ±8× at the ends and
# ±2^(−6.95) ≈ ±0.008× one step from the stop — ten octaves a side, so
# 0.05× sits at detent 254, a third of the way up the positive side
SPEED_SIDE, SPEED_UNITY = 200, 140
T_SPEED = tapers.exp_signed(SPEED_UNITY, SPEED_SIDE)
# an `amount` param's taper (`ParamSpec.amount`): off at 0, then ten
# doublings (200 detents) up to its hi — about hi / 1000 one step up
AMOUNT_OCTAVES = 10
RELOAD_EVERY = 30               # frames between mtime checks of the folder
# the types an effect's ports and output carry — `graph.IMAGE`
# and `graph.FIELD`, spelled here because this module imports no graph (a
# test holds them equal); NONE is a port the file does not have
PICTURE, FIELD, NONE = "image", "field", "none"
FIELD_PORT = "field"            # the third port: a field an effect reads (unit 3)
# a stack — a delay's kept frames (`graph.STACK`) — read on the
# `stack` port, bound on unit 2 (the hook's: a file that reads a stack has no hook)
STACK = STACK_PORT = "stack"
STACK_UNIT = 2
TAKES_PORTS = ("image", FIELD_PORT, STACK_PORT)
FIELD_UNIT = 3                  # its texture unit (0 the input, 1 the aux, 2 a hook's)
# `// @hook <name>` — an effect with a Python half. The module runs
# the pass (`run(chain, name, prog, vao, src, dst)`, every uniform of the
# file set) and the effect's drives (`advance(spec, values, dt)`, while it
# is live). The Mandelbrot, whose reference orbit, render size and tile
# pre-passes a fragment shader alone cannot hold; the dream (`dreamhook`),
# whose worker runs on its own thread; the Flow (`flowhook`), which keeps
# the last frame and runs its estimate's passes.
HOOKS = {"mandel": mandel, "dream": dreamhook, "flow": flowhook, "accumulate": accumhook, "style": stylehook,
         "transfer": transferhook}

_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_DIRECTIVE = re.compile(
    r"^\s*//\s*@(label|order|blend|speed|cycle|mix|tip|clock|family|hook|makes|takes|pair|volume|section)\s+(.*?)\s*$")
# `@pair u_a u_b "Label"`, `@volume u_a u_b u_c "Label"`
_PAD = re.compile(r"^(?P<uniforms>(?:u_\w+\s+){2,3})\"(?P<label>[^\"]+)\"\s*$")
POLARITIES = ("bipolar", "unipolar")
_CLOCK_UNIFORM = re.compile(r"^u_[a-z][a-z0-9_]*$")
_UNIFORM = re.compile(r"^\s*uniform\s+(float|int)\s+(u_\w+)\s*;\s*//\s*@param\s+(.*?)\s*$")
_CHOICE = re.compile(
    r"^choice\s+\[(?P<names>[^\]]*)\]\s+(?P<default>\d+)\s+(?P<radio>radio\s+)?\"(?P<label>[^\"]+)\"\s*(?P<tip>.*)$"
)
_PARAM = re.compile(
    r"^(?P<nums>(?:[-+]?[\d.]+(?:[eE][-+]?\d+)?\s+){3})"
    r"(?P<flags>(?:(?:log|wrap|amount|knob|bipolar|unipolar)\s+)*)\"(?P<label>[^\"]+)\"\s*(?P<tip>.*)$"
)


class SpecError(ValueError):
    pass


def instance_of_name(name: str) -> int | None:
    """The instance number an effect node's id carries (`acid.2` → 2,
    `acid.1` → 1: the id rule's), or None for a name with none (a file's
    own, as a picker card's state keys it)."""
    _, dot, mark = name.partition(".")
    return int(mark) if dot and mark.isdecimal() and mark[0] != "0" else None


@dataclass
class ParamSpec:
    """One annotated uniform."""

    key: str            # the id suffix: the uniform name without u_
    uniform: str
    label: str
    lo: float
    hi: float
    default: float
    integer: bool = False
    log: bool = False
    wrap: bool = False
    tip: str = ""
    choices: tuple[str, ...] = ()   # a discrete choice's names (`@param choice`): an enum
    radio: bool = False             # the choice is drawn as a radio group (`ui_radio`)
    amount: bool = False            # 0 … hi on the zero-safe log taper
    # `bipolar` or `unipolar` as the line says it, "" when it says
    # neither (the panel infers it, `ui_fields.marks_of`). Drawing only: it
    # declares nothing, so it is not in `EffectSpec.signature`
    polarity: str = ""
    # drawn as a rotary knob in the strip (`Widget.KNOB`); read with a default,
    # since a spec parsed before a reload of this module has no such field
    knob: bool = False


@dataclass(frozen=True)
class PadSpec:
    """One `@pair` or `@volume` line: two or three of the file's
    continuous params drawn as one control — an XY pad, or an XYZ volume
    whose third is the depth. Each param stays its own: its id, its routes,
    its learn and its place in a save are as they were without the line."""

    keys: tuple[str, ...]   # the params' keys, x then y (then z)
    label: str


@dataclass(frozen=True)
class ClockSpec:
    """One `@clock` line: a phase this module integrates and binds."""

    uniform: str            # the uniform the shader reads (`u_…`), declared by this module
    rate: str               # the @param key whose value is the rate, × the effect's speed;
                            # `a*b`: the product of two (or more) of the file's params,
                            # sorted once checked, so one clock has one spelling
    period: float | None    # wrap to [0, period); None runs on like u_phase
    # the rate's @param keys, sorted — set by `_check_clocks` (the grammar
    # lives there), read every frame by `clock_rate`; () on a spec built by
    # hand or before a hot reload, which `clock_rate` splits for itself
    factors: tuple[str, ...] = field(default=(), compare=False)
    # a carried clock (`@clock <uniform> <source> down <ladder>`): the two
    # clocks it reads, by uniform; "" on a clock with a rate
    source: str = ""
    ladder: str = ""


@dataclass
class EffectSpec:
    """One effect file, parsed."""

    name: str
    label: str
    source: str
    params: list[ParamSpec] = field(default_factory=list)
    # `@order`: no part in anything drawn — the stack position an
    # old loadable patch naming none had, which `graphmigrate` reads it as
    order: int = 50
    hook: str = ""          # `// @hook <name>`, a key of `HOOKS` ("" none)
    blend: int = 0
    speed: float = 1.0
    # `@cycle`: the clock units one visible cycle takes, what a tempo division
    # or an LFO cycle advances it by
    cycle: float = 1.0
    # whether anything the file draws moves with its clock (`reads_clock`):
    # only then does a node have `speed`, `clock`, `division` and `lfo`
    timed: bool = False
    mix: float = 1.0         # the default wet/dry (@mix); 0 for a pass that starts as a no-op
    tip: str = ""
    clocks: list[ClockSpec] = field(default_factory=list)   # `@clock` lines, in file order
    # `@family`: the effect picker's group, "" for none (then the
    # picker groups by `order`, `previews.family_of`). Declares nothing, so
    # it is not in `signature`: a family change re-declares no param
    family: str = ""
    # whether the file reads the second picture wired into its
    # `aux` port (`reads_aux`: its code calls `aux(` or `aux_luma(`). GRAPH
    # draws an effect's aux port only when it does (or a saved wire goes
    # in); like `family`, it declares no param, so it is not in `signature`
    aux: bool = False
    # what the file makes (`// @makes field`: a field, else a
    # picture) and what its ports take where not a picture's (`// @takes
    # <port> <type>`: `image` or the `field` port, `field` or `none`).
    # `ports` reads them; the graph types the node's wires by them. Like
    # `family`, they declare no param, so they are not in `signature`
    makes: str = PICTURE
    takes: dict[str, str] = field(default_factory=dict)
    # the `@pair` and `@volume` lines, in file order. Drawing
    # only, like `family`: not in `signature`
    pads: list[PadSpec] = field(default_factory=list)
    # the `@section` lines as `sections` reads them (a Python half's
    # `SECTIONS`, where it has one, stands instead). Drawing only
    laid: list[dict] = field(default_factory=list)

    def signature(self) -> tuple:
        """What the registry declares from this spec — a change means re-declare."""
        return (self.label, self.tip, self.order, self.blend, self.speed, self.mix,
                getattr(self, "timed", False),
                tuple((p.key, p.label, p.lo, p.hi, p.default, p.integer, p.log, p.wrap, p.tip,
                       p.choices, p.amount, getattr(p, "knob", False),
                       getattr(p, "radio", False))
                      for p in self.params),
                tuple((c.uniform, c.rate, c.period) for c in getattr(self, "clocks", ())))


def clock_rate(clock: ClockSpec, values: dict[str, Any]) -> float:
    """A `@clock`'s rate from an effect's values: the product of its
    factors, a factor the values lack read as 0 (a stilled clock, never an
    exception on the frame). `FxState.advance` and the continuity harness
    both read it here. The checked spec's `factors`; a ClockSpec from
    before a hot reload of this module (or built by hand) has none, and
    its rate is split here."""
    rate = 1.0
    for k in getattr(clock, "factors", None) or clock.rate.split("*"):
        rate *= float(values.get(k, 0.0))
    return rate


def _check_key(name: str, n: int, key: str, seen: set[str]) -> None:
    if key in RESERVED or key in seen:
        raise SpecError(f"{name}:{n}: u_{key} — {key!r} is taken")
    if key in PORT_NAMES:
        raise SpecError(f"{name}:{n}: u_{key} — {key!r} is a port's name (a knob's "
                        "field comes in on a port named by its key)")
    if key.isdecimal():
        # the id rule: the segment right after the file's name is the
        # node's number — `acid.2` is the second acid — so no key is digits
        raise SpecError(f"{name}:{n}: u_{key} — a key of digits alone would read as a "
                        "node's number (acid.2 is the second acid)")


def _is_period(word: str) -> bool:
    """`tau` or a number: a period's word, never a rate's factor."""
    if word.lower() == "tau":
        return True
    try:
        float(word)
    except ValueError:
        return False
    return True


def _rate_word(words: list[str]) -> list[str]:
    """A `@clock` line's words with its rate made one word: a product may
    be written with spaces round its `*`s (`drift * scale`), so the words
    after the uniform are joined while one ends or the next starts with
    `*` — but never onto a period's word, so `drift * tau` (a dropped
    factor) stays `drift*` and is refused as an empty factor."""
    if len(words) < 2:
        return words
    rate, i = words[1], 2
    while (i < len(words) and (rate.endswith("*") or words[i].startswith("*"))
           and not _is_period(words[i])):
        rate += words[i]
        i += 1
    return [words[0], rate, *words[i:]]


def _parse_clock(name: str, n: int, val: str) -> ClockSpec:
    """`@clock <uniform> <rate-param>[*<rate-param>…] [period]` → its spec,
    the rate still to be checked against the file's params (`_check_clocks`)."""
    raw = val.split()
    if len(raw) == 4 and raw[2] == "down":
        return _parse_carried(name, n, raw)
    words = _rate_word(raw)
    if len(words) not in (2, 3):
        raise SpecError(f"{name}:{n}: @clock wants <u_uniform> "
                        "<rate-param>[*<rate-param>…] [period]")
    uniform, rate = words[0], words[1]
    if not _CLOCK_UNIFORM.match(uniform):
        raise SpecError(f"{name}:{n}: @clock {uniform} — a clock's uniform is u_lower_snake")
    if uniform in HEAD_UNIFORMS:
        raise SpecError(f"{name}:{n}: @clock {uniform} — every effect already has it")
    period: float | None = None
    if len(words) == 3:
        word = words[2].lower()
        try:
            period = math.tau if word == "tau" else float(word)
        except ValueError as e:
            raise SpecError(f"{name}:{n}: @clock {uniform} — bad period {words[2]!r}") from e
        if not math.isfinite(period):       # `x %= inf` is inf for a backwards rate
            raise SpecError(f"{name}:{n}: @clock {uniform} — a period is finite and > 0 (or `tau`)")
        if not period > 0.0:
            raise SpecError(f"{name}:{n}: @clock {uniform} — a period is > 0 (or `tau`)")
    # the rate as written: a key, or a uniform — resolved against the
    # file's params once they are all read (`_check_clocks`)
    return ClockSpec(uniform=uniform, rate=rate, period=period)


def _parse_carried(name: str, n: int, words: list[str]) -> ClockSpec:
    """`@clock <uniform> <source> down <ladder>` → its spec, the two clocks it
    names still to be checked (`_check_clocks`). Its rate is the line's own
    words, so two carried clocks that differ have two spellings."""
    uniform, source, _, ladder = words
    for u in (uniform, source, ladder):
        if not _CLOCK_UNIFORM.match(u):
            raise SpecError(f"{name}:{n}: @clock {u} — a clock's uniform is u_lower_snake")
    if uniform in HEAD_UNIFORMS:
        raise SpecError(f"{name}:{n}: @clock {uniform} — every effect already has it")
    return ClockSpec(uniform=uniform, rate=f"{source} down {ladder}", period=None,
                     source=source, ladder=ladder)


_DECLARED = re.compile(r"\buniform\s+\w+\s+(u_\w+)\s*(?:\[[^\]]*\])?\s*;")


def _declared_uniforms(source: str) -> set[str]:
    """Every uniform the file's code declares — comments removed first, so
    a comment that mentions a declaration is not one."""
    code = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    code = re.sub(r"//[^\n]*", "", code)
    return set(_DECLARED.findall(code))


def _check_clocks(name: str, spec: EffectSpec) -> None:
    """Every `@clock`'s rate is one of the file's own @param, or a product
    of them (`drift*scale`, each once) — each word as written is a key
    first, then a param's uniform (a key may itself start with `u_`) — its
    uniform is no param's, no other clock's and not
    declared by the file (this module declares it, beside u_phase)."""
    keys = {p.key for p in spec.params}
    by_uniform = {p.uniform: p.key for p in spec.params}
    declared = _declared_uniforms(spec.source)
    seen: set[str] = set()
    for k, c in enumerate(spec.clocks):
        if c.source:
            # a carried clock reads two plain clocks declared above it, and
            # wraps where its source does (a source that runs on would be
            # multiplied by a level's number, and lose its low bits)
            above = {x.uniform: x for x in spec.clocks[:k] if not x.source}
            for u in (c.source, c.ladder):
                if u not in above:
                    raise SpecError(f"{name}: @clock {c.uniform} — {u} is no plain @clock "
                                    "above this line (a carried clock reads two of them)")
            if c.source == c.ladder:
                raise SpecError(f"{name}: @clock {c.uniform} — its source and its ladder "
                                "are one clock")
            if above[c.source].period is None:
                raise SpecError(f"{name}: @clock {c.uniform} — its source {c.source} has no "
                                "period (a carried clock wraps where its source does)")
            if c.uniform in by_uniform or c.uniform in seen:
                raise SpecError(f"{name}: @clock {c.uniform} — that uniform is taken")
            if c.uniform in declared:
                raise SpecError(f"{name}: @clock {c.uniform} — leave the uniform undeclared: "
                                "fx.py declares every clock beside u_phase")
            seen.add(c.uniform)
            spec.clocks[k] = replace(c, period=above[c.source].period)
            continue
        factors: list[str] = []
        for word in c.rate.split("*"):
            if not word:
                raise SpecError(f"{name}: @clock {c.uniform} — an empty factor in its rate "
                                f"{c.rate!r} (a product is <param>*<param>, a param each side "
                                "of every `*`)")
            key = word if word in keys else by_uniform.get(word)
            if key is None:
                raise SpecError(f"{name}: @clock {c.uniform} — its rate {word!r} is no @param of "
                                "this file (a clock runs at speed × the file's own params)")
            if key in factors:
                raise SpecError(f"{name}: @clock {c.uniform} — {key!r} twice in its rate")
            factors.append(key)
        factors.sort()                  # one clock, one spelling: `scale*drift` is `drift*scale`
        if c.uniform in by_uniform or c.uniform in seen:
            raise SpecError(f"{name}: @clock {c.uniform} — that uniform is taken")
        if c.uniform in declared:
            raise SpecError(f"{name}: @clock {c.uniform} — leave the uniform undeclared: fx.py "
                            "declares every clock beside u_phase")
        seen.add(c.uniform)
        spec.clocks[k] = replace(c, rate="*".join(factors), factors=tuple(factors))


_AUX_CALL = re.compile(r"\baux(?:_luma)?\s*\(")


def reads_aux(source: str) -> bool:
    """Does effect source `source` read its aux picture — call
    `aux(uv)` or `aux_luma(uv)` (`_lib.glsl`) outside a comment? Read from
    the file itself, so an effect that starts using one gains the port."""
    code = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    code = re.sub(r"//[^\n]*", " ", code)
    return bool(_AUX_CALL.search(code))


def reads_clock(source: str) -> bool:
    """Does effect source `source` read `u_phase` outside a comment? (A file
    with `@clock` lines moves with its clock too.)"""
    code = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    code = re.sub(r"//[^\n]*", " ", code)
    return bool(re.search(r"\bu_phase\b", code))


def ports(spec: EffectSpec) -> tuple[str, dict[str, str]]:
    """(what effect file `spec` makes, port → type of the ports a
    wire may go into). Every file has `image` and `aux` taking a picture, and
    no `field` port; its `@takes` lines change those (`none`: no such port).
    The aux port is offered whatever the file reads (the canvas hides it
    when the file does not read it)."""
    takes = {"image": PICTURE, "aux": PICTURE}
    for port, typ in getattr(spec, "takes", {}).items():
        if typ == NONE:
            takes.pop(port, None)
        else:
            takes[port] = typ
    for key in field_knobs(spec):           # a knob takes a field on its key
        takes[key] = FIELD
    return getattr(spec, "makes", PICTURE), takes


# any knob takes a field, `value + depth × field(uv)` per
# pixel, on a port named by its key (`wave.amount`). The pass binds each wired
# knob's field from KNOB_UNIT0 on: GL 3.3 promises a fragment shader 16 units,
# 0 … 3 are the input, the aux, a hook's and the field port's
KNOB_UNIT0 = 4
KNOB_UNITS = 12
PORT_NAMES = ("image", "aux", FIELD_PORT, STACK_PORT)      # no knob's key may be a port's


def knob_refusal(spec: EffectSpec, key: str) -> str | None:
    """Why knob `key` of effect file `spec` takes no field, in words, or None
    when it takes one (or is no knob of the file). A choice, a whole number (a
    count) and a `@clock`'s rate cannot vary per pixel (the host integrates one
    phase per effect), nor any knob of a file with a Python half (its hook reads
    the knobs once for the frame)."""
    p = next((p for p in spec.params if p.key == key), None)
    if p is None:
        return None
    what = f"{spec.label}'s {p.label}"
    if getattr(spec, "hook", ""):
        return (f"{what} takes no field: {spec.label} has a Python half, which reads "
                "its knobs once for the whole frame")
    if p.choices:
        return f"{what} is a choice: a choice takes no field"
    if p.integer:
        return f"{what} is a whole number (it counts): a count takes no field"
    if any(key in (c.factors or tuple(c.rate.split("*"))) for c in getattr(spec, "clocks", ())):
        return (f"{what} is a rate: its clock turns once for the whole frame, so it takes "
                "no field")
    return None


def field_knobs(spec: EffectSpec) -> tuple[str, ...]:
    """The keys of effect file `spec`'s knobs that take a field, in file order."""
    return tuple(p.key for p in spec.params if knob_refusal(spec, p.key) is None)


# the accessor's reading: a knob's value + depth × its field's x at this pixel
# (`v_uv`, the pixel `effect` is drawing), clamped to the knob's range or wrapped
KNOB_AT = """// knobs that take a field (fx.knob_declarations)
float knob_at(sampler2D f, float v, float d, float lo, float hi, int wrap) {
    ivec2 n = textureSize(f, 0);
    float x = v + d * texelFetch(f, clamp(ivec2(v_uv * vec2(n)), ivec2(0), n - 1), 0).x;
    return wrap != 0 ? lo + mod(x - lo, hi - lo) : clamp(x, lo, hi);
}
"""


def knob_declarations(spec: EffectSpec, keys) -> tuple[str, str]:
    """The accessor for knobs `keys` of `spec`, each wired to a
    field — (the head's part: each knob's field sampler, its depth and the
    reading function; the part before the file: a `#define` per knob, so the
    file's `u_<key>` reads `knob_at(…)` at this pixel). The file's own
    declaration of `u_<key>` is renamed to `k_<key>_v`, its value
    (`with_knob_fields`). No keys: nothing — the program is the file's own."""
    if not keys:
        return "", ""
    by = {p.key: p for p in spec.params}
    head = [KNOB_AT]
    defs = []
    for key in keys:
        p = by[key]
        head.append(f"uniform sampler2D k_{key}_f; uniform float k_{key}_d;\n")
        defs.append(f"#define u_{key} knob_at(k_{key}_f, k_{key}_v, k_{key}_d, "
                    f"{float(p.lo)!r}, {float(p.hi)!r}, {int(p.wrap)})\n")
    return "".join(head), "".join(defs)


def with_knob_fields(spec: EffectSpec, keys) -> str:
    """The file's source with each of knobs `keys`' declarations renamed to its
    value (`uniform float k_<key>_v;`), on its own line, so every line number
    stays the file's."""
    src = spec.source
    for key in keys:
        src, n = re.subn(rf"\buniform\s+float\s+u_{key}\s*;", f"uniform float k_{key}_v;", src,
                         count=1)
        if n != 1:
            raise SpecError(f"{spec.name}: u_{key} is declared where its field cannot reach")
    return src


# each shipped file's `ports`, by file name — kept by every
# `FxState` that reads the shipped folder, read by the graph's wire checks
# and builder (`ports_of`). Module-level, so it survives a reload of this
# module: the dict is taken over, not made again
_PORTS: dict[str, tuple[str, dict[str, str]]] = globals().get("_PORTS", {})


_SPECS: dict[str, EffectSpec] = globals().get("_SPECS", {})


def spec_of(file: str) -> EffectSpec | None:
    """Shipped effect file `file`'s spec, kept as `_PORTS` is (read
    from the folder now when no state has), or None for a file not there."""
    got = _SPECS.get(file)
    if got is None:
        try:
            got = _SPECS[file] = parse(file, (FX_DIR / f"{file}.glsl").read_text())
        except (OSError, SpecError):
            return None
    return got


def ports_of(file: str) -> tuple[str, dict[str, str]]:
    """`ports` of shipped effect file `file` (a name, no instance mark): as the
    last `FxState` of the shipped folder read it, else read from the folder now
    (a graph read before any state, a test); a file not there is a picture's."""
    got = _PORTS.get(file)
    if got is None:
        try:
            got = ports(parse(file, (FX_DIR / f"{file}.glsl").read_text()))
        except (OSError, SpecError):
            return PICTURE, {"image": PICTURE, "aux": PICTURE}
        _PORTS[file] = got
    return got


# each shipped file's `@hook` (its `EffectSpec.hook`, "" none), kept
# beside `_PORTS` by the same `FxState` reads — what `graph.runs_unfed` asks
# of a file whatever state the asker holds. Taken over on a reload, as `_PORTS`
_HOOK_OF: dict[str, str] = globals().get("_HOOK_OF", {})


def hook_of(file: str) -> str:
    """Shipped effect file `file`'s `@hook` ("" none), read as `ports_of`
    reads its ports: as the last `FxState` of the shipped folder read it, else
    from the folder now; a file not there (or that does not parse) has none."""
    got = _HOOK_OF.get(file)
    if got is None:
        try:
            got = parse(file, (FX_DIR / f"{file}.glsl").read_text()).hook
        except (OSError, SpecError):
            return ""
        _HOOK_OF[file] = got
    return got


def parse(name: str, source: str) -> EffectSpec:
    """An effect file's text → its spec. Raises SpecError on a bad header."""
    if not _NAME.match(name):
        raise SpecError(f"{name}: file names are lower_snake_case")
    spec = EffectSpec(name=name, label=name.replace("_", " "), source=source)
    seen: set[str] = set()
    for n, line in enumerate(source.splitlines(), 1):
        m = _DIRECTIVE.match(line)
        if m:
            key, val = m.groups()
            try:
                if key == "label":
                    spec.label = val
                elif key == "tip":
                    spec.tip = f"{spec.tip} {val}".strip()
                elif key == "order":
                    spec.order = max(0, min(int(val), 99))     # an old stack's 0…99
                elif key == "speed":
                    spec.speed = float(val)
                elif key == "cycle":
                    spec.cycle = math.tau if val == "tau" else float(val)
                    if not (math.isfinite(spec.cycle) and spec.cycle > 0.0):
                        raise SpecError(f"{name}:{n}: @cycle {val!r}: finite and > 0 (or `tau`)")
                elif key == "mix":
                    spec.mix = max(0.0, min(float(val), 1.0))
                elif key == "blend":
                    spec.blend = BLENDS.index(val.lower())
                elif key == "clock":
                    spec.clocks.append(_parse_clock(name, n, val))
                elif key == "family":
                    spec.family = val.strip().lower()
                elif key == "makes":
                    if val not in (PICTURE, FIELD):
                        raise SpecError(f"{name}:{n}: @makes {val!r}: image or field")
                    spec.makes = val
                elif key == "takes":
                    port, _, typ = val.partition(" ")
                    typ = typ.strip()
                    if port not in TAKES_PORTS or typ not in (PICTURE, FIELD, NONE, STACK) \
                            or (typ == STACK) != (port == STACK_PORT):
                        raise SpecError(f"{name}:{n}: @takes {val!r}: a port "
                                        f"({' or '.join(TAKES_PORTS)}) and a type "
                                        f"(image, field or none; the stack port a stack)")
                    spec.takes[port] = typ
                elif key == "hook":
                    if val not in HOOKS:
                        raise SpecError(f"{name}:{n}: @hook {val!r} is none of {sorted(HOOKS)}")
                    spec.hook = val
                elif key in ("pair", "volume"):
                    spec.pads.append(_parse_pad(name, n, key, val))
                elif key == "section":
                    spec.laid.append(_parse_section(name, n, val))
            except SpecError:
                raise                       # already says what is wrong
            except ValueError as e:
                raise SpecError(f"{name}:{n}: bad @{key} {val!r}") from e
            continue
        m = _UNIFORM.match(line)
        if not m:
            if "@param" in line:
                raise SpecError(f"{name}:{n}: @param needs 'uniform float|int u_name;' before it")
            continue
        typ, uniform, body = m.groups()
        key = uniform[2:]
        cm = _CHOICE.match(body)
        if cm or body.startswith("choice"):
            if not cm:
                raise SpecError(f'{name}:{n}: @param choice wants [a|b|…] default "Label" tip')
            if typ != "int":
                raise SpecError(f"{name}:{n}: u_{key} is a choice, so its uniform is an int")
            names = tuple(c.strip() for c in cm["names"].split("|"))
            if len(names) < 2 or not all(names) or len(set(names)) < len(names):
                raise SpecError(f"{name}:{n}: u_{key} needs two or more distinct choices")
            _check_key(name, n, key, seen)
            seen.add(key)
            spec.params.append(ParamSpec(
                key=key, uniform=uniform, label=cm["label"], lo=0.0, hi=float(len(names) - 1),
                default=float(min(int(cm["default"]), len(names) - 1)), integer=True,
                tip=cm["tip"].strip(), choices=names, radio=bool(cm["radio"]),
            ))
            continue
        pm = _PARAM.match(body + " ")
        if not pm:
            raise SpecError(f'{name}:{n}: @param wants lo hi default [log] [wrap] "Label" tip')
        lo, hi, default = (float(x) for x in pm["nums"].split())
        flags = pm["flags"].split()
        _check_key(name, n, key, seen)
        if not lo < hi:
            raise SpecError(f"{name}:{n}: u_{key} needs lo < hi")
        if "log" in flags and lo <= 0:
            raise SpecError(f"{name}:{n}: u_{key} is log, so lo must be > 0")
        if "bipolar" in flags and "unipolar" in flags:
            raise SpecError(f"{name}:{n}: u_{key} is bipolar or unipolar, not both")
        if "amount" in flags and (lo != 0 or typ != "float" or "log" in flags
                                  or "wrap" in flags):
            raise SpecError(f"{name}:{n}: u_{key} is an amount, so it is a float from lo 0, "
                            "neither log nor wrap")
        seen.add(key)
        spec.params.append(ParamSpec(
            key=key, uniform=uniform, label=pm["label"], lo=lo, hi=hi,
            default=min(max(default, lo), hi), integer=typ == "int", log="log" in flags,
            wrap="wrap" in flags, tip=pm["tip"].strip(), amount="amount" in flags,
            polarity=next((f for f in flags if f in POLARITIES), ""), knob="knob" in flags,
        ))
    if not re.search(r"\bvec4\s+effect\s*\(", source):
        raise SpecError(f"{name}: no 'vec4 effect(vec2 uv)'")
    _check_clocks(name, spec)
    _check_pads(name, spec)
    _lay_sections(name, spec)
    if spec.takes.get(STACK_PORT) == STACK and spec.hook:
        # the stack is bound on the hook's unit
        raise SpecError(f"{name}: a file that reads a stack has no @hook")
    spec.aux = reads_aux(source)
    spec.timed = bool(spec.clocks) or reads_clock(source)
    return spec


_SECTION = re.compile(r'^"(?P<title>[^"]+)"\s+(?P<folded>folded\s+)?(?P<keys>\S.*)$')
KNOBS_A_ROW = 2     # of a `@section`'s knobs, side by side: three cut their words short


def _parse_section(name: str, n: int, val: str) -> dict:
    m = _SECTION.match(val)
    if not m:
        raise SpecError(f'{name}:{n}: @section wants "Title" [folded] key key …')
    return {"title": m["title"], "folded": bool(m["folded"]), "keys": m["keys"].split()}


def _lay_sections(name: str, spec: EffectSpec) -> None:
    """The `@section` lines' keys into rows: a choice and a pad's square each
    a row of its own, knobs `KNOBS_A_ROW` to one. A pad is named by all its
    keys, side by side."""
    by_key = {p.key: p for p in spec.params}
    named: set[str] = set()
    laid = []
    for s in spec.laid:
        rows: list[tuple] = []
        run: list[str] = []
        keys = list(s["keys"])
        for key in keys:
            if key not in by_key or key in named:
                raise SpecError(f"{name}: @section {s['title']!r}: {key!r} is no param, or named twice")
            named.add(key)
        while keys:
            pad = next((q for q in spec.pads if keys[0] in q.keys), None)
            alone = by_key[keys[0]].choices or pad is not None
            if run and (alone or len(run) == KNOBS_A_ROW):
                rows.append(tuple(run))
                run = []
            if pad is not None:
                if len(pad.keys) != 2 or not set(pad.keys) <= set(keys):
                    raise SpecError(f"{name}: @section {s['title']!r}: name both keys of {pad.label!r}")
                rows.append(((*pad.keys, pad.label),))
                keys = [k for k in keys if k not in pad.keys]
            elif alone:
                rows.append((keys.pop(0),))
            else:
                run.append(keys.pop(0))
        if run:
            rows.append(tuple(run))
        laid.append({"title": s["title"], "risk": "", "note": "", "folded": s["folded"], "rows": rows})
    spec.laid = laid


def _parse_pad(name: str, n: int, key: str, val: str) -> PadSpec:
    """`@pair u_a u_b "Label"` or `@volume u_a u_b u_c "Label"` → its spec;
    whether the uniforms are the file's params is `_check_pads`'s, once
    every line is read."""
    want = 2 if key == "pair" else 3
    m = _PAD.match(val)
    uniforms = m["uniforms"].split() if m else []
    if m is None or len(uniforms) != want:
        raise SpecError(f'{name}:{n}: @{key} wants {want} uniforms then "Label"'
                        f' (u_x u_y{" u_z" if want == 3 else ""} "Centre")')
    if len(set(uniforms)) != want:
        raise SpecError(f"{name}:{n}: @{key} names a uniform twice")
    return PadSpec(keys=tuple(u[2:] for u in uniforms), label=m["label"])


def _check_pads(name: str, spec: EffectSpec) -> None:
    """Every `@pair` and `@volume` names the file's own continuous params
    (no choice), and a param is on one pad at most."""
    plain = {p.key for p in spec.params if not p.choices}
    seen: set[str] = set()
    for pad in spec.pads:
        for k in pad.keys:
            if k not in plain:
                raise SpecError(f"{name}: @pair/@volume {pad.label!r} — u_{k} is no continuous "
                                "@param of this file")
            if k in seen:
                raise SpecError(f"{name}: @pair/@volume {pad.label!r} — u_{k} is on another pad")
            seen.add(k)


def pad_of(spec: EffectSpec, key: str) -> PadSpec | None:
    """The `@pair` or `@volume` that draws `key`, or None."""
    return next((p for p in getattr(spec, "pads", ()) if key in p.keys), None)


class FxState(writes.Observed):
    """The effects' params' object: the specs on disk, their values, their clocks.

    Each effect node is `<file>.<n>`, numbered from 1 (`view.node_name`):
    `acid.1`, `acid.2` — in `specs` (the file's spec, labelled "Acid 1",
    "Acid 2"), `values`, `phase` and `names()` alike, its params
    `<node id>.<key>` (`declare`), its own clock, every node of a file
    running on the file's one program. Where a node runs is the graph's
    wires.

    `values[name]` is node `name`'s settings by key — its four own (on,
    mix, speed, blend) and one per annotated uniform — a `view.EffectState`
    kept in the node store (`nodes`, the deck's `ViewState.nodes` once a
    registry binds it, `bind`) under the node's id. A node's values are
    kept across a reload of its file, so a value survives an edit that
    does not remove its uniform.

    `files` is every effect file on disk (the library the GRAPH picker and
    the migration read); `specs` is the nodes that exist. Until a loadable
    patch's graph lands that is node 1 of every file and the further nodes
    `set_node_counts` counts (a test rig's, a tool's); once one does
    (`hold`), exactly the nodes its section names, and nothing else has
    params.
    """

    def __init__(self, directory: Path | str = FX_DIR):
        self.dir = Path(directory)
        self._t_last: float | None = None      # the frame time of the last advance_to
        self._moved: tuple[int, float] | None = None    # the drawn frame it was for, and its time
        self.specs: dict[str, EffectSpec] = {}
        self.files: dict[str, EffectSpec] = {}  # every file on disk, held or not
        # the instances a landed graph names (None: none landed —
        # every file, and `node_counts`' extras)
        self.held: frozenset[str] | None = None
        # the node store each node's `EffectState` is kept in (`bind`)
        self.nodes: dict[str, Any] = {}
        self.phase: dict[str, float] = {}
        # the `@clock` phases: effect name → uniform → phase (read through
        # `_clocks`: an FxState from before a hot reload has no dict yet)
        self.clocks: dict[str, dict[str, float]] = {}
        # node → what its synced clock was last locked to (`_phase_step`)
        self.locks: dict[str, tuple] = {}
        self.errors: dict[str, str] = {}       # file → why it is not loaded
        self.lib = ""                          # _lib.glsl's text
        self.common = ""                       # shaders/_common.glsl's text
        # the registry's re-declare hook (params.py sets it): called with
        # the effect names whose params changed shape on a reload
        self.on_specs: Callable[[set[str]], None] | None = None
        self._mtimes: dict[str, float] = {}
        # file → how many nodes of it exist before a graph lands (a file
        # not named here: one, `<file>.1`)
        self.node_counts: dict[str, int] = {}
        self.load()

    # ---- the node store ----

    @property
    def values(self) -> dict[str, EffectState]:
        """Each effect node's values by its id: its `view.EffectState` in
        the node store."""
        store = self.nodes
        return {n: store[n] for n in self.specs if n in store}

    def bind(self, store: dict[str, Any]) -> None:
        """Keep each node's values in `store` (a deck's `ViewState.nodes`,
        `params.build_patch`): the values held so far move there."""
        if store is self.nodes:
            return
        for name in list(self.specs):
            st = self.nodes.pop(name, None)
            if st is not None:
                store[name] = st
        self.nodes = store

    def follow(self, tempo: Any, lfos: Any) -> None:
        """The tempo clock (`tempo.Clock`) and LFO bank a synced effect clock
        reads. Without them every clock runs free."""
        self.tempo, self.lfos = tempo, lfos

    def set_values(self, name: str, values: dict[str, Any]) -> None:
        """Node `name`'s values made `values` (a picker card's own state)."""
        self.nodes[name] = EffectState(values)

    # ---- the folder ----

    def _scan(self) -> dict[str, float]:
        out = {"_common": common_mtime()}      # the shared helpers count as a change too
        if self.dir.is_dir():
            for p in self.dir.glob("*.glsl"):
                try:
                    out[p.name] = p.stat().st_mtime
                except OSError:
                    pass
        return out

    def _watched(self) -> filewatch.Entries:
        """The files `_scan` stats, for `filewatch`."""
        return (*filewatch.files((COMMON_GLSL,)), *filewatch.folder(self.dir, ".glsl"))

    def load(self) -> set[str]:
        """(Re)read the folder. Returns the effects whose declared params
        changed (added, removed, or re-shaped)."""
        mt = self._scan()
        self._mtimes = mt
        try:
            self.lib = (self.dir / LIB_FILE).read_text()
        except OSError:
            self.lib = ""
        self.common = common()
        changed: set[str] = set()
        found: dict[str, EffectSpec] = {}
        self.errors = {}
        for fname in sorted(mt):
            if fname.startswith("_"):
                continue
            name = fname[:-5]
            if not _NAME.match(name):
                # the id rule: `acid.2` is the second acid node, so a file
                # stem with a dot or of digits would read as one — refused
                # before parsing, and never kept as last good
                self.errors[name] = (f"{fname}: file names are lower_snake_case, no dot and "
                                     "not digits alone (acid.2 would read as the second "
                                     "acid node)")
                continue
            if name in GRAPH_WORDS:
                # a word the graph keeps (`lfo`, `scene`) names no effect node
                self.errors[name] = (f"{fname}: {name} is a word the graph keeps for its own "
                                     "nodes; rename the file")
                continue
            try:
                found[name] = parse(name, (self.dir / fname).read_text())
            except (OSError, SpecError) as e:
                self.errors[name] = str(e)
                last = (getattr(self, "files", None) or self.specs).get(name)
                if last is not None:          # a broken edit keeps the last good spec
                    found[name] = last
        self.files = dict(found)
        note_effect_files(found)
        if Path(self.dir).resolve() == FX_DIR.resolve():
            for name, spec in found.items():          # what the graph reads
                _PORTS[name] = ports(spec)
                _SPECS[name] = spec                   # why a knob refuses a field
                _HOOK_OF[name] = spec.hook
        found = self._wanted(found)
        for name in set(self.specs) - set(found):
            changed.add(name)
            self.nodes.pop(name, None)
            self.phase.pop(name, None)
            self._clocks().pop(name, None)
        for name, spec in found.items():
            old = self.specs.get(name)
            if old is None or old.signature() != spec.signature():
                changed.add(name)
                self._adopt(spec, name)
        self.specs = found
        return changed

    def _every(self, files: dict[str, EffectSpec]) -> dict[str, EffectSpec]:
        """The nodes before a graph lands: for each file on disk,
        `<file>.1` … `<file>.<n>` (`node_counts`; one when not named), each
        the file's spec labelled with its number."""
        counts = getattr(self, "node_counts", None) or {}
        out: dict[str, EffectSpec] = {}
        for file, spec in sorted(files.items()):
            for k in range(1, counts.get(file, 1) + 1):
                out[node_name(file, k)] = replace(spec, label=f"{spec.label} {k}")
        return out

    def _wanted(self, files: dict[str, EffectSpec]) -> dict[str, EffectSpec]:
        """The nodes that exist over the files on disk `files`: the held
        ones (`hold`) whose file is there, else every file's (`_every`)."""
        held = getattr(self, "held", None)
        if held is None:
            return self._every(files)
        out: dict[str, EffectSpec] = {}
        for name in sorted(held):
            spec = files.get(name.partition(".")[0])
            n = instance_of_name(name)
            if spec is not None and n is not None:
                out[name] = replace(spec, label=f"{spec.label} {n}")
        return out

    def set_node_counts(self, counts: dict[str, int]) -> set[str]:
        """Hold each effect file `counts` names that many times (a file
        not named, once) — a test rig's or a tool's, with no graph landed
        (it lets go of any `hold`). Returns the node ids whose params
        appeared or went (`acid.2`, …) — the registry re-declares those
        (`declare`). A file that is not on disk keeps its count and gets its
        nodes when it appears."""
        self.node_counts = {f: int(n) for f, n in counts.items() if int(n) > 1}
        self.held = None
        return self._settle()

    def hold(self, names) -> set[str]:
        """Exactly the effect nodes `names` exist (a landed graph's,
        `graph.GraphSpec.effect_names`); None, node 1 of every file as
        before a graph landed. Returns the ids whose params appeared or
        went, as `set_node_counts`. A name whose file is not on disk gets its
        node when the file appears."""
        self.held = None if names is None else frozenset(names)
        if names is None:
            self.node_counts = {}
        return self._settle()

    def _settle(self) -> set[str]:
        """`specs` made what `_wanted` says over the files on disk: the
        names that went and came."""
        want = self._wanted(getattr(self, "files", None) or {
            s.name: s for s in self.specs.values()})
        changed: set[str] = set()
        for name in [n for n in self.specs if n not in want]:
            changed.add(name)
            del self.specs[name]
            self.nodes.pop(name, None)
            self.phase.pop(name, None)
            self._clocks().pop(name, None)
        for name, spec in want.items():
            if name not in self.specs:
                changed.add(name)
                self.specs[name] = spec
                self._adopt(spec, name)
        return changed

    def file_of(self, name: str) -> str:
        """The effect file an effect node runs (`acid.2` → `acid`)."""
        spec = self.specs.get(name)
        return spec.name if spec is not None else name.partition(".")[0]

    def _adopt(self, spec: EffectSpec, name: str) -> None:
        """Node `name`'s values for a new or re-shaped spec: keep what
        still exists."""
        old = self.nodes.get(name, {})
        v = {"on": bool(old.get("on", False)), "mix": float(old.get("mix", spec.mix)),
             "speed": float(old.get("speed", spec.speed)),
             "clock": int(old.get("clock", CLOCK_FREE)),
             "division": int(old.get("division", DIVISION_DEFAULT)),
             "lfo": int(old.get("lfo", 1)),
             "blend": int(old.get("blend", spec.blend))}
        for p in spec.params:
            x = old.get(p.key, p.default)
            v[p.key] = round(x) if p.integer else float(x)
        v |= {key: old[key] for key in extras(spec) if key in old}      # what a Python half keeps there itself
        st = self.nodes.get(name)
        if isinstance(st, EffectState):          # (its params are bound to it)
            st.clear()
            st.update(v)
        else:
            self.nodes[name] = EffectState(v)
        self.phase.setdefault(name, 0.0)
        # a `@clock` keeps its phase across an edit that keeps the clock;
        # one the edit dropped is forgotten, one it added starts at 0
        clocks = self._clocks()
        had = clocks.get(name, {})
        clocks[name] = {c.uniform: had.get(c.uniform, 0.0)
                        for c in getattr(spec, "clocks", ())}

    def _clocks(self) -> dict[str, dict[str, float]]:
        """The `@clock` phases, made on first use: an FxState built before
        a hot reload of this module has no `clocks` yet (its __init__ does
        not re-run), and the speed phases in `phase` are kept the same way."""
        clocks = getattr(self, "clocks", None)
        if clocks is None:
            clocks = self.clocks = {}
        return clocks

    def poll(self) -> set[str]:
        """Pick up edited, added and removed files; re-declare what changed.
        Stats nothing while `filewatch` says the folder has not moved."""
        at = filewatch.serial(f"fx:{self.dir}", self._watched)
        if at is not None and at == getattr(self, "_looked", None):
            return set()
        seen = self._scan()
        self._looked = at
        if seen == self._mtimes:
            return set()
        changed = self.load()
        if changed and self.on_specs is not None:
            self.on_specs(changed)
        return changed

    # ---- the effects ----

    def names(self) -> list[str]:
        """Every effect, by name (no stack order — an effect's
        place is its wires)."""
        return sorted(self.specs)

    def live(self, name: str) -> bool:
        """Whether effect `name` draws this frame where it is wired: the
        effect on and above mix 0. Its place is its wires, and whether it
        compiled is the chain's to say (`FxChain.ready`)."""
        v = self.nodes.get(name) if name in self.specs else None
        return v is not None and bool(v.get("on")) and float(v.get("mix", 0.0)) > 0.0

    def advance(self, dt: float) -> None:
        """Every effect's clock moved one frame — on or not, so an effect
        switched on mid-set is already moving: by dt at its speed, or to where
        the tempo division or LFO it is synced to says it is (`_phase_step`).
        Each of its `@clock` phases moves by that step × its rate param,
        wrapped to its period when it has one. The rule (DECISIONS,
        "Effects"): a rate-like param is integrated here, never multiplied
        into a time in the shader, so a knob step changes the rate and never
        where the field is."""
        clocks = self._clocks()
        for n, v in self.values.items():
            spec = self.specs.get(n)
            step, lock = self._phase_step(n, v, spec, dt)
            moved: dict[str, tuple[float, float]] = {}      # a plain clock's phase before, and its step
            for c in (getattr(spec, "clocks", None) or ()):
                ph = clocks.setdefault(n, {})
                was = ph.get(c.uniform, 0.0)
                if getattr(c, "source", ""):
                    x = was + carried_step(moved[c.ladder], moved[c.source])
                else:
                    # a lock just taken puts the clock where the source is,
                    # so it lands on the downbeat with it
                    by = step * clock_rate(c, v)
                    x = self.phase[n] * clock_rate(c, v) if lock else was + by
                    moved[c.uniform] = (was, x - was if lock else by)
                if c.period:
                    x %= c.period
                ph[c.uniform] = x
            # a hooked effect's drives, while it draws — not scaled
            # by its speed (they are where the view goes, not a clock)
            hook = HOOKS.get(getattr(spec, "hook", "") or "")
            if hook is not None and self.live(n):
                hook.advance(spec, v, dt)

    def _phase_step(self, name: str, v: dict[str, Any], spec: EffectSpec | None,
                    dt: float) -> tuple[float, bool]:
        """Move node `name`'s phase (`u_phase`) a frame: the step it took, and
        whether it was just locked to a source. Free, it integrates its speed.
        Synced, it is the source's cycle count × the file's `@cycle`, locked
        again when the source changes, is restarted or the clock is triggered.
        A source that is not there (an LFO removed) holds it still."""
        was = self.phase.get(name, 0.0)
        mode = v.get("clock", CLOCK_FREE)
        tempo, lfos = getattr(self, "tempo", None), getattr(self, "lfos", None)
        locks = getattr(self, "locks", None)
        if locks is None:           # an FxState from before a hot reload
            locks = self.locks = {}
        if mode == CLOCK_FREE or tempo is None:
            locks.pop(name, None)
            step = dt * v["speed"]
            self.phase[name] = was + step
            return step, False
        got = synced_cycles(mode, v.get("division", DIVISION_DEFAULT), v.get("lfo", 1),
                            tempo, lfos)
        if got is None:
            locks.pop(name, None)
            self.phase[name] = was
            return 0.0, False
        cycles, key = got
        now = cycles * getattr(spec, "cycle", 1.0)
        lock = locks.get(name) != key
        locks[name] = key
        self.phase[name] = now
        return now - was, lock

    def advance_to(self, t: float, frame: int = 0) -> float:
        """Every effect's clock up to the frame time `t`: advance(dt) with
        dt the time since the last call, clamped to 0…0.25 s, 0 on the
        first. A second call with the same `t` advances nothing — every
        effect node of a frame calls it, and the first moves the clocks.
        `frame`: the drawn frame's number (`FxChain._frame`, 0 outside one);
        a later call of the same frame and time returns at once. Without one
        every call visits every effect, so one whose clock was synced since at
        the same `t` still takes its lock. Returns the dt applied."""
        now = (frame, t) if frame else None
        if now is not None and getattr(self, "_moved", None) == now:
            return 0.0
        self._moved = now
        # getattr: an FxState from before a hot reload has no _t_last
        last = getattr(self, "_t_last", None)
        dt = 0.0 if last is None else max(0.0, min(t - last, 0.25))
        self._t_last = t
        self.advance(dt)
        return dt


def declare(r, fx: FxState, names: set[str] | None = None) -> None:
    """Each effect node's params on registry `r`, `<node id>.<key>` (group
    `fx`): everything, or with `names` just those nodes'
    (a file changed shape on reload, a graph landed). Bindings to an id that
    goes away go dormant, as for a deleted band."""
    g = "fx"
    if names is None:
        for pid in [p.id for p in r if p.group == g]:
            r.remove(pid)
        names = set(fx.specs)
    for name in sorted(names):
        # this node's own ids, `<name>.<key>` (a key has no dot: its black
        # is clear's `<name>.key.<knob>` and its slots' are not its own)
        own = f"{name}."
        for pid in [p.id for p in r if p.group == g and p.id.startswith(own)
                    and "." not in p.id[len(own):]]:
            r.remove(pid)
        spec = fx.specs.get(name)
        if spec is None:
            continue
        v = fx.nodes[name]
        pre, lb = name, spec.label
        r.toggle(f"{pre}.on", lb, *_key(v, "on"), group=g, tip=spec.tip)
        r.continuous(f"{pre}.mix", f"{lb} mix", *_key(v, "mix"), lo=0.0, hi=1.0,
                     fmt=lambda x: f"mix {x:.2f}", group=g,
                     tip="Wet/dry: 0 its input untouched, 1 the effect in full.")
        # on the signed exponential taper (lo / hi say the range
        # spans zero, so the panel's fill starts at the stop)
        if spec.timed:
            _declare_clock(r, pre, lb, v, g)
        r.enum(f"{pre}.blend", f"{lb} blend", *_key(v, "blend"), BLENDS, group=g, widget="radio",
               tip="How the effect's output lands on its input: mix replaces, add and "
                   "screen light up, multiply darkens.")
        for p in spec.params:
            if p.choices:       # a discrete choice: a picker, never a slider
                r.enum(f"{pre}.{p.key}", f"{lb} {p.label.lower()}", *_key(v, p.key),
                       list(p.choices), group=g, tip=p.tip,
                       widget="radio" if getattr(p, "radio", False) else "slider")
                continue
            if p.amount:        # 0 … hi on the zero-safe log taper
                r.continuous(f"{pre}.{p.key}", f"{lb} {p.label.lower()}", *_key(v, p.key),
                             taper=amount_taper(p.hi), lo=p.lo, hi=p.hi, fmt=fmt_amount,
                             group=g, tip=p.tip, widget="knob" if getattr(p, "knob", False) else "slider")
                continue
            r.continuous(f"{pre}.{p.key}", f"{lb} {p.label.lower()}", *_key(v, p.key),
                         lo=p.lo, hi=p.hi, log=p.log, wrap=p.wrap, integer=p.integer,
                         fmt=_fmt(p), group=g, tip=p.tip,
                         widget="knob" if getattr(p, "knob", False) else "slider")
        # what a Python half adds over those: verbs and pickers that write them
        more = getattr(HOOKS.get(spec.hook), "declare", None)
        if more is not None:
            more(r, name, lb, g, v)
        if isinstance(v, EffectState):
            v.base = functools.partial(_base_of, r, pre)


def _base_of(r, name: str, key: str) -> Any:
    """The base of node `name`'s param `key` on registry `r`."""
    return r[f"{name}.{key}"].base


def unsaid(values: dict) -> dict[str, Any]:
    """What a saved file's `values` mean by the params they leave out, by id: where
    a file names some of an effect node's params and not one its Python half
    lists in `UNSAID`, the value it had before there was such a param, not the
    one a new node starts with."""
    out: dict[str, Any] = {}
    for node in {pid.rpartition(".")[0] for pid in values}:
        for key, x in getattr(HOOKS.get(node.partition(".")[0]), "UNSAID", {}).items():
            if f"{node}.{key}" not in values:
                out[f"{node}.{key}"] = x
    return out


def _declare_clock(r, pre: str, lb: str, v: EffectState, g: str) -> None:
    """A timed effect's clock: what drives it, and its speed while free."""
    declare_clock(r, pre, lb, lambda key: _key(v, key), g)
    r.continuous(f"{pre}.speed", f"{lb} speed", *_key(v, "speed"), taper=T_SPEED,
                 lo=-SPEED_MAX, hi=SPEED_MAX, fmt=fmt_speed, group=g, widget="knob",
                 tip="The rate of the effect's clock while it runs free; negative runs it "
                     "backwards, 0 (the middle) freezes it. Exponential either side of "
                     "the stop, so 0.05× is as easy to land as 0.5×.")


def extras(spec: EffectSpec) -> tuple[str, ...]:
    """The keys of the params the file's Python half adds (`EXTRAS`, declared
    by its `declare`): one that only writes the file's own is never saved."""
    return tuple(getattr(HOOKS.get(spec.hook), "EXTRAS", ()))


def extras_above(spec: EffectSpec) -> str:
    """The key of the param whose row `extras` are drawn right above
    (the Python half's `EXTRAS_ABOVE`); "" puts them above every param."""
    return getattr(HOOKS.get(spec.hook), "EXTRAS_ABOVE", "")


RISKS = ("safe", "drift", "live", "cut", "cost")      # what a section's controls can do to the picture
MORE = "More"                   # the section of the params the Python half's name none of


def sections(spec: EffectSpec) -> list[dict[str, Any]]:
    """The strip's sections as the Python half sets them out (`SECTIONS`), else as
    the file's `@section` lines do, each its
    ``title``, its ``risk`` (one of `RISKS`), a ``note`` saying it, whether it starts
    ``folded``, and its ``rows`` of cells: a param key, the file's or the half's own
    (`extras`), or a pair of them to be one XY square, given as (x's key, y's, its label) and
    read as ``{"keys": [x, y], "label": …}``. A key the node has not is left out, and one no section names is in a last one, `MORE`,
    so every param is on the strip. [] for an effect that sets out none.
    Made once a parsed file (kept on `spec`): a strip on show asks each frame."""
    laid = getattr(HOOKS.get(spec.hook), "SECTIONS", ()) or spec.laid
    if not laid:
        return []
    kept = spec.__dict__.get("_sections")
    if kept is not None and kept[0] is laid:
        return kept[1]
    left = [*(p.key for p in spec.params), *extras(spec)]
    has, out = set(left), []
    for s in laid:
        rows = []
        for row in s["rows"]:
            cells: list[Any] = []
            for cell in row:
                keys = [k for k in ((cell,) if isinstance(cell, str) else cell[:2]) if k in has]
                left = [k for k in left if k not in keys]
                cells += [{"keys": keys, "label": cell[2]}] if len(keys) == 2 else keys
            rows.append(cells)
        out.append({"title": s["title"], "risk": s["risk"], "note": s["note"],
                    "folded": bool(s.get("folded", False)), "rows": [row for row in rows if row]})
    if left:
        out.append({"title": MORE, "risk": "", "note": "", "folded": False, "rows": [[k] for k in left]})
    spec.__dict__["_sections"] = (laid, out)
    return out


def reading(spec: EffectSpec, values: Any, now: float) -> dict[str, Any]:
    """What the Python half says of node `values` for its strip (its `reading`): the
    keys the picture does not read now (``idle``), the ends a param may move between with the
    picture kept (``spans``, key → [low, high, what stops it at each]: ``wall``,
    ``drift`` or the param's own ``end``) and that in words (``says``), and how a picker with pictures lays its choices out (``picks``, by
    key, as `mandel.picks`). Nothing of any for a half that says none."""
    read = getattr(HOOKS.get(spec.hook), "reading", None)
    return {"idle": [], "spans": {}, "says": "", "picks": {}} if read is None else read(spec, values, now)


_key = writes.key


def _fmt(p: ParamSpec) -> Callable[[float], str]:
    if p.integer:
        return lambda x: f"{int(x)}"
    if p.log and p.hi >= 1e6 * p.lo:
        # a range of many orders (the Mandelbrot's zoom, to 10¹³)
        # reads in three figures and its power of ten, "4.2e+07×"
        return lambda x: f"{x:.3g}×" if x >= 1e4 else f"{x:.2f}×"
    span = p.hi - p.lo
    digits = 3 if span <= 0.2 else 2 if span <= 20 else 1 if span <= 200 else 0
    if p.log and float(f"{p.lo:.{digits}f}") == 0:
        # a log range whose low end those decimals would print as zero (the
        # Flow's Detail, from 1e-6) reads in significant figures
        return fmt_amount
    return lambda x: f"{x:.{digits}f}"


def fmt_speed(x: float) -> str:
    """A speed's readout: "stop" at 0, else signed with three decimals
    under 0.1× ("+0.050×"), two above ("+0.25×", "−8.00×")."""
    x = float(x)
    if x == 0:
        return "stop"
    return f"{x:+.3f}×" if abs(x) < 0.1 else f"{x:+.2f}×"


def fmt_amount(x: float) -> str:
    """An amount's readout over its ten octaves: "0" when off, else three
    significant figures as a plain decimal ("0.0016", "0.35", "16")."""
    x = float(x)
    if not x > 0:
        return "0"
    s = f"{x:.3g}"
    if "e" in s:
        s = f"{x:.{min(8, max(0, 2 - math.floor(math.log10(x))))}f}"
    return s


@functools.cache
def amount_taper(hi: float) -> tapers.Taper:
    """The zero-safe log taper an `amount` param of range 0 … `hi` is on
    (one per distinct hi, shared by every effect instance)."""
    return tapers.exp_amount(float(hi), AMOUNT_OCTAVES)


def param_of(pid: str, files: dict[str, EffectSpec]) -> tuple[EffectSpec, str] | None:
    """The effect file and key behind param id `pid` — an effect node's
    ``<file>.<n>.<key>`` — over the specs `files` (`FxState.files`, file
    name → spec), or None for any other id."""
    parts = pid.split(".")
    if len(parts) != 3 or instance_of_name(f"{parts[0]}.{parts[1]}") is None:
        return None
    spec = files.get(parts[0])
    return (spec, parts[2]) if spec is not None else None


def retaper_of(pid: str, files: dict[str, EffectSpec]
               ) -> tuple[float, float, float, tapers.Taper] | None:
    """What the speed and amount tapers changed under a route onto `pid`, or
    None when it changed nothing there: ``(lo, hi, default, taper)`` — the linear range
    the param had before (and still declares as `lo` / `hi`), its default
    (the base a loadable patch that does not name it takes), and the taper it is
    on now — for an effect's `speed` and for each `amount` param. What
    tools/migration/retaper.py measures a saved depth against."""
    got = param_of(pid, files)
    if got is None:
        return None
    spec, key = got
    if key == "speed":
        return -SPEED_MAX, SPEED_MAX, spec.speed, T_SPEED
    for p in spec.params:
        if p.key == key and p.amount:
            return p.lo, p.hi, p.default, amount_taper(p.hi)
    return None


# ---- GL ----

FRAME_S = 1.0 / 60.0       # the frame interval a pass is told when there is no last frame
MAX_DT = 0.25               # the longest frame interval a pass is told (a stall's)


def frame_interval(t: float, last: float | None) -> float:
    """The interval from the frame time `last` to `t`, in seconds: FRAME_S
    with no last frame or none before `t`, at most MAX_DT."""
    if last is None or not t > last:
        return FRAME_S
    return min(t - last, MAX_DT)


# every effect is compiled inside this: the shared helpers (string 1,
# shaders/_common.glsl), the lib (string 2) and the effect file (string 3)
# — #line makes a compile error name the file's own line
FS_HEAD = """#version 330
uniform sampler2D u_src;   // the frame so far
uniform vec2 u_res;        // its size, px
uniform float u_phase;     // the effect's clock: seconds × its speed
uniform float u_time;      // seconds, wall clock
uniform float u_dt;        // seconds since the chain's last frame (FRAME_S on its first)
uniform int u_frame;       // the chain's frame count (`FxChain._frame`)
uniform float u_mix;       // its mix (wet/dry)
uniform int u_blend;       // index into BLENDS
uniform int u_opaque;      // 1 on an opaque ground (window, fullscreen): alpha stays 1
                           // (always 0 on the faces' chain: there alpha is a face's intensity)
uniform sampler2D u_aux;   // the second picture (unit 1), wired by `<effect>.aux`
uniform int u_aux_on;      // 1 while one is wired; 0 and `aux(uv)` is transparent black
uniform vec2 u_aux_size;   // its size, px (0, 0 with none)
uniform sampler2D u_field; // the field on the `field` port (unit 3)
uniform int u_field_on;    // 1 while one is wired; 0 and `field_port(uv)` is no field
uniform int u_field_show;  // a field maker's pass into a target that is no field: shown grey
uniform int u_scaled;      // 1 when u_src is not the target's size
uniform ivec2 u_origin;    // the target rect's origin (gl_FragCoord is window-relative)
in vec2 v_uv;
out vec4 f_color;
"""
# the uniforms every effect has: a `@clock` may not take one of their names
HEAD_UNIFORMS = frozenset(re.findall(r"^uniform\s+\w+\s+(u_\w+)\s*;", FS_HEAD, re.MULTILINE))


# the head's part for a file that reads a stack (`@takes stack
# stack`), after its clocks — the stack and its helpers, declared only there,
# so every other file's source is unchanged. MAX_STACK is `stack.MAX_DEPTH`
MAX_STACK = 64
STACK_HEAD = f"""uniform sampler2DArray u_stack;   // the stack on the `stack` port (unit {STACK_UNIT})
uniform int u_stack_n;            // the frames it holds, newest first (0: none)
uniform float u_stack_layer[{MAX_STACK}]; // each one's layer in the array, newest first
uniform float u_stack_age[{MAX_STACK}];   // …and its age, seconds
uniform vec2 u_stack_size;        // its frames' own size, px: fitted by cover

// where `uv` of this pass lands in a frame of the stack: fitted by cover, as
// a delay's own picture is (`graph.OWN_FIT`) — a square stack in a wide frame
// is cropped top and bottom, never stretched
vec2 stack_uv(vec2 uv) {{
    if (u_stack_size.x <= 0.0 || u_stack_size.y <= 0.0) return uv;
    float k = (u_stack_size.x / u_stack_size.y) / (u_res.x / u_res.y);
    return k > 1.0 ? vec2(0.5 + (uv.x - 0.5) / k, uv.y) : vec2(uv.x, 0.5 + (uv.y - 0.5) * k);
}}

// the k-th newest frame it holds (0 the newest), clamped into what it holds;
// transparent black while it holds none
vec4 stack_frame(int k, vec2 uv) {{
    if (u_stack_n <= 0) return vec4(0.0);
    k = clamp(k, 0, u_stack_n - 1);
    return texture(u_stack, vec3(stack_uv(uv), u_stack_layer[k]));
}}

// `steps` frames back (0 the newest), clamped into what it holds: between two,
// both blended by how far between, or (`nearest`) the nearer alone
vec4 stack_at(float steps, vec2 uv, bool nearest) {{
    if (u_stack_n <= 0) return vec4(0.0);
    float x = clamp(steps, 0.0, float(u_stack_n - 1));
    if (nearest) return stack_frame(int(floor(x + 0.5)), uv);
    int k = int(floor(x));
    return mix(stack_frame(k, uv), stack_frame(k + 1, uv), x - float(k));
}}
"""


def clock_declarations(clocks) -> str:
    """The `uniform float u_…;` lines for an effect's `@clock`s, part of
    the head (string 0), so a compile error's line numbers are the file's."""
    return "".join(f"uniform float {c.uniform};   // @clock: integrated by fx.py\n"
                   for c in clocks)


FS_TAIL = """
// the pixel under this one, 1:1 by texelFetch when the source is the
// target's size: llvmpipe does not land a 1:1 read through a LINEAR
// sampler on its texel (a half-float source comes back a step off)
vec4 here() {
    return u_scaled != 0 ? texture(u_src, v_uv)
                         : texelFetch(u_src, ivec2(gl_FragCoord.xy) - u_origin, 0);
}

void main() {
    vec4 a = here();
    vec4 b = effect(v_uv);
    vec4 c = u_blend == 1 ? a + b
           : u_blend == 2 ? a + b - a * b
           : u_blend == 3 ? a * b
           : b;
    c = clamp(mix(a, c, u_mix), 0.0, 1.0);
    // premultiplied: a pass that lights a pixel also covers it
    c.a = max(c.a, max(c.r, max(c.g, c.b)));
    // on an opaque ground nothing may let the desktop through
    if (u_opaque != 0) c.a = 1.0;
    f_color = c;
}
"""

# the tail of a file that makes a field (`@makes field`): what
# `effect` returns is the field itself — no blend, no mix, no clamp, no
# alpha rule (a field is signed and unbounded; its .a says scalar 0 or
# vector 1, `as_scalar` / `as_vector`) — written raw into a float32 target,
# or shown grey (`field_grey`) into any other: a preview, a thumbnail, the card
FIELD_TAIL = """
void main() {
    vec4 v = effect(v_uv);
    f_color = u_field_show != 0 ? vec4(field_grey(v), 1.0) : v;
}
"""

# a field texture shown as a picture — the grey promotion
# (`graph.FieldPicture`), one pass of the lib's `field_grey`
SHOW_FIELD = ("uniform float u_gain;   // a thumbnail's: the field scaled to its own range\n"
              "vec4 effect(vec2 uv) { vec4 f = field_in(uv); return vec4(f.xyz * u_gain, f.a); }\n")
FIELD_SAMPLE = (48, 27)      # `field_range`'s reduction of a field: one texel a region
# its reduction pass: each texel the largest magnitude over its region of the
# field (a vector's x and y, a scalar's x), every texel of the region read
FIELD_MAX = """
#version 330
uniform sampler2D u_src;
uniform ivec2 u_step;
out vec4 f_color;
void main() {
    ivec2 n = textureSize(u_src, 0);
    ivec2 o = ivec2(gl_FragCoord.xy) * u_step;
    float m = 0.0;
    for (int j = 0; j < u_step.y; j++)
        for (int i = 0; i < u_step.x; i++) {
            ivec2 at = o + ivec2(i, j);
            if (at.x >= n.x || at.y >= n.y) continue;
            vec4 v = texelFetch(u_src, at, 0);
            m = max(m, v.a > 0.5 ? max(abs(v.x), abs(v.y)) : abs(v.x));
        }
    f_color = vec4(m);
}
"""

# an effect with no program: its source across, 1:1 by texelFetch as
# FS_TAIL's `here` reads it
COPY_FS = """
#version 330
uniform sampler2D u_src;
uniform int u_scaled;
uniform ivec2 u_origin;
in vec2 v_uv;
out vec4 f_color;
void main() {
    f_color = u_scaled != 0 ? texture(u_src, v_uv)
                            : texelFetch(u_src, ivec2(gl_FragCoord.xy) - u_origin, 0);
}
"""


def fragment_source(lib: str, effect: str, shared: str | None = None, clocks=(),
                    makes: str = PICTURE, knobs: tuple[str, str] = ("", ""),
                    stack: bool = False) -> str:
    """The whole fragment shader of an effect: the head (with the file's
    `@clock` uniforms declared), the shared helpers, the lib, the file,
    the tail — a field maker's own (`FIELD_TAIL`). `knobs`
    (`knob_declarations`): the accessor of the knobs wired to a
    field, its head's part and its `#define`s; none, and the source is the
    file's own."""
    shared = common() if shared is None else shared
    tail = FIELD_TAIL if makes == FIELD else FS_TAIL
    head, defs = knobs
    defs = f"#line 1 3\n{defs}" if defs else ""
    stacked = STACK_HEAD if stack else ""
    return (f"{FS_HEAD}{clock_declarations(clocks)}{stacked}{head}#line 1 1\n{shared}\n"
            f"#line 1 2\n{lib}\n"
            f"{defs}#line 1 3\n{effect}\n#line 1 4\n{tail}")


def _is_field_target(dst: moderngl.Framebuffer) -> bool:
    """Is `dst` a field's (a float32 colour target)? A field
    maker's pass writes raw into one and shows grey into anything else."""
    atts = getattr(dst, "color_attachments", ()) or ()
    return bool(atts) and getattr(atts[0], "dtype", "f1") == "f4"


class FxChain:
    """The effects' textures and one program per effect, on one GL context.

    Every effect is a render graph node (`graph.Effect`), one pass each
    (`run_one`) between textures of this chain's `pool`. That is the only
    way an effect runs; a branch onto the faces is effect nodes too. Every uniform is set before
    each pass, so one program serves every instance of a file in a frame."""

    def __init__(self, ctx: moderngl.Context, state: FxState | None = None):
        self.ctx = ctx
        self.state = state if state is not None else FxState()
        self.size = (0, 0)
        self._tex: list[moderngl.Texture] = []
        self._fbo: list[moderngl.Framebuffer] = []
        # name → (source it was built from, program, vao); a failed build
        # keeps the last good entry and records why in `errors`
        self._progs: dict[str, tuple[str, moderngl.Program, moderngl.VertexArray]] = {}
        self._tried: dict[str, str] = {}        # name → source of the last attempt
        # (effect, wired knobs) → (the spec, lib and common it was built from, the whole source)
        self._sources: dict[tuple[str, tuple[str, ...]], tuple[EffectSpec, str, str, str]] = {}
        self.errors: dict[str, str] = {}
        self._frame = 0
        self.dt = FRAME_S       # this chain frame's interval (`u_dt`, `_clock`)
        self._clocked: tuple[int, float] | None = None  # (frame, t) of the last frame clocked
        self.fed_by = None      # the node that fed this pass's input (`run_one`'s `source`)
        self.slot = ""          # the slot this pass is (`run_one`'s `slot`)
        self.opaque = False     # the ground is opaque: every pass writes alpha 1 (Renderer.draw)
        self.mandel = None      # `mandel.Gl`, the hook's GL objects, made on first use
        # the dream's — its GL objects (`dreamhook.Gl`), the worker
        # it hands pictures to (app.py; a deck fade lends it), and what each
        # hooked instance last said (its node shows it)
        self.dream = None
        self.dream_source = None
        self.flow = None        # `flowhook.Gl`: the Flow's pyramids and programs
        self.accum = None       # `accumhook.Gl`: what each Accumulate holds
        # `pairhook.Gl` of each effect that hands pairs of pictures to a worker, and the
        # worker (app.py; lent by a fade)
        self.style = self.transfer = None
        self.style_source = self.transfer_source = None
        self.clip: dict[str, Any] | None = None     # the file behind this pass's input (`run_one`'s `clip`)
        self.said: dict[str, str] = {}
        self._build_copy()

    def _build_copy(self) -> None:
        self._copy = self.ctx.program(vertex_shader=QUAD_VS, fragment_shader=COPY_FS)
        self._copy_vao = self.ctx.vertex_array(self._copy, [])
        self._copy["u_src"].value = 0

    def on_reload(self) -> None:
        """Hot-swap hook: every program is rebuilt from source on next use (the
        hook's GL objects too, made again by the reloaded module)."""
        self._release_programs()
        gl = getattr(self, "mandel", None)
        if gl is not None:
            gl.release()
            self.mandel = None
        dreamhook.release(self)
        flowhook.release(self)
        accumhook.release(self)
        stylehook.release(self)
        transferhook.release(self)
        self._copy_vao.release()
        self._copy.release()
        self._build_copy()

    # ---- per frame ----

    def tick(self) -> None:
        """Once a frame, on or off: watch the folder every RELOAD_EVERY frames."""
        self._frame += 1
        if self._frame % RELOAD_EVERY == 0:
            self.state.poll()
        mandel.tick(self)       # the hook's objects for gone instances, or a reload
        dreamhook.tick(self)    # a holder that stopped lets the worker go
        flowhook.tick(self)     # the Flow's objects for gone instances, or a reload
        accumhook.tick(self)    # the Accumulates' held fields, likewise
        stylehook.tick(self)    # a holder that stopped lets the style worker go
        transferhook.tick(self)

    def pool(self, size: tuple[int, int], n: int = 2
             ) -> list[tuple[moderngl.Texture, moderngl.Framebuffer]]:
        """The chain's half-float textures at `size`, at least `n` of them:
        the textures the frame's `graph.Effect` nodes paint
        into — two for a straight run of effects, one more for each effect held for the frame
        (`graph.Graph.pool`). Made again, all of them, when the size
        changes; grown by appending (a texture handed out this frame stays
        what it is); shrunk only by `fit_pool` and `release_targets`."""
        if size != self.size:
            self.release_targets()
            self.size = size
        while len(self._tex) < n:
            tex = self.ctx.texture(size, 4, dtype="f2")
            tex.repeat_x = tex.repeat_y = False
            self._tex.append(tex)
            self._fbo.append(self.ctx.framebuffer(color_attachments=[tex]))
        return list(zip(self._tex, self._fbo, strict=True))

    def fit_pool(self, n: int) -> None:
        """Release the pool when it holds more than `n` textures — a graph
        that needs fewer was built (`Renderer._graph_for`); the next use
        makes what that graph asks for."""
        if len(self._tex) > n:
            self.release_targets()

    def release_targets(self) -> None:
        for res in (*self._fbo, *self._tex):
            res.release()
        self._fbo, self._tex = [], []
        self.size = (0, 0)

    def release(self) -> None:
        """Everything this chain made on the GL context: its textures, its
        copy program and its effect programs."""
        self.release_targets()
        self._release_programs()
        self._copy_vao.release()
        self._copy.release()
        gl = getattr(self, "mandel", None)      # the hook's GL objects
        if gl is not None:
            gl.release()
            self.mandel = None
        dreamhook.release(self)                 # the dream's
        flowhook.release(self)                  # the Flow's
        accumhook.release(self)                 # the Accumulates'
        stylehook.release(self)                 # the Style's
        transferhook.release(self)              # the Transfer's
        shown = getattr(self, "_show_field", None)
        if shown is not None:
            shown[2].release()
            shown[1].release()
            self._show_field = None

    def _release_programs(self) -> None:
        """This chain's effect programs."""
        for _, prog, vao in self._progs.values():
            vao.release()
            prog.release()
        self._progs.clear()
        self._tried.clear()
        self._sources = {}

    def _opaque(self) -> int:
        """u_opaque for a pass that says none: 1 over an opaque ground (a
        node on a see-through one — a scene laid over a picture, the faces' picture —
        passes its own, `run_one`'s `opaque`)."""
        return int(getattr(self, "opaque", False))

    def _uniforms(self, prog: moderngl.Program, name: str, size: tuple[int, int],
                  t: float, opaque: int) -> None:
        """Every uniform of effect `name`'s pass over a source of `size`:
        one program serves every instance of a file, so all of them are set
        before each pass."""
        st = self.state
        w, h = size
        v = st.nodes[name]
        self._set(prog, "u_src", 0)
        self._set(prog, "u_res", (float(w), float(h)))
        self._set(prog, "u_phase", float(st.phase.get(name, 0.0)))
        self._set(prog, "u_time", float(t))
        self._set(prog, "u_dt", float(getattr(self, "dt", FRAME_S)))
        self._set(prog, "u_frame", int(self._frame))
        self._set(prog, "u_mix", float(v["mix"]))
        self._set(prog, "u_blend", int(v["blend"]))
        self._set(prog, "u_opaque", opaque)
        self._set(prog, "u_aux", 1)
        self._set(prog, "u_aux_on", 0)
        self._set(prog, "u_aux_size", (0.0, 0.0))
        self._set(prog, "u_field", FIELD_UNIT)
        self._set(prog, "u_field_on", 0)
        self._set(prog, "u_field_show", 0)
        spec = st.specs[name]
        for p in spec.params:
            x = v[p.key]
            self._set(prog, p.uniform, round(x) if p.integer else float(x))
        clocks = getattr(st, "clocks", None) or {}
        for c in getattr(spec, "clocks", None) or ():
            self._set(prog, c.uniform, float(clocks.get(name, {}).get(c.uniform, 0.0)))

    def _clock(self, t: float) -> None:
        """The frame interval `dt` (`u_dt`): at the first pass of a chain
        frame, the time from the first pass of the last chain frame that ran
        one to `t` (`frame_interval`). Every later pass of the frame keeps it."""
        at = getattr(self, "_clocked", None)
        if at is None or at[0] != self._frame:
            self.dt = frame_interval(t, None if at is None else at[1])
            self._clocked = (self._frame, t)

    def ready(self, name: str) -> bool:
        """Whether effect `name` has a program to run (built now if it has
        not been tried): False for a file that never compiled."""
        return self._program(name) is not None

    def run_one(self, name: str, src: moderngl.Texture, dst: moderngl.Framebuffer,
                t: float, opaque: int | None = None,
                aux: moderngl.Texture | None = None,
                res: tuple[int, int] | None = None,
                field: moderngl.Texture | None = None,
                knobs: dict[str, tuple[moderngl.Texture, float]] | None = None,
                stack: dict | None = None, source: Hashable | None = None, slot: str = "",
                clip: dict[str, Any] | None = None) -> None:
        """One effect's pass (a `graph.Effect` node's): its
        program over `src` into `dst`'s viewport, every uniform set, the
        clocks moved first (once per frame time,
        `FxState.advance_to`). An effect with no program copies `src`
        across, so `dst` always holds the picture (the node reads such an
        effect through and never asks). `opaque`: `u_opaque`
        for this pass when not the chain's — 0 for an effect wired on a
        see-through picture (a scene laid over another), whose ground is
        see-through whatever the window's.
        `aux`: the picture wired into the effect's `aux` port,
        bound on unit 1 (`u_aux_on` 1); None leaves it off, and `aux(uv)`
        reads transparent black. `res`: the size the pass is told its
        picture has (`u_res`) when that is not `src`'s — a generator painted
        over no picture of the size it draws at (the test card,
        `render.card_through`). `field`: the field on the
        effect's `field` port, bound on unit 3 (`u_field_on` 1). A field
        maker's pass (`@makes field`) writes its field raw into a float32
        target and shows it grey into any other (`u_field_show`). `knobs`:
        knob key → (the field wired into it, the wire's depth);
        each such knob reads `value + depth × field` at every pixel, through a
        program of its own (`_program`), its field bound from `KNOB_UNIT0` on.
        A knob that takes no field (`knob_refusal`) is left out: its wire was
        refused in words before it got here. `stack`: a delay's
        kept frames on the effect's `stack` port (`stack.DelayStack.read`: the
        array, each frame's layer and age newest first), bound on
        unit 2; None, and the file's `stack_at` reads transparent black.
        `source`: what names `src`'s picture within this chain frame (the
        graph's node that fed it, `graph.FieldEffect.image`), so a hook may
        share work between two passes over one picture (`flowhook`); None:
        nothing does, and the texture alone is no such name (the pool hands
        one texture to several pictures in a frame). `slot`: which of the node's
        slots this is, for a hook that keeps something of one picture (`pairhook`).
        `clip`: the file a media channel plays straight into the input, and where it is in
        it (`media.Channels.clip`); None for any other picture."""
        self._clock(t)
        self.fed_by = source
        self.slot = slot or name
        self.clip = clip
        self.state.advance_to(t, self._frame)
        spec = self.state.specs.get(name)
        given = knobs or {}
        ok = field_knobs(spec) if spec is not None and given else ()
        knobs = {k: given[k] for k in ok if k in given}
        wired = tuple(sorted(knobs))[:KNOB_UNITS]
        pv = self._program(name, wired)
        ctx = self.ctx
        ctx.disable(moderngl.BLEND)
        try:
            dst.use()
            src.use(location=0)
            vp = tuple(dst.viewport)
            one = {"u_scaled": int(tuple(vp[2:]) != tuple(src.size)),
                   "u_origin": (int(vp[0]), int(vp[1]))}
            if pv is None:
                for k, x in one.items():
                    self._set(self._copy, k, x)
                self._copy_vao.render(moderngl.TRIANGLES, vertices=3)
                return
            prog, vao = pv
            self._uniforms(prog, name, src.size if res is None else res, t,
                           self._opaque() if opaque is None else int(opaque))
            for k, x in one.items():
                self._set(prog, k, x)
            if aux is not None:
                aux.use(location=1)
                self._set(prog, "u_aux_on", 1)
                self._set(prog, "u_aux_size", tuple(float(x) for x in aux.size))
            if field is not None:
                field.use(location=FIELD_UNIT)
                self._set(prog, "u_field_on", 1)
            if "u_stack" in prog:
                self._bind_stack(prog, stack)
            v = self.state.nodes[name]
            for i, key in enumerate(wired):     # each knob's field and depth
                tex, depth = knobs[key]
                tex.use(location=KNOB_UNIT0 + i)
                self._set(prog, f"k_{key}_f", KNOB_UNIT0 + i)
                self._set(prog, f"k_{key}_d", float(depth))
                self._set(prog, f"k_{key}_v", float(v[key]))
            if getattr(self.state.specs[name], "makes", PICTURE) == FIELD:
                self._set(prog, "u_field_show", int(not _is_field_target(dst)))
            hook = HOOKS.get(getattr(self.state.specs[name], "hook", "") or "")
            if hook is not None:        # the Python half runs the pass
                hook.run(self, name, prog, vao, src, dst, aux)
                return
            vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            ctx.enable(moderngl.BLEND)

    @staticmethod
    def _bind_stack(prog: moderngl.Program, stack: dict | None) -> None:
        """A stack reader's stack uniforms — what `stack` holds
        (at most MAX_STACK frames, newest first), or none."""
        layers = np.zeros(MAX_STACK, dtype="f4")
        ages = np.zeros(MAX_STACK, dtype="f4")
        n = 0
        if stack is not None:
            got = list(zip(stack["layers"], stack["ages"], strict=True))[:MAX_STACK]
            n = len(got)
            for i, (layer, age) in enumerate(got):
                layers[i], ages[i] = layer, age
            stack["tex"].use(location=STACK_UNIT)
        FxChain._set(prog, "u_stack", STACK_UNIT)
        FxChain._set(prog, "u_stack_n", n)
        size = stack.get("size", (0, 0)) if stack else (0, 0)
        FxChain._set(prog, "u_stack_size", (float(size[0]), float(size[1])))
        for name, arr in (("u_stack_layer", layers), ("u_stack_age", ages)):
            if name in prog:
                # the driver keeps only as much of an array as the shader can
                # index: a file that reads entry 0 alone has an array of one
                u = cast(moderngl.Uniform, prog[name])
                u.write(arr[: max(1, int(u.array_length))].tobytes())

    def show_field(self, tex: moderngl.Texture, dst: moderngl.Framebuffer,
                   gain: float = 1.0, raw: bool = False) -> None:
        """Field texture `tex` as a picture into `dst`'s viewport —
        the grey promotion (`field_grey`: a scalar grey about mid-grey, a vector
        its x in red and y in green), read texel for texel, opaque. `gain`
        scales the field first (a thumbnail's, `field_range`; a field wired
        into a picture port is shown at 1, as it is); `raw` writes the field
        itself (into a float target), not its grey."""
        prog = getattr(self, "_show_field", None)
        if prog is None or prog[0] != self.state.lib:
            src = fragment_source(self.state.lib, SHOW_FIELD, self.state.common, (), FIELD)
            p = self.ctx.program(vertex_shader=QUAD_VS, fragment_shader=src)
            if prog is not None:
                prog[2].release()
                prog[1].release()
            prog = self._show_field = (self.state.lib, p, self.ctx.vertex_array(p, []))
        _, p, vao = prog
        dst.use()
        tex.use(location=0)
        vp = tuple(dst.viewport)
        for k, x in (("u_src", 0), ("u_field_show", 0 if raw else 1), ("u_gain", float(gain)),
                     ("u_res", tuple(float(v) for v in vp[2:])),
                     ("u_scaled", int(tuple(vp[2:]) != tuple(tex.size))),
                     ("u_origin", (int(vp[0]), int(vp[1])))):
            self._set(p, k, x)
        self.ctx.disable(moderngl.BLEND)
        try:
            vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            self.ctx.enable(moderngl.BLEND)

    def field_range_reader(self) -> gpu.LateRead:
        """The late read one `field_range_begin` packs its reduction into."""
        return gpu.LateRead(self.ctx, FIELD_SAMPLE[0] * FIELD_SAMPLE[1] * 16)

    def field_range_begin(self, tex: moderngl.Texture, late: gpu.LateRead) -> None:
        """The reduction of field texture `tex` (see `field_range`) packed by
        the GPU into `late`, with no wait: `field_range_end` reads it once the
        GPU has finished with it."""
        got = getattr(self, "_field_sample", None)
        if got is None:
            t = self.ctx.texture(FIELD_SAMPLE, 4, dtype="f4")
            p = self.ctx.program(vertex_shader=QUAD_VS, fragment_shader=FIELD_MAX)
            got = self._field_sample = (t, self.ctx.framebuffer(color_attachments=[t]), p,
                                        self.ctx.vertex_array(p, []))
        _, fbo, p, vao = got
        fbo.use()
        fbo.viewport = (0, 0, *FIELD_SAMPLE)
        tex.use(location=0)
        self._set(p, "u_src", 0)
        self._set(p, "u_step", tuple(-(-n // k) for n, k in zip(tex.size, FIELD_SAMPLE, strict=True)))
        self.ctx.disable(moderngl.BLEND)
        try:
            vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            self.ctx.enable(moderngl.BLEND)
        late.pack_framebuffer(fbo, components=4, dtype="f4")

    @staticmethod
    def field_range_end(late: gpu.LateRead) -> float | None:
        """The largest magnitude in what `field_range_begin` packed into
        `late`; 0 for an empty field; None while the GPU has not finished it
        (ask again on a later frame)."""
        raw = late.take()
        return None if raw is None else _largest(raw)

    def field_range(self, tex: moderngl.Texture) -> float:
        """The largest magnitude field texture `tex` holds — what a thumbnail
        scales by, so a field of small values (a cell's push, a measure at a
        small Scale) shows its shape, not mid-grey. Reduced on the GPU: each of
        `FIELD_SAMPLE`'s texels is the largest magnitude over its whole region
        of the field (`FIELD_MAX`; a vector's x and y, a scalar's x), so a
        field repeating at the sample's spacing is not read at its zero
        crossings alone; a few kilobytes read. 0 for an empty field. The read
        waits for the GPU's whole queue: the frame thread uses
        `field_range_begin` and `field_range_end` frames apart instead."""
        late = self.field_range_reader()
        try:
            self.field_range_begin(tex, late)
            return _largest(late.read_waiting())
        finally:
            late.release()

    def upscale(self, tex: moderngl.Texture, dst: moderngl.Framebuffer) -> None:
        """`tex` over `dst`'s viewport (a picture a hooked pass made or kept,
        `mandel.run`): stretched through its LINEAR sampler, or texel for
        texel when it is the viewport's size."""
        dst.use()
        tex.use(location=0)
        self._set(self._copy, "u_scaled", int(tuple(tex.size) != tuple(dst.viewport[2:])))
        self._set(self._copy, "u_origin", tuple(int(x) for x in dst.viewport[:2]))
        self._copy_vao.render(moderngl.TRIANGLES, vertices=3)

    @staticmethod
    def _set(prog: moderngl.Program, name: str, value) -> None:
        # the driver drops a uniform the effect never reads
        if name in prog:
            prog[name].value = value

    def _program(self, name: str, knobs: tuple[str, ...] = ()):
        """The effect's (program, vao), built on first use and on every
        change to its file or the lib; None if it never compiled. `knobs`:
        the keys of its knobs wired to a field, sorted — a
        program of its own for each set wired, the file's for none."""
        st = self.state
        spec = st.specs.get(name)
        if spec is None:
            return None
        # a save replaces the spec, the lib or the common text, never edits one in place
        made = self._sources.get((name, knobs))
        if made is not None and made[0] is spec and made[1] is st.lib and made[2] is st.common:
            src = made[3]
        else:
            try:
                source = with_knob_fields(spec, knobs)
            except SpecError as e:
                self.errors[spec.name] = str(e)
                return None
            src = fragment_source(st.lib, source, st.common, getattr(spec, "clocks", ()),
                                  getattr(spec, "makes", PICTURE), knob_declarations(spec, knobs),
                                  stack=getattr(spec, "takes", {}).get(STACK_PORT) == STACK)
            self._sources[name, knobs] = (spec, st.lib, st.common, src)
        # the file: every instance of it runs one program (A4); with knobs
        # wired to a field, one per set of them
        key = spec.name if not knobs else f"{spec.name}|{','.join(knobs)}"
        have = self._progs.get(key)
        if (have is None or have[0] != src) and self._tried.get(key) != src:
            self._tried[key] = src
            try:
                prog = self.ctx.program(vertex_shader=QUAD_VS, fragment_shader=src)
            except Exception as e:  # noqa: BLE001 — a bad edit must not kill the show
                self.errors[spec.name] = gl_error(
                    e, {1: "_common.glsl:", 2: "_lib.glsl:", 3: "line "})
            else:
                if have is not None:
                    have[2].release()
                    have[1].release()
                self._progs[key] = have = (src, prog, self.ctx.vertex_array(prog, []))
                self.errors.pop(spec.name, None)
        return None if have is None else (have[1], have[2])

    def compile_all(self) -> dict[str, str]:
        """Build every effect now (tests, tools); returns name → error."""
        for n in self.state.specs:
            self._program(n)
        return dict(self.errors)

    def error(self, name: str) -> str:
        """Why an effect is not what its file says: parse, then compile
        (an instance's are its file's)."""
        file = self.state.file_of(name) if hasattr(self.state, "file_of") else name
        return self.state.errors.get(file) or self.errors.get(file, "")


def _largest(raw: bytes) -> float:
    """The largest magnitude of a packed field reduction (x of each RGBA
    float texel); 0 for an empty or non-finite one."""
    v = np.frombuffer(raw, np.float32)
    m = float(np.nanmax(v[0::4])) if v.size else 0.0
    return m if np.isfinite(m) else 0.0
