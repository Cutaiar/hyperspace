"""Controls-shell test rig: the headless panel, its fixture and the frame, mouse
and menu drivers the UI tests share."""

from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from imgui_bundle import imgui, implot

from hyperspace import envelope, hands, lfo, routing, surface, tempo, ui, ui_client
from hyperspace import grip as grips
from hyperspace.app import CONTROL_SIZE
from hyperspace.control import Control
from hyperspace.library import Library
from hyperspace.loadable import LoadedPatch
from hyperspace.outputs import Slot
from hyperspace.overlay import Output, register_switches
from hyperspace.params import build_registry
from hyperspace.routing import Bindings, Router
from hyperspace.ui import PAGE_KEYS, PageHistory, Panel, apply_style, load_fonts, panel_w
from hyperspace.view import ViewState
from support.analyzer import engine
from support.local_client import HeldDevices
from support.routing import legacy6_routes
from support.wire import inner, settled


class PanelDeck:
    """The deck the rig's control API lands on: its registry, loaded patch,
    clock, router (and its table), Learn, view, renderer, sequencer and
    envelopes, its own (a test gives the engine a Learn or another router by
    setting it here); the playlist and pad the panel holds now; and
    the meta controller, device registry, band patches' control and displays' rows the
    panel holds, which the app hands the engine (`Surface.meta`, `Surface.devices`,
    `Surface.control`, `Surface.display_rows`), the media folder and
    channels, outputs, recorder, audio and home (`Surface.folder` …), the
    hot reloader, stall log, fade and desk the SYSTEM page reads
    (`Surface.reloader` …), the render watch the banner reads, and GRAPH's
    canvas pictures (`Surface.preview`, `Surface.monitor`)."""

    def __init__(self, panel, reg, loaded_patch, clock, *, router=None, view=None, renderer=None):
        self.panel, self.reg, self.loaded_patch, self.clock = panel, reg, loaded_patch, clock
        self.router, self.view, self.renderer = router, view, renderer
        self.learn = self.seq = self.envs = None

    @property
    def table(self):
        return getattr(self.router, "table", None)

    @property
    def playing(self):
        return getattr(self.panel, "playing", None)

    @property
    def pad(self):
        return getattr(self.panel, "pad", None)

    @property
    def meta(self):
        return getattr(self.panel, "meta", None)

    @property
    def devices(self):
        got = getattr(self.panel, "devices", None)
        return got if got is not None else HeldDevices(self.panel)

    @property
    def device_list(self):
        return getattr(self.panel, "devices", None)

    @property
    def control(self):
        return getattr(self.panel, "control", None)

    @property
    def displays(self):
        return getattr(self.panel, "displays", None)

    @property
    def media(self):
        return getattr(getattr(self.panel, "media", None), "state", None)

    @property
    def folder(self):
        return getattr(getattr(self.panel, "media", None), "folder", None)

    @property
    def outputs(self):
        return getattr(self.panel, "outputs", None)

    @property
    def recorder(self):
        return getattr(self.panel, "recorder", None)

    @property
    def preview(self):
        return getattr(self.panel, "preview", None)

    @property
    def monitor(self):
        return getattr(self.panel, "monitor", None)

    @property
    def output(self):
        return getattr(self.panel, "output", None)

    @property
    def audio(self):
        return getattr(self.panel, "audio", None)

    @property
    def home(self):
        return getattr(self.panel, "publish_home", None)

    @property
    def reloader(self):
        return getattr(self.panel, "reloader", None)

    @property
    def watchdog(self):
        return getattr(self.panel, "watchdog", None)

    @property
    def render_watch(self):
        return getattr(self.panel, "render_watch", None)

    @property
    def fade(self):
        return getattr(self.panel, "fade", None)

    @property
    def midi(self):
        return getattr(self.panel, "midi", None)


def give_client(panel, reg, *, loaded_patch=None, clock=None, control=None, audio=None,
                router=None, view=None, renderer=None):
    """The panel a client of the control API over a `PanelDeck`, as app.main
    makes it; with no frame here to poll the clients' slot, the panel's next
    frame lands what it sent. Returns (the surface, its clients' device)."""
    api = surface.Surface(deck=PanelDeck(panel, reg, loaded_patch, clock, router=router, view=view,
                                         renderer=renderer), audio=audio)
    api.control = control       # the analyzer the desk controls, and the band patches a removal forgets
    clients = surface.ClientsDevice(api)
    panel.client = ui_client.PanelClient(
        api, clients, held=lambda: any(imgui.is_mouse_down(b) for b in (0, 1, 2)), lands=True)
    return api, clients


