"""Helpers the hands tests of this part share: fake-hand geometry, a router
double, the interaction-box rigs and sweeps, and the learn drivers."""

import math

from support.hands import FakeSource, hand, make_app, rig, run


def tilt(rad):
    """A right palm pitched up by rad."""
    return (0.0, math.sin(rad), -math.cos(rad))


def rolled(deg):
    """A palm normal rolled by `deg` about the fingers' axis."""
    a = math.radians(deg)
    return (math.sin(a), -math.cos(a), 0.0)


def ax(r, name):
    return r.io.axis(name)


def fresh_app(tmp_path, name):
    """A host half in its own directory, for a test that needs several."""
    d = tmp_path / name
    d.mkdir()
    return make_app(d)


class FakeRouter:
    def __init__(self):
        self.fed = []
        self.labels, self.gates, self.rests, self.names = {}, {}, {}, {}

    def feed(self, scheme, vec):
        self.fed.append((scheme, vec))


BOX = {"x": (-200.0, 200.0), "y": (80.0, 400.0), "z": (-150.0, 150.0)}


class SkelSource(FakeSource):
    """A FakeSource that also hands out a skeleton per hand (`snapshot`)."""

    def snapshot(self):
        return self.seq, self.clock(), self.hands, {s: {"palm": s} for s in self.hands}


def boxed(tmp_path=None, box=BOX, **cfg):
    r = rig(tmp_path, **cfg)
    r.io.box = dict(box) if box is not None else None
    return r


def pct(vals):
    """The sweep's own rule: the 2nd and 98th percentile."""
    v = sorted(vals)
    return v[int(0.02 * (len(v) - 1))], v[int(0.98 * (len(v) - 1))]


def tri(j, n):
    return (j % n) / (n - 1)


def wide(j, side="right"):
    """A hand sweeping x 20…200, y 120…320, z −90…90 mm, out of step."""
    return hand(side, pos=(20.0 + 180.0 * tri(j, 20), 120.0 + 200.0 * tri(j, 15),
                           -90.0 + 180.0 * tri(j, 12)))


def sweep(r, path, seconds=1.0):
    """A whole calibration sweep of `path(j)` → hands; the palms it saw."""
    r.io.start_calibration(seconds)
    seen, j = [], 0
    while r.io._cal is not None:
        assert j < 1000
        hs_ = path(j)
        hs_ = hs_ if isinstance(hs_, tuple) else (hs_,)
        seen += [(h.palm.position.x, h.palm.position.y, h.palm.position.z) for h in hs_]
        run(r, 1, *hs_)
        j += 1
    return seen


def same(a, b):
    return len(a) == len(b) and all((math.isnan(x) and math.isnan(y)) or x == y
                                    for x, y in zip(a, b))


def hand_learn(r, app, pid, pose, want=None):
    """Arm `pid` and move until the learn completes: `pose(k)` is the hand
    on frame k. Returns the param's performer."""
    run(r, 1, pose(0), learn=app.learn, router=app.router)
    app.learn.arm(pid, want)
    for k in range(1, 12):
        run(r, 1, pose(k), learn=app.learn, router=app.router)
        if app.learn.learning is None:
            break
    assert app.learn.learning is None and app.learn.pending is None
    return app.table.owner(pid)


def rolling(k):
    return hand(normal=rolled(8.0 * k))


def rising(k):
    return hand(pos=(0.0, 200.0 + 20.0 * k, 0.0))


def wrong_hand_cases():
    """Two measured cases, as frames of (left, right) hands (None: not in
    view). In both the left hand is the one meant and the right hand travels
    further."""
    # the left hand rolls slowly on purpose while the right hand, the one
    # that armed the learn with the mouse, travels in from the edge
    entering = [(hand("left", pos=(-120.0, 200.0, 0.0), normal=rolled(2.0 * k)),
                 None if k < 2 else hand("right", pos=(330.0 - 25.0 * k, 200.0, 0.0)))
                for k in range(40)]
    # both hands in the box: the left rolls 29 degrees, and then goes on (a
    # roll needs 45 to win), while the right drops 150 mm
    dropping = [(hand("left", pos=(-120.0, 200.0, 0.0), normal=rolled(min(2.9 * k, 60.0))),
                 hand("right", pos=(120.0, 320.0 - min(15.0 * k, 150.0), 0.0)))
                for k in range(40)]
    return {"the right hand travels in": entering, "the right hand drops": dropping}


def play(r, app, frames) -> int | None:
    """Feed the frames; the frame number at which the learn completed."""
    for k, (left, right) in enumerate(frames):
        run(r, 1, *[h for h in (left, right) if h is not None],
            learn=app.learn, router=app.router)
        if app.learn.learning is None:
            return k
    return None
