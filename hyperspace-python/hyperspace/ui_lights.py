"""OUTPUT's Lights section: what the patch's light groups do, the room's
master over them, and under a fold the rig this Mac has wired.

The controls played live come first: the patch's colour, the master and
blackout, then a block for each group a fixture is in. A group's own hue and
saturation show only while its Colour is own, its strobe only where a fixture
has a strobe channel. The rig is the file `lights.rig`, read again when it
changes and written whole on each edit."""

from __future__ import annotations

from typing import Any

from imgui_bundle import imgui

from . import machinestore, ui, ui_fx
from .lights import rig, spec
from .lights.params import COLOURS

# the fixtures offered, in the words on a box
LAYOUTS = (("RGB par", "rgb"), ("RGBW par", "rgbw"), ("RGBAW par", "rgbaw"),
           ("dimmer + RGB", "drgb"), ("dimmer + RGB + strobe", "drgbs"), ("dimmer only", "d"))
PROTOCOL_WORDS = {"sacn": "sACN", "artnet": "Art-Net", "usbpro": "DMX (USB Pro)"}
OUT_WORDS = {"out": "sends", "in": "receives"}
KNOBS = {"dimmer": "Brightness", "hue": "Hue", "sat": "Saturation", "strobe": "Strobe"}
NEW_LINK = {"protocol": "sacn", "direction": "out", "universe": 1, "host": "", "serial": ""}
NEW_FIXTURE = {"layout": 0, "address": 1, "group": 1}
FIELD_W, NUMBER_W = 190.0, 56.0


class _State:
    """The rig as last read and what is typed into the add rows."""

    def __init__(self, home: Any) -> None:
        self.home = home
        self.stamp: Any = ()
        self.links: dict[str, dict[str, Any]] = {}
        self.status: dict[str, str] = {}
        self.read_at = float("-inf")
        self.link = dict(NEW_LINK)
        self.fixtures: dict[str, dict[str, int]] = {}
        self.said = ""

    def read(self) -> None:
        now = imgui.get_time()
        if now - self.read_at < 0.5:
            return
        self.read_at = now
        self.status = rig.status(self.home)
        stamp = machinestore.stamp(self.home)
        if stamp != self.stamp:
            self.stamp, self.links = stamp, rig.read(self.home)

    def write(self, links: dict[str, dict[str, Any]]) -> None:
        try:
            rig.write(self.home, links)
        except (ValueError, OSError) as e:
            self.said = str(e)
            return
        self.said, self.links, self.stamp = "", rig.read(self.home), machinestore.stamp(self.home)


def _state(panel: Any) -> _State | None:
    """The section's state; None for a panel that was given no machine home."""
    home = panel.__dict__.get("machine_home")
    if home is None:
        return None
    got = panel.__dict__.get("lights_state")
    if got is None or got.home != home:
        got = panel.__dict__["lights_state"] = _State(home)
    return got


def section(panel: Any) -> None:
    state = _state(panel)
    if state is None:
        return
    state.read()
    panel._section("lights", about="Stage lights over sACN, Art-Net or a USB DMX adapter. "
                                   "The patch holds what the groups do; this Mac holds the rig.")
    fixtures = [f for link in state.links.values() for f in link.get("fixtures", [])]
    if fixtures:
        _live(panel, fixtures)
    else:
        imgui.text_disabled("no fixtures yet: add a link and a fixture below")
    imgui.set_next_item_open(not fixtures, imgui.Cond_.once)
    if imgui.tree_node("rig##lights"):
        _rig(state)
        imgui.tree_pop()
    if state.said:
        imgui.text_colored(ui.WARN, state.said)


def _swatch(panel: Any) -> None:
    """The patch's colour as it leaves: modulation included."""
    hue, sat = (panel._view_of(f"light.colour.{p}") for p in ("hue", "sat"))
    imgui.align_text_to_frame_padding()
    imgui.text("patch colour")
    if hue is None or sat is None:
        return
    imgui.same_line()
    size = imgui.get_frame_height()
    r, g, b = spec.colour(hue.norm, sat.norm)
    imgui.color_button("##light.swatch", imgui.ImVec4(r, g, b, 1.0),
                       imgui.ColorEditFlags_.no_tooltip, imgui.ImVec2(size * 2, size))


def _live(panel: Any, fixtures: list[dict[str, Any]]) -> None:
    _swatch(panel)
    ui_fx.knob_rows(panel, "light.colour", ["hue", "sat"], KNOBS)
    ui_fx.knob_rows(panel, "rig", ["master"], {"master": "Master"})
    panel._check("rig.blackout")
    strobes = {f.get("group", 1) for f in fixtures if "s" in f.get("layout", "")}
    for n in sorted({f.get("group", 1) for f in fixtures}):
        imgui.dummy(imgui.ImVec2(0, 4))
        panel._row(f"light.{n}.colour", width=130, label=f"group {n}")
        keys = ["dimmer"]
        view = panel._view_of(f"light.{n}.colour")
        if view is not None and int(view.base or 0) == COLOURS.index("own colour"):
            keys += ["hue", "sat"]
        if n in strobes:
            keys.append("strobe")
        ui_fx.knob_rows(panel, f"light.{n}", keys, KNOBS)


