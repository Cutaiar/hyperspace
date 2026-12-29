"""Patch-document helpers the meta-rule tests share with other test files."""

import copy

from support.graph_groups import BREATH


def _with(**more):
    doc = copy.deepcopy(BREATH)
    for k, v in more.items():
        doc[k] = doc[k] + v if isinstance(doc[k], list) else {**doc[k], **v}
    return doc
