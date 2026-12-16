"""The shape map: the catalog drawn as a graph, three ways.

One picture of the catalog (`Model`, laid out once by `layout`) is shown
by three views. In each, a node is a shape, drawn as its glyph
(`glyphs`); a family is a tinted territory round its shapes, in its colour
of the palette picked in the atlas (`PALETTES`, `_palettes`); a **descent** link is a branch that tapers
from the parent to the child, in the parent's colour; a **kin** link is a
dashed arc; and a shape's prominence (`catalog.rank`) is its size. A link
is one opaque stroke (`_ribbon`, `_over`): where links cross or meet
neither shows through the other.

- **The atlas** (`open_atlas`, `draw_atlas`): a dialog over the window
  with the whole map. Scroll pans, a pinch or ⌘-scroll zooms, a drag pans.
  Hovering a shape lights its lineage (every ancestor and descendant by
  descent, and its kin) and says it in the card; a click takes it (the
  dialog stays, so the output can be watched while walking); a double
  click or Enter closes. The keys go to one of two places, the one
  outlined: the map (arrows walk, `/` or Tab goes to the search) or the
  search (typing; Enter takes the first answer; Tab, Esc or ↓ goes back to
  the map with the words kept). Esc is one step back: out of the search,
  then the search's words, then the atlas. The atlas owns Esc and Tab
  while it is open (`_own`), so imgui acts on neither. Its keys are said
  in its keys button's hover, not on the frame. Family names fly to their
  family.
- **The console** (`console`): the same map as a strip in the shape's side
  pane, beside its wireframe, its camera following the node's shape.
  A click in it gives it the keys (it is outlined): the arrow keys walk
  the graph and take each shape they land on (`step`), so the wireframe
  and the outputs follow. Esc, a click elsewhere or a text field takes the
  keys away; that Esc is the console's alone (`holding`), the node stays
  selected.
- **The node view** (`node_body`): the shape and its nearest relations in
  the shape node's own body on the canvas, in place of its picture. It
  reads no pointer.

There is no cursor apart from the shape: in the atlas and the console the
lit ring is the node's form, and moving it is choosing a shape (a click's
write, `Panel._choose`).

The graph and the glyphs are the engine's, read through the panel's
client (`PanelClient.shape_graph`, the ``glyph`` pictures). View state
only: the cameras, the search and what is lit live on the panel
(`STATE`), never in a file, never an undo step.

`build`, `layout`, `hull`, `step`, `trace`, `matches` and `fit` are pure:
no imgui.
"""

from __future__ import annotations

import colorsys
import dataclasses
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from imgui_bundle import imgui

from . import ui, ui_client
from .dkit.tokens import DARK, RADII, SPACE, rgba
from .surface.pictures import GLYPH

STATE = "_shape_map"                # the panel's attribute: the views' state
KEY = "shape.map"                   # the atlas popup's id, and its controls' prefix
SEARCH = f"{KEY}.search"
NODE = "{}.node.{}"                 # a node's id: its view's prefix, its shape's index
FAMILY = KEY + ".family.{}"         # a family name's id in the atlas
ATLAS_CHIP = "atlas"                # the id's tail of the button that opens the atlas
ATLAS_ICON = "expand"               # … and its Lucide icon
SEARCH_HINT = "search shapes"
ATLAS_TIP = "Atlas"
KEYS = "keys"                       # the button whose hover says the atlas's keys and gestures
CONSOLE_TIP = "Click to walk the graph with the arrow keys · Esc lets go"
KIND_TIPS = {"descent": "The lines of descent: a shape made from another",
             "kin": "The dashed lines of kinship: shapes related without one making the other"}
DESCENT, KIN = "descent", "kin"

# ---- the layout, in world units (a landmark's glyph is 2 × RADIUS[3] across)
RADIUS = {1: 17.0, 2: 21.0, 3: 28.0}
GAP = 22.0                          # kept clear between two glyphs
HULL_PAD = 20.0                     # a family's territory past its glyphs
FAMILY_GAP = 26.0                   # kept clear between two families' territories
SEED = 7
STEPS = 420
SECTION_AT = {"4D": (-520.0, 0.0), "3D": (520.0, 0.0), "Compound shapes": (0.0, 430.0)}

# ---- the look
GROUND = rgba("popover", theme=DARK)
PAPER = (0.025, 0.025, 0.03)         # the ground the map is drawn on
BORDER = rgba("border", theme=DARK)
PAD = SPACE[4]
EDGE = SPACE[8]
ROUND = RADII["lg"]
ZOOM_MIN, ZOOM_MAX = 0.22, 3.2
REST_DESCENT, REST_KIN = 0.46, 0.34  # a link's strength with nothing lit, by its kind
PAN_PX = 10.0                       # px a wheel step pans the atlas (the canvas's own, `ui_graph.PAN_PX`)
WHEEL_ZOOM = 0.08                   # a ⌘-wheel step's zoom, as a logarithm
FOCUS = (1.0, 1.0, 1.0, 0.55)       # the outline of the view the keys go to
CONSOLE_ZOOM = 1.05
CONSOLE_H = 220.0                   # the console's height when it lies under the wireframe
CONSOLE_MIN_W = 220.0               # narrower than this beside the wireframe, it goes under
GLYPH_MIN, GLYPH_MAX = 9.0, 170.0   # a glyph's side on screen, px
LABEL_PX = 12.0
EASE = 11.0                         # the camera's and the fades' rate, 1/s
CROSS = 0.5                         # a link between two families at rest, of one within a family
DIM = 0.16                          # a node off the lit lineage
SAMPLES = 9                         # points along a link's curve
DASH = 7.0                          # a kin link's dash, and its gap, px
BEND = 0.11                         # a link's bow, of its length
CARD_W = 330.0
CARD_ROWS = 14                      # lines of relations the card has at most


# ================================================================ the model

@dataclass
class Family:
    name: str
    section: str
    members: list[int]
    color: tuple[float, float, float]
    hull: np.ndarray = field(default_factory=lambda: np.zeros((0, 2)))


@dataclass
class Model:
    """The catalog's graph as the views draw it: every array by shape index."""
    names: list[str]
    alias: list[str]
    sym: list[str]
    dims: list[int]
    rank: list[int]
    family: list[int]                               # a shape's family, by place in `families`
    families: list[Family]
    links: list[tuple[str, int, int, str]]          # (kind, a, b, how)
    parents: list[list[tuple[int, str]]]
    children: list[list[tuple[int, str]]]
    kin: list[list[tuple[int, str]]]
    radius: np.ndarray
    pos: np.ndarray = field(default_factory=lambda: np.zeros((0, 2)))

    @property
    def n(self) -> int:
        return len(self.names)


def _hex(*codes: str) -> list[tuple[float, float, float]]:
    return [(int(c[0:2], 16) / 255, int(c[2:4], 16) / 255, int(c[4:6], 16) / 255) for c in codes]


def _spectrum(sections: list[dict]) -> list[tuple[float, float, float]]:
    """The 4D families from cyan to magenta, the 3D ones from orange to
    green, any other section's gold."""
    out = []
    for sec in sections:
        count = len(sec["families"])
        lo, hi = {"4D": (0.50, 0.87), "3D": (0.04, 0.40)}.get(sec["name"], (0.13, 0.13))
        for k in range(count):
            hue = lo + (hi - lo) * (k / max(count - 1, 1))
            out.append(colorsys.hsv_to_rgb(hue, 0.52, 1.0))
    return out


# painters' pigments, picked by hand: the cool ones the 4D families', the
# warm ones the 3D families', chalk any other section's
PIGMENT = {
    "4D": _hex("4F7BD9", "5FA89A", "BFD9E6", "7A68C8", "6E88A6", "A9C9A4",
               "C58BC9", "4FA3D1", "B4AEDB", "3FA57C", "9C6FA0"),
    "3D": _hex("D9A441", "C9643F", "E6DCC3", "F0B429", "D4677A", "9BA348",
               "F0A58A", "B5793C", "F2D98C", "E8857A"),
    "": _hex("E9E6DF"),
}
# two printer's inks and the paper: a section is an ink, a family a tint of it
RISO = {"4D": _hex("5D5FEF")[0], "3D": _hex("FF6C2F")[0], "": _hex("F2EDE4")[0]}
RISO_TINTS = (0.0, 0.42, 0.16, 0.58, 0.28)     # toward the paper, neighbours in the tree apart
# greys of bone, cool for 4D and warm for 3D, and one acid mark for the rest
BONE = {"4D": _hex("C4CCD6", "8E9AA8", "E3E8EE", "A7B2BF", "D3DAE2"),
        "3D": _hex("D9D0C0", "A89C88", "EEE8DC", "C2B6A1", "E4DCCD"),
        "": _hex("D7FF3A")}


