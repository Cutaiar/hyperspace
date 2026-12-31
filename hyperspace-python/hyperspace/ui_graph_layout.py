"""GRAPH's drawing aids: the canvas's automatic layout and the geometry a
drop onto a cable is measured by, beside the page that draws them.

**The layout** (`layout`, `auto_layout`, `flow`): a node no layout map
holds is laid out by its cables alone, left to right, one column past the
deepest node feeding it, at the height it is drawn (`height`: its title, its
lines or its ports, its thumbnail `THUMB_H`). **A drop** (`cables_near`,
`cable_near`, `drop_reach`): the cables under a dragged node, by the curve
the widget draws between their pins (`bezier`) or the one the page
stroked. Both read the client's view (`graphmodel.View`, its canvas units) and
nothing of the engine: a collapsed node's lines are the model's (`graphmodel.summary`)."""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .graphmodel import (
    BAND_AIR,
    COL_W,
    GAP,
    GROUP_BAR,
    HEAD_H,
    RENDER_TYPES,
    ROW_H,
    SCALE,
    SUMMARY_LINES,
    VCable,
    VGroup,
    View,
    VNode,
    folded_clusters,
    kept,
    node_of,
    sections,
    stub_in,
    stub_out,
    summary,
    visible,
)

# the thumbnail's box on a node, canvas units: the node's inner width
# (`ui_graph.NODE_W`, 190 × SCALE) at 16:9 — a picture of another aspect
# is fitted inside it, so the layout never moves with a picture's size
THUMB_H = float(round(190 * 1.25 * 9 / 16))


# ---------------------------------------------------------------- the flow layout
#
# The graph is read from left to right, and tidy lays it out that way: the
# things moving parameters on the left, the geometry, the scene and the
# hands after them, the picture work (the effects) nearer the outputs, with
# clear cables running from node to node that are not occluded behind other
# nodes and that have room to breathe. So the canvas is laid out as a
# layered drawing (Sugiyama's method, kept small), in four steps, each one
# tunable below:
#
# 1. columns (`_ranks`): a node sits one column past the deepest node that
#    feeds it, so every cable runs right but a loop's closing one. A node
#    fed by nothing sits just left of the nearest node it feeds, not at the
#    canvas's left edge; a node with no cable at all sits in the first
#    column.
# 2. lanes: a cable that passes columns gets a *lane* in each (a short
#    stand-in item, `LANE_H` tall), so the column makes room for it rather
#    than drawing a node across it.
# 3. order (`_order`): down each column, nodes and lanes sorted by where
#    what they connect to sits (the barycentre, `SWEEPS` sweeps both ways),
#    the order with the fewest crossings kept.
# 4. heights (`_heights`): each item pulled toward the height of what it
#    connects to (`SETTLE` sweeps), the column's order and spacing held
#    (`FLOW_GAP` between nodes) — a cable's lanes settle on the straight
#    line between its ends, which is where the editor draws it, and a
#    picture cable pulls `PICTURE_PULL` times as hard, so the signal chain
#    reads as one straight run.

FLOW_GAP = GAP * 1.5        # between two nodes of a column ("room to breathe")
CLEAR = GAP - 1.0          # the least between a node that appears and a drawn one (a
                           # laid-out place is rounded, so may be a unit nearer than `GAP`)
LANE_H = ROW_H * 0.6        # a passing cable's room in a column
PICTURE_PULL = 4.0          # a picture cable's pull on its ends, a value cable's 1
FLOW_NODE_W = float(round(190 * SCALE))    # a node's width (as `ui_graph.NODE_W`)
LANE_MAX = HEAD_H * 1.5       # the most room a steep cable is given (more feeds back:
                            # a taller lane pushes its own ends apart, steepening it)
LANE_PULL = 4.0             # a passing cable's pull on its lanes: how hard it keeps straight
SWEEPS = 8                  # ordering sweeps (each one down and one up)
SETTLE = 12                 # height sweeps (each one down and one up)
PIN_DY = HEAD_H / 2         # a collapsed node's pins: on its title line


