"""GRAPH's patch card: open opens the library's patch folder and loads a pick onto the deck off air;
duplicate writes a new patch beside the loaded one; save as never writes over a file, and save to
replaces the patch whose file the dialog asked to replace; new starts a blank patch and save writes
the deck back over its own file."""

from __future__ import annotations

import itertools
from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from support.save_live import _graph
from support.ui_shell import build_rig, rig  # noqa: F401 — the headless panel fixture
from support.wire import heard

from hyperspace import loadable, ui_client, ui_graph, ui_loadable
from hyperspace.library import LOADABLE

FOLDER = "4-install-nov/distort"


def _stand_in_meta(r):
    """Enough of a meta controller for GRAPH's patch card: the panel on deck 1, on air."""
    one, two = NS(name="deck 1"), NS(name="deck 2")
    m = NS(decks=(one, two), panel=one, on_air=one, timed=None, moved=[],
           deck_name=lambda deck: deck.name, playing=None, bars_copy=lambda: None)
    m.words = lambda deck: f"{deck.name} · {'on air' if deck is m.on_air else 'off air'}"
    m.point_panel = m.moved.append
    return m


def _values(reg) -> dict:
    """What a loadable patch holds of the registry: its part of the split."""
    return reg.snapshot(part="patch")


def _naming(r):
    return ui_loadable._state(r.panel).get("naming")


def _strip_heard(r) -> None:
    """The loaded patch as the strip reads it every frame, its answer in: a
    save the person presses on a drawn panel finds it so."""
    client = ui_client.of(r.panel)
    heard(client, lambda: client.library(LOADABLE, dirty=False))


def _duplicated(r) -> str | None:
    """One press of duplicate, landed: the name the chip shows, or None."""
    ui_loadable._state(r.panel).pop("saved", None)
    assert ui_loadable.duplicate(r.panel)
    ui_client.frame(r.panel)                        # the press lands in the next frame
    said = ui_loadable._state(r.panel).get("saved")
    return said[0] if said else None


def test_a_picked_patch_loads_off_air_by_the_pads_road(rig):  # noqa: F811
    """`DeckMetaState.load_named`: the deck `row_load` names, refused (said) while the fader is
    between its ends."""
    from hyperspace.library import DeckMetaState

    said, loaded = [], []
    deck = NS(current=None)

    def load(name):
        loaded.append(name)
        deck.current = name
    deck.load = load
    target = NS(_loader=lambda: deck, lib=NS(error=""))
    inst = DeckMetaState.__new__(DeckMetaState)
    object.__setattr__(inst, "lib", NS(say=lambda **k: said.append(k)))
    object.__setattr__(inst, "meta", NS(
        row_load=lambda: (target, None), loaded_words=lambda n: f"{n} loaded off air"))
    target.lib.say = lambda **k: said.append(k)
    assert inst.load_named("TRIP") == "TRIP" and loaded == ["TRIP"]
    assert said[-1] == {"status": "TRIP loaded off air"}
    object.__setattr__(inst, "meta", NS(row_load=lambda: (None, "between its ends")))
    assert inst.load_named("WAKE") is None and loaded == ["TRIP"]
    assert "between its ends" in said[-1]["warning"]


# ---- duplicate ----


def _one_click(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))
        assert ui_loadable.DUPLICATE_ID in d.rects                   # on open's card
        load, pad = d.rects["graph.load"], d.rects[ui_loadable.SAVE_ID]
        assert load[1] >= pad[3] and load[0] - pad[0] < ui_graph.PATCH_W   # open, the row under
        r.reg["shape.1.bright"].set(0.37)
        want = _values(r.reg)
        files = set((lib.home / "loadable").rglob("*.json"))

        d.run(d.click(ui_loadable.DUPLICATE_ID, frames=2))

        made = set((lib.home / "loadable").rglob("*.json")) - files
        assert len(made) == 1
        new = made.pop()
        assert new.parent == lib.home / "loadable" / FOLDER          # the loaded one's folder
        assert lib.current(LOADABLE) == f"{FOLDER}/moo 2"
        assert ui_loadable.saved_words(r.panel) == "saved moo 2"     # the name, for a moment
        d.run(d.wait(1))
        assert ui_loadable._state(r.panel)["save"][ui_loadable.PAD_KEY] == ("SAVED", False)
        assert ui_loadable.saved_words(
            r.panel, imgui.get_time() + ui_loadable.SAVED_S) is None
        # loads back equal: move away, load it, every saved value as it was
        r.reg["shape.1.bright"].set(0.9)
        lib.load(LOADABLE, f"{FOLDER}/moo 2")
        assert _values(r.reg) == want


