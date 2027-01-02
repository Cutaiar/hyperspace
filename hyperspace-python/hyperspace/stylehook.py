"""The Style effect's Python half (`shaders/fx/style.glsl`, `// @hook style`): the
picture on ``image`` redrawn in the look of the one on ``aux``, by the Style's worker
(`stylework.StyleWorker`, a process of its own with torch). How the pictures go there and
its answer comes back, and what one live style means, is `pairhook`'s."""

from __future__ import annotations

from typing import Any

from .pairhook import Pair

QUALITY = ("low", "normal", "high")     # `u_quality`'s choices, in their stored order
PATCH_SIDE = 384            # the patch's square, px (`stylenet.READ_MOST`)
DETAIL_FULL = 0.25          # the detail the answer's alpha 1 stands for (`stylenet.DETAIL_FULL`)

# the strip (`fx.sections`): what is played, then how it follows, then what is set before a show
SECTIONS = (
    {"title": "Look", "risk": "safe", "note": "Nothing here can lose the picture.",
     "rows": (("marks", "reach"), ("medium", "fine"), ("colour", "light"))},
    {"title": "Time", "risk": "safe", "note": "How it follows the patch and the picture.",
     "rows": (("steady", "freeze"),)},
    {"title": "Setup", "risk": "cut", "folded": True,
     "note": "Changes its rate and the marks themselves: choose it before a show.",
     "rows": (("quality",),)},
)


def params_of(values: dict[str, Any]) -> dict[str, Any]:
    """The worker's knobs from an instance's values (`style.<n>.*`)."""
    q = int(values.get("quality", 1))
    return {"marks": float(values.get("marks", 1.0)), "medium": float(values.get("medium", 1.0)),
            "fine": float(values.get("fine", 1.0)), "steady": float(values.get("steady", 0.5)),
            "freeze": bool(int(values.get("freeze", 0))),
            "quality": QUALITY[min(max(q, 0), len(QUALITY) - 1)]}


PAIR = Pair("style", lambda chain, name: params_of(chain.state.values.get(name, {})),
            lambda work: (min(PATCH_SIDE, work[0]), min(PATCH_SIDE, work[0])), square=True,
            answer="styled", uniforms={"u_detail_full": DETAIL_FULL})
gl_of, tick, forget, release, run = PAIR.gl_of, PAIR.tick, PAIR.forget, PAIR.release, PAIR.run


def advance(spec, values: dict, dt: float) -> None:
    """No drives: the style's own time is the worker's."""
