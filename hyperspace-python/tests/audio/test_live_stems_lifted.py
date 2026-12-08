"""Real audio through BlackHole 16ch into a loadable patch the migration made of
the old casting: a device list with an interface ``bh`` on BlackHole 16ch and two
analyzers on it, ``kick`` tapping 13–14 and ``snare`` tapping 15–16, and a loadable
patch whose rows read both. The migration (`tools/migration/analyzernodes.py`) makes
each a node of the patch on ``bh`` and makes ``bh`` an input of this Mac; loaded on a
deck, a tone into 13 moves ``kick``'s lanes and route and not ``snare``'s, a tone into
15 the other way round. BlackHole loops each output channel back to the same input.

Channels 13–16 only: BlackHole mixes every client, and the live rig listens on 1–12.
Tones play from a process of their own (`support.live_audio`). Runs with
``HYPERSPACE_LIVE_AUDIO=1`` and BlackHole 16ch present (conftest)."""

import json
import time

import numpy as np
import pytest
from support import live_audio
from support.meta_controller import _pointed
from support.undo import boot

from hyperspace import schema
from hyperspace.bands import CEIL
from hyperspace.inputs import FILE, Inputs
from tools.migration import analyzernodes, loadables

pytestmark = [pytest.mark.live, pytest.mark.live_audio]

DEVICE = live_audio.DEVICE
SECS = 2.0
FRAME = 1 / 60
REST = 0.05          # a node's loudest lane at most this high (out / CEIL) is at rest
RISEN = 0.15         # …and the one hearing its tone reaches at least this
MOVED = 0.05         # a routed param moves past this off its base under its tone
TARGETS = {"kick": "shape.1.bright", "snare": "shape.1.speed"}
LIST = {"schema": "devices/1", "devices": [
    {"role": "bh", "kind": "audio-in", "device": DEVICE, "channels": 0, "rate": 0},
    {"role": "kick", "kind": "analyzer", "source": "bh", "taps": [[13, 0.5], [14, 0.5]]},
    {"role": "snare", "kind": "analyzer", "source": "bh", "taps": [[15, 0.5], [16, 0.5]]}]}


def _old_look() -> dict:
    return {"schema": f"{schema.LOADABLE_KIND}/26", "name": "stems-look", "note": "",
            "graph": {"frame": "wired", "nodes": [{"kind": "camera"}],
                      "wires": [{"from": "camera.1", "to": "scene.camera"},
                                {"from": "shape.1", "to": "scene.geometry"},
                                {"from": "scene", "to": "output.all.image"}]},
            "values": {"shape.1.bright": 0.2, "shape.1.speed": 0.2},
            "routes": [{"source": f"lane@{who}:1", "target": pid, "op": "push", "value": 0.6}
                       for who, pid in TARGETS.items()],
            "desk": [], "macros": {}}


def _listen(x, ins: Inputs, secs: float) -> tuple[dict[str, float], dict[str, float]]:
    """Real frames for `secs`: each node's loudest lane, and how far each routed param
    moved off its base, at most."""
    held = {lst.id: lst for lst in x.one.analyzers()}
    peak = dict.fromkeys(held, 0.0)
    params = {who: x.one.reg[pid] for who, pid in TARGETS.items()}
    base = {who: float(p.base) for who, p in params.items()}
    swing = dict.fromkeys(TARGETS, 0.0)
    end = time.monotonic() + secs
    while time.monotonic() < end:
        ins.poll(time.monotonic())
        x.audio.step(FRAME)
        x.audio.publish()
        x.one.router.modulate(FRAME)
        x.one.reg.apply()
        for who, lst in held.items():
            if lst.live:
                peak[who] = max(peak[who], float(np.max(lst.chain.lanes)) / CEIL)
        for who, p in params.items():
            swing[who] = max(swing[who], abs(float(p.value) - base[who]))
        time.sleep(FRAME)
    return peak, swing


def test_a_migrated_stems_look_hears_each_tone_on_its_own_node_only(tmp_path):
    lib, home = tmp_path / "lib", tmp_path / "mac"
    lib.mkdir()
    home.mkdir()
    (lib / "devices.json").write_text(json.dumps(LIST))
    rig, interfaces, _roles, _said = analyzernodes.rig_of(
        lib, home, devices_file="devices.json", copy_file="devices.last.json")
    doc = loadables.migrate(_old_look(), analyzers=rig).doc
    nodes = {e["id"]: (e["source"], e["taps"]) for e in doc["graph"]["nodes"]
             if e["kind"] == "analyzer"}
    assert nodes == {"kick": ("bh", [[13, 0.5], [14, 0.5]]),
                     "snare": ("bh", [[15, 0.5], [16, 0.5]])}
    made, _ = analyzernodes.inputs(None, interfaces)
    (home / FILE).write_text(json.dumps(made))

    x = _pointed(boot(tmp_path / "home"))
    x.audio = x.r.audio
    ins = Inputs.load(x.audio, home)
    ins.poll(time.monotonic())
    try:
        assert ins.inputs["bh"].status == "connected", ins.inputs["bh"].last
        x.one.loaded_patch.load_doc(doc)
        assert sorted(lst.id for lst in x.one.analyzers()) == ["kick", "snare"]
        hz = float(x.one.analyzers()[0].chain.spec[1].f)
        quiet, still = _listen(x, ins, 1.5)
        live_audio.play(13, hz, SECS)
        on13, moved13 = _listen(x, ins, SECS + 0.5)
        live_audio.wait()
        _listen(x, ins, 1.5)                      # the lanes fall back
        live_audio.play(15, hz, SECS)
        on15, moved15 = _listen(x, ins, SECS + 0.5)
        live_audio.wait()
    finally:
        live_audio.stop()
        ins.close()
    print(f"\n{DEVICE}, a {hz:g} Hz tone; loudest lane (kick, snare) and route swing "
          f"(kick, snare):"
          f"\n  silence     {quiet['kick']:.3f} {quiet['snare']:.3f}   "
          f"{still['kick']:.3f} {still['snare']:.3f}"
          f"\n  tone on 13  {on13['kick']:.3f} {on13['snare']:.3f}   "
          f"{moved13['kick']:.3f} {moved13['snare']:.3f}"
          f"\n  tone on 15  {on15['kick']:.3f} {on15['snare']:.3f}   "
          f"{moved15['kick']:.3f} {moved15['snare']:.3f}")
    assert all(v <= REST for v in quiet.values()), quiet
    assert on13["kick"] >= RISEN and on13["snare"] <= REST, on13
    assert on15["snare"] >= RISEN and on15["kick"] <= REST, on15
    assert moved13["kick"] > MOVED and moved15["snare"] > MOVED
