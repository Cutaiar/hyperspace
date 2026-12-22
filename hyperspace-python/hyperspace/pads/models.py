"""Which controllers the app knows, and what an entry's ``controller =`` picks.

**One vocabulary for every pad.** A row names a control by what it is on
an Xbox pad — ``pad:S``, ``axis:LT`` — whatever pad is in the hand: the
DualSense's cross is ``pad:S``, its L2 ``axis:LT``, its Create
``pad:VIEW`` (SDL's positional mapping), so a loadable patch made on one pad
plays on the other. `CANON` is that vocabulary as indices into a pad's
button list: the Xbox's raw GLFW indices as they always were
(gamepad.py's map, captured on a Series S), then the controls an Xbox
pad lacks at indices well past anything a GLFW pad reports
(`TOUCH`…`RFN`, from 32), so no raw index ever lands on one.

**A `Model` per kind of pad**: its USB ids, its family, the road that
reads it (``glfw``, ``hid``, ``usb``), what it has (`caps`), what its
controls are called on its own face (`glyphs`: ✕ for ``pad:S`` on a
DualSense) — the on-screen pad draws that, the rows keep the canonical
name — and, for a pad that is less than an Xbox face, which canonical
controls it has at all (`controls`: one Joy-Con has one stick, four
face buttons and no D-pad; None is the whole face). A new controller is
one entry in `MODELS` (and a codec module in `pads/` if no road reads it
yet: `sony` for the DualSense, `nintendo` for the Joy-Con).

**Which pad is which role** (`matches`): an entry's ``controller =``
names a model (``"edge"``), a family (``"sony"``, ``"xbox"``), a USB id
(``"054c:0df2"``) or ``"any"`` (the default: the next free pad, as
before). Entries are served in list order, so two ``any`` pads take the
first two found and ``controller = "edge"`` pins the Edge to its role
whatever else is plugged in.

A leaf: the standard library only (pads/__init__.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field

# ---- the canonical buttons: today's Xbox indices, then the extras ----
CANON: dict[str, int] = {
    "S": 0, "E": 1, "W": 3, "N": 4, "LB": 6, "RB": 7, "VIEW": 10, "MENU": 11,
    "GUIDE": 12, "LSTICK": 13, "RSTICK": 14, "SHARE": 15,
}
TOUCH, LP, RP, LFN, RFN = 32, 33, 34, 35, 36     # a pad without them never sets them
EXTRAS: dict[str, int] = {"TOUCH": TOUCH, "LP": LP, "RP": RP, "LFN": LFN, "RFN": RFN}
CANON.update(EXTRAS)
N_CANON = max(CANON.values()) + 1                # a decoded pad's button list length

# what a pad may have beyond the Xbox's face
CAPS = ("touch", "motion", "back", "fn", "light", "rumble", "triggers", "players", "mic")
# the light bar by the pad's place, as a PlayStation colours its pads
PLAYER_LIGHTS = ((0, 0, 255), (255, 0, 0), (0, 255, 0), (255, 0, 255), (0, 255, 255))
OUTPUT_CAPS = frozenset({"light", "rumble", "triggers", "players", "mic"})

SONY_VID = 0x054C
MICROSOFT_VID = 0x045E
NINTENDO_VID = 0x057E
# the families the hid road (pads/hid.py) reads, each through its own codec
HID_FAMILIES = ("sony", "nintendo")


@dataclass(frozen=True)
class Model:
    """One kind of controller. `ids` are the (vendor, product) pairs it
    answers to; `road` the driver that reads it by default; `caps` what
    it has past the Xbox face; `glyphs` canonical control → what its own
    face calls it (anything absent keeps its canonical glyph); `controls`
    the canonical controls it has at all, None for the whole Xbox face."""

    id: str
    name: str
    family: str
    road: str
    ids: tuple[tuple[int, int], ...] = ()
    caps: frozenset[str] = frozenset()
    glyphs: dict[str, str] = field(default_factory=dict)
    controls: frozenset[str] | None = None
    # a pad's own controls: (control, param, op, value)
    # rows that stand in for every table row on that control, whichever table
    # is loaded (a controller is generic, with extensions by model)
    layout: tuple[tuple[str, str, str, float], ...] = ()
    # the totem's reset is a row of `layout`, and its sticks and triggers have
    # no steering job but the one the totem leaves (a Joy-Con's). Apart from
    # `layout`: having rows of its own says nothing of the steering job
    totem_layout: bool = False

    def has(self, cap: str) -> bool:
        return cap in self.caps

    def has_control(self, name: str) -> bool:
        """Does this pad have the canonical control `name` (``S``, ``LX``,
        ``hat.N`` …)? Every pad has the whole Xbox face unless its `controls`
        say less (a single Joy-Con: one stick, no D-pad)."""
        return self.controls is None or name in self.controls

    @property
    def outputs(self) -> frozenset[str]:
        return self.caps & OUTPUT_CAPS


_SONY_GLYPHS = {
    "S": "✕", "E": "○", "W": "□", "N": "△", "LB": "L1", "RB": "R1",
    "VIEW": "CREATE", "MENU": "OPTIONS", "GUIDE": "PS", "SHARE": "MIC",
    "LSTICK": "L3", "RSTICK": "R3", "LT": "L2", "RT": "R2", "TOUCH": "TOUCH",
    "LP": "L4", "RP": "R4", "LFN": "LFn", "RFN": "RFn",
}
_SONY_OUT = frozenset({"touch", "motion", "light", "rumble", "triggers", "players", "mic"})

# A single Joy-Con is held like a Wii Remote — face up, the stick
# under the thumb, pointing where the hand points — and is first of all
# its six-axis sensor. What it has reads by position: its one stick is the
# left stick (``axis:LX`` / ``LY``, its click ``pad:LSTICK``); the (L)'s
# four arrow buttons are the face by where they sit (↓ ``pad:S``, →
# ``E``, ← ``W``, ↑ ``N``); its L and ZL ``pad:LB`` and ``axis:LT``, the
# (R)'s R and ZR ``pad:RB`` and ``axis:RT``; SL and SR on the rail are the
# back pair ``pad:LP`` / ``pad:RP`` (as the Edge's paddles); − ``VIEW``,
# + ``MENU``, capture ``SHARE``, HOME ``GUIDE``. No D-pad, no right stick,
# no touchpad. Its outputs: rumble (two bands) and the four player lights
# — no light bar, no trigger resistance, no mic light.
_JOYCON_CAPS = frozenset({"motion", "back", "rumble", "players"})
_JOYCON_COMMON = frozenset({"LX", "LY", "LSTICK", "S", "E", "W", "N", "LP", "RP"})
# the Joy-Con's own layout: SL / SR the shape in every
# mode, the stick's click the view's reset; − (+ on the R) the totem's reset,
# capture (HOME on the R) the totem on and off; L (R) holds the base chase.
# ZL (ZR) is free
_JOYCON_ROWS = (("LP", "shape.1.form", "step", -1.0), ("RP", "shape.1.form", "step", 1.0),
                ("LSTICK", "shape.1.reset", "fire", 1.0))
_JOYCON_L_LAYOUT = (*_JOYCON_ROWS, ("VIEW", "totem.reset", "fire", 1.0),
                    ("SHARE", "totem.on", "toggle", 1.0),
                    ("LB", "deck.chase", "momentary", 1.0))
_JOYCON_R_LAYOUT = (*_JOYCON_ROWS, ("MENU", "totem.reset", "fire", 1.0),
                    ("GUIDE", "totem.on", "toggle", 1.0),
                    ("RB", "deck.chase", "momentary", 1.0))
# Create, held, starts the recording on every Sony pad (a brush does
# nothing) and, while it records, a press stops it, so Create is not the
# base chase there. Hold-to-save is the Edge's alone, and so is the patch
# list on its D-pad, for that same reason and only on this pad: ← / → walk
# the list from the patch on air onto the deck off air and fade the room into
# it (`preset.fade.*`), the one row that moves the room from a controller.
# ↑ / ↓ stay the brightness the table gives every pad. Named `hat.W` /
# `hat.E`: a layout row on a D-pad direction (`routing._layout_source`). Its
# two back buttons and its two Fn buttons each hold the base chase, as BACK
# does on a pad with no layout: a tap keeps what the pad is pushing, a hold
# goes on keeping it
_SONY_LAYOUT = (("VIEW", "record.on", "hold", 1.0),)
_EDGE_LAYOUT = (*_SONY_LAYOUT, ("MENU", "preset.save_new", "hold", 1.0),
                ("hat.W", "preset.fade.prev", "fire", 1.0),
                ("hat.E", "preset.fade.next", "fire", 1.0),
                *((c, "deck.chase", "momentary", 1.0) for c in ("LP", "RP", "LFN", "RFN")))
_JOYCON_L_GLYPHS = {
    "S": "↓", "E": "→", "W": "←", "N": "↑", "LB": "L", "LT": "ZL", "LP": "SL", "RP": "SR",
    "VIEW": "−", "SHARE": "◉", "LSTICK": "L3",
}
# the (R)'s face by position too: its B sits at the bottom (``pad:S``), its
# A at the right (``E``), its Y at the left (``W``), its X at the top (``N``)
_JOYCON_R_GLYPHS = {
    "S": "B", "E": "A", "W": "Y", "N": "X",
    "RB": "R", "RT": "ZR", "LP": "SL", "RP": "SR", "MENU": "+", "GUIDE": "HOME",
    "LSTICK": "R3",
}
_PRO_GLYPHS = {"S": "B", "E": "A", "W": "Y", "N": "X", "LB": "L", "RB": "R", "LT": "ZL", "RT": "ZR", "VIEW": "−", "MENU": "+",
               "GUIDE": "HOME", "SHARE": "◉", "LSTICK": "L3", "RSTICK": "R3"}

MODELS: dict[str, Model] = {m.id: m for m in (
    Model("xbox", "Xbox pad", "xbox", "glfw", ((MICROSOFT_VID, 0),)),
    Model("x360", "wired Xbox 360 pad", "xbox", "usb"),
    Model("dualsense", "DualSense", "sony", "hid", ((SONY_VID, 0x0CE6),),
          _SONY_OUT, {**_SONY_GLYPHS}, None, _SONY_LAYOUT),
    Model("edge", "DualSense Edge", "sony", "hid", ((SONY_VID, 0x0DF2),),
          _SONY_OUT | {"back", "fn"}, {**_SONY_GLYPHS}, None, _EDGE_LAYOUT),
    Model("joycon-l", "Joy-Con (L)", "nintendo", "hid", ((NINTENDO_VID, 0x2006),),
          _JOYCON_CAPS, {**_JOYCON_L_GLYPHS},
          _JOYCON_COMMON | {"LB", "LT", "VIEW", "SHARE"},
          _JOYCON_L_LAYOUT, True),
    Model("joycon-r", "Joy-Con (R)", "nintendo", "hid", ((NINTENDO_VID, 0x2007),),
          _JOYCON_CAPS, {**_JOYCON_R_GLYPHS},
          _JOYCON_COMMON | {"RB", "RT", "MENU", "GUIDE"},
          _JOYCON_R_LAYOUT, True),
    # the Pro Controller speaks the Joy-Con's protocol with the whole face
    # (both sticks, a D-pad): the codec reads it; no hand has checked one
    Model("procon", "Pro Controller", "nintendo", "hid", ((NINTENDO_VID, 0x2009),),
          frozenset({"motion", "rumble", "players"}), {**_PRO_GLYPHS}),
    # any other GLFW pad: read with the Xbox map, as the default
    Model("generic", "gamepad", "generic", "glfw"),
)}
SONY_IDS = {pid for m in MODELS.values() if m.family == "sony" for _, pid in m.ids}
# vendor → the product ids the hid road opens: every model whose road is hid
HID_IDS: dict[int, set[int]] = {}
for _m in MODELS.values():
    if _m.road == "hid":
        for _vid, _pid in _m.ids:
            HID_IDS.setdefault(_vid, set()).add(_pid)

# The controls anyone reads as one degree of freedom with two poles,
# (+ pole, − pole), up and right high as on a stick. The order is the lanes'
# order on every pad, so it only grows at the end (`natural_pairs` says which
# a model has). A single Joy-Con's four arrows are the face, so they are here
PAIRS: tuple[tuple[str, str], ...] = (
    ("hat.N", "hat.S"), ("hat.E", "hat.W"), ("RB", "LB"), ("RP", "LP"), ("RFN", "LFN"),
    ("N", "S"), ("E", "W"),
)
_POLE_CAP = {"LP": "back", "RP": "back", "LFN": "fn", "RFN": "fn"}
# the four-button cluster and the D-pad are each north, south, east and
# west on every pad, since every pad is orientable. A row says which by its scheme (`pad:N`,
# `hat:N`); a control's own name needs one more word for the D-pad, `hat.N`
HAT_PREFIX = "hat."
HAT_NAMES = frozenset(f"{HAT_PREFIX}{d}" for d in "NESW")
HAT_WORDS = {"N": "up", "E": "right", "S": "down", "W": "left"}     # what a person reads
FACE_WORDS = {"N": "north", "E": "east", "S": "south", "W": "west"}  # what a person reads
# between a pair's two controls in its address, ``pair:hat.N/hat.S``
PAIR_SEP = "/"
# a face button's letter where the model prints none of its own: the Xbox pad's
XBOX_FACE = {"S": "A", "E": "B", "W": "X", "N": "Y"}


def pole_source(name: str) -> str:
    """The unqualified row source a discrete control's name is (``hat.N`` →
    ``hat:N``, ``S`` → ``pad:S``)."""
    return f"hat:{name[len(HAT_PREFIX):]}" if name in HAT_NAMES else f"pad:{name}"


def pole_name(source: str) -> str:
    """A discrete control's name from its row source, the inverse of `pole_source`
    (``hat:N`` → ``hat.N``, ``pad@p2:S`` → ``S``)."""
    head, _, addr = source.partition(":")
    return f"{HAT_PREFIX}{addr}" if head.partition("@")[0] == "hat" else addr


def control_free(model: Model | None, name: str, skip=frozenset()) -> bool:
    """May the discrete control `name` be a pole on `model` right now? The one
    question asked wherever a pair is offered, counted or read: not
    while something else holds it, `skip` (sources, as `Router.pad`'s: the
    totem's), nor a control the pad's own layout holds."""
    return pole_source(name) not in skip and not any(row[0] == name for row in getattr(model, "layout", ()))


def natural_pairs(model: Model | None) -> tuple[tuple[str, str], ...]:
    """The pairs `model` has both poles of, each free (None: the Xbox face)."""
    def has(name: str) -> bool:
        cap = _POLE_CAP.get(name)
        if cap is not None and (model is None or not model.has(cap)):
            return False
        return (model is None or model.has_control(name)) and control_free(model, name)
    return tuple(pair for pair in PAIRS if has(pair[0]) and has(pair[1]))


def pair_label(model: Model | None, pos: str, neg: str) -> str:
    """A pair in the pad's own words: "D-pad up / down", "R1 / L1", "Y / A"."""
    if pos in HAT_NAMES and neg in HAT_NAMES:
        return f"D-pad {HAT_WORDS[pos[-1]]} / {HAT_WORDS[neg[-1]]}"

    def one(n: str) -> str:
        if n in HAT_NAMES:
            return f"D-pad {HAT_WORDS[n[-1]]}"
        return glyph(model, n, XBOX_FACE.get(n, n))
    return f"{one(pos)} / {one(neg)}"


def pair_of(addr: str) -> tuple[str, str] | None:
    """The two controls a pair's address names (``hat.N/hat.S`` →
    ``("hat.N", "hat.S")``), or None unless two different controls a pad
    can have."""
    pos, sep, neg = addr.partition(PAIR_SEP)
    if sep and pos != neg and all(n in HAT_NAMES or n in CANON for n in (pos, neg)):
        return pos, neg
    return None


SPECS_WORDS = ("any",) + tuple(MODELS) + tuple(sorted({m.family for m in MODELS.values()}))


def is_model(m) -> bool:
    """Is `m` a `Model` — by its shape, so one made before a hot reload of
    this module (a reader opened earlier holds it) still counts, and a
    test's recording stub does not."""
    return isinstance(getattr(m, "caps", None), frozenset) and isinstance(getattr(m, "id", None), str)


def by_ids(vid: int | None, pid: int | None) -> Model:
    """The model a (vendor, product) pair is: an exact pair first, then a
    vendor-wide entry (product 0: any Microsoft pad is read as an Xbox
    pad), else `generic`."""
    if vid is None:
        return MODELS["generic"]
    for m in MODELS.values():
        if (vid, pid) in m.ids:
            return m
    for m in MODELS.values():
        if (vid, 0) in m.ids:
            return m
    return MODELS["generic"]


def parse_spec(spec) -> str | None:
    """A ``controller =`` value made canonical (lower case, no spaces), or
    None when it names nothing: a word of `SPECS_WORDS`, or ``vvvv:pppp``
    in hex."""
    if not isinstance(spec, str):
        return None
    s = spec.strip().lower()
    if s in SPECS_WORDS:
        return s
    v, colon, p = s.partition(":")
    if colon and len(v) == 4 and len(p) == 4:
        try:
            int(v, 16), int(p, 16)
        except ValueError:
            return None
        return s
    return None


def shown_model(pad):
    """The model the on-screen pad draws: the one read now, else the one
    the entry's ``controller =`` names, else None (the Xbox face)."""
    m = getattr(pad, "model", None) if getattr(pad, "on", False) else None
    if is_model(m):
        return m
    spec = parse_spec(getattr(pad, "controller", "any") or "any")
    return MODELS.get(spec) if spec else None


def nintendo_kind(model_id: str) -> str:
    """"l", "r" or "pro" for a Nintendo model id."""
    if model_id == "joycon-r":
        return "r"
    if model_id == "procon":
        return "pro"
    return "l"


def matches(spec: str | None, model: Model, vid: int | None = None,
            pid: int | None = None) -> bool:
    """May a pad entry with ``controller = spec`` read this controller?
    ``any`` (or none) takes anything; a model id or a family takes its
    own; ``vvvv:pppp`` exactly that USB id."""
    s = parse_spec(spec) if spec else "any"
    if s is None or s == "any":
        return True
    if s == model.id or s == model.family:
        return True
    if ":" in s and vid is not None and pid is not None:
        return s == f"{vid:04x}:{pid:04x}"
    return False


def may_be_hid(spec: str | None) -> bool:
    """Could an entry with ``controller = spec`` take a pad the hid road
    reads (a Sony pad, a Joy-Con)? Else the road need not open — and
    seize — any."""
    s = parse_spec(spec) if spec else "any"
    if s is None:
        return True
    if s == "any" or s in HID_FAMILIES:
        return True
    if s in MODELS:
        return MODELS[s].road == "hid"
    return any(s.startswith(f"{vid:04x}:") for vid in HID_IDS)


may_be_sony = may_be_hid       # the Sony-only name, kept as an alias


def glfw_ids(guid: str | bytes | None) -> tuple[int | None, int | None]:
    """(vendor, product) from a GLFW joystick GUID — SDL's layout: bus
    (LE16) 0000, vendor (LE16) 0000, product (LE16) 0000, version … —
    or (None, None) for a GUID that does not carry them. GLFW hands the
    GUID over as bytes; a str is read the same."""
    if isinstance(guid, bytes):
        guid = guid.decode("ascii", "replace")
    if not isinstance(guid, str) or len(guid) < 20:
        return None, None
    try:
        vid = int(guid[10:12] + guid[8:10], 16)
        pid = int(guid[18:20] + guid[16:18], 16)
    except ValueError:
        return None, None
    return (vid, pid) if vid else (None, None)


def glyph_name(source: str) -> str:
    """The name `glyph` looks a source up by: a button's or axis's own (``pad:N`` → ``N``),
    a hat's with `HAT_PREFIX` (``hat:N`` → ``hat.N``), so the D-pad's north never reads as
    the face's north button."""
    scheme, _, rest = source.partition(":")
    return f"{HAT_PREFIX}{rest}" if scheme.partition("@")[0] == "hat" else rest


def glyph(model: Model | None, name: str, default: str) -> str:
    """What `model`'s face calls the canonical control `name`."""
    if model is None:
        return default
    return model.glyphs.get(name, default)
