"""The recorded Joy-Con (L) tape and its calibration, shared by the Joy-Con tests."""

import json
from pathlib import Path

from hyperspace.pads import nintendo

HERE = Path(__file__).resolve().parent.parent
TAPE = HERE / "fixtures" / "pads" / "joycon-bt-excerpt.jsonl"
FINDINGS = HERE.parent / "docs" / "plans" / "assets" / "46-joycon" / "joycon-findings.json"


def windows() -> dict[str, list[tuple[float, bytes]]]:
    rows = [json.loads(line) for line in TAPE.read_text().splitlines()]
    assert rows[0] == {"tape": "hyperspace.padtape/1", "model": "joycon-l",
                       "transport": "bluetooth"}
    out: dict[str, list] = {}
    name = None
    for d in rows[1:]:
        if "note" in d:
            name = d["note"]
            out[name] = []
        else:
            out[name].append((d["t"], bytes.fromhex(d["r"])))
    return out


def calibration() -> nintendo.Calibration:
    """The flash as the probe read it, then the stick's rest as the app
    takes it at connect (`recentre`), from the tape's own still step."""
    found = json.loads(FINDINGS.read_text())
    records = {int(a, 16): bytes.fromhex(h) for a, h in found["flash"].items()}
    cal = nintendo.calibration(records, "l")
    rest = [nintendo.raw_sticks(r)[0] for _, r in windows()["still"]]
    return nintendo.recentre(cal, "l", rest)
