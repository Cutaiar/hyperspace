"""An effect slider's readout is drawn whole inside the pane at any value: an `amount` param, whose
ends read "0" and "0.5" while the values between read "0.0718", keeps room for its widest readout."""

from __future__ import annotations

import pytest
from support.ui_pane import _st

from hyperspace import ui_fields, ui_graph
from panel._1 import strip

WIDTHS = [pytest.param(ui_graph.SIDE_MIN, id="SIDE_MIN"), pytest.param(ui_graph.SIDE_W, id="SIDE_W")]

AMOUNTS = ("displace.1.amount", "bloom.1.amount")


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("pid", AMOUNTS)
def test_an_amount_readout_between_its_ends_is_drawn_inside_the_pane(tmp_path, monkeypatch,
                                                                     pid, width):
    with strip(tmp_path, monkeypatch, pid.rsplit(".", 1)[0]) as (r, d, _fx):
        _st(r)["side_w"] = width
        p = r.reg[pid]
        p.set_norm(0.72)
        shown = p.text()
        assert len(shown) > max(len(p.fmt(p.lo)), len(p.fmt(p.hi)))   # wider than either end
        drawn: list[tuple[str, float]] = []
        real = ui_fields.text

        def text(dl, x, y, h, s, font, size, col):
            w = real(dl, x, y, h, s, font, size, col)
            drawn.append((s, x + w))
            return w
        monkeypatch.setattr(ui_fields, "text", text)
        d.run(d.wait(4))
        (px, _py), (pw, _ph) = _st(r)["details_rect"]
        ends = [x1 for s, x1 in drawn[-200:] if s == shown]
        assert ends, f"{shown!r} not drawn"
        assert max(ends) <= px + pw + 1