def _second_click(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))
        first = _duplicated(r)
        moo = (lib.home / "loadable" / FOLDER / "moo.json").read_text()
        second = _duplicated(r)
        assert (first, second) == (f"{FOLDER}/moo 2", f"{FOLDER}/moo 3")
        assert (lib.home / "loadable" / FOLDER / "moo.json").read_text() == moo
        assert len(list((lib.home / "loadable" / FOLDER).glob("*.json"))) == 3


def _nothing_loaded(tmp_path, monkeypatch):
    """The library's top level, ``PATCH <n>``."""
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        assert lib.current(LOADABLE) is None
        _strip_heard(r)
        name = _duplicated(r)
        assert name is not None and "/" not in name and name.startswith("PATCH ")
        assert lib.path_of(LOADABLE, name).parent == lib.home / "loadable"


def _dialog(tmp_path, monkeypatch):
    """The Mac's dialog is asked on the loaded patch's folder with no prefilled
    name; its answer saves there."""
    from hyperspace import ui_browse, ui_dialog
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        asked = {}

        class Dialog:
            def __init__(self, title, default_path, filters):
                asked["at"] = default_path

            def ready(self):
                return True

            def result(self):
                return str(lib.home / "loadable" / FOLDER / "picked.json")

        ui_dialog.use(type("StandIn", (), {"save_file": staticmethod(Dialog)})())
        try:
            _strip_heard(r)
            ui_browse.open_save(r.panel)
            assert asked["at"] == f"{lib.home / 'loadable' / FOLDER}/"
            assert ui_browse.is_saving(r.panel) and not ui_browse.is_loading(r.panel)
            ui_browse.draw(r.panel)
            assert not ui_browse.is_open(r.panel)
            ui_client.frame(r.panel)                    # the save lands in the next frame
            assert lib.current(LOADABLE) == f"{FOLDER}/picked"
        finally:
            ui_dialog.use(None)


DUPLICATE_CASES = {
    "one click saves a new patch that loads back equal": _one_click,
    "a second click never overwrites": _second_click,
    "nothing loaded saves at the top": _nothing_loaded,
    "the dialog opens on the loaded folder": _dialog,
}


@pytest.mark.parametrize("case", sorted(DUPLICATE_CASES))
def test_duplicate_writes_a_new_patch_beside_the_loaded_one(tmp_path, monkeypatch, case):
    DUPLICATE_CASES[case](tmp_path, monkeypatch)


# ---- save as, save to ----


def _pad_and_rail(tmp_path, monkeypatch):
    """Save is the pad; the ways to a new file are stacked down its right, smaller."""
    with build_rig(tmp_path) as r:
        r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))
        pad = d.rect(ui_loadable.SAVE_ID)
        rail = [d.rect(k) for k in (ui_loadable.SAVE_AS_ID, ui_loadable.SAVE_TO_ID,
                                    ui_loadable.DUPLICATE_ID)]
        assert all(c[0] > pad[2] for c in rail)                  # right of the pad
        assert all(a[3] <= b[1] for a, b in itertools.pairwise(rail))  # one under the other
        assert rail[0][1] >= pad[1] - 1 and rail[-1][3] <= pad[3] + 1   # within its height
        area = lambda c: (c[2] - c[0]) * (c[3] - c[1])
        assert area(pad) > sum(area(c) for c in rail)            # the pad is the block's weight


