"""Helpers for the moved desk-map test."""

from hyperspace import apc40


def _old_map() -> list[tuple[str, str]]:
    """The unsorted apc40.DEFAULT_MAP: its 113 (source, target) pairs,
    frozen here so the sorting can be checked against it."""
    a = apc40
    knobs = ("trim", "exp", "trn", "pre", "post", "atk", "dec", "thr")
    planes = ("ZW", "XW", "YW", "XY", "XZ", "YZ")
    view = ("shape.1.bright", "shape.1.speed", "instances.1.count", "pattern.1.mix",
            "instances.1.amplitude", "instances.1.rate", "pattern.1.media_alpha", "shape.1.scale")
    n = lambda num, ch=0: f"note:{ch}:{num}"
    return [
        *[(f"cc:*:{cc}", f"band.sel.{k}") for k, cc in zip(knobs, a.DEVICE_KNOBS)],
        *[(f"cc:0:{0x30 + i}", p) for i, p in enumerate(view)],
        *[(f"cc:{i}:{a.CC_FADER}", f"band.ctl.{i}.post") for i in range(6)],
        (f"cc:6:{a.CC_FADER}", "band.ctl.dyn"), (f"cc:7:{a.CC_FADER}", "band.ctl.trim"),
        (f"cc:0:{a.CC_MASTER}", "output.dim"),
        (f"cc:0:{a.CC_XFADE}", "output.xfade"),
        (f"cc:0:{a.CC_CUE}", "shape.1.form"),
        *[(n(a.N_SELECT, i), "band.select") for i in range(6)],
        *[(n(a.N_ACTIVATOR, i), f"shape.1.plane.{pl}") for i, pl in enumerate(planes)],
        *[(n(a.N_SOLO, i), f"band.ctl.{i}.fn") for i in range(6)],
        *[(n(a.N_ARM, i), f"band.ctl.{i}.reset") for i in range(6)],
        *[(n(a.N_CLIP[0], k), "preset.select") for k in range(8)],
        *[(n(a.N_CLIP[1], k), "band.preset") for k in range(8)],
        *[(n(a.N_CLIP[2], k), "band.preset") for k in range(3)],
        *[(n(a.N_CLIP[2], 4 + k), "instances.1.motion") for k in range(4)],
        *[(n(a.N_CLIP[3], k), "shape.1.form") for k in range(8)],
        *[(n(a.N_CLIP[4], k), "shape.1.form") for k in range(8)],
        (n(a.N_SCENE[0]), "shape.1.points"), (n(a.N_SCENE[1]), "shape.1.lines"),
        (n(a.N_SCENE[2]), "shape.1.faces"), (n(a.N_SCENE[3]), "shape.1.rotate"),
        (n(a.N_SCENE[4]), "shape.1.reset"), (n(a.N_STOP_ALL), "band.reload"),
        (n(a.N_PLAY), "audio.play"), (n(a.N_STOP), "audio.stop"), (n(a.N_REC), "audio.mic"),
        (n(a.N_TAP), "tempo.tap"), (n(a.N_NUDGE_P), "tempo.nudge"),
        (n(a.N_NUDGE_M), "tempo.nudge"), (n(a.N_METRO), "lfo.trigger"),
        (n(a.N_QUANT), "preset.next"), (n(a.N_UP), "shape.1.bright"), (n(a.N_DOWN), "shape.1.bright"),
        (n(a.N_RIGHT), "band.select"), (n(a.N_LEFT), "band.select"),
        (n(a.N_DEVICE_ON), "ui.panel"), (n(a.N_DETAIL), "ui.cheatsheet"),
        (n(a.N_CLIPTRACK), "audio.restart"), (n(a.N_MASTER_SEL), "overlay.on"),
        (n(a.N_PAN), "overlay.passthrough"),
    ]


def _layer_by_plan(source: str) -> str | None:
    """The three layer tables, as a rule over the control."""
    a = apc40
    kind, ch, num = source.split(":")
    num = int(num)
    if kind == "cc":
        if num in a.DEVICE_KNOBS:
            return "global"
        if num in a.TRACK_KNOBS or num == a.CC_CUE:
            return "preset"
        if num == a.CC_FADER:
            return "global"     # S1–S8: the audio strip under SHIFT (track faders)
        return None                                        # MASTER, crossfader
    ch = int(ch)
    if num in a.N_SCENE[:4]:
        return None             # the render toggles: invariant
    if num == a.N_CLIP[1] or (num == a.N_CLIP[2] and ch < 3):
        return "global"                                    # the analyzer presets
    if (num in (a.N_ACTIVATOR, *a.N_SCENE, a.N_UP, a.N_DOWN)
            or (num == a.N_CLIP[2] and ch >= 4)):
        return "preset"
    return None                                            # the invariant buttons


