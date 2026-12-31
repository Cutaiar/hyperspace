"""OUTPUT and SYSTEM say what is shown, what is black, every device and alert."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from support.ui_pane import _only, _st, _tall_driver
from support.ui_shell import (
    SHAPE_BODY,
    _drawn,
    _output_page,
    build_rig,
    frame,
    landed,
    page_frame,
    rig,  # noqa: F401 — the headless panel fixture
)
from support.wire import inner
from wiredframe import Shows, wiring

from hyperspace import app, devices, frametimes, graphview, ui, ui_graph, ui_system
from hyperspace import graph as G
from hyperspace.graph import BUS_PORTS, EMPTY, BusCuts, Wire, Wiring, bus_wire
from hyperspace.library import HOME_UNSET, Library
from hyperspace.outputs import Switches as S
from hyperspace.routing import Binding
from hyperspace.surface import library as surface_library
from hyperspace.surface import outputs
from hyperspace.ui import PAGE_KEYS, Panel
from hyperspace.watchdog import RenderWatch, Watchdog


def output_shows(sw, master, w, **k):
    """`outputs.output_shows`' words and reason, seen through the hands
    overlay composites the wiring holds."""
    groups = w.overlays if w is not None else frozenset()
    return outputs.output_shows(sw, master, w, groups=groups, **k)


def test_the_output_section_says_what_each_output_shows_and_why_black(rig, monkeypatch):  # noqa: F811
    # the words and the reason, as a pure function of the picture mute, the dims and the wiring
    T = wiring()
    # where the hands come from is said whether or not the output is black
    hands = G.hands_words(T, 1, None, T.overlays)
    assert hands.startswith("hands: ") and hands != "hands: none"
    words, why = output_shows(S(), 1.0, T)
    assert why == "" and "scene" in words and "hands over" in words
    # a window wired the picture alone, and one the hands alone
    words, why = output_shows(S(), 1.0, wiring(None, Shows(hands=False)), n=1)
    assert why == "" and "scene" in words and "hands" not in words
    words, why = output_shows(S(), 1.0, wiring(None, Shows(picture=False)), n=1)
    assert why == "" and "hands" in words and "scene" not in words
    words, why = output_shows(S(dim=0.8), 0.8, T)
    assert why == "" and "scene" in words and "64%" in words
    # the picture mute mutes the window, its hands with it
    assert output_shows(S(picture=False), 1.0, T)[1] == "nothing"
    assert output_shows(S(), 1.0, wiring(None, Shows(picture=False, hands=False)),
                        n=1)[1] == "nothing"
    assert output_shows(S(), 1.0, None)[1] == "nothing"
    assert output_shows(S(dim=0.0), 1.0, T)[1] == "dim"
    assert output_shows(S(), 0.0, T)[1] == "master"
    # the page: one "shows:" line per output, a black one saying why, an output that did not
    # open as one line saying why
    reg, slots = rig.reg, rig.slots
    reg["output.2.dim"].set(0.6)
    reg["output.3.picture"].set(False)
    slots[1].error = "present: RuntimeError: lost the context"
    drawn, _ = _output_page(rig, monkeypatch, body=True)
    assert any("glass" in s for s in drawn) and any("projector" in s for s in drawn)
    shows = [s for s in drawn if s.startswith("shows: ")]
    assert len(shows) == len(slots) + 1               # one per window, All outputs' first
    assert "60%" in shows[2] and "black" in shows[3] and "black" not in shows[1]
    assert "present: RuntimeError: lost the context" in drawn
    slots[1].win, slots[1].missing = None, "screen 2 is not connected"
    drawn, _ = _output_page(rig, monkeypatch, body=True)
    assert any("projector" in s and "screen 2 is not connected" in s for s in drawn)
    assert len([s for s in drawn if s.startswith("shows: as All")]) == 3
    # the black outputs answer fresh over everything an output is made of
    wired = Wiring(wires=(Wire("scene", "output.all.image"),))
    sw, other = (NS(picture=True, dim=1.0) for _ in range(2))
    st = NS(master=1.0, wiring=wired, cuts=BusCuts())
    deck = NS(reg={"output.dim": NS(value=1.0)},
              renderer=NS(wiring=None), loaded_patch=NS(bus_cuts=st.cuts))
    api = NS(outputs=[NS(n=1, opened=True, switches=sw), NS(n=2, opened=True, switches=other)],
             deck_of=lambda by: deck)
    by = NS(role="panel")
    real = outputs.output_shows

    def black():
        """`outputs.black`, which is the fresh answer, asked twice."""
        deck.reg["output.dim"].value = st.master
        deck.renderer.wiring, deck.loaded_patch.bus_cuts = st.wiring, st.cuts
        fresh = [s.n for s in api.outputs
                 if real(s.switches, st.master, st.wiring, n=s.n,
                         bus_cuts=st.cuts, groups=G.overlay_composites(deck.loaded_patch))[1] not in ("", "master")]
        assert outputs.black(api, by) == fresh == outputs.black(api, by)
        return fresh

    assert black() == []
    sw.dim = 0.0
    assert black() == [1]
    sw.dim, other.picture = 1.0, False
    assert black() == [2]
    other.picture = True
    st.master = 0.0
    assert black() == []                              # the status line's own "dim black"
    st.master, st.cuts = 1.0, BusCuts(frozenset({bus_wire(2, BUS_PORTS[0])}))
    assert black() == [2]
    st.cuts, st.wiring = BusCuts(), EMPTY             # another patch
    assert black() == [1, 2]
    # the hands over nothing are a picture; a window wired to its ground shows none
    alone = (Wire("hands.1", "scene.2.geometry"), Wire("scene.2", "composite.1.over"),
             Wire("composite.1", "output.all.image"))
    deck.loaded_patch.groups = [{"id": "group.1", "name": G.HANDS_GROUP,
                                 "nodes": ["render:composite.1"]}]
    st.wiring = Wiring(hands=(G.HandsAt(1),), wires=alone, composites=(G.CompositeAt(1),))
    assert black() == []
    st.wiring = Wiring(hands=(G.HandsAt(1),), wires=(*alone, Wire(G.GROUND, "output.1.image")),
                       composites=(G.CompositeAt(1),))
    assert black() == [1]
    monkeypatch.setattr(outputs, "output_shows", lambda *a, **k: ("", "reloaded"))  # a hot reload
    assert outputs.black(api, by) == [1, 2]
    assert outputs.black(api, NS(role="performer")).code == "role"


def test_the_status_line_names_a_black_output_and_a_dim(rig, monkeypatch):  # noqa: F811
    reg = rig.reg
    drawn, _ = _output_page(rig, monkeypatch, "faces")
    assert not any("black" in s for s in drawn)
    reg["output.2.picture"].set(False)
    for page in ("faces", "loadable", "output"):
        drawn, _ = _output_page(rig, monkeypatch, page)
        assert "·  output 2 black" in drawn, page
    reg["output.4.dim"].set(0.0)
    drawn, _ = _output_page(rig, monkeypatch, "faces")
    assert "·  outputs 2, 4 black" in drawn
    # the master at black: the status line's "dim black" says it; no output is named for it
    reg["output.2.picture"].set(True)
    reg["output.4.dim"].set(1.0)
    reg["output.dim"].set(0.0)
    drawn, _ = _output_page(rig, monkeypatch, "faces")
    assert "·  dim black" in drawn and not any(s.endswith(" black") and "output" in s
                                                for s in drawn)
    # the master dim is OUTPUT's first row, and the status line reads `dim NN%` on every page while
    # it is under full and says nothing at full
    reg["output.dim"].set(1.0)
    rows: list[str] = []
    real = Panel._row
    monkeypatch.setattr(Panel, "_row",
                        lambda self, pid, *a, **k: (rows.append(pid), real(self, pid, *a, **k))[1])
    said = _drawn(monkeypatch)
    frame(rig.panel, "output")
    assert rows[0] == "output.dim"
    assert not any("dim " in s for s in said)
    reg["output.dim"].set(0.4)
    for page in ("output", "faces", "system"):
        said.clear()
        frame(rig.panel, page)
        assert "·  dim 40%" in said, page
    reg["output.dim"].set(0.0)
    said.clear()
    frame(rig.panel, SHAPE_BODY)
    assert "·  dim black" in said
    rig.deck.renderer = NS(dim_error="dim: Error: refused", pattern_error="")
    frame(rig.panel, "output")      # OUTPUT's read, last asked pages ago, comes fresh a frame later
    said.clear()
    frame(rig.panel, "output")
    assert "dim: Error: refused — the picture is not dimmed" in said


def test_a_panel_process_shows_its_own_frames_beside_the_engines_and_says_when_those_are_old(
        rig, monkeypatch):  # noqa: F811
    said: list[str] = []
    monkeypatch.setattr(ui_system, "said", lambda text, col: said.append(text))
    ring = frametimes.FrameTimes()
    for _ in range(30):
        ring.add(0.0167)
    inner(rig.panel.client.api).frames = ring
    frame(rig.panel, "system")
    assert "Frame time" in said and "Panel frame" not in said       # drawn by the engine: one loop, one card

    t = [0.0]
    own = frametimes.PanelFrames(lambda: t[0])
    for look in [0.0] * 20 + [1.0, 0.0]:
        own.frame()
        t[0] += 0.020
        own.timed(frametimes.PICTURES, lambda s: t.__setitem__(0, t[0] + s))(look)
    own.frame()
    rig.panel.__dict__["own_frames"] = own
    said.clear()
    frame(rig.panel, "system")
    assert "Engine frame" in said and "Panel frame" in said and "Frame time" not in said
    assert "in the worst, pictures took 1000 ms" in said and "worst 1020 ms" in said
    assert not any(s.startswith("old:") for s in said)

    t[0] += 12.0                                # the engine's numbers have not moved since
    said.clear()
    frame(rig.panel, "system")
    assert "old: nothing new from the engine for 12 s" in said
    ring.add(0.0301)
    frame(rig.panel, "system")                  # (a read in a panel process is a frame behind)
    said.clear()
    frame(rig.panel, "system")
    assert not any(s.startswith("old:") for s in said)


def test_system_draws_a_tile_per_device_its_state_as_a_word(rig, monkeypatch, tmp_path, request):  # noqa: F811
    # the test's own patches, undone between its parts; the fixtures' (`monkeypatch`'s, the
    # panel's transport and the frozen budget clocks among them) hold to its end
    own = pytest.MonkeyPatch()
    request.addfinalizer(own.undo)
    drawn: list[tuple[str, object]] = []
    own.setattr(ui_system, "said", lambda text, col: drawn.append((text, col)))

    def shown() -> list[ui_system.Tile]:
        """The section drawn once, and its tiles as it read them."""
        drawn.clear()
        page_frame(rig.panel, "system")
        imgui.end_frame()
        return ui_system.tiles(rig.panel._status())

    def words() -> list[str]:
        return [t for t, _ in drawn]

    assert shown() == [] and "no device registry" in words()
    bridge = NS(on=False, name="", error="", encoding="pitch", room=16, sent=0,
                decoder=NS(n=16), close=lambda: None)
    midi = NS(on=False, name="", error="", last="", profile=None, bindings=[],
              close=lambda: None)
    rig.panel.devices = devices.DeviceRegistry(devices=[
        devices.PadDevice("pad", io=NS(on=False, usb_pad=None, close=lambda: None)),
        devices.MidiDevice("apc40", io=midi),
        devices.OffDevice("leap", "hands"),
        devices.BridgeDevice("bridge", io=bridge, audio=None)])
    # broken ones first, then a device the patch wants that has no entry (the rig's
    # patch reads the analyzer), off ones last, the list's order otherwise
    assert [(t.role, t.state, t.word) for t in shown()] == [
        ("pad", "lost", "lost"), ("apc40", "lost", "lost"), ("bridge", "lost", "lost"),
        ("analyzer", "missing", "missing"), ("leap", "off", "off")]
    assert "pad" in words() and "gamepad · 27 sources" in words()
    bridge.on, bridge.name, bridge.sent = True, "out IAC Bus 1", 42
    midi.on, midi.name, midi.last = True, "Akai APC40", "cc 0 48 = 64"
    got = {t.role: t for t in shown()}
    assert (got["apc40"].state, got["apc40"].word) == ("live", "live")
    assert got["apc40"].last == "Akai APC40 · 0 bindings · cc 0 48 = 64"
    assert got["bridge"].last == "out IAC Bus 1 · pitch, 16 lanes · 42 sent"
    assert ("live", ui.GOOD) in drawn                 # the chip's word in the live colour
    assert "2 of 5 live" in words()
    bridge.error = "no such port"
    got = {t.role: t for t in shown()}
    assert (got["bridge"].state, got["bridge"].why) == ("error", "no such port")
    assert ("no such port", ui.BAD_TEXT) in drawn and ("error", ui.BAD_TEXT) in drawn
    # an off device's words are dimmed
    leap = [(t, c) for t, c in drawn if t == "leap"]
    assert leap and leap[0][1].w < 1.0
    rig.panel.devices = devices.DeviceRegistry([])
    # an empty list says so, and the patch's wanted devices still stand as dashed tiles
    assert {t.state for t in shown()} == {"missing"}
    assert "no devices — plug one in" in words()
    own.undo()

    # the loud lines stand at the section's top, before PERFORMANCE
    own.setattr(ui_system, "said", lambda text, col: drawn.append((text, col)))
    rig.panel.config_error = "config: Expected ']' at line 1"
    shown()
    assert words().index(rig.panel.config_error) < words().index("PERFORMANCE")
    assert (rig.panel.config_error, ui.CAUTION_TEXT) in drawn
    rig.panel.config_error = ""
    own.undo()

    # the config error is loud; the notes are in the setup fold, said once it is open
    said: list[str] = []
    own.setattr(ui_system, "said", lambda text, col: said.append(text))
    own.setattr(imgui, "collapsing_header", lambda *a, **k: True)
    rig.panel.config_error = "config: Expected ']' at line 1"
    rig.panel.config_notes = ["config: [output] bg = 'x' is not a number — 0.0"]
    frame(rig.panel, "system")
    assert rig.panel.config_error in said and rig.panel.config_notes[0] in said
    said.clear()
    rig.panel.config_error, rig.panel.config_notes = "", []
    frame(rig.panel, "system")
    assert not any(s.startswith("config:") for s in said)

    # the dream worker's reason is loud; the stall log's line and count are on the stalls card
    rig.panel.dream_error = app.dream_error(ModuleNotFoundError("no torch", name="torch"))
    assert rig.panel.dream_error == (
        "dream worker off: torch is not installed — run `uv sync`, "
        "then launch with `uv run hyperspace`")
    clock = [0.0]
    wd = Watchdog(tmp_path / "stall.log", loadable=lambda: "FACES", clock=lambda: clock[0])
    rig.panel.watchdog = wd
    said.clear()
    frame(rig.panel, "system")
    assert rig.panel.dream_error in said
    assert not any(s.startswith("stall log:") for s in said)
    assert said[said.index("Stalls") + 1] == "0"
    clock[0] = 3.0                                  # no frame for 3 s: a stall
    assert wd.open() and wd.check()
    said.clear()
    frame(rig.panel, "system")
    assert f"stall log: {wd.path} (1 stall)" in said
    assert said[said.index("Stalls") + 1] == "1"
    wd.close()
    rig.panel.dream_error = ""
    own.undo()

    # where the library is, or that it is missing
    def lines(lib):
        return [tuple(line) for line in surface_library.where(lib)]

    assert lines(Library(tmp_path / "home", period=0.0)) == [
        (f"library: {tmp_path / 'home'}", False)]
    (tmp_path / "L").mkdir()
    (tmp_path / "A").mkdir()
    machine = tmp_path / "A"
    assert lines(Library(tmp_path / "L", machine=machine, period=0.0)) == [
        (f"library: {tmp_path / 'L'}", False), (f"machine: {machine}", False)]
    root = tmp_path / "Dropbox" / "Hyperspace"
    from hyperspace import library
    try:
        assert lines(Library(root, machine=machine, period=0.0)) == [
            (f"library: {root} — not found, saves are off (restart once it is there)", True),
            (f"machine: {machine}", False)]
    finally:
        library._missing.discard(root)

    # a render error and the dream error are a red banner, drawn even with the panel hidden,
    # which dismisses
    said = _drawn(monkeypatch)
    rw = RenderWatch(Watchdog(tmp_path / "banner.log"))
    rig.panel.render_watch = rw
    frame(rig.panel)
    assert rig.panel.alerts() == [] and not any("render window" in s for s in said)
    rw.failed(ValueError("boom"), 0.0)
    rig.panel.dream_error = "dream worker off: FileNotFoundError: vgg16 weights"
    rig.panel.open = False
    said.clear()
    frame(rig.panel)
    assert said[-2:] == ["render window stopped — ValueError: boom",
                         "dream worker off: FileNotFoundError: vgg16 weights"]
    rw.drew(1.0)                          # the render recovers: the error stays until dismissed
    said.clear()
    frame(rig.panel)
    assert said[-2].startswith("the render window stopped once, last at ")
    assert "ValueError: boom" in said[-2] and rw.dismissible
    rw.dismiss()
    said.clear()
    frame(rig.panel)
    assert said[-1] == "dream worker off: FileNotFoundError: vgg16 weights"
    assert not any("render window" in s for s in said)
    rig.panel.dismiss_alerts()
    assert rig.panel.alerts() == []


HAND_ROW = Binding("hand:right.y", "shape.1.bright", "position")
DESK = {"role": "apc40", "kind": "midi", "enabled": True, "port": "APC40", "profile": "apc40"}
ANALYZER = {"role": "analyzer", "kind": "analyzer", "source": "audio"}   # the rig's routes' lanes


def test_a_missing_device_is_said_on_output_the_graph_head_and_system(rig, monkeypatch):  # noqa: F811
    p = rig.panel
    seen: list[str] = []
    texts: list[str] = []
    real_chip, real_colored = ui.chip, ui.imgui.text_colored

    def chip(label, *a, **k):
        seen.append(label)
        return real_chip(label, *a, **k)
    monkeypatch.setattr(ui, "chip", chip)
    monkeypatch.setattr(ui.imgui, "text_colored",
                        lambda col, text: texts.append(text) or real_colored(col, text))
    frame(p, "graph")
    frame(p, "graph")
    assert not any("missing" in s for s in seen)          # no registry: nothing
    p.devices = devices.DeviceRegistry([DESK, ANALYZER], devices.Context(audio=p.audio))
    p.devices.get("analyzer").io = lst = p.audio.analyzer("analyzer")    # listed, hearing
    lst.live = True
    rig.router.table.bindings.append(HAND_ROW)
    frame(p, "graph")
    assert "·  2 devices missing" in texts               # the status line's standing warnings
    tiles: list[tuple[str, object]] = []
    monkeypatch.setattr(ui_system, "said", lambda text, col: tiles.append((text, col)))
    frame(p, "system")
    words = [t for t, _ in tiles]
    # leap has no entry: a dashed tile of its own; the lost desk's tile says what waits on it
    assert "leap" in words and "missing" in words
    assert "not set up on this Mac · 1 row wait" in words
    assert any(t.startswith("the patch waits: ") and "control" in t for t in words)
    assert (words[words.index("leap") + 1], tiles[words.index("leap") + 1][1]) == (
        "missing", ui.CAUTION_TEXT)
    rig.router.table.bindings.remove(HAND_ROW)

    # a window the meta lacks: a patch wiring Output 6 and cutting a bus cable into Output 5
    p.devices = None
    texts.clear()
    frame(p, "graph")
    frame(p, "output")
    assert not any("which is not open on this Mac" in t for t in texts)
    loaded = p.library.loaded_patch
    spec = G.read_graph({"frame": "wired", "wires": [{"from": "scene", "to": "output.6.image"}]})
    loaded.graph.land(spec, spec.to_json())
    loaded.bus = loaded.bus.cutting(G.bus_wire(5, "hands"))
    want = [graphview.WINDOW_WANTED.format(n=n) for n in (5, 6)]
    landed(p)                       # a panel process reads the patch's change a frame later
    assert ui_graph.window_wants(p) == want
    frame(p, "output")             # its reads in, so the frame recorded draws it once
    texts.clear()
    said = [f"·  {w}" for w in want]        # the status line's standing warnings, on every view
    frame(p, "output")             # the focused section says them; the status line has them too
    assert [t for t in texts if t in want] == want
    standing = [text for text, _tip, _click in p._standing()]
    assert standing[-2:] == said
    count = f"·  {len(standing)} warnings"  # too long for one line together: their count
    assert count in texts
    texts.clear()
    frame(p, "graph")
    assert not [t for t in texts if t in want] and count in texts


@contextmanager
def _audio_pane(tmp_path, monkeypatch, width=ui_graph.SIDE_W):
    """The audio section alone in the real pane at `width`, with `audio.mix` declared (the rig
    has no media), noting each frame where the line is drawn: (r, d, st, lines)."""
    with build_rig(tmp_path) as r:
        r.reg.toggle("audio.mix", "Video sound", lambda: False, lambda on: None, group="audio",
                     persist=False)
        for pid in ("audio.stop", "audio.play", "audio.restart"):
            if pid not in r.reg:
                r.reg.trigger(pid, pid, lambda: None, group="audio")
        r.panel.desk = False
        r.panel.page = PAGE_KEYS.index("graph")
        d = _tall_driver(r, monkeypatch)
        d.run(d.wait(2))
        st = _st(r)
        st["side_w"] = width
        _only(r, "audio")
        drawn = imgui.text_colored
        lines: list[tuple] = []

        def noted(color, text, *a):
            drawn(color, text, *a)
            if text == ui.VIDEO_SOUND_REACHES:
                lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
                lines.append((lo.x, lo.y, hi.x, hi.y, color.x))

        monkeypatch.setattr(imgui, "text_colored", noted)
        yield r, d, st, lines


@pytest.mark.parametrize("on, mode, says", [(False, "", False), (True, "mic", False),
                                            (True, "file", False), (True, "mix", True)])
def test_the_video_sound_line_shows_only_while_true(tmp_path, monkeypatch, on, mode, says):
    with _audio_pane(tmp_path, monkeypatch) as (r, d, _pane, lines):
        audio = r.panel.audio
        audio.on, audio.mode = on, mode
        audio.playing, audio.position, audio.duration = False, lambda: 0.0, lambda: 1.0
        d.run(d.wait(3))
        assert bool(lines) is says
        d.rect("audio.mix")                                  # the toggle stands in every state


def test_the_status_line_shows_each_library_line_once_per_saying(rig, monkeypatch):  # noqa: F811
    panel, lib, reg = rig.panel, rig.lib, rig.reg
    proj = lib.meta_state
    clock = [1000.0]
    monkeypatch.setattr(ui.time, "monotonic", lambda: clock[0])
    page_frame(panel, SHAPE_BODY)                                      # the first look only remembers
    assert panel._message() == ("", False)
    # a line said twice shows twice
    proj.bank[2] = None
    empty = "F3: an empty slot — hold its pad (or ⇧F3) to save the live state into it"
    proj.startup = None
    for trigger, line in (("preset.load.2", empty), ("preset.home", HOME_UNSET)):
        for _ in range(2):
            clock[0] += ui.MESSAGE_S + 1
            assert panel._message() == ("", False)
            reg[trigger].fire()
            landed(panel)       # a panel process reads the library's line the frame after
            assert lib.warning == line and panel._message() == (line, True), trigger
    proj.bank[3] = "GONE"                                     # a pad naming no file
    for _ in range(2):
        clock[0] += ui.MESSAGE_S + 1
        assert panel._message() == ("", False)
        reg["preset.load.3"].fire()
        landed(panel)
        assert panel._message() == ("F4: no patch 'GONE'", True)
    for _ in range(2):                                        # a status as well
        clock[0] += ui.MESSAGE_S + 1
        assert panel._message() == ("", False)
        lib.say("saved MINE")
        landed(panel)
        assert panel._message() == ("saved MINE", False)
    # a line assigned in the same words every frame is not said again, and clears on time
    clock[0] += ui.MESSAGE_S + 1
    frame(panel, SHAPE_BODY)
    lib.say(warning=HOME_UNSET)
    said = dict(lib.said)
    shown = []
    for k in range(60):                                       # six seconds at 10 fps
        clock[0] += 0.1
        lib.warning = HOME_UNSET                              # the same words, every frame
        lib.status = "show: party"
        frame(panel, PAGE_KEYS[k % len(PAGE_KEYS)])           # every page's own code runs
        shown.append(panel._message()[0])
    assert shown[0] == HOME_UNSET and shown[-1] == "" and lib.said == said
    assert "" in shown and all(s == "" for s in shown[shown.index(""):])
    assert abs(shown.index("") * 0.1 - ui.MESSAGE_S) < 0.25   # gone on time
