"""Shared fixtures.

Every test runs with ``HYPERSPACE_HOME`` pointed at its own tmp_path
(audit L7), so nothing can read or write the owner's ~/Hyperspace by
accident — a test that needs a specific home still sets the variable
itself, on top of this. ``library.home()`` reads the variable on every
call, so there is no cache to clear.

``owner_home`` (plan 19 WP1) is a home shaped like the owner's, for every
test that proves a rule about the owner's files "on a copy".
"""

import os
from pathlib import Path

import pytest

# ---------------------------------------------------------------- test tiers
# A bare `pytest` runs the fast tier in parallel (pyproject addopts:
# -n auto -m "not golden and not slow and not live and not sweep"); `pytest
# --all` runs everything. The markers are applied here, by name, so no test
# file carries them: re-measure with `pytest --all --durations=60` and edit
# these tables when a test is added or its time changes.

_FAST = "not golden and not slow and not live and not sweep"   # = pyproject's addopts -m
_GOLDEN_FILES = {"test_golden_frames.py"}
# whole files: torch on MPS, or loopbacks with multi-second timeouts
_LIVE_FILES = {"test_media_live.py", "test_media_publish.py"}
_SLOW_FILES = {"test_dream.py"}
# single tests, "file::function" (any parametrisation)
_LIVE_TESTS = {
    # the real app's windows take the focus on a Mac; its rule stays in the fast tier
    "test_hot_reload_app.py::test_a_save_reaches_every_live_object_of_the_real_app",
    "test_media_render.py::test_a_syphon_frame_samples_through_the_fit_pass",
    "test_media_core.py::test_bad_file_is_an_error",      # polls; fails under load
    # plan 39 T4: the real segment backends, once each on a synthetic frame
    # (one worker at a time: torch must not share MPS with another test)
    "test_segment.py::test_vision_runs_once_on_a_synthetic_frame",
    "test_segment.py::test_vision_frees_each_jobs_memory",     # 300 Vision jobs, ~2 s
    "test_segment.py::test_torch_runs_once_on_a_synthetic_frame",
    # the dream's real VGG on MPS (its file's only MPS test; also slow, by
    # file): the same rule, so it never shares MPS with the segment's torch
    "test_dream.py::test_end_to_end_offscreen",
}
_SLOW_TESTS = {
    "test_media_core.py::test_heic_opens",
    "test_media_channels.py::test_close_with_a_hung_source_returns_within_two_seconds",
    "test_media_channels.py::test_rapid_switching_with_slow_closes_stays_fast_and_balances",
    "test_media_channels.py::test_a_video_stuck_opening_never_jams_the_closer",
    "test_media_channels.py::test_a_slow_close_never_holds_the_frame_thread",
    "test_ghost.py::test_tethers_draw_only_when_toggled_and_keep_the_alpha",
    "test_ghost.py::test_a_style_never_draws_the_guide",
    "test_analyzer.py::test_manual_normalisation_makes_trim_monotonic",
    "test_geometry.py::test_warm_all_fills_every_shapes_caches",
    "test_app_boundary.py::test_the_app_exits_within_two_seconds_with_reads_and_a_transcode_stuck",
    "test_watchdog.py::test_a_stall_that_holds_the_gil_is_caught_by_the_c_backstop",
    "test_render.py::test_nothing_aimed_at_the_faces_is_the_old_frame_exactly",
    "test_render.py::test_every_layout_and_motion_draws_any_count",
}