def _flow_links(view: View, ids: set[str]) -> dict[tuple[str, str], float]:
    """The cables between the nodes `ids` as (maker, taker) → pull: a
    picture cable `PICTURE_PULL`, any other 1, summed per pair (capped at
    `PICTURE_PULL`); a cable kept for the next frame (`kept`) and a node's
    cable to itself left out — a loop by design is no part of the flow."""
    out: dict[tuple[str, str], float] = {}
    for c in view.cables:
        a, b = node_of(view, c.src_port), node_of(view, c.dst_port)
        if a == b or a not in ids or b not in ids:
            continue
        bn = view.node(b)
        if bn is not None and kept(c, bn):
            continue
        w = PICTURE_PULL if c.kind == "render" or c.type in RENDER_TYPES else 1.0
        out[(a, b)] = min(PICTURE_PULL, out.get((a, b), 0.0) + w)
    return out


def _ranks(nodes: list[VNode], links: Iterable[tuple[str, str]]) -> dict[str, int]:
    """Each node's column (step 1 of the flow layout): one past the deepest
    node feeding it (a loop's closing cable left out: a DFS in view order
    drops each cable back onto its stack), then a node fed by nothing moved
    right to just left of the nearest node it feeds."""
    ids = [n.id for n in nodes]
    known = set(ids)
    succ: dict[str, list[str]] = {}
    for a, b in links:
        if a != b and a in known and b in known:
            succ.setdefault(a, []).append(b)
    dag: dict[str, list[str]] = {k: [] for k in ids}
    state: dict[str, int] = {}
    post: list[str] = []
    for root in ids:
        if root in state:
            continue
        state[root] = 1
        stack = [(root, iter(succ.get(root, ())))]
        while stack:
            v, it = stack[-1]
            for w in it:
                if state.get(w) == 1:          # back onto the stack: a loop's cable
                    continue
                dag[v].append(w)
                if w not in state:
                    state[w] = 1
                    stack.append((w, iter(succ.get(w, ()))))
                    break
            else:
                state[v] = 2
                post.append(v)
                stack.pop()
    topo = post[::-1]
    fed = {w for v in dag for w in dag[v]}
    depth = dict.fromkeys(ids, 0)
    for v in topo:
        for w in dag[v]:
            depth[w] = max(depth[w], depth[v] + 1)
    for v in post:                             # (reverse topological: what it feeds is settled)
        if v not in fed and dag[v]:
            depth[v] = max(depth[v], min(depth[w] for w in dag[v]) - 1)
    return depth


def _crossings(order: list[list[str]], edges: list[tuple[str, str, float]],
               rank: dict[str, int]) -> int:
    """How many pairs of segments cross between neighbouring columns."""
    pos = {k: i for col in order for i, k in enumerate(col)}
    per: dict[int, list[tuple[int, int]]] = {}
    for a, b, _ in edges:
        per.setdefault(rank[a], []).append((pos[a], pos[b]))
    total = 0
    for segs in per.values():
        segs.sort()
        seen: list[int] = []
        for _, q in segs:                  # inversions: an earlier segment landing lower
            lo, hi = 0, len(seen)
            while lo < hi:
                mid = (lo + hi) // 2
                if seen[mid] <= q:
                    lo = mid + 1
                else:
                    hi = mid
            total += len(seen) - lo
            seen.insert(lo, q)
    return total


def _mean_at(near: Iterable[tuple[str, float]], pos: Mapping[str, int], i: int) -> float:
    """The weighted mean place in `pos` of what an item connects to
    (`near`: item → pull); its own place `i` when none is there."""
    got = [(pos[m], w) for m, w in near if m in pos]
    if not got:
        return float(i)
    return sum(p * w for p, w in got) / sum(w for _, w in got)