def answered(panel, got, frames: int = 4):
    """What comes of `got` (the `ui_client.Asked` a page's verb returned)
    once the panel's client has landed it and heard its reply: the client's
    frames run (the clients' slot polled first where no frame of the client
    does) until it is done. Anything else is returned as it is."""
    if not isinstance(got, ui_client.Asked):
        return got
    client = ui_client.of(panel)
    for k in range(frames):
        if got.done:
            break
        if not client.lands:
            client.device.poll(1 / 60, k / 60)
        client.frame()
    assert got.done, "the panel's ask was not answered"
    return got.value


def landed(panel, frames: int = 1) -> None:
    """`frames` of the panel's client: what its pages asked lands, and what
    they do with each reply runs (`answered`, for what no verb returned)."""
    client = ui_client.of(panel)
    for k in range(frames):
        if not client.lands:
            client.device.poll(1 / 60, k / 60)
        client.frame()


def panel_on(meta):
    """A `Panel` with no imgui, its client of a `Surface` over `meta` on the
    meta controller's panel pointer, as `app.main` makes it."""
    panel = Panel.__new__(Panel)
    api = surface.Surface(meta=meta)
    panel.client = ui_client.PanelClient(api, surface.ClientsDevice(api), meta.panel_pointer)
    return panel


def deck_of(panel):
    """The deck `panel`'s client lands on: the rig's `PanelDeck`, or the deck
    a host handed the engine. Read through the engine's own session: a panel
    in a process of its own holds only its id, never the pointer."""
    client = ui_client.of(panel)
    api = inner(client.api)
    return api.deck_of(api.clients.get(client.me.id, client.me))


class FakeLeap:
    """A tracker that sees no hands: enough for the HANDS page to draw every
    part of itself (status, switches, box, axes, editor)."""

    status = "tracking"
    on = True

    def latest(self):
        return 0, 0.0, {}

    def close(self):
        pass


# the narrowest control window that opens the panel at ui.PANEL_W (the
# default before the 4:3 split): the small desk, glyphs only, beside it
NARROW_CONTROL = (960, 900)