# The sweep tier (row 870): a test that walks a whole library of content (every
# finished migration still lands as the old way did. Its use is while that content
# changes, not on every merge, so it is out of the fast tier and of `tests.yml`:
# `pytest -m sweep` runs it, `--all` too, and `.github/workflows/sweeps.yml` runs it
# on its own runner when a PR touches what it walks (its `paths:` name every file
# below, tests/test_ci_layout.py holds the two together). A contract any PR can
# break (the watch list, the walls, the words, a registration) stays in the fast
# tier however it is spelled.
_SWEEP_TESTS = {
    "test_analyzer.py::test_legacy_layout_is_bit_exact",
    "test_catalog.py::test_a_catalog_shape_is_well_formed",
    "test_catalog.py::test_a_shortlisted_polytope_has_the_counts_plan_22_measured",
    "test_fx.py::test_each_effect_changes_the_frame",
    "test_fx.py::test_every_effect_runs_on_the_face_target",
    "test_fx_palette.py::test_the_defaults_leave_every_frame_byte_identical",
    "test_ghost.py::test_the_guide_on_the_hand_reads_the_same_in_every_style_but_hands",
    "test_media_faces_aux.py::test_old_effects_still_compile",
    "test_outputs.py::test_every_style_behaves_as_the_hands_in_every_state",
    "test_patterns.py::test_every_input_moves_every_mode_from_1_to_2_6",
    "test_render.py::test_shape_renders",
    "test_shapes4d.py::test_every_4d_shape_clears_the_volume_floor",
    "test_shapes4d.py::test_every_shape_draws_what_it_was_recorded_drawing",
    "test_step_continuity.py::test_every_knob_of_every_effect_steps_the_same_an_hour_in",
}


def pytest_addoption(parser):
    parser.addoption("--all", action="store_true",
                     help="run every tier (golden, slow, live), not just the fast one")


def _serial(config) -> bool:
    """No xdist workers: `-n0`, `-p no:xdist`, and not a worker itself."""
    if hasattr(config, "workerinput"):
        return False
    try:
        return not config.getoption("numprocesses")
    except ValueError:                  # xdist not loaded
        return True


def _method_named(config) -> bool:
    """A timeout method was named for this run: `--timeout-method` (the
    option is None otherwise: pyproject sets the ini key, not an addopt)
    or `-o timeout_method=...`."""
    if config.getoption("timeout_method", None) is not None:
        return True
    overrides = getattr(config.option, "override_ini", None) or []
    return any(o.split("=", 1)[0].strip() == "timeout_method" for o in overrides)


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    # (an explicit `-m` with --all still wins: only the default is lifted)
    if config.getoption("--all") and config.option.markexpr == _FAST:
        config.option.markexpr = ""
    # Serial = signal method, workers = thread method (row 589). The thread
    # watchdog ends its whole process with os._exit: in a worker xdist
    # names the test, but in a serial run (`-n0`, the debugger's mode) it
    # would end the run with no summary. The signal method there fails the
    # test and goes on. (tryfirst: before pytest-timeout reads the option)
    if _serial(config) and not _method_named(config):
        config.option.timeout_method = "signal"


def pytest_collection_modifyitems(config, items):
    for item in items:
        path = item.path.name
        key = f"{path}::{item.originalname or item.name}"
        if path in _GOLDEN_FILES:
            item.add_marker(pytest.mark.golden)
        if path in _LIVE_FILES or key in _LIVE_TESTS:
            # loopbacks share global Syphon / NDI names, torch and Vision the
            # GPU: one at a time across every worker and run (the live lock)
            item.add_marker(pytest.mark.live)
        if path in _SLOW_FILES or key in _SLOW_TESTS:
            item.add_marker(pytest.mark.slow)
        if key in _SWEEP_TESTS:
            item.add_marker(pytest.mark.sweep)
    # The longest first (row 870): `--dist load` hands tests out in this order,
    # so a 20 s test that sorts late by name starts while the quick ones fill in
    # around it, not alone at the end with every other worker idle. The times are
    # CI's (tests/ci_durations.json, `tools/ci_shard.py durations`); a test it
    # doesn't name keeps its place. Stable, so every worker sees one order.
    slow = _ci_durations().get("tests", {})
    if slow:
        items.sort(key=lambda item: -slow.get(item.nodeid, 0.0))


def _ci_durations() -> dict:
    """tests/ci_durations.json, or nothing: a missing or broken file only loses
    the order."""
    import json

    try:
        return json.loads((Path(__file__).parent / "ci_durations.json").read_text())
    except (OSError, ValueError):
        return {}


# pytest's own fixtures wider than a test, which hold no device
_WIDE_OK = {"tmp_path_factory", "tmpdir_factory", "pytestconfig", "worker_id",
            "testrun_uid", "cache", "record_testsuite_property", "doctest_namespace"}


