"""A loadable patch's document as the file text a save writes."""

from hyperspace import loadable


def save_text(r, name):
    return loadable.dumps(r.loaded_patch.document(name))
