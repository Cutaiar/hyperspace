"""An output takes one picture: the hands and the guide laid on by composites.

Up to `hyperspace.loadable/26`, `hyperspace.patch/16` and
`hyperspace.bindings/15` an output (`output.<n>`, `output.all`) had four
ports. It showed the picture on `image`, laid the picture on `hands` over it
— by the blend its hands entry said (`laid`), depth-aware against the scene
on `depth` — and the guide of the hands node on `guide` over that. All
outputs reached a window by a bus cable per port, each of which the patch
could cut. Each window had a hands mute, `output.<n>.hands`.

Today an output has `image` alone, and the same picture is ordinary nodes:

- what was on `hands` is laid over the picture by a composite with the blend
  it was laid by, the scene's depth into its `depth` when that is `depth`;
- what was on `guide` is the hands node's guide (`hands.<n>.guide`) laid
  over that by a second composite, last;
- the result is wired into All outputs' `image`, and into the `image` of each
  window whose four ports resolved to something else (its own wire, else
  the standing bus cable, as the app resolved them): windows that showed
  the same share one overlay;
- the composites, with the layer, the guide and their hands node where
  nothing else reads them and no group holds them, are one folded group;
- `laid` leaves every hands entry; a bus cut on a port that is gone goes.

`output.<n>.hands` has nothing left to write: a row's target or `param:`
source, a route's `scale`, a macro's or modifier's target, a device's send
(`machine.sends_text`, `devices_doc`) naming it is dropped, said.

A document's words (`schema`, `name`, `note`) are left as they are. On a
document in today's form it changes nothing. It runs last.
"""

from __future__ import annotations

import re
from typing import Any

PORTS = ("hands", "guide", "depth")
ALL = "output.all"
GROUND = "ground"
GROUP = "hands overlay"
_PORT = re.compile(r"output\.(all|[1-9][0-9]*)\.(image|hands|guide|depth)")
_OLD = re.compile(r"output\.[1-9][0-9]*\.hands")
_LAYER = re.compile(r"hands\.([1-9][0-9]*)\.layer")
_PASS = re.compile(r"(.+\.slot\.[1-9][0-9]*|resize\.[1-9][0-9]*|delay\.[1-9][0-9]*)")
_SWITCH = re.compile(r"switch\.[1-9][0-9]*")
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")
# a loadable's and a patch's keys that hold the graph: a wire's `to` there
# is a port, never the switch
_GRAPH = ("graph", "nodes", "wires", "ports", "bus", "rig", "layout", "groups", "keys")
REFS = ("source", "target", "base", "param", "scale")
NESTED = ("depth",)
# where the new composites are laid out, from the node they feed: a column
# and a row of the GRAPH page's grid
COLUMN, ROW = 325, 220

GONE = ("dropped {what}: {pid}, a window's hands mute, is gone — the hands are the "
        "patch's own nodes (hands.<n>.on switches them off)")
LAID = ("{comp} lays {over} over {under}, {blend}{depth}: what {out} showed by its hands "
        "port")
GUIDE = "{comp} lays {guide} over that, last: what {out} showed by its guide port"
WINDOW = "{out} showed something else than All outputs: its own picture is {src}"
LAYER_UNREAD = ("{layer} carried the guide alone: its hands wire is dropped, {guide} draws "
                "the guide")
NO_GUIDE = ("{layer} was on {out}'s guide port and laid nowhere: it showed no guide, and "
            "none is wired")
IN_WORLD = ("{comp} lays {layer}, which was laid depth-aware at the outputs: its blend is "
            "depth now, so the layer is still drawn through the scene's camera")
IN_WORLD_KEPT = ("{comp} lays {layer}, which was laid depth-aware at the outputs, by a blend "
                 "of its own: the layer is drawn through the reference camera now, not the "
                 "scene's")
PATCH_LAID = ("hands {n} was laid {laid} at the outputs: lay its layer by a composite "
              "with that blend")
WAS = ("an outlet that fed {was} is to feed {now}: wire it by hand where that is not what "
       "is wanted (an output takes one picture)")
SCREEN_PICTURE = ("config: [[output.screens]] output {n}: picture = false showed the hands "
                  "alone; it shows the ground now — wire that window's picture from a "
                  "hands-over group")


