"""A hot reload of the media modules keeps what is running: the mixer is
re-classed keeping its stream, and state made before a field existed gets
it on first use."""

from __future__ import annotations

import numpy as np
import pytest
from support.media_mixer import DT, opened, rig

from hyperspace.media import mixer as M
from hyperspace.media.channels import Channels, MediaSources, NoResolver


def test_a_reload_keeps_the_stream_and_reaches_the_new_callback(monkeypatch):
    m, _, f = rig("shared:a.mp4", values={"shared:a.mp4": 0.5})
    m.channels["a"].play_audio = True
    m.poll(DT, 0.0)
    s = opened(m, f)

    # the class the live mixer had before a save: the module's own `Mixer`, an older one
    before = type("Mixer", (M.Mixer,), {"__module__": M.__name__})
    m.mixer.__class__ = before
    del m.mixer.__dict__["errors"]              # a field the saved module added
    m.poll(DT, 0.1)
    assert type(m.mixer) is M.Mixer and f.made == [s] and not s.closed
    assert m.mixer.errors == 0                  # backfilled from a fresh one's default
    seen = []
    old = M.Mixer._callback
    monkeypatch.setattr(M.Mixer, "_callback",
                        lambda self, *a: seen.append(1) or old(self, *a))
    s.pull()                                    # (its first block fades in)
    assert np.allclose(s.pull(), 0.5) and seen == [1, 1]


@pytest.mark.parametrize("case", ["no_mixer", "no_sources"])
def test_state_made_before_a_field_existed_gets_it_on_first_use(case):
    if case == "no_mixer":
        m, _, _ = rig("shared:a.mp4")
        del m.sources.__dict__["mixer"]          # (the mixer is the sources')
        m.poll(DT, 0.0)
        assert isinstance(m.mixer, M.Mixer)
        return
    old = Channels.__new__(Channels)
    res = NoResolver()
    old.__dict__.update(resolver=res, channels={}, _closed=False)
    assert old.resolver is res and isinstance(old.sources, MediaSources)
    assert "resolver" not in old.__dict__