def _link_words(link: dict[str, Any]) -> str:
    return (f"{PROTOCOL_WORDS.get(link.get('protocol', 'sacn'), '?')} "
            f"{OUT_WORDS.get(link.get('direction', 'out'), '?')} · universe {link.get('universe', 1)}")


def _wrapped(text: str, colour: imgui.ImVec4 | None = None) -> None:
    """`text` on as many lines as the pane needs."""
    imgui.push_style_color(imgui.Col_.text, colour or ui.FAINT)
    imgui.text_wrapped(text)
    imgui.pop_style_color()


def _fit(label: str) -> float:
    """A control's width beside `label`: what the pane leaves, never past `FIELD_W`."""
    room = imgui.get_content_region_avail().x - imgui.calc_text_size(label).x
    return min(max(room - imgui.get_style().item_inner_spacing.x, 40.0), FIELD_W)


def _number(label: str, uid: str, value: int, lo: int, hi: int) -> int:
    imgui.set_next_item_width(NUMBER_W)
    return min(max(imgui.input_int(f"{label}##{uid}", value, 0)[1], lo), hi)


def _pick(uid: str, at: int, words: list[str]) -> int:
    imgui.set_next_item_width(_fit(""))
    return imgui.combo(f"##{uid}", at, words)[1]


def _rig(state: _State) -> None:
    for name, link in list(state.links.items()):
        imgui.spacing()
        if imgui.small_button(f"remove##link.{name}"):
            state.write({k: v for k, v in state.links.items() if k != name})
            continue
        imgui.same_line()
        imgui.text(name)
        _wrapped(_link_words(link))
        said = state.status.get(name)
        if said:
            _wrapped(said, ui.WARN if said.startswith("error") else None)
        if link.get("direction", "out") == "in":
            _wrapped(f"Learn a param, then move one of channels 1-"
                     f"{link.get('channels', spec.IN_CHANNELS)}.")
        else:
            _fixtures(state, name, link)
        imgui.separator()
    _add_link(state)


def _fixtures(state: _State, name: str, link: dict[str, Any]) -> None:
    held = list(link.get("fixtures", []))
    for i, f in enumerate(held):
        words = next((w for w, layout in LAYOUTS if layout == f.get("layout")), f.get("layout", ""))
        if imgui.small_button(f"x##fixture.{name}.{i}"):
            state.write({**state.links, name: {**link, "fixtures": held[:i] + held[i + 1:]}})
        imgui.same_line()
        _wrapped(f"{f.get('address', 1)}: {words}, group {f.get('group', 1)}")
    draft = state.fixtures.setdefault(name, dict(NEW_FIXTURE))
    draft["layout"] = _pick(f"layout.{name}", draft["layout"], [w for w, _ in LAYOUTS])
    draft["address"] = _number("channel", name, draft["address"], 1, spec.CHANNELS)
    imgui.same_line()
    draft["group"] = _number("group", name, draft["group"], 1, spec.GROUPS)
    if imgui.button(f"add fixture##{name}"):
        layout = LAYOUTS[draft["layout"]][1]
        new = {"layout": layout, "address": draft["address"], "group": draft["group"]}
        state.write({**state.links, name: {**link, "fixtures": [*held, new]}})
        draft["address"] = min(draft["address"] + len(layout), spec.CHANNELS)     # the next one along


def _add_link(state: _State) -> None:
    new = state.link
    names = list(PROTOCOL_WORDS)
    new["protocol"] = names[_pick("protocol", names.index(new["protocol"]),
                                  list(PROTOCOL_WORDS.values()))]
    ways = list(OUT_WORDS)
    new["direction"] = ways[_pick("direction", ways.index(new["direction"]), list(OUT_WORDS.values()))]
    if new["protocol"] == "usbpro":
        imgui.set_next_item_width(_fit("device"))
        new["serial"] = imgui.input_text("device", new["serial"])[1]
        new["universe"] = 1
    else:
        low, high = spec.UNIVERSES[new["protocol"]]
        new["universe"] = _number("universe", "new", new["universe"], low, high)
        imgui.set_next_item_width(_fit("IP"))
        new["host"] = imgui.input_text("IP", new["host"])[1]
        if imgui.is_item_hovered():
            ui.tooltip("One receiver's address. Blank reaches every one on the network.")
    if imgui.button("add link"):
        n = 1
        while f"link{n}" in state.links:
            n += 1
        state.write({**state.links, f"link{n}": dict(new)})