def _order(order: list[list[str]], edges: list[tuple[str, str, float]],
           rank: dict[str, int]) -> list[list[str]]:
    """Each column's items sorted by the weighted mean place of what they
    connect to in the column before (a sweep down) or after (up), an item
    connected to nothing there keeping its place — `SWEEPS` times, the
    order with the fewest crossings kept (step 3)."""
    preds: dict[str, list[tuple[str, float]]] = {}
    succs: dict[str, list[tuple[str, float]]] = {}
    for a, b, w in edges:
        succs.setdefault(a, []).append((b, w))
        preds.setdefault(b, []).append((a, w))
    order = [list(c) for c in order]
    best, fewest = [list(c) for c in order], _crossings(order, edges, rank)

    def sweep(cols: Iterable[int], near: dict[str, list[tuple[str, float]]]) -> None:
        for c in cols:
            pos = {k: i for i, k in enumerate(order[c - 1 if near is preds else c + 1])}
            here = order[c]

            order[c] = [k for _, _, k in sorted((_mean_at(near.get(k, ()), pos, i), i, k)
                                                for i, k in enumerate(here))]

    for _ in range(SWEEPS):
        sweep(range(1, len(order)), preds)
        sweep(range(len(order) - 2, -1, -1), succs)
        k = _crossings(order, edges, rank)
        if k < fewest:
            best, fewest = [list(c) for c in order], k
    return best


def _fit_in_order(want: list[float], weight: list[float], seps: list[float]) -> list[float]:
    """The heights nearest `want` (weighted least squares) that keep the
    items in order, item i+1 at least `seps[i]` under item i: the
    pool-adjacent-violators answer on the heights less their spacing."""
    off = [0.0]
    for s in seps:
        off.append(off[-1] + s)
    blocks: list[list[float]] = []         # [weighted sum, weight, items]
    for z, w in zip((v - o for v, o in zip(want, off, strict=True)), weight, strict=True):
        blocks.append([z * w, w, 1])
        while len(blocks) > 1 and blocks[-2][0] * blocks[-1][1] > blocks[-1][0] * blocks[-2][1]:
            s, w2, k = blocks.pop()
            blocks[-1][0] += s
            blocks[-1][1] += w2
            blocks[-1][2] += k
    out: list[float] = []
    for s, w, k in blocks:
        out += [s / w] * int(k)
    return [v + o for v, o in zip(out, off, strict=True)]


def _heights(order: list[list[str]], edges: list[tuple[str, str, float]],
             above: dict[str, float], below: dict[str, float],
             chain: Mapping[str, tuple[str, str]]) -> dict[str, float]:
    """Each item's pin height (step 4): stacked down its column at first,
    then `SETTLE` sweeps each way pulling every item toward the weighted
    mean height of what it connects to, each column kept in order and
    spaced by `above` and `below` (an item's room over and under its pins).
    A lane (`chain`: lane → the items before and after it on its cable) is
    as tall as its cable's sweep across a node's width at its slope, so a
    steep cable is given the room it crosses, not a sliver of it."""
    near: dict[str, list[tuple[str, float]]] = {}
    for a, b, w in edges:
        near.setdefault(a, []).append((b, w))
        near.setdefault(b, []).append((a, w))
    y: dict[str, float] = {}
    for col in order:
        t = 0.0
        for k in col:
            t += above[k]
            y[k] = t
            t += below[k]

    def settle(c: int) -> None:
        col = order[c]
        if not col:
            return
        for k in col:
            if k in chain:
                p, q = chain[k]
                sweep = abs(y[q] - y[p]) / (2 * COL_W) * FLOW_NODE_W
                half = (LANE_H + min(sweep, LANE_MAX)) / 2
                above[k] = below[k] = half
        want, weight = [], []
        for k in col:
            got = near.get(k, ())
            w = sum(x for _, x in got)
            want.append(sum(y[m] * x for m, x in got) / w if w else y[k])
            weight.append(w if w else 1e-3)
        seps = [below[a] + above[b] for a, b in itertools.pairwise(col)]
        for k, v in zip(col, _fit_in_order(want, weight, seps), strict=True):
            y[k] = v

    for _ in range(SETTLE):
        for c in range(len(order)):
            settle(c)
        for c in range(len(order) - 1, -1, -1):
            settle(c)
    return y