def _typed_name(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2), d.click(ui_loadable.SAVE_AS_ID, frames=2), d.wait(2))
        assert _naming(r) == ui_loadable.NAMING
        assert lib.meta_state.next_save_name() == f"{FOLDER}/moo 2"
        assert ui_loadable._state(r.panel)["buf"] == "moo 2"     # one press's name, to type over
        r.reg["shape.1.bright"].set(0.41)
        want = _values(r.reg)
        d.run(d.type("closing look"), d.key(imgui.Key.enter), d.wait(2))
        assert _naming(r) is None
        assert lib.current(LOADABLE) == f"{FOLDER}/closing look"
        assert lib.path_of(LOADABLE, f"{FOLDER}/closing look").parent \
            == lib.home / "loadable" / FOLDER
        assert f"{FOLDER}/closing look" in lib.meta_state.bank               # it took a pad
        assert ui_loadable.saved_words(r.panel) == "saved closing look"
        r.reg["shape.1.bright"].set(0.9)
        lib.load(LOADABLE, f"{FOLDER}/closing look")
        assert _values(r.reg) == want


def _taken_name(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        moo = (lib.home / "loadable" / FOLDER / "moo.json").read_text()
        r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))
        ui_loadable.begin_save_as(r.panel)
        d.run(d.wait(2), d.key(imgui.Key.a, d.ctrl), d.type("MOO"), d.key(imgui.Key.enter),
              d.wait(2))
        assert _naming(r) == ui_loadable.NAMING                  # still open, to type another
        assert "already" in lib.warning
        assert (lib.home / "loadable" / FOLDER / "moo.json").read_text() == moo
        assert lib.current(LOADABLE) == f"{FOLDER}/moo"
        d.run(d.key(imgui.Key.escape), d.wait(2))
        assert _naming(r) is None


def _location_names(tmp_path, monkeypatch):
    from hyperspace import ui_browse
    from hyperspace.surface.library import save_name
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        base = lib.home / "loadable"
        assert save_name(base, base / "top.json") == "top"
        assert save_name(
            base, base / "party" / "deep" / "Last One.json") == "party/deep/Last One"
        assert save_name(base, base / "plain") == "plain"          # no suffix typed
        assert save_name(base, tmp_path / "Desktop" / "x.json") is None
        assert save_name(base, base.parent / "installs" / "x.json") is None
        # a new folder made in the dialog: saved there, loaded, on a pad
        (base / "new era").mkdir(parents=True)
        _strip_heard(r)
        assert ui_browse.save_at(r.panel, base / "new era" / "opener.json") == "new era/opener"
        ui_client.frame(r.panel)                    # the save lands in the next frame
        assert lib.current(LOADABLE) == "new era/opener"
        assert lib.path_of(LOADABLE, "new era/opener").parent == base / "new era"
        assert "new era/opener" in lib.meta_state.bank


def _location_refused(tmp_path, monkeypatch):
    from hyperspace import ui_browse
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as("moo")
        before = set(tmp_path.rglob("*.json"))
        assert ui_browse.save_at(r.panel, tmp_path / "Desktop" / "x.json") is None
        assert "patches folder" in ui_client.of(r.panel).warning
        assert set(tmp_path.rglob("*.json")) == before


def _location_replaces(tmp_path, monkeypatch):
    """A file already there is the one the dialog asked to replace: the deck is
    written over that patch and its old text is kept in the trash."""
    from hyperspace import ui_browse
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as("moo")
        lib.loaded_patch.save_as("other")           # the one loaded is not "moo"
        moo = lib.path_of(LOADABLE, "moo")
        was = moo.read_text()
        r.reg["shape.1.bright"].set(0.37)              # something to write over it
        assert ui_browse.save_at(r.panel, moo) == "moo"
        ui_client.frame(r.panel)                    # the save lands in the next frame
        assert moo.read_text() != was
        assert any(item.name == "moo" for item in lib.trash())


def _location_replaces_the_file_picked(tmp_path, monkeypatch):
    """The file the dialog asked to replace is the one written, and it keeps the
    name it was listed by: a stem is no name (`Library.path_of` answers a name
    inside a file before a file stem), so the pick is mapped by `Library.name_at`
    and every pad and startup entry naming it still loads it."""
    from hyperspace import ui_browse
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        base = lib.home / "loadable"
        # one patch named "last-one" in a file of another stem…
        lib.poll(1e9)
        lib.loaded_patch.save_as("last-one")
        (base / "last-one.json").rename(base / "other.json")
        lib.poll(2e9)
        # …and another whose own stem is "last-one"
        lib.loaded_patch.save_as("Last One")
        picked, bystander = base / "last-one.json", base / "other.json"
        assert picked.exists() and lib.name_at(picked) == "Last One"
        assert lib.name_at(bystander) == "last-one"
        safe = bystander.read_text()

        r.reg["shape.1.bright"].set(0.37)
        assert ui_browse.save_at(r.panel, picked) == "Last One"
        ui_client.frame(r.panel)

        assert bystander.read_text() == safe        # not the file the dialog asked about
        assert lib.name_at(picked) == "Last One"    # its name, so a pad still finds it
        assert any(item.name == "Last One" for item in lib.trash())