def old(x: Any) -> bool:
    """Whether `x` names a window's hands mute (`output.2.hands`,
    `param:output.2.hands`)."""
    return isinstance(x, str) and bool(_OLD.fullmatch(x.removeprefix("param:")))


def rename(x: Any) -> Any:
    """`x` as it is: the mute has no successor to be renamed to (`old`)."""
    return x


# ---------------------------------------------------------------- the switch

def _named(e: Any) -> str | None:
    if isinstance(e, dict):
        got = next((e[k] for k in REFS if old(e.get(k))), None)
        if got is not None:
            return got
        return next((x for k in NESTED if (x := _named(e.get(k))) is not None), None)
    return e if old(e) else None


def _strip(v: Any, notes: list[str], what: str) -> Any:
    """`v` less every list entry, and every dict key, naming the mute."""
    if isinstance(v, list):
        out = []
        for e in v:
            pid = _named(e)
            if pid is not None:
                notes.append(GONE.format(what=f"an entry of {what}",
                                         pid=pid.removeprefix("param:")))
                continue
            out.append(_strip(e, notes, what))
        return out
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if old(k):
                notes.append(GONE.format(what=f"{what}'s {k}", pid=k))
                continue
            out[k] = _strip(x, notes, what)
        return out
    return v


def rows(table: Any, notes: list[str] | None = None) -> Any:
    """A bindings table's rows (or any list of rows) less each one naming a
    window's hands mute, said into `notes`."""
    said: list[str] = []
    out = _strip(table, said, "the bindings")
    if notes is not None:
        notes += said
    return out


# ---------------------------------------------------------------- the section

def _wire(w: Any) -> tuple[str, str] | None:
    if isinstance(w, dict) and isinstance(w.get("from"), str) and isinstance(w.get("to"), str):
        return w["from"], w["to"]
    return None


def _port_of(dst: str) -> tuple[str, str] | None:
    """(`output.2`, `hands`) of an output's port, else None."""
    m = _PORT.fullmatch(dst)
    return (f"output.{m.group(1)}", m.group(2)) if m else None


def owed(doc: Any) -> bool:
    """Whether loadable `doc` still says the old ports: a wire into one, a
    bus cut on one, or a hands entry's `laid`."""
    if not isinstance(doc, dict):
        return False
    sec = doc.get("graph") if isinstance(doc.get("graph"), dict) else {}
    for w in sec.get("wires") or ():
        got = _wire(w)
        port = _port_of(got[1]) if got else None
        if port is not None and port[1] in PORTS:
            return True
    if any(isinstance(e, dict) and e.get("kind") == "hands" and "laid" in e
           for e in sec.get("nodes") or ()):
        return True
    return any((p := _port_of(c[1])) is not None and p[1] in PORTS
               for c in map(_wire, _cuts(doc)) if c)


def _cuts(doc: dict) -> list:
    bus = doc.get("bus")
    cut = bus.get("cut") if isinstance(bus, dict) else None
    return cut if isinstance(cut, list) else []