@contextmanager
def build_rig(tmp_path, renderer=None, audio=None):
    """The panel with everything app.py gives it, on a headless imgui
    context. With a `renderer` the registry's `fx.*` are its
    own states and the panel draws over it, as in the app. With an `audio`
    engine (audio.AudioEngine) the panel's audio is it, its analyzer devices'
    params declared; else a stand-in with the main analyzer alone."""
    ctx = imgui.create_context()
    pctx = implot.create_context()      # the spectrogram plots (ui_spectrogram.py)
    io = imgui.get_io()
    io.set_ini_filename("")             # no imgui.ini: a layout left in the cwd moves the panel
    io.display_size = imgui.ImVec2(820, 820)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    apply_style()
    load_fonts()
    if audio is None:
        audio, _ = engine()
    lst = audio.controls()
    chain = lst.chain if lst is not None else None
    control = Control(audio)
    view = ViewState()
    lib = Library(tmp_path, period=0.0)
    live = {} if renderer is None else {"fx": renderer.fx.state}
    reg = build_registry(view, control, audio, lib.meta_state, **live)
    # the rig has everything app.py gives the panel, so every page is
    # measured full: a hands setup over a tracker that sees no hands, an
    # Output, the factory table in a Router, the clock and the LFOs
    settings = hands.HandSettings.from_config({})
    hands.register(reg, settings)
    grips.register(reg, grips.GripState())  # the HANDS page's grip section
    hands_io = hands.HandsIO(settings, {"out": ""}, source=FakeLeap(), clock=lambda: 0.0)
    clock, lfos = tempo.Clock(now=lambda: 0.0), lfo.LFOs()   # the head's tempo, the LFO nodes
    tempo.register(reg, clock)
    lfo.register(reg, lfos, clock)
    output = Output(None, None)
    output.register(reg)
    # four render outputs, the most the config allows: the
    # OUTPUT page measured full, each with its switches and its own dim
    slots = [Slot(k + 1, name=nm, win=f"w{k + 1}")
             for k, nm in enumerate(("glass", "projector", "wall", "floor"))]
    slots[0].size = (1920, 1080)
    register_switches(reg, slots)
    # the table before attach, as app.main reads it: the desk's meta controller
    # param (`desk.slew`) is the table's and exists when the meta controller's values land
    table = Bindings.factory(path=tmp_path / "desk.json")
    routing.register_desk(reg, table)
    lib.attach(reg)
    panel = Panel(control, audio, bank=lib.meta_state, registry=reg, library=lib)
    # the launch defaults (GRAPH, no desk) asserted once, by
    # test_controls_fills_the_window_or_sits_right_of_the_column; the rig keeps the
    # desk up
    panel.desk, panel.page = True, PAGE_KEYS.index("graph")
    # the canvas at its start zoom and corner, as the canvas tests were measured;
    # the fit on open and on a load has its own (tests/graph/test_editor_canvas.py)
    panel.graph_fit = False
    panel.history = PageHistory(panel.page)
    panel.clock = clock
    panel.hands, panel.hand_settings = hands_io, settings
    panel.output = output
    panel.outputs = slots
    router = Router(reg, table)
    envs = envelope.Envelopes()                 # the envelope bank, as a deck steps it
    envelope.register(reg, envs, clock)
    router.use_bank(envs, clock)
    router.table.set_routes(legacy6_routes())   # a house preset's performer rows
    loaded_patch = LoadedPatch(lib, reg, router)  # the bank and the preset strip, as app.py builds them
    # nothing landed is the empty frame (every output black); the
    # app always lands its startup loadable patch — here today's frame and
    # the one channel a startup patch has, as one would
    import frame_runs

    from hyperspace import graph as G

    today = G.with_channels(G.read_graph(frame_runs.section()), "a")
    loaded_patch.graph.land(today, today.to_json())
    api, clients = give_client(panel, reg, loaded_patch=loaded_patch, clock=clock, control=control,
                               audio=audio, router=router, view=view, renderer=renderer)
    r = SimpleNamespace(panel=panel, lib=lib, reg=reg, view=view, chain=chain, router=router,
                        slots=slots, clock=clock, lfos=lfos, envs=envs, loaded_patch=loaded_patch,
                        api=api, clients=clients, deck=api.deck, renderer=renderer)
    try:
        yield r
    finally:
        panel.close()                   # the GRAPH page's node editor context, if drawn
        implot.destroy_context(pctx)
        imgui.destroy_context(ctx)


SHAPE_BODY = "shape"     # `frame`'s and `page_frame`'s word for the shape's panel (`ui_shape`)
PATTERN_BODY = "pattern"  # …and for the faces pattern's panel (`ui_pattern`)
INSTANCES_BODY = "instances"  # …and for the instancing node's (`ui_instances`)


@pytest.fixture()
def rig(tmp_path):
    with build_rig(tmp_path) as r:
        yield r


def frame(panel, page=None):
    """One frame of the whole panel, the pane on `page` (a `PAGE_KEYS` name) or, for
    `SHAPE_BODY`, on the shape's panel (`shape_frame`), for `PATTERN_BODY` on
    the faces pattern's (`pattern_frame`), for `INSTANCES_BODY` on the
    instancing node's (`instances_frame`)."""
    if page == SHAPE_BODY:
        shape_frame(panel)
        return
    if page == PATTERN_BODY:
        pattern_frame(panel)
        return
    if page == INSTANCES_BODY:
        instances_frame(panel)
        return
    if page is not None:
        panel.go_page(PAGE_KEYS.index(page))
        panel.__dict__.pop("_body_frames", None)    # the real route again (`_mouse`)

    def draw() -> None:
        imgui.new_frame()
        panel.draw(1 / 60, 60.0)
        imgui.end_frame()
    settled(panel, draw)


SHAPE_NODE = "render:shape.1"
PATTERN_NODE = "render:pattern.1"
INSTANCES = "instances.1"
INSTANCES_NODE = f"render:{INSTANCES}"


