"""The VIEW section's rows: which show, by what is on."""

from __future__ import annotations

from hyperspace.view import shape_of
from panel._1 import view_page


def test_the_faces_opacity_shows_only_while_the_faces_are_on(tmp_path, monkeypatch):
    with view_page(tmp_path, monkeypatch) as (r, d):
        shape_of(r.view).faces = False
        d.run(d.wait(2))
        assert "shape.1.faces_opacity" not in d.rects
        shape_of(r.view).faces = True
        d.run(d.wait(2))
        x0, _, x1, _ = d.rect("shape.1.faces_opacity")
        assert x1 - x0 > 100
