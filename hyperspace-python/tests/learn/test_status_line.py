"""What a learn says: one status line per outcome."""

# ruff: noqa: F811

from support.paired_axes import rig  # noqa: F401 — the fixture

from hyperspace.learn import PAIR_WANT


def test_each_learn_outcome_is_one_status_line_and_the_count_moves(rig):
    learn = rig.learn
    n = learn.said_n
    learn.arm("shape.1.speed")
    learn.learn_source("hand:3")
    assert learn.last and not learn.refused
    assert rig.table.owner("shape.1.speed").source == "hand:3"
    landed = learn.said_n
    assert landed > n

    def refused_pair() -> int:
        """The count the refusing press alone moves."""
        learn.arm("shape.1.faces", PAIR_WANT)          # a toggle has no two directions
        learn.learn_pad_button("hat:N")
        assert not learn.refused
        before = learn.said_n
        learn.learn_pad_button("hat:S")
        return learn.said_n - before

    assert refused_pair() == 1
    assert learn.refused and learn.last
    words = learn.last
    assert refused_pair() == 1
    assert learn.refused and learn.last == words
