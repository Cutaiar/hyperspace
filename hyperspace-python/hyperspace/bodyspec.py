"""A fitted body's joints and bounds: the fifteen joints by name (`JOINTS`)
and by index (`J`), the heights a person may be, and the most a term of the
fit's cost may weigh.

A leaf of the standard library: what the fit (`skeleton`) runs by and what
the Kinect's pane (`ui_kinect`) draws and bounds its sliders by."""

from __future__ import annotations

JOINTS = ("pelvis", "neck", "head",
          "l_shoulder", "l_elbow", "l_wrist", "r_shoulder", "r_elbow", "r_wrist",
          "l_hip", "l_knee", "l_ankle", "r_hip", "r_knee", "r_ankle")
J = {name: i for i, name in enumerate(JOINTS)}
NJ = len(JOINTS)

HEIGHT_MIN, HEIGHT_MAX = 0.9, 2.3      # metres: a blob outside is not taken as a person
HEIGHT_DEFAULT = 1.75
WEIGHT_MAX = 1000.0                    # a term's weight, at most (0 is off)