def _picked(table: dict[str, list[tuple[float, float, float]]]
            ) -> Callable[[list[dict]], list[tuple[float, float, float]]]:
    def colors(sections):
        out = []
        for sec in sections:
            row = table.get(sec["name"], table[""])
            out += [row[k % len(row)] for k in range(len(sec["families"]))]
        return out
    return colors


def _riso(sections: list[dict]) -> list[tuple[float, float, float]]:
    out = []
    for sec in sections:
        ink = RISO.get(sec["name"], RISO[""])
        out += [_mix(ink, RISO_TINTS[k % len(RISO_TINTS)]) for k in range(len(sec["families"]))]
    return out


PALETTES: dict[str, Callable[[list[dict]], list[tuple[float, float, float]]]] = {
    "pigment": _picked(PIGMENT), "riso": _riso, "bone": _picked(BONE), "spectrum": _spectrum}
PALETTE = "pigment"                 # the one a map opens in
SWATCH = 4                          # colours a palette's button shows
PALETTE_ID = "shape.map.palette.{}" # a palette's button in the atlas's picker


def family_colors(sections: list[dict], palette: str = PALETTE) -> list[tuple[float, float, float]]:
    """A colour per family, in the tree's order, from `PALETTES[palette]`."""
    return PALETTES[palette](sections)


def palette_colors(m: Model, palette: str) -> list[tuple[float, float, float]]:
    """`palette`'s colour for each of `m`'s families."""
    sections: list[dict] = []
    for fam in m.families:
        if not sections or sections[-1]["name"] != fam.section:
            sections.append({"name": fam.section, "families": []})
        sections[-1]["families"].append(fam)
    return family_colors(sections, palette)


def repaint(m: Model, palette: str) -> None:
    """Give `m`'s families `palette`'s colours."""
    for fam, color in zip(m.families, palette_colors(m, palette), strict=True):
        fam.color = color


def swatch(m: Model, palette: str) -> list[tuple[float, float, float]]:
    """`SWATCH` of `palette`'s colours, spread over `m`'s families: what
    its button in the picker shows."""
    colors = palette_colors(m, palette)
    return [colors[round(k * (len(colors) - 1) / (SWATCH - 1))] for k in range(SWATCH)]


def build(graph: dict) -> Model:
    """`catalog.graph()`'s value as a `Model`, laid out."""
    colors = family_colors(graph["sections"])
    shapes: dict[int, tuple[dict, int]] = {}
    families: list[Family] = []
    for sec in graph["sections"]:
        for fam in sec["families"]:
            families.append(Family(fam["name"], sec["name"], [s["index"] for s in fam["shapes"]],
                                   colors[len(families)]))
            for s in fam["shapes"]:
                shapes[s["index"]] = (s, len(families) - 1)
    n = max(shapes) + 1
    got = [shapes[i][0] for i in range(n)]
    links = [(ln["kind"], ln["a"], ln["b"], ln["how"]) for ln in graph["links"]]
    parents: list[list] = [[] for _ in range(n)]
    children: list[list] = [[] for _ in range(n)]
    kin: list[list] = [[] for _ in range(n)]
    for kind, a, b, how in links:
        if kind == DESCENT:
            children[a].append((b, how))
            parents[b].append((a, how))
        else:
            kin[a].append((b, how))
            kin[b].append((a, how))
    m = Model([s["name"] for s in got], [s["alias"] for s in got], [s["sym"] for s in got],
              [s["dims"] for s in got], [s["rank"] for s in got],
              [shapes[i][1] for i in range(n)], families, links, parents, children, kin,
              np.array([RADIUS[s["rank"]] for s in got]))
    m.pos = layout(m)
    for fam in m.families:
        fam.hull = hull(m.pos[fam.members], m.radius[fam.members] + HULL_PAD)
    return m


def layout(m: Model) -> np.ndarray:
    """Where each shape sits, world units, the same every time: a force
    layout seeded with each family round its section's centre. Shapes
    repel, a link is a spring (a descent link within a family the
    stiffest), a family holds together and keeps clear of the others, and
    no two glyphs are left overlapping."""
    rng = np.random.default_rng(SEED)
    n, fams = m.n, m.families
    fam = np.array(m.family)
    size = np.array([len(f.members) for f in fams], dtype=float)
    reach = 34.0 * np.sqrt(size) + 34.0             # a family's radius, about
    anchor = np.zeros((len(fams), 2))
    for sec, centre in SECTION_AT.items():
        ids = [k for k, f in enumerate(fams) if f.section == sec]
        ring = 0.0 if len(ids) == 1 else 70.0 * math.sqrt(sum(size[ids]))
        for j, k in enumerate(ids):
            a = 2 * math.pi * j / len(ids) + 0.4
            anchor[k] = (centre[0] + ring * math.cos(a), centre[1] + 0.8 * ring * math.sin(a))
    pos = anchor[fam] + rng.normal(0.0, 1.0, (n, 2)) * reach[fam][:, None] * 0.5
    la = np.array([a for _, a, _, _ in m.links])
    lb = np.array([b for _, _, b, _ in m.links])
    same = fam[la] == fam[lb]
    descent = np.array([k == DESCENT for k, *_ in m.links])
    stiff = np.where(same, np.where(descent, 0.10, 0.05), np.where(descent, 0.012, 0.006))
    rest = np.where(same, 84.0, 260.0)
    member = np.zeros((len(fams), n))
    member[fam, np.arange(n)] = 1.0
    centre_of = np.array([SECTION_AT[f.section] for f in fams])
    for it in range(STEPS):
        cool = 1.0 - it / STEPS
        d = pos[:, None, :] - pos[None, :, :]
        dist = np.sqrt((d ** 2).sum(-1)) + 1e-6
        np.fill_diagonal(dist, 1e9)
        other = np.where(fam[:, None] == fam[None, :], 1.0, 2.6)
        force = (d / dist[..., None] ** 3 * (5200.0 * other)[..., None]).sum(1)
        v = pos[lb] - pos[la]
        ln = np.sqrt((v ** 2).sum(-1)) + 1e-6
        pull = (v / ln[:, None]) * (stiff * (ln - rest))[:, None]
        np.add.at(force, la, pull)
        np.add.at(force, lb, -pull)
        cen = member @ pos / size[:, None]
        force += (cen[fam] - pos) * 0.07
        fd = cen[:, None, :] - cen[None, :, :]
        fdist = np.sqrt((fd ** 2).sum(-1)) + 1e-6
        over = np.clip(reach[:, None] + reach[None, :] + 24.0 - fdist, 0.0, None)
        np.fill_diagonal(over, 0.0)
        push = (fd / fdist[..., None] * over[..., None]).sum(1) * 0.35
        push += (centre_of - cen) * np.array([0.020, 0.034])
        force += push[fam]
        mag = np.sqrt((force ** 2).sum(-1))[:, None] + 1e-6
        pos += force / mag * np.minimum(mag, 30.0 * cool + 1.5)
    # no two glyphs overlapping, and two families' territories clear of each other
    apart = np.where(fam[:, None] == fam[None, :], GAP, 2 * HULL_PAD + FAMILY_GAP)
    want = m.radius[:, None] + m.radius[None, :] + apart
    for _ in range(400):
        d = pos[:, None, :] - pos[None, :, :]
        dist = np.sqrt((d ** 2).sum(-1)) + 1e-6
        over = np.clip(want - dist, 0.0, None)
        np.fill_diagonal(over, 0.0)
        if over.max() < 0.5:
            break
        pos += (d / dist[..., None] * over[..., None]).sum(1) * 0.25
    return pos - (pos.min(0) + pos.max(0)) / 2