def _wide_fixtures(item):
    """(name, scope) of each fixture `item` uses that outlives one test and
    is not one of pytest's deviceless own (`_WIDE_OK`): the live lock is
    held per test, so such a fixture would hold its device outside it."""
    info = getattr(item, "_fixtureinfo", None)
    for name, defs in (info.name2fixturedefs.items() if info else ()):
        scope = getattr(defs[-1], "scope", "function") if defs else "function"
        if scope != "function" and name not in _WIDE_OK:
            yield name, scope


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_protocol(item, nextitem):
    """A test marked `live` holds the machine-wide live lock
    (tests/live_lock.py) for its whole protocol — setup, call, teardown —
    so no two live tests run at once: not two workers of one run (`--dist
    load` hands a test to any worker, row 605) and not two pytest
    processes (two sessions, two worktrees). `glfw.init()` and a camera,
    audio or HID open can block in C, not fail, while another process
    holds the window system or the device: the lock is the mitigation,
    the thread timeout the backstop.

    Taken here, outside pytest-timeout's own protocol wrapper (tryfirst:
    this one is outer), so the wait is not timed: a test gets its whole
    120 s after its turn comes. While a worker of this run holds it the
    wait has no bound (that holder's own timeout bounds it, so a run
    never skips its own live tests); another run's holder is waited for
    `live_lock.WAIT_S`, a holder that names no run `RUN_WAIT_S`, then the
    test skips with the reason (`pytest_runtest_setup`). A live test its
    skip marks skip, or one with a fixture wider than the test, takes no
    lock (`_takes_the_lock`)."""
    if not _takes_the_lock(item):
        yield
        return
    import live_lock

    with live_lock.held(run=_run_id(item.config)) as why_not:
        item.stash[_LIVE_WHY_NOT] = why_not
        yield


_LIVE_WHY_NOT = pytest.StashKey[str | None]()


def _skipped_by_marks(item) -> bool:
    """Would pytest's skipping plugin skip `item` on its skip / skipif
    marks? (An `importorskip` or a fixture's skip cannot be known before
    setup: those tests still queue once for a turn they will not use.)"""
    from _pytest.skipping import evaluate_skip_marks

    return evaluate_skip_marks(item) is not None


def _takes_the_lock(item) -> bool:
    """A live test that will run: not one its marks skip, nor one with a
    fixture wider than the test (its setup fails it, row 605)."""
    return (item.get_closest_marker("live") is not None and not _skipped_by_marks(item)
            and not any(_wide_fixtures(item)))


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    """Before any fixture of a live test: refuse a fixture wider than the
    test (`_wide_fixtures`: it would be set up outside the lock, and is
    never set up here), then skip if the lock was not had. Per item, so
    xdist names the test and the rest of the run goes on; only tests that
    run are checked, so a deselected tier is never looked at (row 605). A
    test its skip / skipif marks skip is left to the skipping plugin,
    which runs next: a skip, not an error."""
    if item.get_closest_marker("live") is None or _skipped_by_marks(item):
        return
    wide = [f"{name} ({scope}-scoped)" for name, scope in _wide_fixtures(item)]
    if wide:
        pytest.fail("a live test's fixture wider than the test is set up outside the "
                    "live lock (tests/live_lock.py): open the device in the test or a "
                    "function-scoped fixture — it uses " + ", ".join(wide), pytrace=False)
    why_not = item.stash.get(_LIVE_WHY_NOT, None)
    if why_not:
        pytest.skip(why_not)


def _run_id(config) -> str:
    """This run's id, the same in each of its xdist workers (xdist's
    `testrunuid`), this process's own in a serial run — read from the
    config, not the environment, so a pytest a test starts in a
    subprocess (it inherits `PYTEST_XDIST_TESTRUNUID`) is another run."""
    wi = getattr(config, "workerinput", None)
    return f"xdist-{wi['testrunuid']}" if wi and wi.get("testrunuid") else f"pid-{os.getpid()}"


@pytest.fixture
def gl_window_ok():
    """Skip (with the reason) unless `glfw.init()` completes in a child
    process (tests/gl_probe.py). A test that opens a real GLFW window asks
    for this before its own `glfw.init()`; it runs after the live lock."""
    import gl_probe

    gl_probe.require()


