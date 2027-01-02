"""The Transfer effect's Python half (`shaders/fx/transfer.glsl`, `// @hook transfer`): the
footage on ``image`` redrawn by a diffusion network with the picture on ``aux`` as its
live control, in the effect's worker (`transferwork.TransferWorker`, a process of its own
with torch). How the pictures go there and its answer comes back is `pairhook`'s.

The footage's own words, its **prompt**, and the **Prepare** switch are params this half
adds (`declare`). The prompt is the patch's and is saved with it; Prepare is not. While the
footage is a file a media channel plays straight into ``image``, each picture goes with
the file and the place in it (`FxChain.clip`), so the worker can prepare the whole clip."""

from __future__ import annotations

from typing import Any

from .pairhook import Pair

QUALITY = ("fast", "normal")    # `u_quality`'s choices, in their stored order
PROMPT, PREPARE = "prompt", "prepare"
EXTRAS = (PROMPT, PREPARE)      # the params `declare` adds, by key
PROMPT_MOST = 300               # characters: the network reads about 75 words' worth
CONTROL_SIDE = 480              # the control, px on its short side
KNOBS = ("amount", "scale", "detail", "follow", "material", "smoothing", "freedom")

# the strip (`fx.sections`): what is played, then the footage, then what makes it be prepared again
SECTIONS = (
    {"title": "Control", "risk": "safe", "note": "Played live: none of these needs the footage prepared again.",
     "rows": (("amount", "smoothing"), ("scale", "detail"), ("material", "follow"))},
    {"title": "Footage", "risk": "cost",
     "note": "What the footage shows, in a few words, and its frames made ready ahead. Another prompt needs "
             "them prepared again.",
     "rows": ((PROMPT,), (PREPARE,))},
    {"title": "Setup", "risk": "cost", "folded": True,
     "note": "Each needs the footage prepared again: try them on a paused frame, then prepare the clip.",
     "rows": (("freedom", "quality"),)},
)


def declare(r, name: str, label: str, group: str, values: dict[str, Any]) -> None:
    """Node `name`'s prompt and its Prepare switch on registry `r`, kept in its `values`."""
    values.setdefault(PROMPT, "")
    values.setdefault(PREPARE, False)

    def put(key: str, x: Any) -> None:
        dict.__setitem__(values, key, x)

    r.text(f"{name}.{PROMPT}", f"{label} footage prompt", lambda: values.get(PROMPT, ""),
           lambda s: put(PROMPT, " ".join(str(s).split())[:PROMPT_MOST]), group=group,
           tip="What the footage shows, in a few words: its things, its place, its light. Say nothing of "
               "the control.")
    r.toggle(f"{name}.{PREPARE}", f"{label} prepare the clip", lambda: bool(values.get(PREPARE, False)),
             lambda on: put(PREPARE, bool(on)), group=group, persist=False, modulatable=False,
             tip="On: every frame of the clip is made ready between the live pictures, so the control is the "
                 "only work left. Kept on this computer, so a clip is prepared once.")


def params_of(values: dict[str, Any]) -> dict[str, Any]:
    """The worker's knobs from an instance's values (`transfer.<n>.*`)."""
    q = int(values.get("quality", 1))
    return {**{k: float(values.get(k, 0.0)) for k in KNOBS},
            "quality": QUALITY[min(max(q, 0), len(QUALITY) - 1)],
            PROMPT: str(values.get(PROMPT, "")), PREPARE: bool(values.get(PREPARE, False))}


def _job(chain, name: str) -> dict[str, Any]:
    return {**params_of(chain.state.values.get(name, {})), "clip": getattr(chain, "clip", None)}


def _control(work: tuple[int, int]) -> tuple[int, int]:
    k = min(CONTROL_SIDE / min(work), 1.0)
    return max(round(work[0] * k), 1), max(round(work[1] * k), 1)


def _through(chain, name: str) -> bool:
    """At Amount 0 the footage plays as it is, at its own rate."""
    return float(chain.state.values.get(name, {}).get("amount", 1.0)) <= 0.0


PAIR = Pair("transfer", _job, _control, square=False, answer="drawn", through=_through)
gl_of, tick, release, run = PAIR.gl_of, PAIR.tick, PAIR.release, PAIR.run


def forget(chain) -> None:
    """A patch landed: nothing of the last one's pictures is kept, and no clip of its own is
    prepared until Prepare is turned on for it."""
    PAIR.forget(chain)
    for values in chain.state.values.values():
        if values.get(PREPARE):
            dict.__setitem__(values, PREPARE, False)


def advance(spec, values: dict, dt: float) -> None:
    """No drives: its own time is the worker's."""