def flow(nodes: list[VNode], links: Mapping[tuple[str, str], float],
         size: Callable[[VNode], float]) -> tuple[dict[str, int], dict[str, float]]:
    """The flow layout of `nodes` (the four steps above): each node's
    column and the height of its top, from `links` ((maker, taker) → pull)
    and each node's height on the canvas (`size`). A cable that does not
    run right (a loop's, a return) takes no part in the order or the
    heights: it is drawn back, by design."""
    rank = _ranks(nodes, links)
    by = {n.id: n for n in nodes}
    above = {k: PIN_DY + FLOW_GAP / 2 for k in by}
    below = {k: size(by[k]) - PIN_DY + FLOW_GAP / 2 for k in by}
    edges: list[tuple[str, str, float]] = []
    chain: dict[str, tuple[str, str]] = {}
    for (a, b), w in links.items():
        ra, rb = rank[a], rank[b]
        if rb <= ra:
            continue
        prev = a
        for r in range(ra + 1, rb):        # a lane in each column it passes
            lane = f"lane:{a}>{b}@{r}"
            rank[lane] = r
            above[lane] = below[lane] = LANE_H / 2
            edges.append((prev, lane, w * LANE_PULL))
            chain[lane] = (prev, f"lane:{a}>{b}@{r + 1}" if r + 1 < rb else b)
            prev = lane
        edges.append((prev, b, w * (LANE_PULL if prev != a else 1.0)))
    cols = 1 + max(rank.values(), default=-1)
    order: list[list[str]] = [[] for _ in range(cols)]
    for n in nodes:                        # in view order, until `_order` sorts them
        order[rank[n.id]].append(n.id)
    for a, b, _ in edges:                  # each lane after its maker's, in the order made
        if b.startswith("lane:"):
            order[rank[b]].append(b)
    order = _order(order, edges, rank)
    y = _heights(order, edges, above, below, chain)
    return {k: rank[k] for k in by}, {k: y[k] - PIN_DY for k in by}


def _grid(view: View, revealed: set):
    """The nodes the canvas lays out — every node but an idle one, and an
    idle channel in `revealed` — and their links
    (`_flow_links`)."""
    def gridded(n: VNode) -> bool:
        return not n.idle or (n.id in revealed and n.kind == "channel")

    nodes = [n for n in view.nodes if gridded(n)]
    return nodes, _flow_links(view, {n.id for n in nodes})


@dataclass
class Layout:
    """`layout`'s answer: a position for each node (`nodes`) and each
    laid-out node's column (`cols`)."""

    nodes: dict[str, tuple[float, float]] = field(default_factory=dict)
    cols: dict[str, int] = field(default_factory=dict)









def height(n: VNode, unfolded=frozenset(), collapsed: bool = False) -> float:
    """A node's height as auto_layout stacks it: its title and the air
    under its band, the ports it shows (`visible`) and a line per section
    (`sections`) — or, while it is `collapsed`, its title and its lines
    (`summary`)."""
    pic = THUMB_H if n.thumb is not None else 0.0
    head = HEAD_H + BAND_AIR
    if n.children:      # an interface: its lines always, and its folded outlets
        return head + ROW_H * (len(summary(n)) + len(n.ports))
    if collapsed:
        # (a picture node's lines are its hover's)
        return head + (pic if n.thumb is not None else ROW_H * len(summary(n)))
    return head + pic + ROW_H * (len(visible(n, unfolded)) + len(sections(n)))


def folded_height(g: VGroup) -> float:
    """A folded group's node as the layout stacks it: its title, a line
    saying what it holds and one per boundary pin (at most `SUMMARY_LINES`
    in all), and its picture where it has one."""
    lines = min(SUMMARY_LINES, 1 + len(g.ports))
    return HEAD_H + BAND_AIR + ROW_H * lines + (THUMB_H if g.thumb is not None else 0.0)


