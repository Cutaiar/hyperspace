#!/usr/bin/env python3
"""Send Vive controller positions to Hyperspace as OSC.

Hyperspace on a Mac has no SteamVR to track a Vive, so the machine that does
(a Windows or Linux box with SteamVR and the base stations) runs this and
sends each controller's place to the Mac, where an `osc` device reads it:

    # on the SteamVR machine
    pip install openvr python-osc
    python vive_osc.py --host <the Mac's address> --port 9000

    # in the Mac's ~/Hyperspace/config.toml
    [[devices]]
    role = "vive"
    kind = "osc"
    port = 9000
    range = [-1.0, 1.0]
    axes = ["/left/x", "/left/y", "/left/z", "/left/trigger",
            "/right/x", "/right/y", "/right/z", "/right/trigger"]
    rest = 0.5

The place is in metres about `--centre` (x, y, z) in the standing universe
(y up, x to the right, the floor at 0), divided by `--reach`, so a controller
`reach` metres from the centre reads -1 or +1 and the OSC device's `range
= [-1, 1]` puts it on 0–1. The default centre is a person's chest, 1.2 m up.
A controller the tracker does not see sends nothing, and its lanes hold.

`lanes` and `message` are the whole of the maths and need no VR library;
`openvr` is imported only when the sender runs.
"""
from __future__ import annotations

import argparse
import time

SIDES = ("left", "right")
LANES = ("x", "y", "z", "trigger")


def lanes(position: tuple[float, float, float], centre: tuple[float, float, float],
          reach: float) -> tuple[float, float, float]:
    """`position` in metres as -1…+1 about `centre`, `reach` metres to an end,
    clamped."""
    return tuple(max(-1.0, min(1.0, (p - c) / reach)) for p, c in zip(position, centre, strict=True))


def message(side: str, position: tuple[float, float, float], trigger: float,
            centre: tuple[float, float, float], reach: float) -> list[tuple[str, float]]:
    """The OSC (address, value) pairs one controller sends: `/<side>/x`, `y`, `z`
    and `trigger` (0–1, sent on the same -1…+1 scale as the rest)."""
    x, y, z = lanes(position, centre, reach)
    return [(f"/{side}/x", x), (f"/{side}/y", y), (f"/{side}/z", z),
            (f"/{side}/trigger", trigger * 2.0 - 1.0)]


def _triple(text: str) -> tuple[float, float, float]:
    a = [float(v) for v in text.split(",")]
    if len(a) != 3:
        raise argparse.ArgumentTypeError("x,y,z in metres")
    return a[0], a[1], a[2]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--host", default="127.0.0.1", help="the Mac's address")
    ap.add_argument("--port", type=int, default=9000)
    ap.add_argument("--centre", type=_triple, default=(0.0, 1.2, 0.0))
    ap.add_argument("--reach", type=float, default=1.0)
    ap.add_argument("--rate", type=float, default=90.0, help="messages a second")
    args = ap.parse_args()

    import openvr     # DEBT: vive-osc-untested-on-hardware
    from pythonosc.udp_client import SimpleUDPClient

    vr = openvr.init(openvr.VRApplication_Other)
    client = SimpleUDPClient(args.host, args.port)
    roles = {"left": openvr.TrackedControllerRole_LeftHand,
             "right": openvr.TrackedControllerRole_RightHand}
    poses = (openvr.TrackedDevicePose_t * openvr.k_unMaxTrackedDeviceCount)()
    try:
        while True:
            vr.getDeviceToAbsoluteTrackingPose(openvr.TrackingUniverseStanding, 0, poses)
            for side, role in roles.items():
                i = vr.getTrackedDeviceIndexForControllerRole(role)
                if i == openvr.k_unTrackedDeviceIndexInvalid or not poses[i].bPoseIsValid:
                    continue
                m = poses[i].mDeviceToAbsoluteTracking
                _, state = vr.getControllerState(i)
                trigger = state.rAxis[1].x
                for address, value in message(side, (m[0][3], m[1][3], m[2][3]), trigger,
                                              args.centre, args.reach):
                    client.send_message(address, value)
            time.sleep(1.0 / args.rate)
    finally:
        openvr.shutdown()


if __name__ == "__main__":
    main()