def _selected_frame(panel, node: str) -> None:
    """One frame of `node`'s side panel: the node selected on the canvas and
    the pane on the selection. Selecting it takes a frame of its own the
    first time."""
    for _ in range(3):
        if getattr(panel, "graph_selected", None) == node:
            break
        panel.select_graph_node(node)
        frame(panel, "graph")
    frame(panel, "graph")


def shape_frame(panel):
    """One frame of the shape's panel (`ui_shape`)."""
    _selected_frame(panel, SHAPE_NODE)


def pattern_frame(panel):
    """One frame of the faces pattern's panel (`ui_pattern`): the rig's
    frame holds the pattern node (`pattern.1 → shape.1.faces`)."""
    _selected_frame(panel, PATTERN_NODE)


def with_instances(loaded_patch) -> None:
    """The loaded patch's frame with an instancing node, `INSTANCES`, between
    the shape and the scene (as the tool puts one), landed (no undo step):
    the deck then holds its `instances.1.*` params and the canvas its node."""
    import frame_runs

    from hyperspace import graph as G

    gs = loaded_patch.graph
    doc = gs.spec.to_json()
    spec = G.read_graph(frame_runs.instanced(doc))
    gs.land(spec, spec.to_json())


def instances_frame(panel):
    """One frame of the instancing node's panel (`ui_instances`): the rig's
    frame holds it between the shape and the scene (`build_rig`)."""
    _selected_frame(panel, INSTANCES_NODE)


def head_menu(panel, key="graph.canvas"):
    """One of GRAPH's head menus ("graph.canvas"),
    opened as a click on its chip opens it: one frame with the chip pressed."""
    real = ui.chip, ui.lit_chip

    def pressed(fn):
        return lambda label, *a, **k: fn(label, *a, **k) or label.endswith("##" + key)
    ui.chip, ui.lit_chip = map(pressed, real)
    try:
        frame(panel, "graph")
    finally:
        ui.chip, ui.lit_chip = real


class _Menus(list):
    """What `graph_menus` hands back: the labels of every row that opened,
    and `pick`, the prefix of the row to click — settable, so one test can
    arm another click part way through (`.clear()` and a new `.pick`)."""

    pick: str | None = None


def graph_menus(monkeypatch, pick=None, once=True):
    """Stand in for the graph's menu drawing, and report what opened.

    GRAPH's right-click menus are DESCRIBED and then drawn by one of two
    renderers (`hyperspace/ui_menu.py`), so a test no longer learns what a
    menu holds by intercepting `imgui.menu_item_simple` — it reads the rows.
    This patches `ui_graph._popup`, which is where a menu is built, and:

      * records every row's label, in order, in the list it returns;
      * clicks the first row whose label starts with `pick` — once, unless
        `once` is off, because `_popup` runs on every frame the menu is up
        and a click that repeats every frame is not a click.

    Only a menu ImGui actually has open is built, exactly as `_popup`
    itself does it, so a test still has to perform the right-click.
    """
    from hyperspace import ui_graph, ui_menu
    seen = _Menus()
    seen.pick = pick

    def popup(panel, key, build, at=None):
        # begun and ended as the imgui renderer does, so ImGui's popup
        # lifecycle is the real one: a pick CLOSES the panel, which is what
        # the gesture tests then assert about Escape and the canvas.
        if not imgui.begin_popup(key):
            return None
        m = ui_menu.Menu(key)
        build(m)
        seen.extend(m.labels())
        row = m.starting(seen.pick) if seen.pick is not None else None
        if row is not None:
            if once:
                seen.pick = None
            m.pick(row.id)
            imgui.close_current_popup()
        imgui.end_popup()
        return row.id if row is not None else None

    monkeypatch.setattr(ui_graph, "_popup", popup)
    return seen