def layout(view: View, placed: Mapping[str, Any] | None = None,
           unfolded=frozenset(),
           collapsed: Callable[[str], bool] | None = None,
           revealed: Iterable[str] = (),
           shown: Callable[[str], bool] | None = None,
           open_groups: Iterable[str] | None = None) -> Layout:
    """The canvas laid out left to right by the flow layout (`flow`):
    every node `placed` does not hold at its column
    and height. An idle node (`VNode.idle`) has no place
    unless its id is in `revealed`: then a channel is laid with the rest,
    any other under the canvas in the first column. **A group is laid as
    one block, open or folded**, and its members from the block's corner by
    a flow of their own: a folded group's block is its node (drawn at its
    members' top-left), an open one's its region (`block`) — its title bar,
    `GAP` round its members, as many columns wide as they take — so nothing
    but its members is laid inside it, and the columns after it start past
    its right edge. `open_groups` (group ids) says which groups are open in
    place of each group's own `open`: the layout as it would be with a
    group opened or folded (`regrouped`). The nodes already placed keep
    their positions (a tidy passes
    none). `shown(node id)` False leaves a node out altogether (the preset
    only view's hidden nodes: no room for what is not drawn). `collapsed(node
    id)` (the page's default, every node) says which nodes draw only their
    title and lines; the rest are expanded, and `unfolded` says which of
    their sections are (`visible`), so an expanded node is as tall as it
    is drawn. A folded cluster's analyzers (`folded_clusters`) are left out
    and their cables are the interface's node's; an open one's analyzers
    are laid after it."""
    placed = placed or {}
    seen = set(revealed)
    keep = shown or (lambda nid: True)
    nodes, links = _grid(view, seen)
    nodes = [n for n in nodes if keep(n.id)]
    ids = {n.id for n in nodes}
    links = {ab: w for ab, w in links.items() if ab[0] in ids and ab[1] in ids}
    tucked = {nid: c.id for nid, c in folded_clusters(view).items() if nid in ids}
    if tucked:
        merged: dict[tuple[str, str], float] = {}
        for (a, b), w in links.items():
            ab = (tucked.get(a, a), tucked.get(b, b))
            if ab[0] != ab[1]:
                merged[ab] = min(PICTURE_PULL, merged.get(ab, 0.0) + w)
        links = merged
        nodes = [n for n in nodes if n.id not in tucked]
        ids -= tucked.keys()
    for c in view.clusters:
        if c.open and c.id in ids:
            for m in c.members:
                if m.id in ids:
                    links.setdefault((c.id, m.id), 1.0)

    def size(n: VNode) -> float:
        shut = bool(collapsed(n.id)) if collapsed is not None else False
        return height(n, unfolded, shut)

    # a group is one item here, open or folded: its members stand aside for
    # it, and take their places from where it lands
    is_open = ((lambda g: g.open) if open_groups is None
               else (lambda g, on=frozenset(open_groups): g.id in on))
    pack = {m.id: g for g in view.groups for m in g.members if m.id in ids}
    packs: dict[str, list[VNode]] = {}
    items: list[VNode] = []
    for n in nodes:
        g = pack.get(n.id)
        if g is None:
            items.append(n)
            continue
        if g.id not in packs:
            items.append(VNode(g.id, "group", g.name))
        packs.setdefault(g.id, []).append(n)
    inner: dict[str, tuple[dict[str, int], dict[str, float]]] = {}
    heights: dict[str, float] = {}
    wide: dict[str, int] = {}               # an open group's columns
    opened = {g.id: g for g in pack.values() if is_open(g)}
    for g in {g.id: g for g in pack.values()}.values():
        members = packs[g.id]
        mine = {m.id for m in members}
        mcols, mtops = flow(members, {ab: w for ab, w in links.items()
                                      if ab[0] in mine and ab[1] in mine}, size)
        top = min(mtops.values())
        mtops = {k: v - top for k, v in mtops.items()}
        inner[g.id] = (mcols, mtops)
        if g.id in opened:
            wide[g.id] = 1 + max(mcols.values())
            heights[g.id] = (GROUP_BAR + 2 * GAP
                             + max(mtops[m.id] + size(m) for m in members))
        else:
            heights[g.id] = folded_height(g)

    def room(n: VNode) -> float:
        return heights[n.id] if n.id in packs else size(n)

    outer: dict[tuple[str, str], float] = {}
    for (a, b), w in links.items():
        ab = (pack[a].id if a in pack else a, pack[b].id if b in pack else b)
        if ab[0] != ab[1]:
            outer[ab] = min(PICTURE_PULL, outer.get(ab, 0.0) + w)
    cols, tops = flow(items, outer, room)
    lift = -min(tops.values(), default=0.0)
    # a column is as wide as its widest item: `COL_W`, or an open group's region
    width = [COL_W] * (1 + max(cols.values(), default=-1))
    for gid, k in wide.items():
        width[cols[gid]] = max(width[cols[gid]], k * COL_W + 2 * GAP)
    left = [0.0, *itertools.accumulate(width)]
    at = {k: (left[cols[k]], float(round(tops[k] + lift))) for k in cols}
    for gid, members in packs.items():       # the members, from the group's corner
        mcols, mtops = inner[gid]
        dx, dy = (GAP, GROUP_BAR + GAP) if gid in opened else (0.0, 0.0)
        for m in members:
            cols[m.id] = cols[gid] + mcols[m.id]
            at[m.id] = (at[gid][0] + dx + mcols[m.id] * COL_W,
                        float(round(at[gid][1] + dy + mtops[m.id])))
            tops[m.id] = tops[gid]
        del cols[gid], at[gid]
    out = Layout(cols=cols)
    for n in nodes:
        if n.id not in placed:
            out.nodes[n.id] = at[n.id]
    for c in view.clusters:                 # an open one's analyzers beside a placed interface
        at_head = placed.get(c.id)
        todo = [m for m in c.members if m.id in out.nodes and m.id in ids]
        if not c.open or at_head is None or not todo:
            continue
        y0 = float(at_head[1])
        for m in todo:
            out.nodes[m.id] = (float(at_head[0]) + COL_W, float(round(y0)))
            y0 += size(m) + FLOW_GAP
    y = max((tops[n.id] + lift + room(n) for n in items), default=0.0) + FLOW_GAP
    for n in view.nodes:                    # a revealed idle node: under the canvas
        if n.id in cols or n.id in tucked or not keep(n.id) or (n.idle and n.id not in seen):
            continue
        if n.id not in placed:
            out.nodes[n.id] = (0.0, float(round(y)))
        y += size(n) + GAP
    return out


