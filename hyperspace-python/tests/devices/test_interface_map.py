"""The interface map's pure functions."""

import pytest

from hyperspace import bandrig, deviceentry
from hyperspace import interface_map as im
from hyperspace.players import NAMES


def an(role, source, taps, name=""):
    return {"role": role, "kind": "analyzer", "source": source, "taps": taps, "name": name}


def test_taps_and_channels_round_trip():
    for picked in ([1], [3, 5], [4, 2, 8]):
        assert im.channels_of(im.taps_for(picked, 8)) == picked


def test_taps_share_gain_evenly_as_the_band_rig_does():
    assert im.taps_for([2], 4) == [[2, 1.0]]
    assert im.taps_for([1, 2], 4) == [[1, 0.5], [2, 0.5]]
    assert im.taps_for([1, 2, 3], 4) == bandrig.taps_of((1, 2, 3))


@pytest.mark.parametrize("picked, n, words", [
    ([], 4, "at least one"),
    ([0], 4, "from 1 to 4"),
    ([5], 4, "from 1 to 4"),
    ([-1], 4, "from 1"),
    ([2, 2], 4, "twice"),
    ([True], 4, "from 1 to 4"),
    ([1.5], 4, "from 1 to 4"),
    ([1], 0, "no channels"),
])
def test_bad_picks_raise_readable_errors(picked, n, words):
    with pytest.raises(ValueError, match=words):
        im.taps_for(picked, n)


def test_channels_of_skips_malformed_pairs():
    assert im.channels_of([[1, 1.0], "x", [], [3, 0.5]]) == [1, 3]
    assert im.channels_of(None) == []


def test_next_role_is_first_free_for_the_interface():
    assert im.next_role([], "scarlett") == "scarlett-1"
    held = [an("scarlett-1", "scarlett", [[1, 1.0]]), an("scarlett-3", "scarlett", [[2, 1.0]])]
    assert im.next_role(held, "scarlett") == "scarlett-2"
    held.append(an("scarlett-2", "scarlett", [[3, 1.0]]))
    assert im.next_role(held, "scarlett") == "scarlett-4"


def test_next_role_skips_a_role_any_entry_holds():
    other = [{"role": "scarlett-1", "kind": "midi"}]
    assert im.next_role(other, "scarlett") == "scarlett-2"


def test_next_role_skips_player_names_and_the_daw_sink(monkeypatch):
    monkeypatch.setattr(deviceentry, "DAW_ROLE", "scarlett-1")
    assert im.next_role([], "scarlett") == "scarlett-2"
    name = min(NAMES)
    assert im.next_role([], name).startswith(f"{name}-")


def test_next_role_ignores_other_interfaces_numbering():
    held = [an("blackhole-1", "blackhole", [[1, 1.0]])]
    assert im.next_role(held, "scarlett") == "scarlett-1"


def test_analyzer_entry_has_the_config_shape():
    e = im.analyzer_entry("scarlett", "scarlett-1", "  Vox ", (3, 4))
    assert set(e) == {"role", "kind", "source", "taps", "name"}
    assert (e["kind"], e["source"], e["name"]) == ("analyzer", "scarlett", "Vox")
    assert e["taps"] == [[3, 0.5], [4, 0.5]]
    d = im.analyzer_entry("scarlett", "scarlett-2")
    assert d["taps"] == deviceentry.ANALYZER["taps"] and d["name"] == ""
    d["taps"][0][0] = 9
    assert deviceentry.ANALYZER["taps"] == [[1, 1.0]]


def test_rows_list_this_interfaces_analyzers_in_order():
    entries = [
        {"role": "scarlett", "kind": "audio-in"},
        an("b", "scarlett", [[2, 1.0]], "Bass"),
        an("x", "other", [[2, 1.0]]),
        an("a", "scarlett", [[1, 0.5], [3, 0.5]]),
    ]
    got = im.rows(entries, "scarlett")
    assert [r.role for r in got] == ["b", "a"]
    assert got[0] == im.Row("Bass", "b", (2,), ())
    assert got[1].channels == (1, 3) and got[1].name == ""


