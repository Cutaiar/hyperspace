"""A client for a panel built with engine handles and no host: a test of one
page, or a tool's screenshot. `local_client` puts a `Surface` over the
registry and the handles set on the panel, and its `PanelClient` on the panel."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from imgui_bundle import imgui

from hyperspace.surface import ClientsDevice, Surface
from hyperspace.ui_client import PanelClient


def local_client(panel: Any) -> PanelClient:
    """Give `panel` (a `ui.Panel`, or a namespace a page function is handed) a
    client over the registry it holds (`panel.reg`), landing what it sends at
    its next frame."""
    reg = panel.reg
    api = Surface(deck=LocalDeck(panel, reg))
    got = panel.__dict__["client"] = PanelClient(
        api, ClientsDevice(api), lands=True,
        held=_buttons_down)
    return got


def _buttons_down() -> bool:
    """Is a mouse button down in the panel's imgui? None is without a context."""
    return imgui.get_current_context() is not None and any(
        imgui.is_mouse_down(b) for b in (0, 1, 2))


class LocalDeck:
    """The deck a panel's own client lands on: the registry the panel was
    built with (`Panel.reg`); the router (its lanes), Learn, renderer, view,
    sequencer and envelopes its host set on the panel as plain attributes,
    which `ui.Panel` declares none of; and the playlist, the clock, the meta
    controller, the device registry (`HeldDevices` when it holds none), the band
    patches' control, the displays' rows, the pad and the loaded patch the
    panel holds, the hot reloader, stall log, fade
    and desk the SYSTEM page reads, and the render watch the banner reads; no table, so no performer. The media verbs
    and reads reach the panel's media folder and channels, device registry,
    outputs, recorder, audio engine and home; the OUTPUT page's read, its
    render window's overlay; GRAPH's canvas pictures, the panel's two
    `Preview`s."""

    table = None

    def __init__(self, panel: Any, reg: Any):
        self.panel, self.reg = panel, reg

    @property
    def router(self) -> Any:
        return getattr(self.panel, "router", None)

    @property
    def learn(self) -> Any:
        return getattr(self.panel, "learn", None)

    @property
    def playing(self) -> Any:
        return getattr(self.panel, "playing", None)

    @property
    def pad(self) -> Any:
        return getattr(self.panel, "pad", None)

    @property
    def meta(self) -> Any:
        return getattr(self.panel, "meta", None)

    @property
    def devices(self) -> Any:
        got = getattr(self.panel, "devices", None)
        return got if got is not None else HeldDevices(self.panel)

    @property
    def device_list(self) -> Any:
        """The device registry the panel holds, None for none: what GRAPH draws a node per device of."""
        return getattr(self.panel, "devices", None)

    @property
    def control(self) -> Any:
        return getattr(self.panel, "control", None)

    @property
    def displays(self) -> Any:
        return getattr(self.panel, "displays", None)

    @property
    def clock(self) -> Any:
        return getattr(self.panel, "clock", None)

    @property
    def renderer(self) -> Any:
        return getattr(self.panel, "renderer", None)

    @property
    def view(self) -> Any:
        return getattr(self.panel, "view", None)

    @property
    def loaded_patch(self) -> Any:
        return getattr(getattr(self.panel, "library", None), "loaded_patch", None)

    @property
    def media(self) -> Any:
        return getattr(getattr(self.panel, "media", None), "state", None)

    @property
    def folder(self) -> Any:
        return getattr(getattr(self.panel, "media", None), "folder", None)

    @property
    def outputs(self) -> Any:
        return getattr(self.panel, "outputs", None)

    @property
    def recorder(self) -> Any:
        return getattr(self.panel, "recorder", None)

    @property
    def preview(self) -> Any:
        return getattr(self.panel, "preview", None)

    @property
    def monitor(self) -> Any:
        return getattr(self.panel, "monitor", None)

    @property
    def output(self) -> Any:
        return getattr(self.panel, "output", None)

    @property
    def audio(self) -> Any:
        return getattr(self.panel, "audio", None)

    @property
    def home(self) -> Any:
        return getattr(self.panel, "publish_home", None)

    @property
    def seq(self) -> Any:
        return getattr(self.panel, "seq", None)

    @property
    def envs(self) -> Any:
        return getattr(self.panel, "envs", None)

    @property
    def reloader(self) -> Any:
        return getattr(self.panel, "reloader", None)

    @property
    def watchdog(self) -> Any:
        return getattr(self.panel, "watchdog", None)

    @property
    def render_watch(self) -> Any:
        return getattr(self.panel, "render_watch", None)

    @property
    def fade(self) -> Any:
        return getattr(self.panel, "fade", None)

    @property
    def midi(self) -> Any:
        return getattr(self.panel, "midi", None)


class HeldDevices:
    """The devices as a deck over a panel reads them when the panel holds no
    registry: the hands tracker and setup the panel holds now, the tracker under
    the role ``hands``, as `app.main` points the panel at the registry's."""

    def __init__(self, panel: Any):
        self.panel = panel

    @property
    def devices(self) -> list[Any]:
        io = getattr(self.panel, "hands", None)
        return [] if io is None else [SimpleNamespace(kind="hands", role="hands", io=io)]

    @property
    def ctx(self) -> Any:
        return SimpleNamespace(hand_settings=getattr(self.panel, "hand_settings", None))

    def adapter(self, kind: str) -> Any:
        """The adapter of `kind` the panel holds now: its MIDI desk, tracker or pad."""
        return getattr(self.panel, {"midi": "midi", "hands": "hands", "gamepad": "pad"}.get(kind, ""),
                       None)


def with_client(panel: Any) -> Any:
    """`panel` given a client (`local_client`), for a namespace built where it is handed on."""
    local_client(panel)
    return panel
