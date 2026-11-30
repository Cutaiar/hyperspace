"""Helpers the media loadable tests share with other test modules."""

from hyperspace import loadable


def save_text(r, name):
    return loadable.dumps(r.loaded_patch.document(name))
