"""Plan 44 D3 — the meta controller / performance line made mechanical (schema `/10`).

What crosses the line, and how each half is held:

- the registry: `params.build_meta` → the rig's `MetaRegistry`, one
  for every deck; `build_patch` → a deck's `Registry`, which holds the
  meta controller's `Param` objects by reference (tests/test_params.py proves the
  registry half);
- the table: `routing.MetaTable` (the meta rows, `bindings.json`, the
  latch, the slew, the pad's feel, the rig facts) and a deck's `Bindings`
  holding its rows by reference beside the deck's own;
- the media: `media.channels.MediaSources` (resolver, opener, closer, the
  mixer) shared, a deck's `Channels` (the eight channels) its own;
- the library: what is loaded and the dirty dot are the `LoadedPatch`' own;
- the look made whole: the hands' and clouds' looks and the bus cuts are
  the loadable patch's — an old (`/2`) show's are handed to every old loadable patch a
  load reads while it is open, and the migration writes them into every
  loadable patch (REVIEW.md: an old loadable patch and an old show opened end to end, not
  only the converter).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from test_loadable import boot

from hyperspace import graph as G
from hyperspace import graphmigrate, loadable
from hyperspace.library import PROJECT_V2
from hyperspace.media.channels import Channels, MediaSources, MediaState, NoResolver
from hyperspace.routing import Binding, Bindings, MetaTable
from hyperspace.routing_sources import Sources

ROOT = Path(__file__).resolve().parents[1]
CUT = G.bus_wire(2, "image")
LOOK = {"ghost.alpha": 0.25, "ghost.style": 2, "cloud.size": 3.5}


# ---------------------------------------------------------------- the table


def test_two_decks_tables_hold_the_meta_rows_by_reference():
    """A second deck's table over the first's session: the meta rows are
    the same `Binding` objects, first in its list; a key row learned on one
    deck is the other's at once; the latch, the slew and the pad's feel are
    one value; each deck's routes and patch layer are its own; the file
    holds the meta rows once, whichever deck writes it; the sources
    follow the meta table once."""
    a = Bindings.factory()
    s = a.meta_table
    assert isinstance(s, MetaTable) and s.tables == [a]
    b = Bindings([Binding("hand:7", "view.speed", "push", 0.3)], meta_table=s)
    assert b.meta_table is s and s.tables == [a, b]
    shared = [x for x in a.bindings if x.op not in ("push", "position") and x.layer != "preset"]
    assert all(any(y is x for y in b.bindings) for x in shared)
    assert b.routes() and not a.routes()
    assert not [x for x in b.bindings if x.is_midi and x.layer == "preset"]
    key = Binding("key:F9", "view.lines", "toggle")
    a.bind(key, write=False)
    assert any(x is key for x in b.bindings)
    a.set_layer("global")
    assert b.layer == "global" and b.layer_serial == a.layer_serial
    b.slew = 0.1
    assert a.slew == 0.1 and s.slew == 0.1
    assert a.to_json() == s.to_json() == {**b.to_json()}
    src = Sources()
    src.follow(a)
    src.follow(b)
    assert src.tables == [s]
    a.remove(key)
    assert not any(x is key for x in b.bindings)


def test_the_meta_table_reads_and_writes_the_file(tmp_path):
    """`Bindings.load(path).session` is the file's meta table (the old
    migrations and the backup through the load); `write` writes the meta controller
    rows only. Its descriptors are made from `META_TABLE_ATTRS`, one list."""
    from hyperspace.routing import META_TABLE_ATTRS
    path = tmp_path / "bindings.json"
    t = Bindings.load(path, legacy_midi=None)
    assert isinstance(t.meta_table, MetaTable) and t.meta_table.path == path
    assert not hasattr(MetaTable, "load")
    assert all(isinstance(getattr(Bindings, n), property) for n in META_TABLE_ATTRS)
    t.add(Binding("hand:7", "view.speed", "push", 0.3))
    t.write()
    doc = json.loads(path.read_text())
    assert all(x.get("op") not in ("push", "position") for x in doc["bindings"])
    assert MetaTable.backup is not None and MetaTable.migrate_v1 is not None


# ---------------------------------------------------------------- the media


def test_two_decks_channels_read_through_one_set_of_sources():
    """`MediaSources` is the rig's (one resolver, opener, closer, mixer);
    each deck's `Channels` are its own eight; `MediaState` is the old name."""
    a = Channels(resolver=NoResolver())
    b = Channels(sources=a.sources)
    assert MediaState is Channels and isinstance(a.sources, MediaSources)
    assert b.resolver is a.resolver and b.live_mixer() is a.live_mixer()
    assert b.closer is a.closer and b.opener is a.opener
    assert b.channels["a"] is not a.channels["a"]
    a.channels["a"].slot = 3.0
    assert b.channels["a"].slot == 0.0