class _Lift:
    """One section's overlay, built as it is asked for."""

    def __init__(self, sec: dict, cuts: list, notes: list[str]):
        self.notes = notes
        self.nodes = [dict(e) if isinstance(e, dict) else e for e in sec.get("nodes") or []]
        self.wires = [dict(w) for w in sec.get("wires") or [] if _wire(w)]
        self.cuts = {c for c in map(_wire, cuts) if c}
        self.into = {d: s for s, d in map(_wire, self.wires)}
        laid = {e.get("instance", 1): e["laid"] for e in self.nodes
                if isinstance(e, dict) and e.get("kind") == "hands" and "laid" in e}
        self.laid = laid
        held = {e.get("instance", 1) for e in self.nodes
                if isinstance(e, dict) and e.get("kind") == "composite"}
        for s, d in map(_wire, self.wires):
            for name in (s, d.rpartition(".")[0]):
                head, _, k = name.partition(".")
                if head == "composite" and k.isdigit():
                    held.add(int(k))
        self.next = max(held, default=0) + 1
        self.made: dict[tuple, str | None] = {}
        # the layers a guide port named, whose guide a guide node shows now
        self.carried: set[str] = set()
        self.groups: list[list[str]] = []
        self.placed: list[tuple[str, str, int]] = []      # (new node, the node it feeds, col)
        self.in_scene = {s for s, d in map(_wire, self.wires) if d.endswith(".geometry")}
        # what something other than an output's guide port reads
        self.read = {s for s, d in map(_wire, self.wires)
                     if (p := _port_of(d)) is None or p[1] != "guide"}

    def blend_of(self, src: str) -> str:
        """How the picture on a hands port was laid: its layer's hands
        entry's `laid`, through the passes on the way; else over."""
        layer = self.layer_behind(src)
        m = _LAYER.fullmatch(layer or "")
        return self.laid.get(int(m.group(1)), "over") if m else "over"

    def layer_behind(self, src: str | None) -> str | None:
        """The hands layer picture `src` shows, through the passes that hand
        one picture on: a slot, a resize, a delay (`image`), a switch (the
        first of its inputs that shows one)."""
        todo, seen = [src], set()
        while todo:
            src = todo.pop(0)
            if src is None or src in seen:
                continue
            seen.add(src)
            if _LAYER.fullmatch(src):
                return src
            if _PASS.fullmatch(src):
                todo.append(self.into.get(f"{src}.image"))
            elif _SWITCH.fullmatch(src):
                todo += [self.into[d] for d in sorted(self.into)
                         if d.startswith(f"{src}.in")]
        return None

    def composite(self, blend: str) -> str:
        k, self.next = self.next, self.next + 1
        self.nodes.append({"kind": "composite", **({"instance": k} if k != 1 else {}),
                           **({"blend": blend} if blend != "over" else {})})
        return f"composite.{k}"

    def add(self, src: str, dst: str) -> None:
        self.wires.append({"from": src, "to": dst})
        self.into[dst] = src

    def ports(self, out: str) -> tuple:
        """`out`'s four ports as the app resolved them: its own wire, else
        the standing bus cable's (All outputs'); `ground` is nothing."""
        got = []
        for p in ("image", *PORTS):
            src = self.into.get(f"{out}.{p}")
            if src is None and out != ALL and (f"{ALL}.{p}", f"{out}.{p}") not in self.cuts:
                src = self.into.get(f"{ALL}.{p}")
            got.append(None if src in (None, GROUND) else src)
        image, hands, guide, depth = got
        if hands is None or self.blend_of(hands) != "depth":
            depth = None                          # (a depth is read by a layer laid depth)
        return image, hands, guide, depth

    def overlay(self, key: tuple, out: str) -> str | None:
        """The one picture `key` (image, hands, guide, depth) is: made once
        per distinct key."""
        if key in self.made:
            return self.made[key]
        image, hands, guide, depth = key
        cur, members = image, []
        if hands is not None:
            blend = self.blend_of(hands)
            a = self.composite(blend)
            if cur is not None:
                self.add(cur, f"{a}.under")
            self.add(hands, f"{a}.over")
            if depth is not None:
                self.add(depth, f"{a}.depth")
            self.notes.append(LAID.format(
                comp=a, over=hands, under=cur or "the ground", blend=blend, out=out,
                depth=f" against {depth}" if depth is not None else ""))
            members += [hands, a]
            cur = a
        if guide is not None:
            m = _LAYER.fullmatch(guide)
            name = f"hands.{m.group(1)}.guide" if m else guide
            hands_node = name.rpartition(".")[0]
            # (a layer on a guide port alone, its hands in no scene, never
            # split its guide out: it showed none)
            shown = (m is None or hands_node in self.in_scene or guide in self.read)
            if not shown:
                self.notes.append(NO_GUIDE.format(layer=guide, out=out))
            else:
                if f"{name}.hands" not in self.into:
                    self.add(self.into.get(f"{guide}.hands") or hands_node, f"{name}.hands")
                if m is not None:
                    self.carried.add(guide)
                b = self.composite("over")
                if cur is not None:
                    self.add(cur, f"{b}.under")
                self.add(name, f"{b}.over")
                self.notes.append(GUIDE.format(comp=b, guide=name, out=out))
                members += [name, b]
                cur = b
        if members:
            self.groups.append(members)
            new = [x for x in members if x.startswith("composite.")]
            for col, x in enumerate(reversed(new), 1):
                self.placed.append((x, out, col))
        self.made[key] = cur
        return cur

    def run(self) -> None:
        outs = sorted({p[0] for d in self.into if (p := _port_of(d)) and p[0] != ALL}
                      | {p[0] for _, d in self.cuts if (p := _port_of(d)) and p[0] != ALL},
                      key=lambda o: int(o.rpartition(".")[2]))
        keys = {o: self.ports(o) for o in (ALL, *outs)}
        own_image = {o: self.into.get(f"{o}.image") for o in outs}
        all_new = self.overlay(keys[ALL], ALL)
        want = {o: self.overlay(keys[o], o) for o in outs}
        # every wire into an output's port, then the ones that stand today
        self.wires = [w for w in self.wires if _port_of(w["to"]) is None]
        for d in [d for d in self.into if _port_of(d) is not None]:
            del self.into[d]
        if all_new is not None:
            self.add(all_new, f"{ALL}.image")
        for o in outs:
            cut = (f"{ALL}.image", f"{o}.image") in self.cuts
            if own_image[o] is None and want[o] == (None if cut else all_new):
                continue                          # (its bus cable says it)
            if own_image[o] is not None and want[o] == keys[o][0]:
                self.add(own_image[o], f"{o}.image")      # (its own wire as it was)
                continue
            src = want[o] if want[o] is not None else GROUND
            self.add(src, f"{o}.image")
            if (own_image[o] or all_new) != src:
                self.notes.append(WINDOW.format(out=o, src=src))
        self.cuts = {(s, d) for s, d in self.cuts
                     if (p := _port_of(d)) is None or p[1] not in PORTS}
        self._in_world()
        for e in self.nodes:
            if isinstance(e, dict) and e.get("kind") == "hands":
                e.pop("laid", None)
        self._unread_layers()

    def _in_world(self) -> None:
        """A layer laid `depth` at the outputs was drawn through the scene's
        camera wherever it went: a composite that lays it keeps that by its
        own blend."""
        new = {x for g in self.groups for x in g}
        for e in self.nodes:
            if not (isinstance(e, dict) and e.get("kind") == "composite"):
                continue
            comp = f"composite.{e.get('instance', 1)}"
            if comp in new or e.get("blend", "over") == "depth":
                continue
            layer = self.layer_behind(self.into.get(f"{comp}.over"))
            m = _LAYER.fullmatch(layer or "")
            if m is None or self.laid.get(int(m.group(1))) != "depth":
                continue
            if e.get("blend", "over") != "over" or f"{comp}.depth" in self.into:
                self.notes.append(IN_WORLD_KEPT.format(comp=comp, layer=layer))
            else:
                e["blend"] = "depth"
                self.notes.append(IN_WORLD.format(comp=comp, layer=layer))

    def _unread_layers(self) -> None:
        read = {w["from"] for w in self.wires}
        for d in [d for d in self.into if d.rpartition(".")[0] in self.carried
                  and d.endswith(".hands")]:
            layer = d.rpartition(".")[0]
            if layer not in read:
                self.wires = [w for w in self.wires if w["to"] != d]
                del self.into[d]
                self.notes.append(LAYER_UNREAD.format(
                    layer=layer, guide=layer.rpartition(".")[0] + ".guide"))


