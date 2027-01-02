"""Helpers the pad tests of this part share: the recorded Edge's windows and
motion, a recorded Joy-Con's motion, and a DualSense USB tape written to disk."""

import json
import struct
from pathlib import Path

from support.pads_joycon_real import calibration as joycon_calibration
from support.pads_joycon_real import windows as joycon_windows
from support.pads_sony import usb_report

from hyperspace.pads import gesture, models, nintendo, sony
from hyperspace.pads import tape as padtape

EDGE_TAPE = Path(__file__).resolve().parent.parent / "fixtures" / "pads" / "edge-bt-excerpt.jsonl"
NAMES = {i: n for n, i in models.CANON.items()}


def edge_windows() -> dict[str, list[tuple[float, bytes]]]:
    rows = [json.loads(line) for line in EDGE_TAPE.read_text().splitlines()]
    assert rows[0] == {"tape": "hyperspace.padtape/1", "model": "edge", "transport": "bluetooth"}
    out: dict[str, list] = {}
    name = None
    for d in rows[1:]:
        if "note" in d:
            name = d["note"]
            out[name] = []
        else:
            out[name].append((d["t"], bytes.fromhex(d["r"])))
    return out


def edge_held(name: str) -> set[str]:
    frames = [sony.decode(r, bluetooth=True) for _, r in edge_windows()[name]]
    return {NAMES[i] for i in NAMES if all(f.buttons[i] for f in frames)}


def edge_motion(name: str) -> dict[str, float]:
    """The motion lanes at the end of a step, the reports replayed in time
    through the nominal calibration (the tape holds no feature report)."""
    m, cal, last = gesture.Motion(), sony.Calibration(), None
    for t, r in edge_windows()[name]:
        f = sony.decode(r, bluetooth=True)
        m.step(cal.gyro_dps(f.gyro), cal.accel_g(f.accel), 0.0 if last is None else t - last)
        last = t
    return dict(zip(gesture.MOTION_LANES, m.lanes(), strict=True))


def joycon_motion(name: str) -> dict[str, float]:
    """The motion lanes at the end of a step, the reports replayed in time
    through the flash's calibration and the Joy-Con's axis map."""
    m, cal, last = gesture.Motion(), joycon_calibration(), None
    amap = nintendo.AXIS_MAP
    for t, r in joycon_windows()[name]:
        f = nintendo.decode(r, "l", cal)
        m.step(amap.pick(cal.gyro_dps(f.gyro), amap.gyro), amap.pick(cal.accel_g(f.accel), amap.accel),
               0.0 if last is None else t - last)
        last = t
    return dict(zip(gesture.MOTION_LANES, m.lanes(), strict=True))


def tape(tmp_path, times, gyro_z=2000):
    """A DualSense USB tape: one report at each of `times`, the gyro's z
    at `gyro_z` raw."""
    lines = [json.dumps({"tape": padtape.TAPE_SCHEMA, "model": "dualsense", "transport": "usb"})]
    for t in times:
        rep = usb_report()
        struct.pack_into("<3h", rep, 1 + 15, 0, 0, gyro_z)
        struct.pack_into("<I", rep, 1 + 27, round(t * 3e6))   # its sensor clock
        lines.append(json.dumps({"t": t, "r": bytes(rep).hex()}))
    path = tmp_path / "pad.jsonl"
    path.write_text("\n".join(lines) + "\n")
    return path, bytes(rep)


def one_turn(reader, raw, dt):
    """What one report of `raw` turns over `dt`, as the reader sums it."""
    samples = reader.codec.gyro_of(raw, reader)
    return [dt * v for v in (gesture._banded(d)
                             for d in reader.calibration.gyro_dps(samples[0]))]
