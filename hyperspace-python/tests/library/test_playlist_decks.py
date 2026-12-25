"""The playlist over two real decks, and the hands that reach its cue.

Every bank verb from a row lands on the deck off air, which during the lead time is the
deck the playlist has cued. These are the cases that told the two apart: a hand's load
that takes the room keeps the list's place, a load that never airs keeps the list's own
deadline, a rename touches neither, and a D-pad fade still waiting on its warm draw is
not reloaded over. The guards are `Playing._due` and `Playing._arm`.
"""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from support.loadable import put
from support.undo import boot

from hyperspace import lfo, playlist, undo
from hyperspace.deck import Deck, MetaController
from hyperspace.library import LOADABLE
from hyperspace.loadable import SHAPE, SPIN_KEY, SPIN_UNREAD, STATE_KEY
from hyperspace.playlist import Entry, Playing, Playlist

PATCHES = ("party-acid", "party-trip", "party-tumble", "party-wake")


@pytest.fixture()
def air(tmp_path):
    """`boot` plus deck 2 and a library of four patches, the desk and the library
    pointed as `app.main` points them, each deck on a look of its own."""
    r = boot(tmp_path / "home")
    for name in PATCHES:
        put(r.lib.home, name)
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, two, mix=r.mix)
    r.meta_undo = meta.undo
    r.lib.pointer = meta.panel_pointer
    r.midi.point(meta.pointer("apc40"), meta.panel_pointer)
    r.deck.loaded_patch.load("party-acid")
    two.loaded_patch.load("party-trip")
    for d in (r.deck, two):
        d.undo.tick(1.0)
        d.undo.tick(2.0)
    yield NS(r=r, meta=meta, one=r.deck, two=two, lib=r.lib, mix=r.mix)
    undo.install(None)


def lst(*entries, name="cart"):
    return Playlist(name, [Entry(*e) if isinstance(e, tuple) else Entry(e, 10.0) for e in entries])


def _on_real(air, *entries):
    playlist.save(air.lib, lst(*entries))
    p = Playing(air.meta, air.lib)
    air.meta.playing = p
    playlist.register(air.one.reg, p)
    assert p.select("cart")
    return p


def _run(air, t0: float, seconds: float, dt: float = 0.05) -> float:
    """Frames: the meta controller ticks, every undo stack ticks. The time at the end."""
    t = t0
    while t < t0 + seconds:
        t += dt
        air.meta.tick(t, dt)
        for stack in air.meta.stacks:
            stack.tick(t)
    return t


def _bank(air, *names):
    """The meta state's bank, filled: slot k holds `names[k]`."""
    project = air.one.loaded_patch.lib.meta_state
    project.bank[:] = [None] * len(project.bank)
    for k, name in enumerate(names):
        project.bank[k] = name
    project.startup = names[0]
    return project


def _lead(air, p, t0: float) -> float:
    """Run until the list has cued its next entry and is waiting out the lead time —
    the window in which a hand can reach the deck off air. The clock, at the end."""
    t = _run(air, t0, 0.2)                                     # the first entry airs
    assert p.at is not None and p.armed is None
    t = _run(air, t, (p.load_at - t) + 0.1)                    # into the lead window
    assert p.armed is not None and p.fade_at > t, "cued, and not yet due"
    return t


def test_a_hand_loading_over_the_cue_keeps_its_place_instead_of_skipping_it(air):
    """Replacing the cue on the deck off air used to count the entry as played: `_due`
    saw its deck go on air and advanced. The entry has not aired, so the list keeps its
    place and plays it next."""
    p = _on_real(air, ("party-tumble", 10.0, 0.0), ("party-wake", 10.0, 0.0))
    air.one.reg["output.xfade_s"].set(0.0)                     # the D-pad's fade: a cut, for speed
    air.one.reg["playlist.play"].toggle()
    air.meta.tick(100.0, 0.05)
    assert p.armed is not None and p.armed_on is air.two       # entry 0 cued off air
    cued = air.two.loaded_patch.current
    assert p.armed_loaded is not None, "what the deck landed, not the name it goes by"

    air.one.reg["preset.fade.next"].fire()                     # the Edge's D-pad, mid-lead
    assert air.two.loaded_patch.current != cued, "a hand loaded over the cue"
    t = _run(air, 100.0, 0.5)                                  # its cut goes through
    assert air.meta.on_air is air.two

    assert p.armed is None and p.at is None, "nothing has aired from the list"
    assert p.next == 0, "entry 0 is still next, not skipped"
    assert "a hand loaded over party-tumble and took the room" in air.lib.warning
    assert "1 of 2" not in air.lib.status, "it must not claim the entry played"

    t = _run(air, t, 11.0)                                     # the hand's look gets its dwell
    assert p.at == 0 and air.one.loaded_patch.current == cued, "entry 0 plays, in its turn"