def _grouped(doc: dict, lift: _Lift) -> dict:
    """`doc` with each overlay a folded group and its new composites laid
    out beside the node they feed, where the file holds a layout."""
    out = dict(doc)
    groups = [dict(g) for g in doc.get("groups") or [] if isinstance(g, dict)]
    held = {m for g in groups for m in g.get("nodes") or ()}
    high = max((int(m.group(1)) for g in groups
                if (m := re.fullmatch(r"group\.([0-9]+)", str(g.get("id")))) is not None),
               default=0)
    def node_of(port: str) -> str:
        return port.rpartition(".")[0]

    for members in lift.groups:
        # a layer or a guide nothing outside the overlay reads, then their
        # hands node on the same rule
        nodes = [m for m in members if m.startswith("composite.")]
        for m in members:
            if (_LAYER.fullmatch(m) or m.endswith(".guide")) and all(
                    node_of(w["to"]) in members for w in lift.wires if w["from"] == m):
                nodes.insert(len(nodes) - 1 if m.endswith(".guide") else 0, m)
        for m in [m for m in nodes if not m.startswith("composite.")]:
            hands = node_of(m)
            if hands not in nodes and all(node_of(w["to"]) in nodes
                                          for w in lift.wires if w["from"] == hands):
                nodes.insert(0, hands)
        ids = [f"render:{m}" for m in nodes if f"render:{m}" not in held]
        if not ids:
            continue
        high += 1
        held |= set(ids)
        groups.append({"id": f"group.{high}", "name": GROUP, "nodes": ids, "open": False})
    if groups:
        out["groups"] = groups
    layout = doc.get("layout")
    if isinstance(layout, dict):
        layout = dict(layout)
        for name, feeds, col in lift.placed:
            at = layout.get(f"render:{feeds}")
            if (isinstance(at, (list, tuple)) and len(at) == 2
                    and f"render:{name}" not in layout):
                layout[f"render:{name}"] = [round(at[0] - col * COLUMN), round(at[1] + ROW)]
        out["layout"] = layout
    return out