def hull(points: np.ndarray, pad: np.ndarray) -> np.ndarray:
    """The outline of discs of radius `pad[k]` round `points[k]`, as a
    convex polygon (k, 2): their convex hull grown by the largest `pad`,
    its corners rounded. Wound so that it is clockwise on a screen (y down)."""
    r = float(np.max(pad))
    pts = sorted({(float(x), float(y)) for x, y in points})
    if len(pts) == 1:
        ring = [pts[0]]
    else:
        def half(seq: list[tuple[float, float]]) -> list[tuple[float, float]]:
            out: list = []
            for p in seq:
                while len(out) >= 2 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                         - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                    out.pop()
                out.append(p)
            return out[:-1]
        ring = half(pts) + half(pts[::-1])
    out = []
    k = len(ring)
    for i, p in enumerate(ring):
        if k == 1:
            a0, sweep = 0.0, 2 * math.pi
        else:
            prev, nxt = ring[i - 1], ring[(i + 1) % k]
            a0 = math.atan2(-(p[0] - prev[0]), p[1] - prev[1])
            a1 = math.atan2(-(nxt[0] - p[0]), nxt[1] - p[1])
            sweep = (a1 - a0) % (2 * math.pi)
        steps = max(2, int(sweep / math.radians(18)) + 1)
        for s in range(steps + (k > 1)):
            a = a0 + sweep * s / steps
            out.append((p[0] + r * math.cos(a), p[1] + r * math.sin(a)))
    return np.array(out)


def trace(m: Model, i: int) -> tuple[set[int], set[int]]:
    """Shape `i`'s lineage: (the shapes, the links by place in `m.links`)
    — itself, every ancestor and descendant by descent, and its kin."""
    nodes = {i}
    for table in (m.parents, m.children):
        todo = [i]
        while todo:
            for j, _ in table[todo.pop()]:
                if j not in nodes:
                    nodes.add(j)
                    todo.append(j)
    up = {i} | _reach(m.parents, i)
    down = {i} | _reach(m.children, i)
    edges = set()
    for k, (kind, a, b, _) in enumerate(m.links):
        if kind == DESCENT:
            if (a in up and b in up) or (a in down and b in down):
                edges.add(k)
        elif i in (a, b):
            edges.add(k)
            nodes |= {a, b}
    return nodes, edges


def _reach(table: list[list[tuple[int, str]]], i: int) -> set[int]:
    seen: set[int] = set()
    todo = [i]
    while todo:
        for j, _ in table[todo.pop()]:
            if j not in seen:
                seen.add(j)
                todo.append(j)
    return seen


def linked(m: Model, i: int) -> set[int]:
    """The shapes one link from shape `i`."""
    return {j for table in (m.parents, m.children, m.kin) for j, _ in table[i]}


def step(m: Model, i: int, way: tuple[float, float]) -> int:
    """The shape an arrow key walks to from shape `i`: the nearest in the
    key's direction `way` (screen: y down), a linked one preferred; `i`
    where nothing lies that way."""
    v = m.pos - m.pos[i]
    dist = np.sqrt((v ** 2).sum(-1))
    dist[i] = 1.0
    cos = (v @ np.array(way, dtype=float)) / dist
    cost = dist * (1.8 - cos)
    near = linked(m, i)
    cost *= np.array([0.6 if j in near else 1.0 for j in range(m.n)])
    cost[(cos < 0.38)] = np.inf
    cost[i] = np.inf
    j = int(np.argmin(cost))
    return j if np.isfinite(cost[j]) else i


def matches(m: Model, query: str) -> list[int]:
    """The shapes that answer `query`, best first: each of its words is in
    the shape's name, its other name, its symbol or its family. A name
    that starts with the query leads, then the more prominent."""
    words = query.lower().split()
    if not words:
        return []
    out = []
    for i in range(m.n):
        hay = " ".join((m.names[i], m.alias[i], m.sym[i], m.families[m.family[i]].name)).lower()
        if all(w in hay for w in words):
            name = m.names[i].lower()
            out.append((not name.startswith(words[0]), words[0] not in name, -m.rank[i], i))
    return [i for *_, i in sorted(out)]


def fit(m: Model, size: tuple[float, float], ids=None,
        margin: float = 40.0, top: float = ZOOM_MAX) -> tuple[float, float, float]:
    """The camera (x, y, zoom) that shows shapes `ids` (all of them for
    None) whole in a view of `size` px, `margin` kept clear."""
    ids = list(range(m.n)) if ids is None else list(ids)
    lo = (m.pos[ids] - m.radius[ids, None]).min(0)
    hi = (m.pos[ids] + m.radius[ids, None]).max(0)
    span = np.maximum(hi - lo, 1.0)
    room = (max(size[0] - 2 * margin, 8.0), max(size[1] - 2 * margin, 8.0))
    zoom = float(min(room[0] / span[0], room[1] / span[1], top))
    return float((lo[0] + hi[0]) / 2), float((lo[1] + hi[1]) / 2), max(zoom, 0.05)


def lineage_words(m: Model, i: int) -> list[tuple[str, str]]:
    """What the card says of shape `i`'s relations: (a heading, the words)
    for where it comes from, what comes of it and its kin, those it has."""
    out = []
    if m.parents[i]:
        out.append(("from", ", ".join(f"{m.names[j]} ({how})" for j, how in m.parents[i])))
    if m.children[i]:
        out.append(("gives", ", ".join(f"{m.names[j]} ({how})" for j, how in m.children[i])))
    if m.kin[i]:
        out.append(("kin", ", ".join(f"{m.names[j]} ({how})" for j, how in m.kin[i])))
    return out


def crumbs(m: Model, i: int) -> list[int]:
    """Shape `i`'s line of descent from a shape with no parent, by each
    shape's first parent: the root first, `i` last."""
    out = [i]
    while m.parents[out[0]] and len(out) < 12:
        out.insert(0, m.parents[out[0]][0][0])
    return out


# ================================================================ the views' state

@dataclass
class Cam:
    """A view's camera: what it shows now, and what it eases to."""
    x: float = 0.0
    y: float = 0.0
    z: float = 1.0
    gx: float = 0.0
    gy: float = 0.0
    gz: float = 1.0

    def go(self, x: float, y: float, z: float | None = None, now: bool = False) -> None:
        self.gx, self.gy = x, y
        if z is not None:
            self.gz = z
        if now:
            self.x, self.y, self.z = self.gx, self.gy, self.gz

    def ease(self, dt: float) -> None:
        k = 1.0 - math.exp(-EASE * dt)
        self.x += (self.gx - self.x) * k
        self.y += (self.gy - self.y) * k
        self.z *= (self.gz / self.z) ** k


def state(panel) -> dict:
    """The panel's shape-map state, made on first use."""
    st = panel.__dict__.get(STATE)
    if st is None:
        st = panel.__dict__[STATE] = {"model": None, "atlas": None, "views": {}}
    return st


def model(panel) -> Model | None:
    """The catalog's graph, read through the panel's client once and kept
    (the catalog is the build's: it does not change while the app runs)."""
    st = state(panel)
    if st["model"] is None:
        client = ui_client.of(panel)
        graph = client.shape_graph() if client is not None else None
        if not isinstance(graph, dict):
            return None
        st["model"] = build(graph)
    return st["model"]


class _Glyphs:
    """The glyph pictures through the client, each kept once it is made
    (the atlas is made once and never moves)."""

    def __init__(self, client) -> None:
        self.client = client
        self.got: dict[int, dict] = {}

    def picture(self, kind: str, pid: str):
        i = int(pid)
        pic = self.got.get(i)
        if pic is None:
            pic = self.client.picture(kind, pid)
            if pic is not None:
                self.got[i] = pic
        return pic

    def ask_pictures(self, kind: str, ids: list) -> None:
        if len(self.got) < 1:
            self.client.ask_pictures(kind, ids)


def _glyphs(panel) -> _Glyphs | None:
    """The panel's glyph pictures; None with no client."""
    client = ui_client.of(panel)
    if client is None:
        return None
    st = state(panel)
    got = st.get("glyphs")
    if got is None or got.client is not client:
        got = st["glyphs"] = _Glyphs(client)
    return got


def _view(st: dict, key: str, m: Model) -> dict:
    v = st["views"].get(key)
    if v is None or len(v["alpha"]) != m.n:
        v = st["views"][key] = {"cam": Cam(), "alpha": np.ones(m.n), "edge": np.ones(len(m.links)),
                                "t": time.monotonic(), "fresh": True, "lit": None}
    return v


def _tick(v: dict, now: float) -> float:
    dt = min(max(now - v["t"], 0.0), 0.1)
    v["t"] = now
    return dt