def page_frame(panel, page=None):
    """One frame of a section's body alone, in a window the size the page
    was: a body's own layout and widgets are tested so. The real route — GRAPH, the pane, `ui.page`
    focusing a section — is `frame` (tests/panel/test_side_pane.py). `page` `SHAPE_BODY`: the
    shape's panel's sections (`ui_shape.draw`), the real route to which is `shape_frame`;
    `PATTERN_BODY`: the faces pattern's (`ui_pattern.draw`, `pattern_frame`);
    `INSTANCES_BODY`: the instancing node's (`ui_instances.draw`,
    `instances_frame`). The panel's client has its frame first, as in the
    panel's own: what the page sent in the frame before lands."""
    panel._body_frames = True           # `_mouse`'s frames are these from now on
    if page is None and panel.__dict__.get("_node_body"):
        page = panel._node_body         # no page named: the body drawn last
    panel._node_body = page if page in (SHAPE_BODY, PATTERN_BODY, INSTANCES_BODY) else None
    if page == SHAPE_BODY:
        from hyperspace import ui_shape
        body = lambda dt: ui_shape.draw(panel, "shape.1", (), getattr(deck_of(panel).view, "dive", None))
    elif page == PATTERN_BODY:
        from hyperspace import ui_pattern
        body = lambda dt: ui_pattern.draw(panel, "pattern.1", ())
    elif page == INSTANCES_BODY:
        from hyperspace import ui_instances
        body = lambda dt: ui_instances.draw(panel, INSTANCES, (), "shape.1")
    else:
        if page is not None:
            panel.go_page(PAGE_KEYS.index(page))
        body = getattr(panel, f"_page_{PAGE_KEYS[panel.page]}")
    io = imgui.get_io()
    size = (io.display_size.x, io.display_size.y)

    def draw() -> None:
        imgui.new_frame()
        ui_client.frame(panel)          # first, as `Panel._draw` runs it: what was sent lands
        panel._fine_frame()
        panel.ghosts = 0
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(panel_w(size), size[1]))
        imgui.begin("CONTROLS")
        if imgui.begin_child("##page", imgui.ImVec2(0, -imgui.get_frame_height_with_spacing())):
            body(1 / 60)
        imgui.end_child()
        imgui.end()
        imgui.end_frame()
    settled(panel, draw)


def _drawn(monkeypatch) -> list[str]:
    """Every string the page code hands imgui's text calls, in order (every
    ui module shares the one imgui module, so patching it once is enough)."""
    drawn: list[str] = []
    colored, disabled, wrapped = imgui.text_colored, imgui.text_disabled, imgui.text_wrapped
    monkeypatch.setattr(imgui, "text_colored", lambda col, s: (drawn.append(s), colored(col, s)))
    monkeypatch.setattr(imgui, "text_disabled", lambda s: (drawn.append(s), disabled(s)))
    monkeypatch.setattr(imgui, "text_wrapped", lambda s: (drawn.append(s), wrapped(s)))
    return drawn


def _learn_over(rig):
    from hyperspace.learn import Learn

    rig.deck.learn = Learn(rig.reg, rig.router.table, lane=rig.router.lane)
    return rig.deck.learn


def _mouse(panel, x, y, button=None, down=False):
    """One frame with the mouse at (x, y), a button going down or up."""
    io = imgui.get_io()
    io.add_mouse_pos_event(x, y)
    if button is not None:
        io.add_mouse_button_event(button, down)
    _again(panel)


def _again(panel):
    """One more frame the way the test has been drawing: the real route, or
    the section's body alone since a `page_frame`."""
    (page_frame if panel.__dict__.get("_body_frames") else frame)(panel)


def _click(panel, rect, button=0):
    x, y = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    _mouse(panel, x, y)
    _mouse(panel, x, y, button, True)
    _mouse(panel, x, y, button, False)
    _again(panel)


def _control(glyph: str):
    from hyperspace import apc40

    return next(c for c in apc40.LAYOUT if c.glyph == glyph)