def _location_replaces_a_link_not_its_target(tmp_path, monkeypatch):
    """A symlink beside the patch it points at: the file the dialog asked about is
    the one replaced. `Library.name_at` answers an exact path before a resolved
    one, so which of the two the index lists first cannot decide the write."""
    from hyperspace import ui_browse
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        base = lib.home / "loadable"
        lib.poll(1e9)
        lib.loaded_patch.save_as("A")
        target = base / "a.json"
        link = base / "b.json"
        link.symlink_to(target)
        lib.poll(2e9)
        assert lib.name_at(link) == "b" and lib.name_at(target) == "A"

        r.reg["shape.1.bright"].set(0.37)
        assert ui_browse.save_at(r.panel, link) == "b"
        ui_client.frame(r.panel)
        assert not link.is_symlink()                # written as a patch of its own
        assert lib.name_at(target) == "A"           # the target is untouched


OVER_CASES = {
    "save is the pad and the ways to a new file its rail": _pad_and_rail,
    "a typed name lands in the loaded folder": _typed_name,
    "a taken name is refused and the box stays open": _taken_name,
    "a location is named from the folder and file picked": _location_names,
    "a location outside the library writes nothing": _location_refused,
    "a location already there replaces that patch": _location_replaces,
    "a replace writes the file picked, by its own name": _location_replaces_the_file_picked,
    "a replace writes a link, not what it points at": _location_replaces_a_link_not_its_target,
}


@pytest.mark.parametrize("case", sorted(OVER_CASES))
def test_save_as_and_save_to(tmp_path, monkeypatch, case):
    OVER_CASES[case](tmp_path, monkeypatch)


# ---- ⌘O ----


def _chord_opens(tmp_path, monkeypatch):
    """⌘O (or Ctrl+O) asks what the chip asks: the dialog on the patch's folder,
    and its pick loads off air."""
    from imgui_bundle import portable_file_dialogs as pfd

    from hyperspace import ui_browse
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        lib.loaded_patch.save_as(f"{FOLDER}/other")
        asked = []

        class Dialog:
            def __init__(self, title, default_path, filters):
                asked.append(default_path)

            def ready(self):
                return bool(asked)

            def result(self):
                return [str(lib.home / "loadable" / FOLDER / "moo.json")]

        monkeypatch.setattr(pfd, "open_file", Dialog)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))

        d.run(d.key(imgui.Key.o, d.ctrl), d.wait(2))

        assert asked == [str(lib.home / "loadable" / FOLDER)]
        assert lib.current(LOADABLE) == f"{FOLDER}/moo"
        assert not ui_browse.is_open(r.panel)


def _bare_o_is_the_player_screen(tmp_path, monkeypatch):
    """Bare O belongs to the player screen, so it opens no dialog."""
    from imgui_bundle import portable_file_dialogs as pfd

    from hyperspace import ui_browse
    with build_rig(tmp_path) as r:
        asked = []

        class Dialog:
            def __init__(self, title, default_path, filters):
                asked.append(default_path)

            def ready(self):
                return False

        monkeypatch.setattr(pfd, "open_file", Dialog)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2), d.key(imgui.Key.o), d.wait(2))
        assert asked == [] and not ui_browse.is_open(r.panel)