def _fade(v: dict, m: Model, lit: tuple[set[int], set[int]] | None, dt: float,
          kinds: tuple[bool, bool] = (True, True)) -> None:
    """Ease every node's and link's strength to what `lit` (nodes, links)
    asks: full on it, `DIM` off it; with nothing lit, every node full and
    every link at its kind's rest, one between two families fainter
    (`CROSS`). `kinds`: descent and kin shown at all."""
    k = 1.0 if v.pop("fresh", False) else 1.0 - math.exp(-EASE * dt)
    rest = np.array([(REST_DESCENT if kind == DESCENT else REST_KIN) * kinds[kind != DESCENT]
                     * (1.0 if m.family[a] == m.family[b] else CROSS)
                     for kind, a, b, _ in m.links])
    if lit is None:
        node, edge = np.ones(m.n), rest
    else:
        node = np.full(m.n, DIM)
        node[list(lit[0])] = 1.0
        edge = rest * 0.14
        on = [e for e in lit[1] if rest[e] > 0.0]
        edge[on] = 1.0
    v["alpha"] += (node - v["alpha"]) * k
    v["edge"] += (edge - v["edge"]) * k


# ================================================================ drawing

def _col(rgb, a: float) -> int:
    return imgui.color_convert_float4_to_u32(imgui.ImVec4(rgb[0], rgb[1], rgb[2], a))


def _mix(rgb, toward: float) -> tuple[float, float, float]:
    return tuple(c + (1.0 - c) * toward for c in rgb)


def _over(rgb, a: float) -> int:
    """`rgb` at strength `a` over the map's ground, as one opaque colour:
    where two links cross or meet at a glyph neither shows through the
    other, so the meeting is no brighter than either."""
    return _col(tuple(g + (c - g) * a for c, g in zip(rgb, PAPER, strict=True)), 1.0)


def _ribbon(dl, x, y, w, col: int) -> None:
    """One stroke along the points `x`, `y` of the widths `w`, filled as a
    single outline: its edge is smoothed once, around the whole of it."""
    tx, ty = np.gradient(x), np.gradient(y)
    tl = np.hypot(tx, ty) + 1e-6
    nx, ny = -ty / tl * w / 2, tx / tl * w / 2
    rim = [imgui.ImVec2(float(px), float(py)) for px, py in zip(x + nx, y + ny, strict=True)]
    rim += [imgui.ImVec2(float(px), float(py)) for px, py in zip((x - nx)[::-1], (y - ny)[::-1], strict=True)]
    dl.add_concave_poly_filled(rim[::-1], col)


def _curve(a, b, ra: float, rb: float, dash: float = 0.0):
    """The points of a link from a glyph of radius `ra` at `a` to one of
    `rb` at `b` (screen px), bowed to one side: `SAMPLES` of them, or one
    every `dash` px; None when they touch."""
    vx, vy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(vx, vy)
    if ln <= ra + rb + 2.0:
        return None
    ux, uy = vx / ln, vy / ln
    ax, ay = a[0] + ux * ra, a[1] + uy * ra
    bx, by = b[0] - ux * rb, b[1] - uy * rb
    cx = (ax + bx) / 2 - uy * ln * BEND
    cy = (ay + by) / 2 + ux * ln * BEND
    t = np.linspace(0.0, 1.0, max(int(ln / dash) | 1, 3) + 1 if dash else SAMPLES)
    x = (1 - t) ** 2 * ax + 2 * (1 - t) * t * cx + t ** 2 * bx
    y = (1 - t) ** 2 * ay + 2 * (1 - t) * t * cy + t ** 2 * by
    return x, y


def paint(dl, m: Model, rect, cam: Cam, v: dict, client, *, current: int | None = None,
          hover: int | None = None, labels: str = "auto", clip: bool = True,
          said: set[int] | None = None, t: float = 0.0) -> None:
    """The map in `rect` (x0, y0, x1, y1, screen px) through `cam`, at the
    strengths `v` holds (`_fade`). `current` wears the red ring; `hover`
    and the shapes in `said` are named whatever the zoom; `labels`
    "auto" names shapes as the zoom allows, "none" only those. With
    `clip` off nothing is cut at the rect: only the glyphs whole inside it
    are drawn, and the links between them (a draw list that cannot clip,
    the canvas's)."""
    x0, y0, x1, y1 = rect
    ox, oy = (x0 + x1) / 2, (y0 + y1) / 2
    z = cam.z
    sx = ox + (m.pos[:, 0] - cam.x) * z
    sy = oy + (m.pos[:, 1] - cam.y) * z
    half = np.clip(m.radius * z, GLYPH_MIN / 2, GLYPH_MAX / 2)
    alpha, edge = v["alpha"], v["edge"]
    inset = half if not clip else -half
    seen = (sx > x0 + inset) & (sx < x1 - inset) & (sy > y0 + inset) & (sy < y1 - inset)
    said = said or set()
    if clip:
        dl.push_clip_rect(imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1), True)
        _territories(dl, m, rect, cam, alpha, labels)
    # ---- the links, under the glyphs: the faint first, the lit over them
    for k in (int(k) for k in np.argsort(edge, kind="stable")):
        kind, a, b, how = m.links[k]
        s = float(edge[k])
        if s < 0.02 or not ((seen[a] and seen[b]) if not clip else (seen[a] or seen[b])):
            continue
        got = _curve((sx[a], sy[a]), (sx[b], sy[b]), half[a] * 0.92, half[b] * 0.92,
                     0.0 if kind == DESCENT else DASH)
        if got is None:
            continue
        x, y = got
        if kind == DESCENT:
            rgb = _mix(m.families[m.family[a]].color, 0.25 if s > 0.9 else 0.0)
            w = np.linspace(3.4, 0.9, SAMPLES) * min(max(z, 0.55), 1.5) * (1.25 if s > 0.9 else 1.0)
            _ribbon(dl, x, y, w, _over(rgb, min(s, 1.0) * 0.9))
        else:
            col = _over((0.86, 0.88, 0.95), min(s, 1.0) * 0.8)
            for j in range(0, len(x) - 1, 2):
                dl.add_line(imgui.ImVec2(x[j], y[j]), imgui.ImVec2(x[j + 1], y[j + 1]), col,
                            1.6 if s > 0.9 else 1.1)
        if hover is not None and hover in (a, b) and s > 0.9 and z > 0.5:
            j = int((len(x) - 1) * (0.64 if hover == a else 0.36))     # nearer the other shape
            _tag(dl, (x[j], y[j]), how)
    # ---- the glyphs
    order = np.argsort(alpha, kind="stable")        # the lit ones over the dim
    pulse = 0.5 + 0.5 * math.sin(t * 3.2)
    for i in (int(k) for k in order if seen[k]):
        a, h = float(alpha[i]), float(half[i])
        lit = i in (hover, current)
        if lit:
            h *= 1.14
        c = imgui.ImVec2(sx[i], sy[i])
        fam = m.families[m.family[i]].color
        dl.add_circle_filled(c, h * 1.02, _col(GROUND, 0.92))
        if m.rank[i] == 3:
            dl.add_circle(c, h * 1.02, _col(fam, 0.55 * a), 0, 1.4)
        pic = client.picture(GLYPH, str(i)) if client is not None else None
        if pic is not None:
            g = h * 0.86
            dl.add_image(imgui.ImTextureRef(pic["glo"]), imgui.ImVec2(c.x - g, c.y - g),
                         imgui.ImVec2(c.x + g, c.y + g), imgui.ImVec2(*pic["uv0"]),
                         imgui.ImVec2(*pic["uv1"]), _col(_mix(fam, 0.85 if lit else 0.35), a))
        else:
            dl.add_circle_filled(c, h * 0.42, _col(fam, 0.8 * a))
        if i == current:
            red = (ui.RED.x, ui.RED.y, ui.RED.z)
            dl.add_circle(c, h * 1.08, _col(red, 0.95), 0, 2.2)
            dl.add_circle(c, h * (1.2 + 0.16 * pulse), _col(red, 0.45 * (1.0 - pulse)), 0, 1.4)
        elif i == hover:
            dl.add_circle(c, h * 1.08, _col((1.0, 1.0, 1.0), 0.9), 0, 1.6)
        named = lit or i in said or (labels == "auto" and a > 0.5 and (
            h >= 19.0 or (m.rank[i] == 3 and h >= 11.0)))
        if named:
            _label(dl, (c.x, c.y + h * 1.1 + 2.0), m.names[i],
                   ui.TEXT if lit else ui.DIM, a if not lit else 1.0)
    if clip:
        dl.pop_clip_rect()