def test_a_channel_tapped_by_two_analyzers_is_reported_not_refused():
    entries = [an("a", "s", [[1, 0.5], [2, 0.5]]), an("b", "s", [[2, 1.0]]),
               an("c", "s", [[5, 1.0]])]
    got = {r.role: r.overlap for r in im.rows(entries, "s")}
    assert got == {"a": ("b",), "b": ("a",), "c": ()}
    assert im.taps_for([2], 8) == [[2, 1.0]]


def test_channel_labels_use_names_then_numbers():
    assert im.channel_labels(["s:1", "s:2"], 3) == ["s:1", "s:2", "3"]
    assert im.channel_labels(None, 2) == ["1", "2"]
    assert im.channel_labels(["s:1"], 0) == []


def test_validate_name_strips_caps_and_refuses_control_characters():
    assert im.validate_name("  Lead vox  ") == "Lead vox"
    assert im.validate_name("") == ""
    assert len(im.validate_name("x" * 500)) == im.NAME_MAX
    for bad in ("a\tb", "a\nb", "a\x00b"):
        with pytest.raises(ValueError, match="print"):
            im.validate_name(bad)


@pytest.mark.parametrize("bad", ["a\u200bb", "a\u202eb", "a\u00a0b", "a\ufeffb", "a\u2028b"])
def test_validate_name_refuses_what_does_not_print(bad):
    with pytest.raises(ValueError, match="print"):
        im.validate_name(bad)


def test_a_name_is_cut_reports_when_validate_name_would_cut():
    assert not im.name_is_cut("  " + "x" * im.NAME_MAX + " ")
    assert im.name_is_cut("x" * (im.NAME_MAX + 1))


def test_channels_of_and_rows_list_a_repeated_channel_once():
    assert im.channels_of([[1, 1.0], [2, 1.0], [1, 0.5]]) == [1, 2]
    got = im.rows([an("a", "s", [[3, 1.0], [3, 1.0]])], "s")
    assert got[0].channels == (3,)


def test_gains_of_sums_a_repeated_channel_and_skips_malformed_pairs():
    assert im.gains_of([[1, 0.5], [1, 0.25], "x", [2, 1.0]]) == {1: 0.75, 2: 1.0}


def test_retaps_re_evens_an_even_share_so_a_new_analyzer_follows_taps_for():
    assert im.retaps([[1, 1.0]], [1, 3], 4) == im.taps_for([1, 3], 4)
    assert im.retaps([[1, 0.5], [2, 0.5]], [2], 4) == [[2, 1.0]]
    assert im.retaps([], [2, 4], 4) == im.taps_for([2, 4], 4)


def test_retaps_keeps_the_gain_of_every_channel_that_stays():
    held = [[1, 0.8], [2, 0.3]]
    assert im.retaps(held, [1], 4) == [[1, 0.8]]
    assert im.retaps(held, [2, 1], 4) == [[2, 0.3], [1, 0.8]]


def test_retaps_gives_a_new_channel_the_mean_of_the_gains_that_stay():
    held = [[1, 0.8], [2, 0.4]]
    assert im.retaps(held, [1, 2, 3], 4) == [[1, 0.8], [2, 0.4], [3, pytest.approx(0.6)]]
    assert im.retaps([[1, 0.9]], [2], 4) == [[2, 1.0]]
    assert im.retaps([[1, 0.9], [2, 0.2]], [3], 4) == [[3, 1.0]]


def test_retaps_drops_channels_the_interface_lacks_and_refuses_when_none_is_left():
    assert im.retaps([[7, 1.0]], [7, 2], 4) == [[2, 1.0]]
    assert im.retaps([[1, 1.0]], [1, 9], 4) == [[1, 1.0]]
    with pytest.raises(ValueError, match="at least one"):
        im.retaps([[7, 1.0]], [7], 4)
    with pytest.raises(ValueError, match="no channels"):
        im.retaps([[1, 1.0]], [1], 0)