def loadable(doc: Any, notes: list[str] | None = None) -> Any:
    """A loadable patch with what each output laid over its picture wired as
    composites into its `image`, the three ports' wires, cuts and `laid`
    gone, and every mention of a window's hands mute dropped — said into
    `notes`. The document itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out = {k: v if k in _WORDS or k in _GRAPH else _strip(v, said, k) for k, v in doc.items()}
    sec = doc.get("graph")
    if not isinstance(sec, dict) and "bus" in doc:
        # (no section to resolve them into: a cut on a port that is gone goes)
        cut = [c for c in _cuts(doc) if (w := _wire(c)) is None
               or (p := _port_of(w[1])) is None or p[1] not in PORTS]
        if cut != _cuts(doc):
            if cut:
                out["bus"] = {**doc["bus"], "cut": cut}
            else:
                out.pop("bus")
    if owed(doc) and isinstance(sec, dict):
        lift = _Lift(sec, _cuts(doc), said)
        lift.run()
        new = {**sec, "wires": lift.wires}
        if lift.nodes or "nodes" in sec:
            new["nodes"] = lift.nodes
        out["graph"] = new
        if "bus" in doc:
            cut = [{"from": s, "to": d} for s, d in sorted(lift.cuts, key=lambda c: (c[1], c[0]))]
            if cut:
                out["bus"] = {"cut": cut}
            else:
                out.pop("bus")
        out = _grouped(out, lift)
    if out == doc:
        return doc
    if notes is not None:
        notes += said
    return out


def fragment(doc: Any, notes: list[str] | None = None) -> Any:
    """A patch with `laid` gone from its hands entries, an outlet that fed
    one of an output's three ports feeding its `image`, and every mention of
    a window's hands mute dropped — said into `notes`. The patch itself when
    nothing changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out = {k: v if k in _WORDS or k in _GRAPH else _strip(v, said, k) for k, v in doc.items()}
    nodes = doc.get("nodes")
    if isinstance(nodes, list):
        new = []
        for e in nodes:
            if isinstance(e, dict) and e.get("kind") == "hands" and "laid" in e:
                if e["laid"] != "over":
                    said.append(PATCH_LAID.format(n=e.get("instance", 1), laid=e["laid"]))
                e = {k: v for k, v in e.items() if k != "laid"}
            new.append(e)
        out["nodes"] = new
    ports = doc.get("ports")
    if isinstance(ports, list):
        new = []
        for p in ports:
            was = p.get("was") if isinstance(p, dict) else None
            got = _port_of(was) if isinstance(was, str) else None
            if got is not None and got[1] in PORTS:
                now = f"{got[0]}.image"
                said.append(WAS.format(was=was, now=now))
                p = {**p, "was": now}
            new.append(p)
        out["ports"] = new
    if out == doc:
        return doc
    if notes is not None:
        notes += said
    return out
