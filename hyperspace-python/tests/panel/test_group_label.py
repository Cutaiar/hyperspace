"""The label a control shows inside a group: the group's title dropped from the
front of the param's label, its first letter capitalised; the param's own label
untouched."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from hyperspace import ui_fields


@pytest.mark.parametrize("title, label, shown", [
    ("Camera 1", "Camera 1 yaw", "Yaw"),
    ("Camera 1", "Camera 1 field of view", "Field of view"),
    ("Instances 1", "Instances 1 spacing", "Spacing"),
    ("Camera 1", "Camera 2 yaw", "Camera 2 yaw"),
    ("Camera 1", "Camera 10 yaw", "Camera 10 yaw"),
    ("Camera 1", "Camera 1", "Camera 1"),
    ("Camera 1", "yaw", "yaw"),
    ("", "Camera 1 yaw", "Camera 1 yaw"),
])
def test_a_label_loses_its_groups_title_only_when_it_starts_with_it(title, label, shown):
    assert ui_fields.group_label(title, label) == shown


def test_words_follow_the_innermost_group_and_an_explicit_label_wins():
    a = NS(label="Camera 1 yaw")
    assert ui_fields.words_of(a) == "Camera 1 yaw"
    ui_fields._TITLES.append("Camera 1")
    try:
        assert ui_fields.words_of(a) == "Yaw"
        assert ui_fields.words_of(a, "Heading") == "Heading"
    finally:
        ui_fields._TITLES.pop()
    assert a.label == "Camera 1 yaw"