@pytest.fixture
def ctx():
    """A standalone GL context of the test's own, released after it (skips
    where there is none). Per test, not per module: a Renderer has no
    release, so whatever a test builds lives as long as the context — one
    shared by a module grew a worker past 4 GB on Mesa's llvmpipe, which
    holds textures in the process (CI's runner, 16 GB for four workers).
    test_golden_frames.py and test_graph_frame.py keep their own, and make
    it current again before each test: releasing this one leaves no context
    current, and GL calls go to the current one."""
    moderngl = pytest.importorskip("moderngl")
    try:
        c = moderngl.create_context(standalone=True)
    except Exception as e:  # noqa: BLE001 — any GL failure means skip
        pytest.skip(f"no standalone GL context available: {e}")
    yield c
    c.release()


@pytest.fixture(autouse=True)
def _library_home(tmp_path):
    # set in os.environ directly, not through monkeypatch: a test that calls
    # monkeypatch.undo() mid-way would otherwise drop the variable and run
    # its remaining lines against the owner's real home
    before = os.environ.get("HYPERSPACE_HOME")
    os.environ["HYPERSPACE_HOME"] = str(tmp_path / "home")
    yield
    if before is None:
        os.environ.pop("HYPERSPACE_HOME", None)
    else:
        os.environ["HYPERSPACE_HOME"] = before


@pytest.fixture(autouse=True)
def _a_launch_waits_for_its_read(monkeypatch):
    """A launch waits `devicelist.LAUNCH_S` for the first read of the shared list, which a
    loaded machine can pass, and then says the library isn't answering, as it should (row
    803). Tests are about what that read found, so the ceiling is out of reach; the
    stalled tests of `test_devicelist.py` set their own."""
    from hyperspace import devicelist, displays

    monkeypatch.setattr(devicelist, "LAUNCH_S", devicelist.SYNC_S)
    monkeypatch.setattr(displays, "LAUNCH_S", displays.SYNC_S)


@pytest.fixture(autouse=True)
def _no_real_process_list(monkeypatch):
    """No test reads the machine's process list: `ps -axo …` answers with no
    rows, unless the test patches `subprocess.run` itself (a later setattr
    wins). `tools/migrate_library.py --apply` asks it whether Hyperspace is
    open (`app_running`) and refuses if so, and the suite does open it:
    `test_quit_signal.py` launches the real app, which another xdist worker's
    migration then saw and refused over (PR #458's CI, fast tier 0; on the
    owner's Mac it would be the owner's own running app). Every other
    command goes through untouched."""
    import subprocess

    real = subprocess.run

    def run(args, *a, **k):
        if isinstance(args, (list, tuple)) and list(args[:2]) == ["ps", "-axo"]:
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        return real(args, *a, **k)

    monkeypatch.setattr(subprocess, "run", run)


@pytest.fixture(autouse=True)
def _no_real_midi(monkeypatch):
    """No test reaches the machine's MIDI: the port lists are empty and an
    open raises, unless the test patches mido itself (a later setattr wins).
    A real scan creates a CoreMIDI client, which reaches the owner's desk
    and, when CoreMIDI refuses one, aborts the process inside rtmidi where
    no `except` can catch it (the crash of 2026-10-04 22:36). `midiports`
    asks for no client here, and starts each test with nothing asked."""
    import mido

    from hyperspace import midiports

    def closed(name=None, *a, **k):
        raise OSError(f"the tests have no MIDI ports ({name})")

    monkeypatch.setattr(mido, "get_input_names", list)
    monkeypatch.setattr(mido, "get_output_names", list)
    monkeypatch.setattr(mido, "open_input", closed)
    monkeypatch.setattr(mido, "open_output", closed)
    monkeypatch.setattr(midiports, "_create_client", lambda: 0)
    monkeypatch.setattr(midiports, "_gate", midiports._Gate())