def test_a_media_state_from_before_the_split_finds_its_sources():
    """A hot reload re-classes an old `MediaState` (its resolver and mixer on
    itself): the first read moves them onto its sources, nothing lost."""
    old = Channels.__new__(Channels)
    res = NoResolver()
    old.__dict__.update(resolver=res, channels={}, _closed=False)
    assert old.resolver is res and isinstance(old.sources, MediaSources)
    assert "resolver" not in old.__dict__


# ---------------------------------------------------------------- an old show and an old loadable patch


def test_the_window_a_meta_lacks_is_asked_for():
    from hyperspace import graphview
    spec = G.read_graph({"frame": "wired", "wires": [{"from": "scene", "to": "output.4.image"}]})
    assert graphview.wanted_windows(spec, G.BusCuts().cutting(G.bus_wire(6, "hands"))) == [4, 6]
    assert graphview.wanted_windows(spec) == [4]
    assert "Output 4" in graphview.WINDOW_WANTED.format(n=4)


# ---------------------------------------------------------------- the migration, on a scratch copy


def _tool():
    sys.path.insert(0, str(ROOT / "tools"))
    import migrate_library
    return migrate_library


def same_picture(path, *, library=None, show=None):
    return ["x"] * 8, []


def test_a_newer_file_is_refused_as_an_older_build_refuses_a_ten(tmp_path):
    """The two-Macs rule, as this build sees it: a `/14`, a `/4` show and an install `/2` are
    refused, as a build from before refuses a `/13`; the words say what to do."""
    from hyperspace.library import Install, Library, LibraryError, migrate_doc
    assert loadable.VERSIONS[-1] == 13                    # (plan 89; plan 93)
    with pytest.raises(LibraryError, match="newer than this build"):
        migrate_doc({"schema": "hyperspace.project/4"}, "hyperspace.project")
    lib = Library(tmp_path)
    with pytest.raises(LibraryError):
        Install(lib)._take({"schema": "hyperspace.project/4", "name": "x"}, None)
    with pytest.raises(LibraryError, match="git pull and uv sync"):
        Install(lib)._take({"schema": "hyperspace.install/2", "name": "x"}, None)


# ---------------------------------------------------------------- review of #351


def _two_decks():
    from types import SimpleNamespace

    from hyperspace.analysis import Analyser
    from hyperspace.analyzer import Analyzer
    from hyperspace.control import Control
    from hyperspace.params import build_meta, build_patch
    from hyperspace.view import ViewState
    chain = Analyzer(Analyser())
    meta_reg = build_meta(Control(chain), SimpleNamespace(chain=chain))
    return meta_reg, build_patch(ViewState(), meta_reg=meta_reg), \
        build_patch(ViewState(), meta_reg=meta_reg)


def test_a_part_is_cached_on_the_param_and_a_duplicate_is_refused_once():
    """Findings 6, 7: `part_of` reads the param's cached part; a second
    declaration of a meta controller id on any deck is refused by the meta controller."""
    from hyperspace.params import part_of
    _meta_table, a, b = _two_decks()
    p = a["ghost.mirror"]
    assert p._part == "shared_meta" == part_of(p)
    assert a["view.bright"]._part == "patch"
    with pytest.raises(ValueError, match="duplicate param id master.gain"):
        b.continuous("master.gain", "x", lambda: 0.0, lambda v: None, group="master")


def test_a_table_given_a_new_meta_keeps_its_own_meta_rows(tmp_path):
    """Finding 2: `Bindings(rows, session=)` over a meta controller no table follows
    yet keeps the rows given — they seed the meta controller — and writes them."""
    s = MetaTable(path=tmp_path / "bindings.json")
    key = Binding("key:F9", "view.lines", "toggle")
    t = Bindings([key, Binding("hand:7", "view.speed", "push", 0.3)], meta_table=s)
    assert t.bindings[0] is key and s.rows == [key]
    t.write()
    rows = json.loads((tmp_path / "bindings.json").read_text())["bindings"]
    assert rows == [key.to_json()]


