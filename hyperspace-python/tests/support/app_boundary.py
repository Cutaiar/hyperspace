"""Host-boundary test doubles: scripted GLFW state and window systems, the
recording stubs a frame runs over, and the root/slot rigs of the presenter
handover."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from hyperspace import app, devices
from hyperspace.view import SHAPE


class FakeGlfw:
    """The handful of glfw calls Keys and Mouse make, over scripted state."""

    def __init__(self):
        self.keys: set[tuple[str, int]] = set()      # (window, key) that are down
        self.buttons: set[int] = set()
        self.cursor = (0.0, 0.0)
        self.size = (1000, 800)
        self.scroll = None

    def install(self, monkeypatch):
        g = app.glfw
        monkeypatch.setattr(g, "get_key",
                            lambda win, k: g.PRESS if (win, k) in self.keys else g.RELEASE)
        monkeypatch.setattr(g, "get_cursor_pos", lambda win: self.cursor)
        monkeypatch.setattr(g, "get_mouse_button",
                            lambda win, b: g.PRESS if b in self.buttons else g.RELEASE)
        monkeypatch.setattr(g, "get_window_size", lambda win: self.size)
        monkeypatch.setattr(g, "set_scroll_callback",
                            lambda win, cb: setattr(self, "scroll", cb))


@pytest.fixture()
def fake(monkeypatch):
    f = FakeGlfw()
    f.install(monkeypatch)
    return f


def _boom(*_a, **_k):
    raise RuntimeError("boom")


class Stub:
    """Records every method call by name onto a shared log; attributes
    default to the values the frame reads."""

    def __init__(self, name: str, log: list[str], **attrs):
        self._name, self._log = name, log
        self.__dict__.update(attrs)

    def __getattr__(self, method):
        if method.startswith("_"):
            raise AttributeError(method)

        def call(*_a, **_k):
            self._log.append(f"{self._name}.{method}")
            return self.__dict__.get(f"{method}__returns")
        return call

    def __getitem__(self, pid):
        """reg["shape.1.depth4"]: a param stub named by its id, recording its
        relative writes (`nudge`, `scale`) on the same log."""
        return Stub(pid, self._log, base=2.0, lo=1.0, hi=20.0)


def _host(log: list[str], *, pad_on=True, pressed=(), held=(), super_=False, stick=0.0):
    """Every piece of the loop as a recording stub; the gates all open."""
    g = app.glfw
    down = set(pressed)
    keys = Stub("keys", log, panel_chords=())
    keys.pressed = lambda k: k in down and down.discard(k) is None   # an edge, once
    keys.held = lambda k, now: 0.5 if k in held else 0.0
    keys.shift = lambda: False
    keys.super = lambda: super_
    keys.down = lambda *ks: any(k in down for k in ks)
    pad = Stub("pad", log, on=pad_on)
    pad.axis = lambda i: stick
    pad.trigger = lambda i: 0.0
    chain = object()
    audio = Stub("audio", log, chain=chain, on=True)
    reg = Stub("reg", log)
    fired: list[str] = []
    reg.get = lambda pid: SimpleNamespace(fire=lambda: fired.append(pid),
                                          step=lambda a: None, toggle=lambda: None)
    reg.__dict__["fired"] = fired
    renderer = Stub("renderer", log, hands_devices=None)
    # four devices as the registry's shims over recording stubs: the pad,
    # MIDI, the hands, the bridge — each counted open because it holds an
    # adapter
    midi = Stub("midi", log, on=True, error="", last="", bindings=[])
    midi.name = ""
    rig = devices.DeviceRegistry(devices=[
        devices.PadDevice("pad", None, devices.Context(reg=reg), io=pad),   # its steering job's reg
        devices.MidiDevice("apc40", io=midi),
        devices.HandsDevice("leap", io=Stub("hands", log, status="tracking", last="",
                                            source=SimpleNamespace(on=True))),
        # the bridge's sink half reads the table's sink rows:
        # `table.sinks` then `bridge.send_values`, the path a live environment runs
        devices.BridgeDevice(
            "bridge", None,
            devices.Context(table=SimpleNamespace(
                sinks=lambda role: log.append("table.sinks") or [])),
            io=Stub("bridge", log, on=True, error=""), audio=audio)])
    # the pad's hand and the windows', each command logged as the write it is
    hand = rig.devices[0]._hand = SimpleNamespace(bye=lambda: None, on=lambda _deck: SimpleNamespace(
        nudge=lambda *moves: log.extend(f"{p._name}.nudge" for p, _by in moves)))
    # the control API's clients: the registry's last scene-setter
    rig.clients = Stub("clients", log, role="clients", kind="clients", error="")
    h = app.Host(
        reg=reg, view=Stub("view", log, nodes={SHAPE: Stub("shape", log, zoom=1.0, pan=[0.0, 0.0])}),
        control=Stub("control", log),
        audio=audio,
        # the router's sources are what the feeds go to
        router=Stub("router", log, sources=Stub("sources", log)),
        clock=Stub("clock", log), lfos=Stub("lfos", log),
        keys=keys, mouse=Stub("mouse", log), output=Stub("output", log, bg_alpha=0.5, dim=0.4),
        renderer=renderer, stage=app.Stage(), reloader=Stub("reloader", log, runtime_error="x"),
        draw_render=lambda dt: log.append("render.draw"),
        restart=lambda: log.append("restart"), quit=lambda: log.append("quit"),
        devices=rig, dream_io=None, undo=Stub("undo", log), media=Stub("media", log),
        world=Stub("world", log), hand=hand,
    )
    assert g.KEY_ESCAPE  # the fake never touches glfw; the keys are plain ints
    return h


# ARCHITECTURE §2, top to bottom: the scene-setters, the feeds, the pass,
# the draw. The devices poll in the scene-setter slot (the
# registry, in list order — the pad's rows, then MIDI's — and the control
# API's clients after every listed device, so their writes land last), the sources feed
# in the feed slot (the hands feed `hand`, the bridge feeds `ext`), and the
# sinks run after `reg.apply` (`devices.send`). The sticks' steering job is the pad device's own (`gamepad.steer`, in
# its `act`), so it runs right after the pad's rows, before MIDI's. The bridge is two halves — its ports looked for again in its `poll`,
# the ext lanes received and published in the feed slot, the out half a
# sink after `reg.apply` (effective values, no longer a frame behind)
ORDER = [
    "clock.tick", "reloader.poll",
    "keys.begin",                                    # the panel sessions' keys, ahead of every read
    "router.keys",                                   # key rows (and the loop keys)
    "pad.poll", "router.pad",                        # devices.poll: the pad — axis lanes, pad and hat rows
    "router.claimed",                                #   …its sticks no route names, to the base
    "pad.lanes", "router.felt",                      #   …through the pad's feel (motion.py)
    "midi.poll",                                     #   …MIDI — cc and note rows
    "bridge.reconnect",                              #   …the bridge's ports, looked for again
    "clients.poll",                                  #   …the control API's clients, last
    "media.poll",                                    # the media channels follow their slots
    "router.follow_macros",                          # the macros' base subscribers
    "undo.tick",                                     # the bases, compared
    "output.apply",                                  # reads last frame's objects
    "mouse.poll",                                    # relative writers, to the base
    "audio.step", "audio.publish",                   # new lanes, and their names
    "clock.publish",                                 # the clock's, a pulse a beat and one a bar
    "hands.poll",                                    # devices.feed: the hands feed hand
    "bridge.receive", "bridge.publish",              #   …the bridge feeds ext, its labels
    "router.modulate", "reg.apply",                  # the pass (the LFOs step inside it,
                                                     # then one commit
    "table.sinks", "bridge.send_values",             # devices.send: the sinks' rows
    "view.integrate", "shape.reroot",                # the turn; a fractal's view re-rooted
    "world.sync", "world.frame",                     # every node placed, puppets, physics
    "audio.controls",                                # the renderer's bands: the desk's analyzer's
    "render.draw",                                   # the render windows
]


class _HintGlfw:
    """Records window hints and the hints each window was created under."""

    def __init__(self):
        self.hints: dict = {}
        self.created: list[dict] = []

    def window_hint(self, k, v):
        self.hints[k] = v

    def create_window(self, w, h, title, mon, share):
        self.created.append(dict(self.hints))
        return f"win{len(self.created)}"

    def get_primary_monitor(self):
        return None

    def __getattr__(self, name):        # every glfw constant: its own name
        if name.isupper():
            return name
        raise AttributeError(name)


class _PlaceGlfw(_HintGlfw):
    """Two screens (the laptop, then a projector to its right) and windows
    that record the size they were created at and where they were put."""

    def __init__(self, mons=None):
        super().__init__()
        self.mons = mons if mons is not None else {
            "Built-in": (0, 38, 1728, 1041), "Projector": (1728, 0, 1920, 1080)}
        self.size: dict = {}
        self.pos: dict = {}
        self.iconified: set = set()

    def get_monitors(self):
        return list(self.mons)

    def get_monitor_workarea(self, m):
        return self.mons[m]

    def get_monitor_pos(self, m):
        return self.mons[m][:2]

    def get_monitor_name(self, m):
        return m.encode()

    def create_window(self, w, h, title, mon, share):
        win = super().create_window(w, h, title, mon, share)
        self.size[win] = (w, h)
        return win

    def set_window_pos(self, win, x, y):
        self.pos[win] = (x, y)

    def get_window_pos(self, win):
        return self.pos[win]

    def get_window_size(self, win):
        return self.size[win]

    def get_window_attrib(self, win, attr):
        assert attr == "ICONIFIED"
        return int(win in self.iconified)


class _TwinGlfw(_PlaceGlfw):
    """A window system whose two screens have one name: the part after | is
    only this fake's key."""

    def get_monitor_name(self, m):
        return m.split("|")[0].encode()


