"""Pictures by name and the effect files a client can add: the picker's tiles
are the engine's list, grouped and searched by it, and a tile's picture is a
texture handle and its cell, asked for by kind and id."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from hyperspace import surface
from hyperspace.surface import pictures
from hyperspace.surface.refusal import BAD_COMMAND, REFUSED


class Cache:
    """The renderer's effect previews, as far as a picture's ask reaches."""

    def __init__(self):
        self.wanted: list = []

    def picture(self, name, t=None):
        if name != "wave":
            return None
        return NS(glo=7), (0.0, 0.0), (0.2, 0.25 if t is None else 0.5)

    def want(self, stills, loop=None):
        self.wanted.append((list(stills), loop))


def _deck(files, known, renderer=None):
    gs = NS(files=lambda: set(files), fx=NS(files=known))
    return NS(reg={}, table=None, loaded_patch=NS(graph=gs), renderer=renderer)


def _spec(name, label, family="", order=50, tip="", aux=False):
    return NS(name=name, label=label, family=family, order=order, tip=tip, aux=aux)


@pytest.fixture()
def api():
    cache = Cache()
    known = {"wave": _spec("wave", "Wave", "Move", tip="Ripples it."),
             "glow": _spec("glow", "Glow", "Light", aux=True)}
    s = surface.Surface(deck=_deck(["wave", "glow", "mystery"], known,
                                   NS(effect_previews=lambda: cache)))
    s.cache = cache
    s.me = s.hello("panel", role=surface.PANEL)
    return s


def test_every_effect_file_is_listed_by_family_one_with_no_spec_under_its_name(api):
    got = api.effects(api.me)
    tiles = {t["name"]: t for _, group in got["families"] for t in group}
    assert set(tiles) == {"wave", "glow", "mystery"}
    assert tiles["mystery"]["label"] == "mystery" and tiles["glow"]["aux"]
    assert tiles["wave"] == {"name": "wave", "label": "Wave", "tip": "Ripples it.", "aux": False}
    assert got["first"] in tiles


def test_the_search_filters_the_tiles_and_names_the_one_enter_takes(api):
    got = api.effects(api.me, "ripples")
    assert [t["name"] for _, g in got["families"] for t in g] == ["wave"]
    assert got["first"] == "wave"
    none = api.effects(api.me, "no such words")
    assert none == {"families": [], "first": None}
    assert api.effects(api.me, 3).code == BAD_COMMAND
    bare = surface.Surface(deck=NS(reg={}, table=None))
    assert bare.effects(bare.hello("panel", role=surface.PANEL)).code == REFUSED


def test_a_picture_is_its_texture_handle_and_cell_by_kind_and_id(api):
    assert api.picture(api.me, pictures.EFFECT, "wave") == {
        "glo": 7, "uv0": (0.0, 0.0), "uv1": (0.2, 0.25)}
    assert api.picture(api.me, pictures.EFFECT, "wave", 1.5)["uv1"] == (0.2, 0.5)
    assert api.picture(api.me, pictures.EFFECT, "glow") is None          # not made yet
    assert api.picture(api.me, "thumbnail", "wave").code == BAD_COMMAND


def test_an_ask_reaches_the_renderer_and_a_headless_deck_answers_none(api):
    assert api.ask_pictures(api.me, pictures.EFFECT, ["wave", "glow"], play="wave") is None
    assert api.cache.wanted == [(["wave", "glow"], "wave")]
    assert api.ask_pictures(api.me, pictures.EFFECT, "wave").code == BAD_COMMAND
    headless = surface.Surface(deck=_deck(["wave"], {}))
    me = headless.hello("panel", role=surface.PANEL)
    assert headless.picture(me, pictures.EFFECT, "wave") is None
    assert headless.ask_pictures(me, pictures.EFFECT, ["wave"]) is None


def test_the_tile_is_the_previews_size():
    from hyperspace import previews

    assert (pictures.EFFECT_W, pictures.EFFECT_H) == (previews.PREVIEW_W, previews.PREVIEW_H)


def test_a_shapes_glyph_is_its_cell_of_the_first_decks_atlas():
    class Glyphs:
        wanted = 0

        def want(self):
            self.wanted += 1

        def picture(self, i):
            return (NS(glo=9), (0.0, 0.0), (0.1, 0.1)) if i == 3 else None

    cache = Glyphs()
    s = surface.Surface(deck=_deck([], {}, NS(shape_glyphs=lambda: cache)))
    me = s.hello("panel", role=surface.PANEL)
    assert s.picture(me, pictures.GLYPH, "3") == {"glo": 9, "uv0": (0.0, 0.0), "uv1": (0.1, 0.1)}
    assert s.picture(me, pictures.GLYPH, "4") is None
    assert s.picture(me, pictures.GLYPH, "cube") is None
    assert s.ask_pictures(me, pictures.GLYPH, []) is None and cache.wanted == 1