def test_the_mirror_is_the_rooms_one_setting_and_a_rebuilt_deck_lets_its_old_state_go():
    """Finding 3: the mirror's value lives on the meta controller's param
    (`ghost.RoomSetting`), read there; a deck's hands state is held weakly,
    so a deck rebuilt is written, its old state forgotten."""
    import gc

    from hyperspace.ghost import GhostState, RoomSetting
    from hyperspace.ghost import register as declare_ghost
    meta_reg, _a, b = _two_decks()         # (deck a held: it stays live)
    p = meta_reg["ghost.mirror"]
    room = p.room
    assert isinstance(room, RoomSetting) and len(room.states) == 2
    p.set(True)
    assert p.value is True and all(st.mirror for st in room.states)
    del b
    gc.collect()
    assert len(room.states) == 1
    from hyperspace.params import build_patch
    from hyperspace.view import ViewState
    fresh = GhostState()
    c = build_patch(ViewState(), ghost=fresh, meta_reg=meta_reg)
    assert fresh.mirror is True and c["ghost.mirror"] is p and len(room.states) == 2
    p.set(False)
    assert fresh.mirror is False and p.value is False
    extra = GhostState()
    declare_ghost(c, extra, 2)
    assert "ghost.2.mirror" not in c and extra.mirror is False and len(room.states) == 3
    p.set(True)
    assert extra.mirror is True


def test_one_look_id_set_reads_an_old_show_and_hands_on_to_old_loadables():
    """Finding 5: the ids a /2 show gives up are the ids `ten` hands on —
    the hands' and clouds' looks, never the mirror; any other id stays the
    show's."""
    from hyperspace.library import show_look, show_without_look
    doc = {"schema": PROJECT_V2, "session": {"ghost.alpha": 0.3, "ghost.mirror": True,
                                             "cloud.size": 2.5, "view.bright": 2.0,
                                             "tempo.bpm": 120.0}}
    look, _ = show_look(doc)
    assert look == {"ghost.alpha": 0.3, "cloud.size": 2.5}
    assert show_without_look(doc)["session"] == {"ghost.mirror": True, "view.bright": 2.0,
                                                  "tempo.bpm": 120.0}
    assert graphmigrate.ten({"schema": "hyperspace.preset/9", "values": {}},
                            {**doc["session"]})["values"] == look
    assert all(graphmigrate.is_look_id(k) for k in look)
    assert not graphmigrate.is_look_id("ghost.2.mirror")


def test_force_by_a_bare_stem_is_refused_when_two_folders_hold_it(tmp_path, monkeypatch, capsys):
    """Finding 8: a bare stem two folders hold forces only the loadable patch whose
    path it is — `--force trip` the top-level `trip.json`, never
    `party/trip.json` — and one no loadable patch's path is (`night` in
    `party/` and `club/`) forces none, said; `--force party/trip` forces that one."""
    tool = _tool()
    r1, r2 = tool.Result("trip.json"), tool.Result("party/trip.json")
    stems = {"trip": 2}
    assert tool._forced(r1, {"trip"}, stems) and not tool._forced(r2, {"trip"}, stems)
    assert tool._forced(r2, {"party/trip"}, stems) and not tool._forced(r1, {"party/trip"}, stems)
    n1, n2 = tool.Result("party/night.json"), tool.Result("club/night.json")
    assert tool.stem_counts([n1, n2]) == {"night": 2}
    assert tool.ambiguous_forces([n1, n2], {"night"}, {"night": 2}) == ["night"]
    assert not tool._forced(n1, {"night"}, {"night": 2})
    assert tool._forced(n1, {"night"}, {"night": 1})                 # the only one: by stem


# ---------------------------------------------------------------- review of #351, round 2


def test_the_lead_is_named_and_no_stranger_can_be():
    from hyperspace.params import build_patch
    from hyperspace.view import ViewState
    meta_reg, stale, _b = _two_decks()
    assert meta_reg.on_air_reg is stale                 # nobody named: the first
    live = build_patch(ViewState(), meta_reg=meta_reg)
    meta_reg.on_air_reg = live
    assert meta_reg.on_air_reg is live
    with pytest.raises(ValueError):
        meta_reg.on_air_reg = build_patch(ViewState())        # not a follower


def test_deck_build_names_its_registry_the_lead(tmp_path):
    from test_undo import boot as undo_boot
    rig = undo_boot(tmp_path / "home")
    assert rig.reg.meta_reg.on_air_reg is rig.reg