def _a_row_on_the_chord_wins(tmp_path, monkeypatch):
    """A row the owner learned onto ⌘O is the owner's: the panel stands down for
    the press that row fires, by the table's own rule (`routing.keys_fire`) —
    so a row on ⌘O leaves Ctrl+O, a row on bare O takes both, and a row on
    ⌘⇧O takes neither."""
    from hyperspace import routing

    def rows(*sources):
        return [routing.Binding(f"key:{s}", "shape.1.points", "toggle") for s in sources]

    fires = routing.keys_fire
    cmd, ctrl, bare = frozenset({"SUPER"}), frozenset({"CONTROL"}), frozenset()
    assert fires(rows("SUPER+O"), "O", cmd) and not fires(rows("SUPER+O"), "O", ctrl)
    assert fires(rows("CONTROL+O"), "O", ctrl) and not fires(rows("CONTROL+O"), "O", cmd)
    assert all(fires(rows("O"), "O", held) for held in (cmd, ctrl, bare))
    assert not any(fires(rows("SHIFT+SUPER+O"), "O", held) for held in (cmd, ctrl))
    assert not fires(rows("SUPER+Z"), "O", cmd)                  # another key's row
    off = [routing.Binding("key:O", "shape.1.points", "toggle", enabled=False)]
    assert not any(fires(off, "O", held) for held in (cmd, ctrl))   # a row that acts on nothing


def _a_learned_chord_stands_the_picker_down(tmp_path, monkeypatch):
    """The same, through the panel: a row learned onto one of the two chords
    takes that one, and leaves the other to the picker. Which modifier the
    driver sends is the platform's — imgui swaps Ctrl and ⌘ at the queue
    under a Mac's behaviours — so the row is named to match it."""
    from imgui_bundle import portable_file_dialogs as pfd

    from hyperspace import routing, ui_browse
    with build_rig(tmp_path) as r:
        asked = []

        class Dialog:
            def __init__(self, title, default_path, filters):
                asked.append(default_path)

            def ready(self):
                return False

        monkeypatch.setattr(pfd, "open_file", Dialog)
        mac = imgui.get_io().config_mac_osx_behaviors
        learned, other = ("SUPER", imgui.Key.mod_ctrl) if mac else ("CONTROL",
                                                                    imgui.Key.mod_super)
        r.router.table.add(routing.Binding(f"key:{learned}+O", "shape.1.points", "toggle"))
        d = _graph(r, monkeypatch)

        d.run(d.wait(2), d.key(imgui.Key.o, d.ctrl), d.wait(2))
        assert asked == [] and not ui_browse.is_open(r.panel)       # the row's chord

        d.run(d.key(imgui.Key.o, other), d.wait(2))
        assert asked == [str(r.panel.library.home / "loadable")]    # the other one, still ours


KEY_CASES = {
    "the chord opens the dialog and a pick loads": _chord_opens,
    "bare O opens no dialog": _bare_o_is_the_player_screen,
    "a learned row on the chord takes it": _a_row_on_the_chord_wins,
    "a learned row stands the picker down": _a_learned_chord_stands_the_picker_down,
}


@pytest.mark.parametrize("case", sorted(KEY_CASES))
def test_the_load_chord_opens_the_file_picker(tmp_path, monkeypatch, case):
    KEY_CASES[case](tmp_path, monkeypatch)


def test_a_pick_that_is_no_patch_is_said_on_the_status_line_and_a_patch_loads_next_frame(tmp_path):
    from hyperspace import ui_browse
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as("trip")
        lib.loaded_patch.save_as("wake")
        r.panel._message(now=0.0)                   # the status line's first look only remembers
        stray = tmp_path / "Desktop" / "x.json"
        assert ui_browse.take(r.panel, stray) is None
        words = f"x.json: not a patch in this library — its patches are under {lib.home / LOADABLE}"
        assert r.panel._message(now=0.1) == (words, True)
        assert ui_browse.take(r.panel, lib.path_of(LOADABLE, "trip")) == "trip"
        assert lib.current(LOADABLE) == "wake"      # sent: it lands in the next frame
        ui_client.frame(r.panel)
        assert lib.current(LOADABLE) == "trip"


# ---- new and save, beside save as ----


