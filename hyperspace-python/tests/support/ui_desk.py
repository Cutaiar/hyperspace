from hyperspace import apc40


def _control(glyph: str) -> apc40.Control:
    return next(c for c in apc40.LAYOUT if c.glyph == glyph)