def test_a_param_with_no_group_is_unclassified():
    """Round 2, finding 3: `group=None` is in no part — never handed to the
    meta controller for an id that starts like a shared meta group's."""
    from hyperspace.params import Kind, Param, part_of
    p = Param("master.thing", "x", Kind.TOGGLE, group=None)
    assert part_of(p) is None and p._part is None
    meta_reg, a, _b = _two_decks()
    a.add(p)
    assert "master.thing" in a and "master.thing" not in meta_reg


def test_the_ghost_groups_roads_leave_the_mirror_alone(tmp_path):
    """Round 2, finding 4: the `ghost` group's per-group roads — its
    snapshot, its fresh values, a reset, a module preset's load and its
    dirty dot — leave `ghost.mirror` (the room's) alone, while the HANDS
    page still lists it (`Registry.group`)."""
    from hyperspace.params import in_group
    rig = boot(tmp_path / "home")
    lib, reg = rig.lib, rig.reg
    m = reg["ghost.mirror"]
    assert m in reg.group("ghost") and not in_group(m, "ghost")
    assert "ghost.mirror" not in reg.snapshot("ghost") and "ghost.mirror" not in lib._fresh_of("ghost")
    lib.label("ghost", None)
    m.set(True)
    assert not lib.is_dirty("ghost")             # the mirror moved: no ghost dot
    reg["ghost.alpha"].set(0.2)
    assert lib.is_dirty("ghost")
    lib.reset("ghost")
    assert m.value is True and reg["ghost.alpha"].value == pytest.approx(0.6)
    (rig.home / "patches" / "ghost").mkdir(parents=True, exist_ok=True)   # (plan 50)
    (rig.home / "patches" / "ghost" / "dim.json").write_text(json.dumps(
        {"schema": "hyperspace.preset/1", "group": "ghost", "name": "dim",
         "values": {"ghost.alpha": 0.3, "ghost.mirror": False}}))
    lib._sync()
    lib.load("ghost", "dim")
    assert m.value is True and reg["ghost.alpha"].value == pytest.approx(0.3)


def test_a_second_table_shares_the_meta_rows_it_brings_and_refuses_another_file(tmp_path):
    """Round 2, finding 5: a second deck's `Bindings(rows, session=)` adds
    the meta rows it brings that the meta controller lacks — every deck gets
    them — and one naming another file or profile is refused, named."""
    a = Bindings.factory(path=tmp_path / "bindings.json")
    s = a.meta_table
    key = Binding("key:F10", "view.lines", "toggle")
    b = Bindings([key, Binding("hand:7", "view.speed", "push", 0.3)], meta_table=s)
    assert any(x is key for x in a.bindings) and any(x is key for x in b.bindings)
    assert key in s.rows
    again = Bindings([Binding("key:F10", "view.lines", "toggle")], meta_table=s)
    assert sum(1 for x in again.bindings if x.source == "key:F10") == 1   # not twice
    with pytest.raises(ValueError, match="the meta table's"):
        Bindings([], meta_table=s, path=tmp_path / "other.json")
    with pytest.raises(ValueError, match="the meta table's"):
        Bindings([], meta_table=s, profile="launchpad")


# ---------------------------------------------------------------- review of #351, round 3


def test_a_mirror_from_before_the_room_is_given_one_never_declared_twice():
    """Round 3, finding 1: a hot reload keeps a meta controller whose `ghost.mirror`
    was declared by the build before (no `room`); a deck's `register` gives
    it a `RoomSetting` with its setting kept, and never re-declares it."""
    from hyperspace.ghost import GhostState, RoomSetting
    from hyperspace.ghost import register as declare_ghost
    from hyperspace.params import MetaRegistry, Registry
    s = MetaRegistry()
    old = GhostState(mirror=True)
    a = Registry(meta_reg=s)
    a.toggle("ghost.mirror", "Ghost mirror", lambda: old.mirror,
             lambda v: setattr(old, "mirror", bool(v)), group="ghost", modulatable=False)
    assert "room" not in s["ghost.mirror"].__dict__
    b = Registry(meta_reg=s)
    st = GhostState()
    declare_ghost(b, st)                         # (no duplicate param id)
    p = s["ghost.mirror"]
    assert isinstance(p.room, RoomSetting) and b["ghost.mirror"] is p
    assert st.mirror is True and p.value is True
    p.set(False)
    assert st.mirror is False and p.value is False