def nearest_free(at: tuple[float, float], size: tuple[float, float], taken: Iterable[Box],
                 clear: float = CLEAR) -> tuple[float, float]:
    """The top-left nearest `at` for a box of `size` (w, h) that leaves
    `clear` between it and every box of `taken` (x0, y0, x1, y1): `at`
    itself where that is free, else a point on the edge of what is taken, in
    whole units. Of two as near, the one lower down, then the one further right."""
    (ax, ay), (w, h) = at, size
    # where the top-left may not be: each box, grown by this one's size and the clearance
    shut = [(math.floor(x0 - w - clear), math.floor(y0 - h - clear),
             math.ceil(x1 + clear), math.ceil(y1 + clear)) for x0, y0, x1, y1 in taken]
    best, far = at, math.inf
    for x in sorted({ax, *(b[0] for b in shut), *(b[2] for b in shut)},
                    key=lambda x: (abs(x - ax), -x)):
        if abs(x - ax) >= far:
            break
        spans = [(b[1], b[3]) for b in shut if b[0] < x < b[2]]
        down = up = ay
        for lo, hi in sorted(spans):
            if lo < down < hi:
                down = hi
        for lo, hi in sorted(spans, key=lambda s: -s[1]):
            if lo < up < hi:
                up = lo
        y = down if down - ay <= ay - up else up
        d = math.hypot(x - ax, y - ay)
        if d < far:
            best, far = (float(x), float(y)), d
    return best


def _corner(at: Mapping[str, Any], ids: Iterable[str]) -> tuple[float, float] | None:
    """The top-left of the nodes `ids` that `at` places, or None for none."""
    xy = [at[k] for k in ids if at.get(k) is not None]
    if not xy:
        return None
    return (min(float(p[0]) for p in xy), min(float(p[1]) for p in xy))


