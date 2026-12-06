"""A patch's groups are its `groups` key."""

from hyperspace import loadable, schema

NOITA_CORE = ["render:warp.1", "render:doublevision.1", "render:fractals.1"]
ENTRY = {"id": "group.1", "name": "noita core", "nodes": NOITA_CORE, "open": False}


def test_the_key_absent_is_no_groups():
    """A patch's GRAPH groups are its `groups` key; no key is no group."""
    assert loadable.GROUPS_KEY == "groups"
    assert schema.groups_of({"schema": loadable.SAVE_SCHEMA}) == []
    assert schema.groups_of({"groups": [ENTRY]}) == [ENTRY]
    assert schema.groups_of(None) == []