def _save_writes_over_the_loaded_patch(tmp_path, monkeypatch):
    """The pad, no new file: the deck goes over the patch it was loaded from."""
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))
        r.reg["shape.1.bright"].set(0.37)
        want = _values(r.reg)
        files = set((lib.home / "loadable").rglob("*.json"))

        d.run(d.click(ui_loadable.SAVE_ID, frames=2), d.wait(2))

        assert set((lib.home / "loadable").rglob("*.json")) == files
        assert lib.current(LOADABLE) == f"{FOLDER}/moo"
        r.reg["shape.1.bright"].set(0.9)
        lib.load(LOADABLE, f"{FOLDER}/moo")
        assert _values(r.reg) == want


def _save_of_an_unwritten_patch_asks_for_a_name(tmp_path, monkeypatch):
    """A patch **new** made has no file: the pad becomes the name field."""
    with build_rig(tmp_path) as r:
        r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))
        r.panel.library.loaded_patch.new((0.0, 0.0))
        d.run(d.wait(2))
        assert _naming(r) is None

        d.run(d.click(ui_loadable.SAVE_ID, frames=2), d.wait(2))

        assert _naming(r) == ui_loadable.NAMING


def _new_starts_a_blank_patch(tmp_path, monkeypatch):
    """The chip is on the row, right of open, and makes the untitled patch."""
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))
        load, new = d.rects["graph.load"], d.rects[ui_loadable.NEW_ID]
        assert new[0] > load[2] and abs(new[1] - load[1]) < 1    # on its line, right of it

        d.run(d.click(ui_loadable.NEW_ID, frames=2))

        assert lib.current(LOADABLE) == loadable.UNTITLED_PATCH




def _the_pad_lights_while_edited(tmp_path, monkeypatch):
    """The pad is quiet on a deck as its patch holds it, lit once it has moved off,
    and quiet again as soon as a save lands."""
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))
        said = ui_loadable._state(r.panel)["save"]
        assert said[ui_loadable.PAD_KEY] == ("SAVE", False)   # saved: nothing to say

        r.reg["shape.1.bright"].set(0.37)
        # the edited mark is on the poll cadence, and a panel in its own process answers a
        # poll from its mirror: the edit shows at the poll after the one that asked for it
        d.run(d.wait(2 * int(ui_loadable.LIST_POLL * 60) + 4))

        assert said[ui_loadable.PAD_KEY] == ("SAVE", True)

        d.run(d.click(ui_loadable.SAVE_ID, frames=2))
        for _ in range(30):                      # the save's reply, then the frame that draws it
            if said[ui_loadable.PAD_KEY] == ("SAVED", False):
                break
            d.run(d.wait(1))

        assert said[ui_loadable.PAD_KEY] == ("SAVED", False), (_naming(r), lib.warning, lib.error)


def _the_name_fields_answers(tmp_path, monkeypatch):
    """While a name is typed the rail is save and cancel: cancel writes nothing, save
    writes the name typed."""
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        files = set((lib.home / "loadable").rglob("*.json"))
        d.run(d.wait(2), d.click(ui_loadable.SAVE_AS_ID, frames=2), d.wait(2))
        assert ui_loadable.SAVE_AS_ID not in d.rects          # the rail is the field's now

        d.run(d.click(ui_loadable.CANCEL_ID, frames=2), d.wait(2))

        assert _naming(r) is None
        assert set((lib.home / "loadable").rglob("*.json")) == files

        d.run(d.click(ui_loadable.SAVE_AS_ID, frames=2), d.wait(2),
              d.click(ui_loadable.OK_ID, frames=2), d.wait(2))

        assert _naming(r) is None
        assert lib.current(LOADABLE) == f"{FOLDER}/moo 2"     # the name the field opened on


def _deck_toggle(tmp_path, monkeypatch):
    """A tile each deck over the fader's ends, the panel's lit; the other moves the panel."""
    from hyperspace.deck import Mix, register_xfade

    with build_rig(tmp_path) as r:
        register_xfade(r.reg, Mix())                               # the row draws the fader
        meta = r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))
        one, two = d.rect("graph.deck.0"), d.rect("graph.deck.1")
        fader = d.rect("##output.xfade")
        assert abs(two[1] - one[1]) < 1 and one[2] <= two[0]    # side by side, deck 1 first
        assert fader[1] >= one[3]                               # the fader under them
        assert abs(fader[0] - one[0]) < 1 and fader[2] >= two[2]   # a deck over each end of it

        d.run(d.click("graph.deck.1", frames=2))
        assert meta.moved == [meta.decks[1]]

        d.run(d.click("graph.deck.0", frames=2))
        assert meta.moved == [meta.decks[1]]       # still on deck 1: its own chip moves nothing