class _SwapGlfw:
    """The calls `_open_presenters` and `_draw_render` make, logged."""

    def __init__(self, log, sizes=None):
        self.log, self.sizes = log, sizes or {}

    def make_context_current(self, win):
        self.log.append(f"current {win}")

    def swap_interval(self, n):
        self.log.append(f"interval {n}")

    def swap_buffers(self, win):
        self.log.append(f"swap {win}")

    def get_window_size(self, win):
        return self.sizes.get(win, (640, 400))

    def get_framebuffer_size(self, win):
        return self.sizes.get(win, (640, 400))


class _Frame:
    """`Root.frame`, as `_draw_render` touches it."""

    def __init__(self, log):
        self.tex = "frame-tex"
        self.fbo = None
        self.asked: list = []
        self._target = SimpleNamespace(use=lambda: log.append("bind frame"), glo=5)

    def fit(self, size):
        self.asked.append(tuple(size))
        self.fbo = self._target
        return self.fbo


def _rig_root(log, slots=(), glfw=None):
    """The root for these slots, output 1 pacing already (the launch's handover
    done, unlogged), so a frame's log holds only the frame's calls."""
    from hyperspace.pacing import Pacer

    root = app.Root("root", _Frame(log), Pacer(glfw or app.glfw))
    wins = [sl.win for sl in slots if sl.opened and sl.presenter is not None]
    root.pacer.owner = wins[0] if wins else None
    return root