def _territories(dl, m: Model, rect, cam: Cam, alpha: np.ndarray, labels: str) -> None:
    """Each family's ground and outline, and its name over it."""
    x0, y0, x1, y1 = rect
    ox, oy = (x0 + x1) / 2, (y0 + y1) / 2
    for fam in m.families:
        px = ox + (fam.hull[:, 0] - cam.x) * cam.z
        py = oy + (fam.hull[:, 1] - cam.y) * cam.z
        if px.max() < x0 or px.min() > x1 or py.max() < y0 or py.min() > y1:
            continue
        s = float(alpha[fam.members].max())
        pts = [imgui.ImVec2(float(a), float(b)) for a, b in zip(px, py)]
        dl.add_convex_poly_filled(pts, _col(fam.color, 0.055 * s))
        dl.add_polyline(pts, _col(fam.color, 0.30 * s), 1.2, imgui.ImDrawFlags_.closed)
        if labels != "none":
            _label(dl, (float(px.mean()), float(py.min()) - LABEL_PX - 6.0), fam.name,
                   imgui.ImVec4(*fam.color, 1.0), 0.35 + 0.6 * s, centred=True, backed=False)


def _label(dl, at, text: str, color, a: float, centred: bool = True, backed: bool = True) -> None:
    imgui.push_font(ui._FONTS["micro"], LABEL_PX)
    size = imgui.calc_text_size(text)
    x = at[0] - (size.x / 2 if centred else 0.0)
    if backed:
        dl.add_rect_filled(imgui.ImVec2(x - 3, at[1] - 1), imgui.ImVec2(x + size.x + 3, at[1] + size.y + 1),
                           _col(GROUND, 0.62 * a), 3.0)
    dl.add_text(imgui.ImVec2(x, at[1]), _col((color.x, color.y, color.z), a), text)
    imgui.pop_font()


def _tag(dl, at, text: str) -> None:
    """A link's `how`, on the link."""
    imgui.push_font(ui._FONTS["micro"], LABEL_PX - 1.0)
    size = imgui.calc_text_size(text)
    a = imgui.ImVec2(at[0] - size.x / 2 - 5, at[1] - size.y / 2 - 2)
    b = imgui.ImVec2(at[0] + size.x / 2 + 5, at[1] + size.y / 2 + 2)
    dl.add_rect_filled(a, b, _col((0.04, 0.04, 0.05), 0.92), 99.0)
    dl.add_rect(a, b, _col((1.0, 1.0, 1.0), 0.22), 99.0)
    dl.add_text(imgui.ImVec2(a.x + 5, a.y + 2), _col((0.92, 0.92, 0.95), 1.0), text)
    imgui.pop_font()


def _nodes(m: Model, rect, cam: Cam, prefix: str) -> tuple[int | None, int | None, bool]:
    """A button over each glyph in `rect`: (the hovered shape, the clicked
    one, was it a double click). The cursor is left on the last button:
    the caller puts it back (`_rest`)."""
    x0, y0, x1, y1 = rect
    ox, oy = (x0 + x1) / 2, (y0 + y1) / 2
    sx = ox + (m.pos[:, 0] - cam.x) * cam.z
    sy = oy + (m.pos[:, 1] - cam.y) * cam.z
    half = np.clip(m.radius * cam.z, GLYPH_MIN / 2, GLYPH_MAX / 2)
    hover = hit = None
    twice = False
    for i in range(m.n):
        h = float(half[i])
        ax, ay = max(float(sx[i]) - h, x0), max(float(sy[i]) - h, y0)
        bx, by = min(float(sx[i]) + h, x1), min(float(sy[i]) + h, y1)
        if bx - ax < 4.0 or by - ay < 4.0:
            continue
        imgui.set_cursor_screen_pos(imgui.ImVec2(ax, ay))
        imgui.set_next_item_allow_overlap()         # (a chip drawn over a glyph takes the click)
        if imgui.invisible_button(f"##{NODE.format(prefix, i)}", imgui.ImVec2(bx - ax, by - ay)):
            hit = i
        if imgui.is_item_hovered():
            hover = i
            twice = imgui.is_mouse_double_clicked(0)
    return hover, hit, twice


def _rest(rect) -> None:
    """Leave the cursor under `rect`, as an item of its size would: the
    buttons drawn over it moved the cursor, and a window may not end on a
    moved cursor."""
    imgui.set_cursor_screen_pos(imgui.ImVec2(rect[0], rect[1]))
    imgui.dummy(imgui.ImVec2(rect[2] - rect[0], rect[3] - rect[1]))


def _form(panel, pid: str):
    """(the form's view, the shape index it holds); (None, None) with no such param."""
    p = panel._view_of(pid) if hasattr(panel, "_view_of") else None
    if p is None:
        return None, None
    return p, int(p.base or 0)


def _take(panel, p, i: int, cur: int) -> None:
    if p is not None and i != cur:
        panel._choose(p, i)


def _keys_tip() -> ui.Tip:
    """The atlas's keys and gestures, as its keys button's hover."""
    return ui.Tip(
    eyebrow="atlas", title="Keys and gestures",
    actions=(ui.Action("← ↑ → ↓", "walk the graph"),
             ui.Action("Enter", "take the shape and close"),
             ui.Action("/ or Tab", "search; Tab or Esc comes back to the map"),
             ui.Action("Esc", "back out: the search's words, then the atlas"),
             ui.Action("F", "fit the whole catalog"),
             ui.Action("P", "the next palette of family colours (or pick one, top right)"),
             ui.Action("", "click takes a shape, a double click takes it and closes"),
             ui.Action("", "scroll pans; pinch or ⌘-scroll zooms")))


def atlas_button_w() -> float:
    """The width `atlas_button` takes."""
    return imgui.get_frame_height() if ui.ui_kit.ready() else ui.chip_w(ATLAS_TIP)


def atlas_button(panel, pid: str, tail: str = ATLAS_CHIP) -> None:
    """The button that opens the atlas on form `pid`: Lucide's expand icon
    (its word where no icon can be drawn), its hover "Atlas"; its id
    ``<pid>.<tail>``."""
    if ui.icon_chip(f"{ATLAS_TIP}##{pid}.{tail}", ATLAS_ICON):
        open_atlas(panel, pid)
    if imgui.is_item_hovered():
        ui.tooltip(ATLAS_TIP)


def _own(*keys) -> int:
    """Keep `keys` this view's for the next frame, so that neither imgui's
    own handling (Esc closing a popup or reverting a text field, Tab moving
    between items) nor another view acts on them; the owner's id, for
    `_pressed`."""
    owner = imgui.get_id("##shape.map.keys")
    for key in keys:
        imgui.internal.set_key_owner(key, owner)
    return owner


def _pressed(key, owner: int) -> bool:
    return imgui.internal.is_key_pressed(key, 0, owner)


_held_frame = -10       # the last frame a console held the keyboard


def holding() -> bool:
    """Does a console hold the keyboard (as of its last frame)? Esc is its
    to let go with, not the canvas's to deselect on."""
    return imgui.get_frame_count() - _held_frame <= 1


ARROWS = ((imgui.Key.left_arrow, (-1.0, 0.0)), (imgui.Key.right_arrow, (1.0, 0.0)),
          (imgui.Key.up_arrow, (0.0, -1.0)), (imgui.Key.down_arrow, (0.0, 1.0)))


def _walk(m: Model, cur: int) -> int:
    """Where this frame's arrow keys walk to from shape `cur`."""
    for key, way in ARROWS:
        if imgui.is_key_pressed(key):
            cur = step(m, cur, way)
    return cur


# ================================================================ the console