def loose(at: Mapping[str, Any], tight: Mapping[str, Any],
          size: Callable[[str], float]) -> bool:
    """Do the nodes `tight` places sit loose in `at` — over a rect more than
    a column (`COL_W`) wider or taller than the one `tight`, their own flow,
    gives them (`size(node id)`: a node's height)? A group that loose is
    laid by its flow as it opens (`regrouped`); a tighter one keeps the
    places its nodes were given by hand."""
    def extent(m: Mapping[str, Any]) -> tuple[float, float]:
        ids = [k for k in tight if m.get(k) is not None]
        corner = _corner(m, ids)
        if corner is None:
            return (0.0, 0.0)
        x0, y0 = corner
        return (max(float(m[k][0]) for k in ids) + FLOW_NODE_W - x0,
                max(float(m[k][1]) + size(k) for k in ids) - y0)

    (w, h), (tw, th) = extent(at), extent(tight)
    return w > tw + COL_W or h > th + COL_W


def regrouped(view: View, gid: str, at: Mapping[str, Any],
              lay: Callable[[frozenset[str]], Mapping[str, Any]],
              size: Callable[[str], float]) -> dict[str, tuple[float, float]]:
    """The canvas after group `gid` was opened or folded (`view` holds it as
    it is now): a place for every node of `at` (node id → where it sits)
    that moves. `lay(open group ids)` is the flow layout of everything with
    those groups open (`layout(..., open_groups=)`'s nodes).

    Every node moves by what the flow layout moves it between the two
    states, so the canvas makes room for a group that opens and closes up
    behind one that folds, and a node placed by hand keeps its offset from
    where the flow had it. The group's members move as one, so the opened
    region's corner is the folded node's and the other way round — but a
    group that opens `loose` is laid by its own flow from that corner."""
    g = view.group(gid)
    if g is None:
        return {}
    now = frozenset(x.id for x in view.groups if x.open)
    before, after = lay(now ^ {gid}), lay(now)
    mine = [m.id for m in g.members]
    out: dict[str, tuple[float, float]] = {}
    for nid, xy in at.items():
        if nid in mine or xy is None or nid not in before or nid not in after:
            continue
        dx, dy = after[nid][0] - before[nid][0], after[nid][1] - before[nid][1]
        if dx or dy:
            out[nid] = (float(xy[0]) + dx, float(xy[1]) + dy)
    c0, c1, here = _corner(before, mine), _corner(after, mine), _corner(at, mine)
    if c0 is None or c1 is None or here is None:
        return out
    dx, dy = c1[0] - c0[0], c1[1] - c0[1]
    tight = {k: (after[k][0] - c1[0], after[k][1] - c1[1]) for k in mine if k in after}
    relaid = g.open and loose({k: at.get(k) for k in mine}, tight, size)
    for k in mine:
        if relaid and k in tight:
            xy = (here[0] + dx + tight[k][0], here[1] + dy + tight[k][1])
        elif at.get(k) is not None:
            xy = (float(at[k][0]) + dx, float(at[k][1]) + dy)
        else:
            continue
        if at.get(k) is None or (float(at[k][0]), float(at[k][1])) != xy:
            out[k] = xy
    return out


def auto_layout(view: View, placed: Mapping[str, Any] | None = None,
                unfolded=frozenset(),
                collapsed: Callable[[str], bool] | None = None,
                revealed: Iterable[str] = (),
                shown: Callable[[str], bool] | None = None) -> dict[str, tuple[float, float]]:
    """A position for every laid-out node `placed` does not hold: `layout`'s
    nodes."""
    return layout(view, placed, unfolded, collapsed, revealed, shown).nodes



# ---- a node dropped onto a cable: the geometry ----

LINK_STRENGTH = 100.0      # imgui_node_editor's default `Style.link_strength`
NEAR = 14.0                # canvas units: how close a drop must come to a cable…


def drop_reach(zoom: float = 1.0) -> float:
    """…and never under `NEAR` screen px while the canvas is zoomed out
    (`zoom`: canvas units a screen pixel, 4 zoomed out four times — the
    page passes the editor's, this module reads no imgui)."""
    return NEAR * max(1.0, zoom)


def bezier(p0, p3, strength: float = LINK_STRENGTH, steps: int = 16) -> list[tuple]:
    """A cable's curve as the widget draws it: a cubic from an output pin
    at `p0` to an input pin at `p3`, its handles `strength` out to the
    right of the output and to the left of the input."""
    return cubic(p0, (p0[0] + strength, p0[1]), (p3[0] - strength, p3[1]), p3, steps)


