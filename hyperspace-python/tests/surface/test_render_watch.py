"""The red banner and the status line's dream rate through the control API: the
render watch's lines and whether a dismiss lets any go, the ``dismiss`` verb,
the dream worker's steps a second, and which rotation planes an analyzer's
lane drives; each the panel's alone."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from hyperspace import routing
from hyperspace.params import Registry
from hyperspace.surface import PANEL, Batch, Command, Surface
from hyperspace.surface.refusal import Refusal


class Watch:
    """A render watch: a live line, and kept warnings a dismiss lets go."""

    def __init__(self, live=(), kept=()):
        self.live, self.kept = list(live), list(kept)

    def alerts(self) -> list[str]:
        return self.live + self.kept

    @property
    def dismissible(self) -> bool:
        return bool(self.kept)

    def dismiss(self) -> None:
        self.kept = []


def _api(**deck):
    api = Surface(deck=NS(reg=Registry(), **deck))
    return api, api.hello("panel", role=PANEL)


def _land(api, me, *commands, dry=False):
    return api.land(Batch(me.id, tuple(commands), "banner", dry=dry), me)


def test_with_no_render_watch_the_banner_says_nothing():
    api, me = _api()
    assert api.alerts(me) == {"lines": [], "dismissible": False}


def test_the_banner_reads_the_app_s_render_watch_over_the_deck_s():
    api, me = _api(render_watch=Watch(live=["the deck's"]))
    assert api.alerts(me) == {"lines": ["the deck's"], "dismissible": False}
    api.render_watch = Watch(live=["render stalled"], kept=["covered"])
    assert api.alerts(me) == {"lines": ["render stalled", "covered"], "dismissible": True}


def test_a_render_watch_that_raises_is_said_as_a_line():
    class Broken(Watch):
        def alerts(self) -> list[str]:
            raise RuntimeError("no window")
    api, me = _api(render_watch=Broken())
    assert api.alerts(me)["lines"] == ["render watch: RuntimeError: no window"]


def test_a_dismiss_lets_the_kept_lines_go_and_the_live_one_stays():
    rw = Watch(live=["render stalled"], kept=["covered"])
    api, me = _api(render_watch=rw)
    assert _land(api, me, Command("dismiss"), dry=True).ok and rw.kept == ["covered"]
    got = _land(api, me, Command("dismiss"))
    assert got.ok and got.results == [{"verb": "dismiss"}]
    assert api.alerts(me) == {"lines": ["render stalled"], "dismissible": False}


def test_a_dismiss_with_no_render_watch_is_refused_in_words():
    api, me = _api()
    got = _land(api, me, Command("dismiss"))
    assert not got.ok and "no render watch" in got.refusal.words


def test_the_dream_rate_is_the_worker_s_steps_a_second_and_none_without_one():
    api, me = _api(renderer=NS(fx=NS(dream_source=NS(stats=lambda: {"hz": 6.6}))))
    assert api.dream_rate(me) == pytest.approx(6.6)
    api, me = _api(renderer=NS(fx=NS(dream_source=None)))
    assert api.dream_rate(me) == 0.0


def test_a_lane_names_the_rotation_planes_it_drives_with_a_push_s_direction():
    rows = [routing.Binding("lane@bass:0", "shape.1.rate.xy", "push", 0.5),
            routing.Binding("lane@bass:0", "shape.1.rate.zw", "push", -0.5),
            routing.Binding("lane@bass:0", "shape.1.bright", "push", 0.5),
            routing.Binding("lane@bass:1", "shape.1.rate.xw", "push", 0.5)]
    api, me = _api(router=NS(table=routing.Bindings(rows)))
    assert api.lane_planes(me, "lane@bass", 0) == ["xy forward", "zw reverse"]
    assert api.lane_planes(me, "lane@kick", 0) == []
    assert api.lane_planes(me, "lane@bass", "0").code == "bad-value"
    api, me = _api()
    assert api.lane_planes(me, "lane@bass", 0) == []


def test_the_reads_and_the_verb_are_the_panels_alone():
    api, _me = _api(render_watch=Watch(kept=["covered"]))
    t = api.hello("telephone")
    for got in (api.alerts(t), api.dream_rate(t), api.lane_planes(t, "lane@bass", 0)):
        assert isinstance(got, Refusal) and got.code == "role"
    assert not _land(api, t, Command("dismiss")).ok
