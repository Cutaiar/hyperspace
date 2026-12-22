"""Pictures of an effect param's choices, for a picker that shows them: one image
shipped per param, `FOLDER`/``<effect file>.<key>.png``, a cell a choice in order, `COLS`
across, each `CELL_W` × `CELL_H`. `tools/pick_pictures.py` makes them.

A picture's id is ``<effect file>.<key>:<choice>``. `PickPictures` is a context's cache of
them: nothing is read until a page asks (`want`), then a thread decodes the image and
the frame's end uploads it (`make`), once a session.

Imports `glyphs` (its `Atlas`)."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from PIL import Image

from .glyphs import Atlas

FOLDER = Path(__file__).with_name("pick_images")
CELL_W, CELL_H = 160, 90        # px
COLS = 6                        # cells across an image
OF = "of"                       # the image's text: what it was made of, so a test sees it go stale
_NAME = re.compile(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*")


def path(name: str) -> Path:
    return FOLDER / f"{name}.png"


def cell(i: int) -> tuple[int, int]:
    """Choice `i`'s cell: its top left, px."""
    return (i % COLS) * CELL_W, (i // COLS) * CELL_H


def pixels(name: str) -> np.ndarray:
    """Image `name`, (h, w, 4) uint8."""
    with Image.open(path(name)) as im:
        return np.asarray(im.convert("RGBA"))


class PickPictures:
    """A context's images, by name."""

    def __init__(self, ctx) -> None:
        self.ctx = ctx
        self.images: dict[str, Atlas] = {}

    def want(self, ids) -> None:
        """These pictures are on show this frame."""
        for name in {str(pid).partition(":")[0] for pid in ids}:
            if name not in self.images:
                if _NAME.fullmatch(name) is None or not path(name).is_file():
                    continue
                self.images[name] = Atlas(self.ctx, lambda name=name: pixels(name), "pick-pictures")
            self.images[name].want()

    def picture(self, pid: str):
        """(texture, uv0, uv1) of picture `pid`; None until its image is up, or for a
        choice it has no cell for."""
        name, _, i = str(pid).partition(":")
        tex = getattr(self.images.get(name), "tex", None)
        if tex is None or not i.isdecimal():
            return None
        x, y = cell(int(i))
        w, h = tex.size
        if y + CELL_H > h:
            return None
        return tex, (x / w, y / h), ((x + CELL_W) / w, (y + CELL_H) / h)

    def make(self) -> bool:
        """`Atlas.make` of each; True when one was made. Never raises."""
        made = [a.make() for a in self.images.values()]     # every one, not up to the first made
        return any(made)

    def release(self) -> None:
        for a in self.images.values():
            a.release()
        self.images.clear()