def console(panel, pid: str, size: tuple[float, float]) -> None:
    """The map as a strip of `size` px for the shape node whose form is
    param `pid`: the camera on its shape, the shape's lineage lit, a click
    on a glyph taking it, and, while the pointer is over the strip, the
    arrow keys walking the graph (`step`) and taking each shape they land
    on. Its corner chip opens the atlas."""
    m = model(panel)
    p, cur = _form(panel, pid)
    if m is None or p is None or cur is None or size[0] < 40.0 or size[1] < 40.0:
        return
    client = _glyphs(panel)
    st = state(panel)
    v = _view(st, pid, m)
    now = time.monotonic()
    fresh = v.get("fresh", False)
    dt = _tick(v, now)
    cur = min(max(cur, 0), m.n - 1)
    p0 = imgui.get_cursor_screen_pos()
    rect = (p0.x, p0.y, p0.x + size[0], p0.y + size[1])
    imgui.set_next_item_allow_overlap()
    imgui.invisible_button(f"##{pid}.map", imgui.ImVec2(*size))
    over = imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_overlapped_by_item)
    cam = v["cam"]
    zoom = min(max(min(size) / 300.0, 0.6), CONSOLE_ZOOM)
    cam.go(float(m.pos[cur, 0]), float(m.pos[cur, 1]), zoom, now=fresh)
    cam.ease(dt)
    pressed = imgui.is_item_clicked(0)
    hover, hit, _ = _nodes(m, rect, cam, pid)
    over = over or hover is not None
    io = imgui.get_io()
    if hit is not None or pressed:
        v["focus"] = True
    elif imgui.is_mouse_clicked(0) and not over:
        v["focus"] = False                          # a click anywhere else lets go
    if st["atlas"] is not None or io.want_text_input:
        v["focus"] = False
    target = cur
    if hit is not None:
        target = hit
    if v.get("focus"):
        global _held_frame
        _held_frame = imgui.get_frame_count()
        imgui.set_next_frame_want_capture_keyboard(True)
        owner = _own(imgui.Key.escape)
        if _pressed(imgui.Key.escape, owner):
            v["focus"] = False
        elif hit is None:
            target = _walk(m, cur)
    _take(panel, p, target, cur)
    lit = trace(m, hover if hover is not None else cur)
    _fade(v, m, lit, dt)
    dl = imgui.get_window_draw_list()
    dl.add_rect_filled(imgui.ImVec2(rect[0], rect[1]), imgui.ImVec2(rect[2], rect[3]),
                       _col((0.0, 0.0, 0.0), 1.0), 4.0)
    if client is not None:
        client.ask_pictures(GLYPH, [])
    if st["atlas"] is None:                         # (under the open atlas it is not seen)
        paint(dl, m, rect, cam, v, client, current=cur, hover=hover, said=linked(m, cur), t=now)
    dl.add_rect(imgui.ImVec2(rect[0], rect[1]), imgui.ImVec2(rect[2], rect[3]),
                _col(*((FOCUS[:3], FOCUS[3]) if v.get("focus")
                       else ((1.0, 1.0, 1.0), 0.30 if over else 0.10))), 4.0)
    _crumbs(dl, m, cur, rect)
    if hover is not None:
        ui.tooltip(_tip(m, hover))
    elif over and not v.get("focus") and imgui.is_item_hovered(imgui.HoveredFlags_.delay_normal
                                                               | imgui.HoveredFlags_.allow_when_overlapped_by_item):
        ui.tooltip(CONSOLE_TIP)
    # the atlas button, in the strip's top right corner
    imgui.set_cursor_screen_pos(imgui.ImVec2(rect[2] - atlas_button_w() - 6.0, rect[1] + 6.0))
    atlas_button(panel, pid)
    _rest(rect)


def _popup_up() -> bool:
    return imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id)


def _crumbs(dl, m: Model, i: int, rect) -> None:
    """The shape's line of descent along the strip's foot."""
    text = "  ▸  ".join(m.names[j] for j in crumbs(m, i))
    imgui.push_font(ui._FONTS["micro"], LABEL_PX)
    text = ui.fit_text(text, rect[2] - rect[0] - 20.0)
    size = imgui.calc_text_size(text)
    at = imgui.ImVec2(rect[0] + 8.0, rect[3] - size.y - 7.0)
    dl.add_rect_filled(imgui.ImVec2(at.x - 4, at.y - 2), imgui.ImVec2(at.x + size.x + 4, at.y + size.y + 2),
                       _col((0.0, 0.0, 0.0), 0.72), 3.0)
    dl.add_text(at, ui.u32(ui.DIM), text)
    imgui.pop_font()


def _tip(m: Model, i: int) -> str:
    head = f"{m.names[i]} · {m.dims[i]}D · {m.families[m.family[i]].name}\n{m.alias[i]}"
    rows = [f"{k}: {words}" for k, words in lineage_words(m, i)]
    return "\n".join([head, *rows])


# ================================================================ the atlas

def open_atlas(panel, pid: str) -> None:
    """Ask for the atlas next frame, on the shape node whose form is `pid`."""
    state(panel)["atlas"] = {"open": True, "pid": pid, "query": "", "focus": False,
                             "descent": True, "kin": True, "hover": None, "zone": "map"}


def atlas_state(panel) -> dict | None:
    """The atlas's state while it is asked for or open, else None."""
    return state(panel)["atlas"]


def draw_atlas(panel) -> None:
    """The atlas this frame, if asked for: opened on its first frame, drawn
    while open, its state dropped once closed. Call it once a frame from
    the window the chip that opens it is drawn in."""
    st = state(panel)
    s = st["atlas"]
    m = model(panel)
    if s is None or m is None:
        return
    if s.pop("open", False):
        imgui.open_popup(KEY)
        st["views"].pop(KEY, None)
    if not imgui.is_popup_open(KEY):
        st["atlas"] = None
        return
    vp = imgui.get_main_viewport()
    w, h = vp.work_size.x - 2 * EDGE, vp.work_size.y - 2 * EDGE
    imgui.set_next_window_pos(imgui.ImVec2(vp.work_pos.x + EDGE, vp.work_pos.y + EDGE))
    imgui.set_next_window_size(imgui.ImVec2(w, h))
    imgui.push_style_color(imgui.Col_.popup_bg, imgui.ImVec4(*GROUND))
    imgui.push_style_color(imgui.Col_.border, imgui.ImVec4(*BORDER))
    imgui.push_style_var(imgui.StyleVar_.window_rounding, ROUND)
    imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(PAD, PAD))
    flags = (imgui.WindowFlags_.no_move | imgui.WindowFlags_.no_saved_settings
             | imgui.WindowFlags_.no_scrollbar | imgui.WindowFlags_.no_scroll_with_mouse)
    if imgui.begin_popup(KEY, flags):
        s["up"] = True
        if _atlas_body(panel, st, s, m):
            imgui.close_current_popup()
        imgui.end_popup()
    imgui.pop_style_var(2)
    imgui.pop_style_color(2)


def _use(st: dict, m: Model, palette: str) -> None:
    st["palette"] = palette
    repaint(m, palette)


def _palettes(st: dict, m: Model, w: float, h: float) -> None:
    """The palette picker: a button a palette, showing `SWATCH` of its
    colours, the one in use outlined; a click takes it. Ids `PALETTE_ID`."""
    dl = imgui.get_window_draw_list()
    now = st.get("palette", PALETTE)
    for k, name in enumerate(PALETTES):
        if k:
            imgui.same_line()
        at = imgui.get_cursor_screen_pos()
        if imgui.invisible_button("##" + PALETTE_ID.format(name), imgui.ImVec2(w, h)):
            _use(st, m, name)
        over = imgui.is_item_hovered()
        if over:
            ui.tooltip(f"{name} palette")
        lit = name == now
        dl.add_rect_filled(at, imgui.ImVec2(at.x + w, at.y + h), _col((1.0, 1.0, 1.0), 0.07 if over or lit else 0.03),
                           h / 2)
        if lit:
            dl.add_rect(at, imgui.ImVec2(at.x + w, at.y + h), _col(FOCUS[:3], 0.8), h / 2)
        for j, rgb in enumerate(swatch(m, name)):
            dl.add_circle_filled(imgui.ImVec2(at.x + h * 0.5 + j * h * 0.5, at.y + h / 2), h * 0.2,
                                 _col(rgb, 1.0))