def test_the_cue_untouched_still_counts_as_played_when_a_hand_takes_the_fader(air):
    """The guard must not fire on the move it was never about: the cue's own patch
    aired, so the entry played (the line `_due` already had)."""
    p = _on_real(air, ("party-tumble", 10.0, 0.0), ("party-wake", 10.0, 0.0))
    air.one.reg["playlist.play"].toggle()
    air.meta.tick(100.0, 0.05)
    cued = air.two.loaded_patch.current
    air.mix.xfade = 1.0                                        # a hand takes it across
    _run(air, 100.0, 0.5)
    assert p.at == 0 and p.next == 1, "the cue aired: it played"
    assert air.meta.on_air is air.two and air.two.loaded_patch.current == cued


def test_a_slot_load_that_never_airs_keeps_the_lists_own_deadline(air):
    """A bank slot asks for no fade, so the room has not moved: the list must reload the
    entry for its original turn, not postpone the show by a whole dwell."""
    p = _on_real(air, ("party-tumble", 6.0, 0.0), ("party-wake", 6.0, 0.0))
    _bank(air, "party-tumble", "party-acid")                   # `preset.load.1` is slot 1
    air.one.reg["playlist.play"].toggle()
    t = _lead(air, p, 100.0)
    due, cued, on_air = p.fade_at, air.meta.off_air.loaded_patch.current, air.meta.on_air

    air.one.reg["preset.load.1"].fire()                        # a slot, off air, no fade
    assert air.meta.off_air.loaded_patch.current != cued, "the slot landed over the cue"
    t = _run(air, t, 0.2)
    assert air.meta.on_air is on_air, "nothing aired: the fader never moved"
    assert p.fade_at == due, "the list keeps its own deadline"
    assert "loaded over off air" in air.lib.warning and "on time" in air.lib.warning
    assert air.meta.off_air.loaded_patch.current == cued, "the entry is reloaded for its turn"

    _run(air, t, (due - t) + 0.5)
    assert p.at == 1 and air.meta.on_air is not on_air, "it airs on schedule"


def test_save_as_on_the_cued_deck_leaves_the_cue_alone(air):
    """Save As renames a patch without loading one, so the cue is untouched and the
    transition stays on time. A name-based guard dropped it."""
    p = _on_real(air, ("party-tumble", 6.0, 0.0), ("party-wake", 6.0, 0.0))
    air.one.reg["playlist.play"].toggle()
    t = _lead(air, p, 100.0)
    due, cued, on_air = p.fade_at, air.meta.off_air.loaded_patch.current, air.meta.on_air

    air.meta.off_air.loaded_patch.save_as("party-wake-2")      # the cued deck, renamed
    assert air.meta.off_air.loaded_patch.current != cued, "its name moved"
    t = _run(air, t, 0.2)
    assert p.armed is not None, "the cue is not lost: nothing was loaded over it"
    assert p.fade_at == due and "loaded over" not in air.lib.warning

    _run(air, t, (due - t) + 0.5)
    assert p.at == 1 and air.meta.on_air is not on_air, "it airs on schedule"