def _rig_slots(*names, presenter=None):
    from hyperspace.outputs import Slot

    out = []
    for k, name in enumerate(names):
        sl = Slot(k + 1, name=name, win=f"w{k + 1}")
        sl.presenter = presenter(sl) if presenter else None
        out.append(sl)
    return out


class _Ctx:
    """The renderer's moderngl context as `_draw_render` touches it: never its
    window's framebuffer, as nothing is drawn on the root's (SC3a)."""

    error = "GL_NO_ERROR"

    def __init__(self, log):
        self.fbo = None
        self.viewport = None


class _Renderer:
    """draw_outputs over the views: a Handoff per presenter view (or a
    raise for output 1's, recorded on its view as the renderer does)."""

    bg_alpha = 1.0

    def __init__(self, log, raise_first=None):
        self.log, self.raise_first, self.calls = log, raise_first, []

    def draw_outputs(self, s, w, h, dpr, views, t_now=None):
        from hyperspace.outputs import Handoff

        self.calls.append(views)
        self.log.append(f"draw {len(views)}")
        for v in views[1:]:
            v.handoff = Handoff(None, (640, 400), (0, 0, *v.size))
        if self.raise_first is not None:
            views[0].error, views[0].exc = "SCENE: boom", self.raise_first


class _Pres:
    def __init__(self, log, name, boom=False, handed=None):
        self.log, self.name, self.boom, self.handed = log, name, boom, handed

    def present(self, ho, size):
        self.log.append(f"present {self.name}")
        if self.handed is not None:
            self.handed.append((ho, size))
        if self.boom:
            raise RuntimeError("lost the context")