def _atlas_body(panel, st: dict, s: dict, m: Model) -> bool:
    """The atlas's head, map and card. True to close it."""
    client = _glyphs(panel)
    p, cur = _form(panel, s["pid"])
    cur = min(max(cur or 0, 0), m.n - 1)
    io = imgui.get_io()
    close = False
    # ---- the head: the search, the link kinds, fit
    imgui.push_style_var(imgui.StyleVar_.frame_padding, imgui.ImVec2(SPACE[3], SPACE[2]))
    imgui.push_style_var(imgui.StyleVar_.frame_rounding, RADII["md"])
    imgui.set_next_item_width(min(300.0, imgui.get_content_region_avail().x * 0.4))
    imgui.set_next_frame_want_capture_keyboard(True)        # (no key row of the app's hears the atlas's keys)
    owner = _own(imgui.Key.escape, imgui.Key.tab)
    esc, tab = _pressed(imgui.Key.escape, owner), _pressed(imgui.Key.tab, owner)
    if s.pop("focus", False):
        imgui.set_keyboard_focus_here()
    _, s["query"] = imgui.input_text_with_hint(f"##{SEARCH}", SEARCH_HINT, s["query"])
    typing = imgui.is_item_active()
    entered = imgui.is_item_deactivated() and (imgui.is_key_pressed(imgui.Key.enter)
                                               or imgui.is_key_pressed(imgui.Key.keypad_enter))
    if typing and (esc or tab or imgui.is_key_pressed(imgui.Key.down_arrow)):
        imgui.internal.clear_active_id()            # out of the search, to the map: what is typed stays
        typing, esc, tab, left = False, False, False, True
    else:
        left = False
    if typing:
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        imgui.get_window_draw_list().add_rect(lo, hi, _col(FOCUS[:3], FOCUS[3]), RADII["md"])
    imgui.pop_style_var(2)
    found = matches(m, s["query"])
    for kind in (DESCENT, KIN):
        imgui.same_line()
        if ui.ui_kit.ready():
            flipped = ui.ui_fields.switch_row(panel, f"{KEY}.{kind}", kind, s[kind], KIND_TIPS[kind])
        else:
            flipped = ui.lit_chip(f"{kind}##{KEY}.{kind}", s[kind])
        if flipped:
            s[kind] = not s[kind]
    imgui.same_line()
    refit = ui.chip(f"fit##{KEY}.fit")
    if imgui.is_item_hovered():
        ui.tooltip("Fit the whole catalog in view (F)")
    if s["query"]:
        imgui.same_line()
        imgui.align_text_to_frame_padding()
        imgui.text_colored(ui.FAINT, f"{len(found)} of {m.n}" if found else "no shape answers")
    fh, gap = imgui.get_frame_height(), imgui.get_style().item_spacing.x
    sw_w = SWATCH * fh * 0.5 + fh * 0.5
    imgui.same_line(imgui.get_window_width() - ui.icon_chip_w(KEYS) - imgui.get_style().window_padding.x
                    - len(PALETTES) * (sw_w + gap))
    _palettes(st, m, sw_w, fh)
    imgui.same_line()
    ui.icon_chip(f"{KEYS}##{KEY}.keys", "keyboard")
    if imgui.is_item_hovered():
        ui.tooltip(_keys_tip())
    # ---- the map
    avail = imgui.get_content_region_avail()
    p0 = imgui.get_cursor_screen_pos()
    rect = (p0.x, p0.y, p0.x + avail.x, p0.y + avail.y)
    size = (avail.x, avail.y)
    v = _view(st, KEY, m)
    cam = v["cam"]
    now = time.monotonic()
    if v.get("fresh"):
        cam.go(*fit(m, size), now=True)
    dt = _tick(v, now)
    imgui.set_next_item_allow_overlap()
    imgui.invisible_button(f"##{KEY}.canvas", imgui.ImVec2(*size))
    if imgui.is_item_active() and imgui.is_mouse_dragging(0, 2.0):
        cam.go(cam.gx - io.mouse_delta.x / cam.z, cam.gy - io.mouse_delta.y / cam.z)
        cam.x, cam.y = cam.gx, cam.gy
    mouse = imgui.get_mouse_pos()
    inside = (rect[0] <= mouse.x < rect[2] and rect[1] <= mouse.y < rect[3]
              and imgui.is_window_hovered(imgui.HoveredFlags_.allow_when_blocked_by_active_item))
    if inside:
        _gestures(s, cam, rect, mouse, io)
    cam.ease(dt)
    hover, hit, twice = _nodes(m, rect, cam, KEY)
    flew = _family_names(m, rect, cam)
    if flew is not None:
        cam.go(*fit(m, size, m.families[flew].members, margin=90.0, top=1.6))
    # ---- the keys: the search's while it is typed in, else the map's
    target = cur
    if hit is not None:
        target = hit
        close = twice
    if entered and found:
        target = found[0]
    elif not typing and not entered and not left and not io.want_text_input:
        walked = _walk(m, cur)
        if walked != cur:
            target = walked
        if imgui.is_key_pressed(imgui.Key.enter) or imgui.is_key_pressed(imgui.Key.keypad_enter):
            close = True
        if imgui.is_key_pressed(imgui.Key.slash) or tab:
            s["focus"] = True
        if imgui.is_key_pressed(imgui.Key.f):
            refit = True
        if imgui.is_key_pressed(imgui.Key.p):
            names = list(PALETTES)
            _use(st, m, names[(names.index(st.get("palette", PALETTE)) + 1) % len(names)])
        if esc:                                     # one step back: the search's words, then the atlas
            if s["query"]:
                s["query"] = ""
            else:
                close = True
    if refit:
        cam.go(*fit(m, size))
    if target != cur:
        _take(panel, p, target, cur)
        _keep_in_view(m, cam, size, target)
        cur = target
    # ---- what is lit
    if hover is not None:
        lit = trace(m, hover)
    elif found:
        lit = (set(found), set())
    elif s["query"]:
        lit = (set(), set())
    else:
        lit = None
    _fade(v, m, lit, dt, (s[DESCENT], s[KIN]))
    s["hover"] = hover
    dl = imgui.get_window_draw_list()
    dl.add_rect_filled(imgui.ImVec2(rect[0], rect[1]), imgui.ImVec2(rect[2], rect[3]),
                       _col(PAPER, 1.0), RADII["md"])
    s["zone"] = "search" if typing else "map"
    if client is not None:
        client.ask_pictures(GLYPH, [])
    paint(dl, m, rect, cam, v, client, current=cur, hover=hover,
          said=set(found[:12]) if found else None, t=now)
    _sections(dl, m, rect, cam)
    _card(dl, m, hover if hover is not None else cur, rect, client, hover is None)
    if not typing:                                  # the keys go to the map
        dl.add_rect(imgui.ImVec2(rect[0], rect[1]), imgui.ImVec2(rect[2], rect[3]),
                    _col(FOCUS[:3], FOCUS[3]), RADII["md"])
    _rest(rect)
    return close


def _gestures(s: dict, cam: Cam, rect, mouse, io) -> None:
    """The wheel and the pinch over the map: scroll pans, a pinch or a
    ⌘-scroll zooms about the pointer."""
    spread, s["pinch"] = s.get("pinch", 0.0), 0.0
    zoom = math.exp(spread)
    if io.key_ctrl or io.key_super:
        zoom *= math.exp(io.mouse_wheel * WHEEL_ZOOM)
    elif io.mouse_wheel or io.mouse_wheel_h:
        cam.go(cam.gx - io.mouse_wheel_h * PAN_PX / cam.z, cam.gy - io.mouse_wheel * PAN_PX / cam.z,
               now=True)
    if zoom != 1.0:
        z = min(max(cam.gz * zoom, ZOOM_MIN), ZOOM_MAX)
        ox, oy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
        wx = cam.gx + (mouse.x - ox) / cam.gz
        wy = cam.gy + (mouse.y - oy) / cam.gz
        cam.go(wx - (mouse.x - ox) / z, wy - (mouse.y - oy) / z, z)


def offer_pinch(panel, spread: float) -> None:
    """A pinch the canvas drained while the atlas is open: the atlas's."""
    s = panel.__dict__.get(STATE, {}).get("atlas") if spread else None
    if s is not None:
        s["pinch"] = s.get("pinch", 0.0) + spread


def _keep_in_view(m: Model, cam: Cam, size, i: int) -> None:
    """Pan so that shape `i` is inside the view, a margin in, if it is not."""
    mx, my = size[0] * 0.5 - 110.0, size[1] * 0.5 - 110.0
    dx = (m.pos[i, 0] - cam.gx) * cam.gz
    dy = (m.pos[i, 1] - cam.gy) * cam.gz
    if abs(dx) > mx or abs(dy) > my:
        cam.go(cam.gx + (dx - max(-mx, min(mx, dx))) / cam.gz,
               cam.gy + (dy - max(-my, min(my, dy))) / cam.gz)


