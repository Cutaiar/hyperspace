"""A patch document with rows added to the breath patch."""

import copy

from support.graph_groups import BREATH


def _with(**more):
    doc = copy.deepcopy(BREATH)
    for k, v in more.items():
        doc[k] = doc[k] + v if isinstance(doc[k], list) else {**doc[k], **v}
    return doc