@pytest.fixture(autouse=True)
def _no_real_hid(monkeypatch):
    """No test reaches the machine's game controllers over hidapi (plan
    42): `hid.available()` says no, so no pad entry makes a hub, opens a
    DualSense exclusively, writes its light bar or fights a running app.
    A test that wants the hid road builds its hub over a fake enumerate
    and opener, or patches `available` back (a later setattr wins)."""
    from hyperspace.pads import hid
    monkeypatch.setattr(hid, "available", lambda: False)


@pytest.fixture(autouse=True)
def _no_real_joysticks(monkeypatch):
    """No test reads the machine's GLFW joysticks: none is present and a
    GUID, buttons, hats and axes are empty, unless the test patches the
    getter itself (a later setattr wins). Before GLFW is initialised the
    real getters say nothing anyway; after a test in the same worker has
    called `glfw.init()` (the real-GL ones) they read whatever pad the Mac
    has on index 0 — a Joy-Con (L), 2026-11-03 — and a test that faked
    the buttons but not the GUID read that pad's model (row 605)."""
    import glfw

    monkeypatch.setattr(glfw, "joystick_present", lambda j: False)
    monkeypatch.setattr(glfw, "get_joystick_guid", lambda j: None)
    for name in ("get_joystick_buttons", "get_joystick_hats", "get_joystick_axes"):
        monkeypatch.setattr(glfw, name, lambda j: None)


@pytest.fixture(autouse=True)
def _renderers_draw_todays_frame(request, monkeypatch):
    """Plan 36 T3 (W3): the app's `Renderer` starts on the empty frame
    (`graph.EMPTY`, black) until a loadable patch's graph lands. The tests' bare
    renderers draw a scene to look at, so here — the tests' word, never the
    app's — a new one is handed today's frame as the one-way migration
    writes it for a section-less old loadable patch (`graphmigrate.wired_wiring(
    Wiring())`). A test marked `empty_frame` gets the app's own."""
    if request.node.get_closest_marker("empty_frame") is not None:
        return
    from hyperspace import render
    from hyperspace.graph import Wiring
    from hyperspace.graphmigrate import wired_wiring

    init = render.Renderer.__init__

    def today(self, *a, **k):
        init(self, *a, **k)
        # (plan 90 H3: the dream is an effect a graph wires, never a state a
        # renderer is made with — today's frame, with no look-back or dream)
        self.wiring = wired_wiring(Wiring())

    monkeypatch.setattr(render.Renderer, "__init__", today)


@pytest.fixture(autouse=True)
def _graph_page_starts_on_the_full_canvas(request, monkeypatch):
    """Plan 36 T6 (D4): the GRAPH page's **preset only** chip starts lit in
    the app, hiding the controllers and modulation. The page tests look at
    the whole canvas, so theirs starts off; tests/test_graph_patch_only.py
    turns it back on."""
    from hyperspace import ui_graph

    if request.node.name == "test_default_is_on":
        return
    monkeypatch.setattr(ui_graph, "PATCH_ONLY", False)


@pytest.fixture(autouse=True)
def _no_undo_left_installed():
    """`undo.install` is one per process (the app has one Undo): a test
    that installs one must not leave it for the next test's push sites."""
    yield
    leave_no_undo()


def leave_no_undo() -> None:
    """What the next test on this worker must not inherit from `undo`'s module state. A
    panel drawn by a test sets `_hand` from live ImGui (`ui_pane.left`), and it moves the
    latch's focus; a load inside its settle time leaves `_loading` on a dead stack, and
    the next ⌘Z shuts whatever deck is installed."""
    from hyperspace import undo

    undo.install(None)
    undo.install_meta(None)
    undo.by_hand(False)
    undo._loading = None


def opened_last(home, show: str):
    """A home whose last opened show is `show` (library.LAST_INSTALL)."""
    from pathlib import Path

    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    (home / "last_install").write_text(f"{show}\n")
    return home


# ------------------------------------------------ plan 19: a home like the owner's

# in NIGHT TWO: a pad of clip row 4 the owner re-aimed, as its desk row,
# and a device knob the owner learned (knob 1–8, target)
OWNER_PAD = {"source": "note:2:56", "target": "fx.acid.on", "op": "toggle", "feedback": "led"}
# the meta row of bindings.json the owner changed: (source, new target)
OWNER_ROW = ("cc:0:15", "master.gain")


