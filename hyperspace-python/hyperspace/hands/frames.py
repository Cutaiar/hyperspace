"""One tracking frame as a row of numbers, for the channel between the program that reads the hands
(`leapsource`) and the engine: what `leapwire.LeapSource.snapshot` gives, and back.

A leaf: `spec` alone."""

from __future__ import annotations

from .spec import BONES, DIGITS, FEATURES, SIDES

COUNT = 1 << 20                     # a frame's number goes round here, where an f32 still holds it
_KEYS = tuple(FEATURES)
_BONE = 3 + 3 + 1 + 4               # prev, next, width, rot
_DIGITS = len(DIGITS) * len(BONES) * _BONE
_PALM = 3 + 3 + 3 + 1               # palm, normal, direction, width
# a hand: is it there; its confidence; each feature, and which there are; is there a skeleton, with
# its palm; are there digits, and they; is there an arm, and it
_HAND = 1 + 1 + 2 * len(_KEYS) + 1 + _PALM + 1 + _DIGITS + 1 + _BONE
WIDTH = 1 + len(SIDES) * _HAND


def _bone(b: dict) -> list[float]:
    return [*b["prev"], *b["next"], b["width"], *b["rot"]]


def _hand(hand: tuple[dict, float] | None, skel: dict | None) -> list[float]:
    if hand is None:
        return [0.0] * _HAND
    feats, conf = hand
    out = [1.0, conf, *(feats.get(k, 0.0) for k in _KEYS), *(float(k in feats) for k in _KEYS)]
    sk = skel or {"palm": (0.0,) * 3, "normal": (0.0,) * 3, "direction": (0.0,) * 3, "width": 0.0, "digits": [], "arm": None}
    out += [float(skel is not None), *sk["palm"], *sk["normal"], *sk["direction"], sk["width"], float(bool(sk["digits"]))]
    out += [v for d in sk["digits"] for b in d for v in _bone(b)] or [0.0] * _DIGITS
    return out + [float(sk["arm"] is not None), *(_bone(sk["arm"]) if sk["arm"] is not None else [0.0] * _BONE)]


def flat(seq: int, hands: dict, skel: dict) -> list[float]:
    """Frame number `seq`: side → (features, confidence), side → skeleton."""
    return [float(seq % COUNT), *(v for s in SIDES for v in _hand(hands.get(s), skel.get(s)))]


def read(row: tuple[float, ...]) -> tuple[int, dict, dict]:
    """`flat`'s number and two dicts."""
    hands: dict = {}
    skels: dict = {}
    at = 1

    def take(n: int) -> tuple[float, ...]:
        nonlocal at
        at += n
        return row[at - n:at]

    def bone() -> dict:
        return {"prev": take(3), "next": take(3), "width": take(1)[0], "rot": take(4)}
    for side in SIDES:
        here, conf = take(2)
        feats, had = take(len(_KEYS)), take(len(_KEYS))
        some = take(1)[0]
        sk = {"palm": take(3), "normal": take(3), "direction": take(3), "width": take(1)[0]}
        digits = take(1)[0]
        bones = [[bone() for _ in BONES] for _ in DIGITS]
        arm, last = take(1)[0], bone()
        if here:
            hands[side] = ({k: v for k, v, h in zip(_KEYS, feats, had, strict=True) if h}, conf)
            if some:
                skels[side] = {**sk, "digits": bones if digits else [], "arm": last if arm else None}
    return int(row[0]), hands, skels