def _on_air_swap_does_not_move_the_fader(tmp_path, monkeypatch):
    """A drag past the middle swaps what each deck says. "off air" is the wider
    word, so a chip that took its words' width would shift the track beside it
    under the pointer — and the track is absolute, so the mix would jump."""
    from hyperspace.deck import Mix, register_xfade

    with build_rig(tmp_path) as r:
        register_xfade(r.reg, Mix())
        meta = r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))
        before = d.rect("##output.xfade"), d.rect("graph.deck.0")

        meta.on_air = meta.decks[1]          # what `follow_fader` does mid-drag
        d.run(d.wait(2))

        assert meta.words(meta.decks[0]).endswith("off air")      # the words did change
        assert d.rect("##output.xfade") == before[0]              # the track did not move
        assert d.rect("graph.deck.0") == before[1]


def _the_deck_keys_move_the_panel(tmp_path, monkeypatch):
    """The panel's deck targets go where a tile's click goes; one naming the deck the
    panel is on already moves nothing."""
    from hyperspace import ui_nav

    with build_rig(tmp_path) as r:
        meta = r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))
        ui_nav.fire(r.panel, "ui.deck.on_air")
        d.run(d.wait(2))
        assert meta.moved == []
        ui_nav.fire(r.panel, "ui.deck.other")
        d.run(d.wait(2))
        assert meta.moved == [meta.decks[1]]
        ui_nav.fire(r.panel, "ui.deck.off_air")
        d.run(d.wait(2))
        assert meta.moved == [meta.decks[1]] * 2


def _tab_puts_the_keyboard_in_no_slider(tmp_path, monkeypatch):
    """Tab is the panel's key (the other deck), never imgui's walk to the next field: it
    leaves the crossfade's seconds, and every other slider, as they were."""
    from hyperspace.deck import Mix, register_xfade

    with build_rig(tmp_path) as r:
        register_xfade(r.reg, Mix())
        r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2), d.click("graph.deck.0"), d.park(), d.wait(2))   # the head has the focus
        for _ in range(6):
            d.run(d.key(imgui.Key.tab), d.wait(2))
            assert not imgui.get_io().want_text_input and not imgui.is_any_item_active()


def _moving_deck_drops_a_name_being_typed(tmp_path, monkeypatch):
    """The field commits to whatever deck the panel is on when it is answered, so a
    name begun for one deck must not be left standing over another."""
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        meta = r.panel.meta = _stand_in_meta(r)
        d = _graph(r, monkeypatch)
        d.run(d.wait(2), d.click(ui_loadable.SAVE_AS_ID, frames=2), d.wait(2))
        assert _naming(r) == ui_loadable.NAMING
        files = set((lib.home / "loadable").rglob("*.json"))

        d.run(d.click("graph.deck.1", frames=2), d.wait(2))

        assert meta.moved == [meta.decks[1]]
        assert _naming(r) is None
        assert set((lib.home / "loadable").rglob("*.json")) == files


ROW_CASES = {
    "new starts a blank patch": _new_starts_a_blank_patch,
    "save writes over the loaded patch": _save_writes_over_the_loaded_patch,
    "save of an unwritten patch asks for a name": _save_of_an_unwritten_patch_asks_for_a_name,
    "the pad lights while the deck is edited": _the_pad_lights_while_edited,
    "the name field's answers are save and cancel": _the_name_fields_answers,
    "the deck toggle shows both and moves the panel": _deck_toggle,
    "the deck keys move the panel": _the_deck_keys_move_the_panel,
    "tab puts the keyboard in no slider": _tab_puts_the_keyboard_in_no_slider,
    "an on-air swap does not move the fader": _on_air_swap_does_not_move_the_fader,
    "moving deck drops a name being typed": _moving_deck_drops_a_name_being_typed,
}


@pytest.mark.parametrize("case", sorted(ROW_CASES))
def test_the_deck_rows_new_and_save(tmp_path, monkeypatch, case):
    ROW_CASES[case](tmp_path, monkeypatch)