def old_shape_pads() -> list[dict]:
    """The sixteen shape pads of clip rows 4 and 5 as a loadable patch saved before
    plan 19 WP2 holds them in its `desk` (`loadable.desk_json` of the rows
    `apc40.DEFAULT_MAP` had on the patch layer): pad k of row 4 sets shape
    k, pad k of row 5 shape 8 + k."""
    from hyperspace import apc40, loadable
    from hyperspace.routing import Binding

    return loadable.desk_json(
        Binding(f"note:{k}:{apc40.N_CLIP[3 + row]}", "view.shape", "set", float(8 * row + k),
                feedback="led", on=apc40.GREEN, layer="preset")
        for row in range(2) for k in range(8))


def boot_home(home):
    """The app's construction order (app.main), headless, over `home`: the
    library, the registry, the table from `<home>/bindings.json`, the router,
    the loadable patches and the startup loadable patch."""
    from types import SimpleNamespace

    from hyperspace import lfo, loadable, routing, tempo
    from hyperspace.analysis import Analyser
    from hyperspace.analyzer import Analyzer
    from hyperspace.control import Control
    from hyperspace.fx import FxState
    from hyperspace.library import Library
    from hyperspace.params import build_registry
    from hyperspace.view import ViewState

    chain = Analyzer(Analyser())
    control = Control(chain)
    view = ViewState()
    lib = Library(home, period=0.0)
    reg = build_registry(view, control, SimpleNamespace(chain=chain), lib.install,
                         fx=FxState())
    lib.on_layout("band", control.apply_layout)
    lib.extra("band", lambda: {"layout": chain.layout()})
    lib.on_load("band", control.scene_loaded)
    control.library = lib
    clock = tempo.Clock(now=lambda: 0.0)
    tempo.register(reg, clock)
    lfo.register(reg, lfo.LFOs(), clock)
    table = routing.Bindings.load(routing.bindings_path(home), legacy_midi=None)
    routing.register_desk(reg, table)
    lib.attach(reg)
    router = routing.Router(reg, table)
    loaded_patch = loadable.LoadedPatch(lib, reg, router)
    lib.install.load_startup()
    return SimpleNamespace(lib=lib, reg=reg, view=view, control=control, chain=chain,
                           router=router, loaded_patch=loaded_patch, clock=clock, home=home)


def far_pads() -> list[str]:
    """The sources of the bank's sixteen pads on clip rows 4 and 5 (slots
    9–24), in slot order."""
    from hyperspace import apc40, library

    return [f"note:{ch}:{n}" for n, ch in apc40.BANK_PADS[library.F_KEYS:]]


def tree(home, *, but: tuple[str, ...] = ()) -> dict:
    """Every file under `home` — {path: (bytes, mtime_ns)} — less those
    whose relative path starts with one of `but`: what "untouched, byte
    for byte" compares."""
    from pathlib import Path

    home = Path(home)
    return {p.relative_to(home).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in sorted(home.rglob("*"))
            if p.is_file() and not p.relative_to(home).as_posix().startswith(but)}


# ---------------------------------------------------------------- undo's oracle
# `Undo.tick` reads its fingerprint only when a write marked (writes.py). In
# every test each tick takes it all the same, and a change nothing marked
# fails the test: at a show that edit would be on no stack.

def unmarked_lines(stack, old, new) -> list[str]:
    """What changed between two fingerprints of `stack`, in words."""
    out = [f"{pid}: {a!r} → {b!r}" for pid, a, b in zip(new[0], old[1], new[1], strict=False)
           if a != b]
    parts = ("routes", "desk", "macros", "tag", "modifiers", "banks", "rows", "players")
    return out + [name for name, a, b in zip(parts, old[2:], new[2:], strict=True) if a != b]


@pytest.fixture(autouse=True)
def undo_oracle():
    from hyperspace import undo
    unmarked: list[str] = []
    undo.oracle = lambda stack, old, new: unmarked.extend(unmarked_lines(stack, old, new))
    yield unmarked
    undo.oracle = None
    assert not unmarked, f"written with no mark (hyperspace/writes.py): {unmarked[:8]}"
