# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""Every file dialog the panel opens is its own process's (`ui_dialog`), and
what reaches the engine is the path picked, in a command or a read; a file
dropped on an output window is handed to the first panel, which takes it in
as a drop on its own window. Over a stand-in dialog, on the panel's client
(the encoded mode puts each call through the wire's JSON)."""

from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf
from support.audio import fake_sd  # noqa: F401
from support.media_library import FakeFolder, attach
from support.ui_shell import build_rig, page_frame

from hyperspace import ui, ui_browse, ui_client, ui_dialog, ui_media
from hyperspace.library import LOADABLE
from hyperspace.surface import PANEL
from hyperspace.surface.refusal import BUSY, Refusal

FOLDER = "party"
FRAMES = 30         # the frames a drop may take to be asked for, taken and landed


class Dialogs:
    """portable_file_dialogs' face: each dialog asked is recorded, and
    answers at once with `picks` (an open's list, a save's path)."""

    def __init__(self, picks):
        self.picks, self.asked = picks, []

    def _dialog(self, kind, title, at, filters):
        self.asked.append((kind, title, at, tuple(filters)))
        picks = self.picks
        return type("Dialog", (), {"ready": lambda s: True, "result": lambda s: picks})()

    def open_file(self, title, folder, filters):
        return self._dialog("open", title, folder, filters)

    def save_file(self, title, path, filters):
        return self._dialog("save", title, path, filters)


@pytest.fixture()
def dialogs():
    made: list[Dialogs] = []

    def use(picks) -> Dialogs:
        d = Dialogs(picks)
        made.append(d)
        ui_dialog.use(d)
        return d
    yield use
    ui_dialog.use(None)


@pytest.fixture()
def rig(tmp_path):
    with build_rig(tmp_path) as r:
        yield r


def _track(tmp_path):
    sr = 22_050
    path = tmp_path / "tone.wav"
    sf.write(path, np.sin(2 * np.pi * 220 * np.arange(sr) / sr) * 0.5, sr)
    return path


def test_load_track_opens_the_dialog_here_and_sends_the_path(rig, tmp_path, dialogs, fake_sd,
                                                             monkeypatch):
    d = dialogs([str(_track(tmp_path))])
    real = ui.button
    once = iter([True])
    monkeypatch.setattr(ui, "button", lambda label, *a, **k: (
        next(once, False) if label == "Load track" else real(label, *a, **k)))
    page_frame(rig.panel, "audio")                  # opened, answered, ``play_file`` sent
    page_frame(rig.panel, "audio")                  # …and landed
    assert [a[:2] for a in d.asked] == [("open", "Choose a track")]
    said = ui_client.of(rig.panel).audio_source()
    assert said is not None and said["mode"] == "file" and said["label"] == "tone.wav"


def test_add_file_opens_the_dialog_here_and_the_engine_books_the_path(rig, tmp_path, dialogs):
    folder = FakeFolder()
    attach(rig, folder)
    picked = str(tmp_path / "far" / "clip.mp4")
    d = dialogs([picked])
    st = ui_media._state(rig.panel)
    st["dialog"] = rig.panel.open_file_dialog("Add media", ui_media.MEDIA_FILTER)
    for _ in range(FRAMES):                         # its answer taken once the folder is heard
        ui_media._poll_jobs(rig.panel, st)
        ui_client.frame(rig.panel)
        if st["dialog"] is None:
            break
    ui_client.frame(rig.panel)
    assert d.asked == [("open", "Add media", "", tuple(ui_media.MEDIA_FILTER))]
    assert folder.added == [f"file:{picked}"]       # the engine's books, not the panel's


def test_open_loads_the_path_picked_as_the_engine_names_it(rig, dialogs):
    lib = rig.panel.library
    lib.loaded_patch.save_as(f"{FOLDER}/moo")
    lib.loaded_patch.save_as(f"{FOLDER}/other")
    d = dialogs([str(lib.home / "loadable" / FOLDER / "moo.json")])
    ui_browse.open_patches(rig.panel)
    ui_browse.draw(rig.panel)
    ui_client.frame(rig.panel)
    assert d.asked[0][:3] == ("open", ui_browse.TITLE, str(lib.home / "loadable" / FOLDER))
    assert lib.current(LOADABLE) == f"{FOLDER}/moo"


def test_save_to_asks_the_engine_what_is_at_the_place_picked(rig, dialogs):
    """Whether a file is there, and the name a save there takes, are the
    engine's reads (`files` with ``at``): the panel reads no file."""
    lib = rig.panel.library
    lib.loaded_patch.save_as(f"{FOLDER}/moo")
    base = lib.home / "loadable"
    (base / "new era").mkdir()
    said = ui_client.of(rig.panel).files(LOADABLE, at=str(base / "new era" / "opener.json"))
    assert said is not None and said["there"] is False and said["saves_as"] == "new era/opener"
    said = ui_client.of(rig.panel).files(LOADABLE, at=str(base / FOLDER / "moo.json"))
    assert said["there"] is True and said["at"] == f"{FOLDER}/moo"
    assert ui_client.of(rig.panel).files(LOADABLE, at="/elsewhere/x.json")["saves_as"] is None

    d = dialogs(str(base / "new era" / "opener.json"))
    ui_browse.open_save(rig.panel)
    ui_browse.draw(rig.panel)
    ui_client.frame(rig.panel)
    assert d.asked[0][:3] == ("save", ui_browse.SAVE_TITLE, f"{base / FOLDER}/")
    assert lib.current(LOADABLE) == "new era/opener"


def test_split_save_path_keeps_missing_folder_blank_when_trailing_sep(tmp_path):
    missing = tmp_path / "fresh" / "loadable"
    assert not missing.exists()
    assert ui_dialog._split_save_path(f"{missing}/") == (str(missing), "")


def test_mac_save_dialog_opens_expanded_sized_in_list_view_with_blank_name(tmp_path):
    """The macOS save panel configures expanded state, list view, large size,
    no prefilled name when given a folder, and resolves ready()/result()."""
    folder = tmp_path / "loadable"
    folder.mkdir()

    class FakeDefaults:
        def __init__(self):
            self.values = {}
            self.synced = False

        def setBool_forKey_(self, val, key):
            self.values[key] = bool(val)

        def setObject_forKey_(self, val, key):
            self.values[key] = val

        def setInteger_forKey_(self, val, key):
            self.values[key] = int(val)

        def synchronize(self):
            self.synced = True

    std, suite = FakeDefaults(), FakeDefaults()

    class FakeURL:
        def __init__(self, path):
            self._path = path

        def path(self):
            return self._path

    class FakePanel:
        def __init__(self):
            self.message = None
            self.directory = None
            self.name = None
            self.can_create = None
            self.file_types = None
            self.handler = None
            self._url = None

        def setMessage_(self, msg):
            self.message = msg

        def setDirectoryURL_(self, url):
            self.directory = url.path()

        def setNameFieldStringValue_(self, name):
            self.name = name

        def setCanCreateDirectories_(self, flag):
            self.can_create = flag

        def setAllowedFileTypes_(self, exts):
            self.file_types = list(exts)

        def beginWithCompletionHandler_(self, fn):
            self.handler = fn

        def URL(self):
            return self._url

    panel = FakePanel()
    vf_size = type("Size", (), {"width": 1600, "height": 1000})()
    screen = type("Screen", (), {"visibleFrame": lambda self: type("R", (), {"size": vf_size})()})()
    appkit = type("AppKit", (), {
        "NSModalResponseOK": 1,
        "NSScreen": type("NSScreen", (), {"mainScreen": staticmethod(lambda: screen)}),
        "NSSavePanel": type("NSSavePanel", (), {"savePanel": staticmethod(lambda: panel)}),
    })
    ns_defaults = type("NSUserDefaults", (), {
        "standardUserDefaults": staticmethod(lambda: std),
        "alloc": staticmethod(lambda: type("Alloc", (), {"initWithSuiteName_": lambda self, n: suite})()),
    })
    ns_bundle = type("NSBundle", (), {
        "mainBundle": staticmethod(lambda: type("B", (), {"bundleIdentifier": lambda self: None})()),
    })
    foundation = type("Foundation", (), {
        "NSUserDefaults": ns_defaults,
        "NSBundle": ns_bundle,
        "NSURL": type("NSURL", (), {"fileURLWithPath_": staticmethod(FakeURL)}),
    })

    dlg = ui_dialog._MacSaveDialog(appkit, foundation, ui_browse.SAVE_TITLE, str(folder), ui_browse.FILTER)
    assert not dlg.ready()
    for d in (std, suite):
        assert d.synced is True
        assert d.values["NSNavPanelExpandedStateForSaveMode"] is True
        assert d.values["NSNavPanelExpandedStateForSaveMode2"] is True
        assert d.values["NSNavPanelExpandedSizeForSaveMode"] == "{1020, 648}"
        assert d.values["NSNavPanelFileListModeForSaveMode2"] == 2
        assert d.values["NSNavPanelFileLastListModeForSaveModeKey"] == 2
    assert panel.message == ui_browse.SAVE_TITLE
    assert panel.directory == str(folder)
    assert panel.name == ""
    assert panel.can_create is True
    assert panel.file_types == ["json"]

    panel._url = FakeURL(str(folder / "new-patch.json"))
    panel.handler(1)
    assert dlg.ready() and dlg.result() == str(folder / "new-patch.json")


def test_a_file_dropped_on_an_output_window_goes_to_the_first_panels_intake(rig, tmp_path):
    from PIL import Image

    folder = FakeFolder()
    state = attach(rig, folder)
    ui_media._state(rig.panel)["sel"] = "b"
    png = tmp_path / "dropped.png"
    Image.new("RGB", (4, 4)).save(png)
    api = rig.api                                   # the engine's side: its window's drop
    line = api.hello("cli", role=PANEL)             # a panel session that draws no window
    other = api.hello("telephone", role="performer")
    later = api.hello("panel", role=PANEL)          # a second panel window, after the first
    assert api.dropped([str(png)]) is None          # no panel window yet
    api.draws(ui_client.of(rig.panel).me)
    api.draws(later)
    seq = api.events(-1)["seq"]
    to = api.dropped([str(png)])
    assert to == ui_client.of(rig.panel).me.id and to not in (line.id, other.id, later.id)
    said = [e for e in api.events(seq)["events"] if e["kind"] == "dropped"]
    assert len(said) == 1 and said[0]["to"] == to and "paths" not in said[0]   # whose, never what
    assert api.take_dropped(other) == [] and api.take_dropped(later) == [] and api.take_dropped(line) == []
    for _ in range(FRAMES):                         # the event read, taken in as a drop on
        ui_client.frame(rig.panel)                  # its own window, and landed: an ask the
        ui_media.poll_intake(rig.panel)             # engine was too busy for is asked again
        if folder.added:
            break
    ui_client.frame(rig.panel)
    assert state.channels["b"].bin[0] == f"file:{png}" and folder.added == [f"file:{png}"]
    assert ui_client.of(rig.panel).take_dropped() == []


def test_a_file_dropped_on_the_panel_window_is_its_own(rig, tmp_path):
    from PIL import Image

    folder = FakeFolder()
    state = attach(rig, folder)
    ui_media._state(rig.panel)["sel"] = "c"
    png = tmp_path / "mine.png"
    Image.new("RGB", (4, 4)).save(png)
    ui_media.on_drop("panel window", [png])
    for _ in range(FRAMES):                         # taken in once the channels and folder are heard
        ui_media.poll_intake(rig.panel)
        if not ui_media.DROPPED:
            break
        ui_client.frame(rig.panel)
    ui_client.frame(rig.panel)
    assert state.channels["c"].bin[0] == f"file:{png}" and ui_media.DROPPED == []


def test_a_drop_asked_for_while_the_engine_is_busy_is_asked_for_again(rig, tmp_path, monkeypatch):
    png = tmp_path / "dropped.png"
    png.write_bytes(b"")
    client = ui_client.of(rig.panel)
    rig.api.draws(client.me)
    assert rig.api.dropped([str(png)]) == client.me.id
    client.__dict__["dropped"] = True                # what the ``dropped`` event sets
    monkeypatch.setitem(client.api.__dict__, "take_dropped", lambda by: Refusal(BUSY, "busy"))
    assert client.take_dropped() == [] and client.__dict__.get("dropped")
    monkeypatch.delitem(client.api.__dict__, "take_dropped")
    got = client.take_dropped()
    for _ in range(FRAMES):                          # a panel in its own process hears it frames on
        if got:
            break
        client.frame()
        got = client.take_dropped()
    assert got == [str(png)] and not client.__dict__.get("dropped")