BACK_CLEAR = GAP           # how far a cable that runs back passes clear of the nodes it goes round

Box = tuple[float, float, float, float]     # x0, y0, x1, y1 in canvas units


def cubic(p0, p1, p2, p3, steps: int = 16) -> list[tuple]:
    """`steps` + 1 points along the cubic Bézier `p0`…`p3`."""
    out = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        a, b, c, d = u ** 3, 3 * u * u * t, 3 * u * t * t, t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                    a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def _seg_dist(p, a, b) -> float:
    ax, ay = b[0] - a[0], b[1] - a[1]
    n = ax * ax + ay * ay
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / n))
    return math.hypot(p[0] - (a[0] + t * ax), p[1] - (a[1] + t * ay))


def _seg_hits_box(a, b, lo, hi) -> bool:
    """Does the segment `a`–`b` pass through the box `lo`–`hi` (Liang–Barsky)?"""
    t0, t1 = 0.0, 1.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    for p, q in ((-dx, a[0] - lo[0]), (dx, hi[0] - a[0]), (-dy, a[1] - lo[1]), (dy, hi[1] - a[1])):
        if p == 0:
            if q < 0:
                return False
            continue
        r = q / p
        if p < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 > t1:
            return False
    return True


def cables_near(view: View, pins: Mapping[str, tuple], point, within: float = NEAR,
                kinds=("route", "input"), skip: Iterable[str] = (),
                size: tuple[float, float] | None = None,
                curves: Mapping[str, list] | None = None,
                ends: Mapping[str, tuple[str, str]] | None = None
                ) -> list[tuple[float, VCable]]:
    """Every cable of `kinds` under a dragged node centred on `point`
    (canvas units), as (distance from the centre, cable), nearest first —
    by the curve the widget draws between its pins' positions (`pins`: pin
    → (x, y), as the page last drew them): within `within` of the centre,
    or — given the node's `size` — through its box (grown by `within`). A
    cable into or out of a node in `skip` (the node being dropped) is
    passed over. A render cable with a collapsed end is drawn to that
    node's stub, so the stub's position stands for the pin it
    does not draw. So does a value cable drawn one wire to a collapsed
    node's stub: `ends` (cable id → the pins the page drew it between,
    `wiring`'s singles) says where each wire runs, and a value cable not in
    it is in a bundle, which nothing splices into. A cable the page strokes
    itself (`curves`: cable id → its points, as the page drew them) is
    measured along that."""
    skip = set(skip)
    curves = curves or {}
    box = None
    if size is not None:
        hw, hh = size[0] / 2 + within, size[1] / 2 + within
        box = ((point[0] - hw, point[1] - hh), (point[0] + hw, point[1] + hh))
    hits = []
    for c in view.cables:
        if c.kind not in kinds:
            continue
        s, d = node_of(view, c.src_port), node_of(view, c.dst_port)
        a, b = pins.get(c.src_port), pins.get(c.dst_port)
        if ends is not None and c.id in ends:
            a, b = a or pins.get(ends[c.id][0]), b or pins.get(ends[c.id][1])
        if c.type in RENDER_TYPES:
            a = a or pins.get(stub_out(s))
            b = b or pins.get(stub_in(d))
        if a is None or b is None or {s, d} & skip:
            continue
        segs = list(itertools.pairwise(curves.get(c.id) or bezier(a, b)))
        dist = min(_seg_dist(point, p, q) for p, q in segs)
        if dist < within or (box is not None and any(_seg_hits_box(p, q, *box) for p, q in segs)):
            hits.append((dist, c))
    return sorted(hits, key=lambda h: h[0])


def cable_near(view: View, pins: Mapping[str, tuple], point, within: float = NEAR,
               kinds=("route", "input"), skip: Iterable[str] = (),
               curves: Mapping[str, list] | None = None) -> VCable | None:
    """The cable of `kinds` nearest `point` (canvas units) within
    `within` (`cables_near`'s first, a cable in `curves` measured along it); None."""
    near = cables_near(view, pins, point, within, kinds, skip, curves=curves)
    return near[0][1] if near else None