def test_a_pending_d_pad_fade_is_not_stomped_by_the_list(air):
    """The press loads and asks for a fade that waits on a warm draw, so for a tick the
    cued deck is neither on air nor mixing. The list must not reload its entry over the
    patch the room is about to take."""
    p = _on_real(air, ("party-tumble", 6.0, 0.0), ("party-wake", 6.0, 0.0))
    air.one.reg["playlist.play"].toggle()
    t = _lead(air, p, 100.0)

    cued = air.meta.off_air.loaded_patch.current
    air.meta.fade = NS(warm_deck=air.meta.off_air)              # its warm draw is still to come
    air.meta.on_air.reg["preset.fade.prev"].fire()              # (…next is the cue itself)
    pressed = air.meta.off_air.loaded_patch.current
    assert pressed != cued, "the press landed a patch of its own over the cue"
    air.meta.tick(t + 0.05, 0.05)                               # a tick with the fade pending
    assert air.meta.waiting, "the fade is asked for and waiting"
    assert p.armed is None and p.at == 0, "the cue is let go, the place kept"
    # the tick after is the one that used to re-arm: `load_at` was left behind us, so the
    # list reloaded its entry straight over the patch the press had just put there.
    air.meta.tick(t + 0.10, 0.05)
    assert air.meta.off_air.loaded_patch.current == pressed, "the list reloaded over the press"

    air.meta.fade = NS(warm_deck=None)                          # the warm draw lands
    t = _run(air, t + 0.10, 2.6)                                # the 2 s crossfade runs
    assert air.meta.on_air.loaded_patch.current == pressed, "the press is what aired"
    assert p.next == 1, "the cued entry is still next"


def test_a_playing_from_before_a_hot_reload_still_ticks(air):
    """`armed_loaded` is a class-level default: `hotreload` re-classes the live `Playing`
    without running `__init__` again and backfills dataclass fields only, so an instance
    armed before the field existed must still read it. The cue then finishes as normal and
    the next `_arm` records it."""
    p = _on_real(air, ("party-tumble", 6.0, 0.0), ("party-wake", 6.0, 0.0))
    air.one.reg["playlist.play"].toggle()
    t = _lead(air, p, 100.0)
    assert "armed_loaded" in vars(p), "the instance holds its own once it has cued"
    del vars(p)["armed_loaded"]                                # as a `Playing` from before it
    assert p.armed_loaded is None, "the class's default stands in"

    due = p.fade_at
    t = _run(air, t, 0.2)                                      # must not raise, nor drop the cue
    assert p.armed is not None and p.fade_at == due
    _run(air, t, (due - t) + 0.5)
    assert p.at == 1, "the cue played on time"
    assert "armed_loaded" in vars(p) or p.armed is None, "the next arm records it again"


def test_a_spin_only_twin_loaded_over_the_cue_is_still_a_replacement(air):
    """Two patches saved from one look at different turns share a dirty-state signature,
    since the dot leaves out the spin a load applies. The count of patches applied is
    what sees the swap, so the cue is not counted as played."""
    twin = dict(air.lib.read(LOADABLE, "party-tumble"))        # the cued entry, turned
    twin.pop("name", None)
    twin[STATE_KEY] = {SHAPE: {SPIN_KEY: {"ql": [0.0, 0.0, 0.6, 0.8],
                                          "qr": [0.0, 0.8, 0.0, 0.6]}}}
    put(air.lib.home, "tumble-side", **twin)

    p = _on_real(air, ("party-wake", 6.0, 0.0), ("party-tumble", 6.0, 0.0))
    air.one.reg["playlist.play"].toggle()
    t = _lead(air, p, 100.0)
    patch = air.meta.off_air.loaded_patch
    assert p.armed is not None and p.armed.loadable == "party-tumble"
    before, counted = patch.loaded, patch.loads

    patch.load("tumble-side")                                  # a hand's load: the twin
    assert SPIN_UNREAD not in patch.notes, "the twin's spin is a real one"
    assert patch.loaded == before, "the signature cannot tell the two apart"
    assert patch.loads == counted + 1, "but a patch was applied here"

    due = p.fade_at
    t = _run(air, t, 0.2)
    assert p.at == 0 and p.next == 1, "the cued entry is not counted as played"
    assert "loaded over off air" in air.lib.warning, "the swap was seen"
    assert p.fade_at == due, "and the list keeps its deadline: nothing aired"
    _run(air, t, (due - t) + 0.5)
    assert p.at == 1, "the entry airs in its turn"
