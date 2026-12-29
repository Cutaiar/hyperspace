"""A fitted body's joints and bounds: the fifteen joints by name (`JOINTS`)
and by index (`J`), the heights a person may be, the most a term of the
fit's cost may weigh, the capsules the body is made of (`TUBES`) and the
fit's cost terms by name and label (`TERMS`).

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
ITERATIONS_MAX = 30                    # the settle's steps a frame, at most

# (name, joint a, joint b, radius in heights): the capsules the body is made of
TUBES = (
    ("spine", "pelvis", "neck", 0.065),
    ("head", "neck", "head", 0.055),
    ("shoulders", "l_shoulder", "r_shoulder", 0.035),
    ("l_flank", "l_shoulder", "l_hip", 0.045),
    ("r_flank", "r_shoulder", "r_hip", 0.045),
    ("hips", "l_hip", "r_hip", 0.050),
    ("l_upper_arm", "l_shoulder", "l_elbow", 0.028),
    ("l_forearm", "l_elbow", "l_wrist", 0.023),
    ("r_upper_arm", "r_shoulder", "r_elbow", 0.028),
    ("r_forearm", "r_elbow", "r_wrist", 0.023),
    ("l_thigh", "l_hip", "l_knee", 0.042),
    ("l_shin", "l_knee", "l_ankle", 0.030),
    ("r_thigh", "r_hip", "r_knee", 0.042),
    ("r_shin", "r_knee", "r_ankle", 0.030),
)

# the fit's cost terms, in the fit's order (`skeleton.TERMS`): (name, label)
TERMS = (
    ("centroids", "centroids → tubes"),
    ("coverage", "tubes → data"),
    ("free space", "free space"),
    ("bones", "bone lengths"),
    ("limits", "joint limits"),
    ("collisions", "collisions"),
    ("prediction", "prediction"),
    ("rest", "rest pose"),
    ("speed", "speed limit"),
)
