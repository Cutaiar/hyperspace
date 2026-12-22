"""The pictures of the dive points' choices (`pickpics`): shipped whole, made of the points as they are,
and answered by name to a panel."""

from __future__ import annotations

import time
from types import SimpleNamespace as NS

import numpy as np
from PIL import Image

from hyperspace import mandel, pickpics, surface
from hyperspace.media.remote import Pictures

NAME = f"mandel.{mandel.DIVE_AT}"


def test_the_image_is_of_the_points_as_they_are():
    """After a change to `DIVE_POINTS`, `tools/pick_pictures.py` makes it again."""
    with Image.open(pickpics.path(NAME)) as im:
        assert im.text[pickpics.OF] == repr(mandel.DIVE_POINTS)


def test_every_point_has_a_picture_of_its_own():
    px = pickpics.pixels(NAME)[..., 0].astype(float)
    seen = []
    for i in range(1, len(mandel.DIVE_POINTS) + 1):
        x, y = pickpics.cell(i)
        cell = px[y:y + pickpics.CELL_H, x:x + pickpics.CELL_W]
        assert cell.shape == (pickpics.CELL_H, pickpics.CELL_W) and cell.std() > 15.0, i
        assert all(np.abs(cell - other).mean() > 10.0 for other in seen), i
        seen.append(cell)


def test_an_image_is_read_once_asked_for_and_answers_a_cell_a_choice(ctx):
    pics = pickpics.PickPictures(ctx)
    try:
        assert not pics.make() and pics.picture(f"{NAME}:1") is None
        pics.want([f"{NAME}:1", "mandel.nothing:1", "../x:1"])
        assert list(pics.images) == [NAME]
        end = time.monotonic() + 20.0
        while not pics.make() and time.monotonic() < end:
            time.sleep(0.01)
        tex, uv0, uv1 = pics.picture(f"{NAME}:{pickpics.COLS + 1}")
        w, h = tex.size
        assert (uv0[0] * w, uv0[1] * h) == (pickpics.CELL_W, pickpics.CELL_H)
        assert (uv1[0] * w, uv1[1] * h) == (2 * pickpics.CELL_W, 2 * pickpics.CELL_H)
        assert pics.picture(f"{NAME}:999") is None and pics.picture(f"{NAME}:x") is None
        assert not pics.make()
    finally:
        pics.release()


def test_a_panel_in_its_own_process_reads_the_image_itself(ctx):
    asked = []
    pics = Pictures(lambda server, pace: None, ctx=ctx)
    pics.attach(lambda *a, **k: asked.append(a))
    try:
        end = time.monotonic() + 20.0
        while (got := pics.picture("pick", f"{NAME}:1")) is None and time.monotonic() < end:
            pics.ask("pick", [f"{NAME}:1"])
            pics.frame()
            time.sleep(0.01)
        assert got["glo"] and got["uv0"] == (pickpics.CELL_W / (pickpics.COLS * pickpics.CELL_W), 0.0)
        assert asked == []
    finally:
        pics.close()


def test_the_engine_answers_from_the_first_decks_renderer():
    wanted = []
    cache = NS(want=wanted.append, picture=lambda pid: (NS(glo=7), (0.0, 0.0), (0.5, 0.5)) if pid == "a.b:1" else None)
    s = surface.Surface(deck=NS(reg={}, renderer=NS(pick_pictures=lambda: cache)))
    me = s.hello("panel", role="panel")
    s.ask_pictures(me, "pick", ["a.b:1"])
    assert wanted == [["a.b:1"]]
    assert s.picture(me, "pick", "a.b:1") == {"glo": 7, "uv0": (0.0, 0.0), "uv1": (0.5, 0.5)}
    assert s.picture(me, "pick", "a.b:2") is None