def _family_names(m: Model, rect, cam: Cam) -> int | None:
    """A button over each family's name; the family clicked, or None."""
    ox, oy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    got = None
    imgui.push_font(ui._FONTS["micro"], LABEL_PX)
    for k, fam in enumerate(m.families):
        size = imgui.calc_text_size(fam.name)
        cx = ox + (float(fam.hull[:, 0].mean()) - cam.x) * cam.z
        top = oy + (float(fam.hull[:, 1].min()) - cam.y) * cam.z - LABEL_PX - 6.0
        a = (cx - size.x / 2 - 4, top - 2)
        if a[0] < rect[0] or a[1] < rect[1] or a[0] + size.x + 8 > rect[2] or a[1] + size.y + 4 > rect[3]:
            continue
        imgui.set_cursor_screen_pos(imgui.ImVec2(*a))
        if imgui.invisible_button(f"##{FAMILY.format(fam.name)}", imgui.ImVec2(size.x + 8, size.y + 4)):
            got = k
        if imgui.is_item_hovered():
            imgui.set_mouse_cursor(imgui.MouseCursor_.hand)
    imgui.pop_font()
    return got


def _sections(dl, m: Model, rect, cam: Cam) -> None:
    """Each section's name, large and faint, over its families."""
    if cam.z > 0.9:
        return
    ox, oy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    dl.push_clip_rect(imgui.ImVec2(rect[0], rect[1]), imgui.ImVec2(rect[2], rect[3]), True)
    imgui.push_font(ui._FONTS["micro"], 34.0)
    for sec in dict.fromkeys(f.section for f in m.families):
        fams = [f for f in m.families if f.section == sec]
        if len(fams) < 2:
            continue
        pts = np.concatenate([f.hull for f in fams])
        x = ox + (float(pts[:, 0].min()) - cam.x) * cam.z
        y = oy + (float(pts[:, 1].min()) - cam.y) * cam.z - 44.0
        dl.add_text(imgui.ImVec2(max(x, rect[0] + 14.0), max(y, rect[1] + 10.0)),
                    _col((1.0, 1.0, 1.0), 0.16), sec)
    imgui.pop_font()
    dl.pop_clip_rect()


def _card(dl, m: Model, i: int, rect, client, current: bool) -> None:
    """The card in the map's bottom left corner: shape `i`'s glyph, names
    and relations (the node's own shape while nothing is hovered)."""
    fam = m.families[m.family[i]]
    rows = lineage_words(m, i)
    imgui.push_font(ui._FONTS["micro"], LABEL_PX)
    wrap = CARD_W - 2 * 14.0
    lines: list[tuple[str, str]] = []
    for head, words in rows:
        first = True
        line = ""
        for word in words.split(" "):
            wider = f"{line} {word}".strip()
            if line and imgui.calc_text_size(wider).x > wrap - 44.0:
                lines.append((head if first else "", line))
                first, line = False, word
            else:
                line = wider
        lines.append((head if first else "", line))
    if len(lines) > CARD_ROWS:
        lines = [*lines[:CARD_ROWS - 1], (lines[CARD_ROWS - 1][0], "…")]
    step_y = LABEL_PX + 5.0
    h = 96.0 + len(lines) * step_y + (10.0 if lines else 0.0)
    a = imgui.ImVec2(rect[0] + 14.0, rect[3] - 14.0 - h)
    b = imgui.ImVec2(a.x + CARD_W, rect[3] - 14.0)
    dl.add_rect_filled(a, b, _col((0.05, 0.05, 0.06), 0.94), 10.0)
    dl.add_rect(a, b, _col(fam.color, 0.45), 10.0)
    pic = client.picture(GLYPH, str(i)) if client is not None else None
    if pic is not None:
        dl.add_image(imgui.ImTextureRef(pic["glo"]), imgui.ImVec2(a.x + 10, a.y + 10),
                     imgui.ImVec2(a.x + 86, a.y + 86), imgui.ImVec2(*pic["uv0"]),
                     imgui.ImVec2(*pic["uv1"]), _col(_mix(fam.color, 0.7), 1.0))
    x = a.x + 98.0
    dl.add_text(imgui.ImVec2(x, a.y + 12.0), _col(fam.color, 0.95),
                f"{m.dims[i]}D  ·  {fam.name}" + ("  ·  now" if current else ""))
    dl.add_text(imgui.ImVec2(x, a.y + 66.0), ui.u32(ui.FAINT),
                ui.fit_text(m.sym[i], CARD_W - 110.0))
    dl.add_text(imgui.ImVec2(x, a.y + 49.0), ui.u32(ui.RED),
                ui.fit_text(m.alias[i], CARD_W - 110.0))
    for k, (head, words) in enumerate(lines):
        y = a.y + 96.0 + k * step_y
        if head:
            dl.add_text(imgui.ImVec2(a.x + 14.0, y), ui.u32(ui.FAINT), head)
        dl.add_text(imgui.ImVec2(a.x + 58.0, y), ui.u32(ui.DIM), words)
    imgui.pop_font()
    imgui.push_font(ui._FONTS["micro"], 17.0)
    dl.add_text(imgui.ImVec2(x, a.y + 27.0), ui.u32(ui.TEXT), ui.fit_text(m.names[i], CARD_W - 110.0))
    imgui.pop_font()


# ================================================================ the node view

EGO_EACH = 3                        # the relations of a kind the node view has room for


def ego(m: Model, i: int, size: tuple[float, float]) -> tuple[np.ndarray, np.ndarray, list[int]]:
    """Shape `i` and its nearest relations set out for a box of `size` px:
    the shape large in the middle, up to `EGO_EACH` of what it comes from
    down the left, of what it gives down the right, and of its kin along
    the top. (every shape's place, px from the box's centre; every shape's
    radius, px; the links drawn, by place in `m.links`): a shape not shown
    lies far outside the box."""
    w, h = size
    pos = np.full((m.n, 2), 1e6)
    radius = np.array(m.radius, dtype=float)
    big, small = min(h * 0.24, w * 0.15), min(h * 0.11, w * 0.07)
    pos[i] = (0.0, h * 0.06)
    radius[i] = big
    shown = {i}

    def column(table: list[list[tuple[int, str]]], x: float) -> None:
        ids = [j for j, _ in table[i] if j not in shown][:EGO_EACH]
        for k, j in enumerate(ids):
            pos[j] = (x, (k - (len(ids) - 1) / 2) * small * 2.6 + h * 0.04)
            radius[j] = small
            shown.add(j)

    column(m.parents, -w * 0.36)
    column(m.children, w * 0.36)
    kin = [j for j, _ in m.kin[i] if j not in shown][:EGO_EACH]
    for k, j in enumerate(kin):
        pos[j] = ((k - (len(kin) - 1) / 2) * small * 3.0 - w * 0.08, -h * 0.5 + small * 1.3)
        radius[j] = small
        shown.add(j)
    links = [k for k, (_, a, b, _) in enumerate(m.links) if i in (a, b) and a in shown and b in shown]
    return pos, radius, links


def node_body(panel, dl, rect, pid: str) -> None:
    """The shape that form `pid` holds with its nearest relations round it
    (`ego`) in `rect` on draw list `dl` (the canvas's: nothing is clipped,
    so only glyphs whole inside the box are drawn). It reads no pointer."""
    m = model(panel)
    _, i = _form(panel, pid)
    if m is None or i is None or not 0 <= i < m.n:
        return
    client = _glyphs(panel)
    size = (rect[2] - rect[0], rect[3] - rect[1])
    v = state(panel)["views"].get(pid + ".node")
    key = (i, round(size[0]), round(size[1]))
    if v is None or v["key"] != key:
        pos, radius, links = ego(m, i, size)
        edge = np.zeros(len(m.links))
        edge[links] = 0.95
        v = state(panel)["views"][pid + ".node"] = {
            "key": key, "alpha": np.ones(m.n), "edge": edge,
            "model": dataclasses.replace(m, pos=pos, radius=radius)}
    if client is not None:
        client.ask_pictures(GLYPH, [])
    paint(dl, v["model"], rect, Cam(), v, client, current=i, labels="none", clip=False,
          t=time.monotonic())
