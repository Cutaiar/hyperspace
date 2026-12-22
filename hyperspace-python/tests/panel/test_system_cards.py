"""SYSTEM's cards as data: the device tiles from the status rows, the frame trace's points."""

from __future__ import annotations

from hyperspace import devices, ui_system
from hyperspace.frametimes import BUDGET_MS


def _row(role, kind, status, n=0, last="", under=""):
    return {"role": role, "kind": kind, "words": devices.kind_words(kind), "status": status,
            "sources": n, "last": last,
            "under": under, "analyzer": kind == "analyzer"}


def test_a_status_is_a_state_a_chip_word_and_a_reason():
    assert ui_system.state_of("connected") == ("live", "live", "")
    assert ui_system.state_of("lost") == ("lost", "lost", "")
    assert ui_system.state_of("off") == ("off", "off", "")
    assert ui_system.state_of("error: port 9000 in use") == ("error", "error", "port 9000 in use")
    assert ui_system.state_of("waiting") == ("other", "waiting", "")


def test_tiles_put_analyzers_in_their_source_broken_first_off_last_and_a_missing_want_dashed():
    st = {"device_rows": [
        _row("leap", "hands", "off"),
        _row("apc40", "midi", "connected", 0, "Akai APC40  ·  12 bindings"),
        _row("scarlett", "audio-in", "connected", 2, "Scarlett 2i2"),
        _row("scar-1", "analyzer", "lost", 8, "", under="scarlett"),
        _row("bridge", "bridge", "error: port 9000 in use", 16),
        _row("mic-1", "analyzer", "connected", 8, "8 bands")],
        "wanted_rows": [
            {"role": "key", "state": "missing", "words": "not set up on this Mac",
             "count": "3 controls"},
            {"role": "apc40", "state": "lost", "words": "lost", "count": "6 controls"}]}
    ts = ui_system.tiles(st)
    assert [(t.role, t.state) for t in ts] == [
        ("bridge", "error"), ("apc40", "live"), ("scarlett", "live"), ("mic-1", "live"),
        ("key", "missing"), ("leap", "off")]
    by = {t.role: t for t in ts}
    assert [(a.role, a.state) for a in by["scarlett"].analyzers] == [("scar-1", "lost")]
    assert by["apc40"].last == "Akai APC40 · 12 bindings"
    assert by["apc40"].kind == "MIDI desk" and by["scarlett"].kind == "audio in · 2 sources"
    assert by["apc40"].waits == "the patch waits: 6 controls"
    assert by["bridge"].why == "port 9000 in use"
    assert by["key"].last == "not set up on this Mac · 3 controls wait"


def test_the_trace_keeps_each_buckets_longest_frame_and_marks_the_spikes():
    ms = [16.0] * 300
    ms[150] = 31.0
    pts, spikes = ui_system.trace_points(ms, 100.0, 50.0)
    assert len(pts) == 50                           # one point per two px
    assert pts[0][0] == 0.0 and pts[-1][0] == 100.0
    assert spikes == [25]                           # the bucket holding frame 150
    assert pts[25][1] == 50.0 - 31.0 / ui_system.TRACE_TOP_MS * 50.0
    # a frame past the top stands at the top; a machine slow throughout has no spike row
    assert ui_system.trace_points([500.0], 10.0, 50.0)[0][0][1] == 0.0
    slow = [120.0] * 100
    assert ui_system.trace_points(slow, 100.0, 50.0, ui_system.trace_top(120.0))[1] == []
    assert ui_system.trace_top(BUDGET_MS) == ui_system.TRACE_TOP_MS


def test_the_gpu_share_is_the_deck_on_airs_nodes_summed():
    st = {"gpu_decks": [{"deck": "deck 2", "on_air": False, "ms": {"x": 9.0}},
                        {"deck": "deck 1", "on_air": True, "ms": {"scene": 9.5, "out": 4.5}}]}
    assert ui_system.gpu_ms(st) == 14.0
    assert ui_system.gpu_ms({}) == 0.0


def test_a_tile_names_its_kind_in_the_registrys_words():
    named = {k: devices.kind_words(k) for k in ("midi", "osc", "kinect", "ndi", "audio-in",
                                                "gamepad", "analyzer", "no-such-kind")}
    assert named == {"midi": "MIDI desk", "osc": "OSC", "kinect": "Kinect", "ndi": "NDI in",
                     "audio-in": "audio in", "gamepad": "gamepad", "analyzer": "analyzer",
                     "no-such-kind": "no-such-kind"}
    assert all(devices.kind_words(k) for k in devices.kinds())


def _vision(**t):
    tracker = {"role": "room", "device": "Neural Engine", "ms": 6.4, "rate": 30.0, "wanted": True,
               "said": "", **t}
    return {"trackers": [tracker], "ane_w": 0.42, "gpu_w": 0.25, "gpu_busy": 0.12, "load_said": ""}


def test_the_vision_card_says_its_cost_what_it_runs_on_and_the_hardware_s_load():
    vis, ne, gpu = ui_system.vision_cards(_vision())
    assert vis[:2] == ("Vision", "6.4 ms") and vis[2][0] == "Neural Engine · 30 /s · room"
    assert ne[:2] == ("Neural Engine", "0.4 W") and ne[2][0] == ui_system.ANE_NO_SHARE
    assert gpu[:2] == ("GPU", "12%") and gpu[2][0] == "busy · 0.2 W"


def test_the_vision_card_says_why_it_has_no_figures():
    vis, ne, gpu = ui_system.vision_cards({**_vision(wanted=False), "ane_w": None, "gpu_w": None,
                                           "gpu_busy": None})
    assert vis[1] == "—" and vis[2][0].startswith("not asked")
    assert ne[1] == "—" and gpu[1] == "—" and gpu[2][0] == "busy"
    vis, _, _ = ui_system.vision_cards(_vision(said="the infrared starts with the next frame"))
    assert vis[1] == "—" and vis[2][0] == "the infrared starts with the next frame"