def _output_page(rig, monkeypatch, page="output", body=False) -> tuple[list[str], list[tuple]]:
    """Every text and checkbox label the section (and GRAPH and the status line,
    but with `body`) draws, and each closed combo's words ("shows:"
    is a picture combo), and each item's right edge against its
    window's, at the control size."""
    import hyperspace.ui as ui_mod

    drawn: list[str] = []
    edges: list[tuple] = []
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)

    def rec(s):
        drawn.append(s)
        edges.append((s, imgui.get_item_rect_max().x,
                      imgui.get_window_pos().x + imgui.get_window_width()))

    real = {n: getattr(imgui, n) for n in ("text", "text_colored", "text_disabled", "checkbox",
                                           "begin_combo")}
    with monkeypatch.context() as m:
        m.setattr(ui_mod.imgui, "begin_combo",
                  lambda label, preview, *a: (real["begin_combo"](label, preview, *a),
                                              rec(preview))[0])
        m.setattr(ui_mod.imgui, "text", lambda s: (real["text"](s), rec(s))[0])
        m.setattr(ui_mod.imgui, "text_colored",
                  lambda c, s: (real["text_colored"](c, s), rec(s))[0])
        m.setattr(ui_mod.imgui, "text_disabled", lambda s: (real["text_disabled"](s), rec(s))[0])
        m.setattr(ui_mod.imgui, "checkbox",
                  lambda label, v: (real["checkbox"](label, v), rec(label.split("##")[0]))[0])
        # on the kit a check with no param is an invisible_button with the
        # check's own label (ui_fields.check): its words are the label's too
        real_ib = imgui.invisible_button

        def ib(label, *a, **k):
            out = real_ib(label, *a, **k)
            words = label.split("##")[0]
            if words and label.startswith(words + "##") and ui_mod.ui_kit.ready() \
                    and label.split("##", 1)[1].startswith(("through.", "display.")):
                rec(words)
            return out
        m.setattr(ui_mod.imgui, "invisible_button", ib)
        for _ in range(3):
            drawn.clear()
            edges.clear()
            (page_frame if body else frame)(rig.panel, page)
    return drawn, list(edges)


def menu(panel, monkeypatch, pid: str, page: str, click: str | None = None
         ) -> tuple[list[str], list[str]]:
    """One frame of `page` with the context menu of `pid` open: (the lines
    of text it draws, its clickable items), those of the last frame drawn
    where the page is drawn again for a read on its way (`settled`). A submenu is listed as
    "Unbind ▸" and its items as "Unbind/both"; every submenu is opened.
    `click` names the one item that reports a click. Nothing here has a
    mouse: the popup's `begin` is answered for it, so its contents draw
    into the page's own window."""
    if page == SHAPE_BODY:
        shape_frame(panel)          # selected first: the menu's frame is one frame
    elif page == PATTERN_BODY:
        pattern_frame(panel)
    elif page == INSTANCES_BODY:
        instances_frame(panel)
    lines: list[str] = []
    items: list[str] = []
    st = {"open": False, "path": []}
    real = {n: getattr(imgui, n) for n in (
        "new_frame", "begin_popup_context_item", "end_popup", "menu_item_simple", "begin_menu",
        "end_menu", "text", "text_disabled", "text_colored")}

    def new_frame():
        lines.clear()
        items.clear()
        real["new_frame"]()

    def begin_ctx(str_id=None, *a, **k):
        if str_id == f"##ctx.{pid}" and not st["open"]:
            st["open"] = True
            return True
        return False

    def end_popup():
        if st["open"]:
            st["open"] = False
        else:
            real["end_popup"]()

    def item(label, *a, **k):
        if not st["open"]:
            return real["menu_item_simple"](label, *a, **k)
        name = "/".join([*st["path"], label])
        items.append(name)
        return name == click

    def begin_menu(label, *a, **k):
        if not st["open"]:
            return real["begin_menu"](label, *a, **k)
        items.append("/".join([*st["path"], label]) + " ▸")
        st["path"].append(label)
        return True

    def end_menu():
        if st["open"]:
            st["path"].pop()
        else:
            real["end_menu"]()

    def text(name):
        def draw(*a):
            if st["open"]:
                lines.append(a[-1])
            return real[name](*a)
        return draw

    with monkeypatch.context() as m:
        m.setattr(imgui, "new_frame", new_frame)
        m.setattr(imgui, "begin_popup_context_item", begin_ctx)
        m.setattr(imgui, "end_popup", end_popup)
        m.setattr(imgui, "menu_item_simple", item)
        m.setattr(imgui, "begin_menu", begin_menu)
        m.setattr(imgui, "end_menu", end_menu)
        for name in ("text", "text_disabled", "text_colored"):
            m.setattr(imgui, name, text(name))
        frame(panel, page)
    if click is not None:
        ui_client.frame(panel)          # what the click sent lands, as in the next frame's slot
    return lines, items
