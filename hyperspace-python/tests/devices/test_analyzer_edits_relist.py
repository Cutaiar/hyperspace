"""The registry follows an edit of the meta controller's analyzers: a removed analyzer is
closed and gone, its listener with it, and a changed one is opened again with its new
entry."""

from devices._13 import analyzer_set
from hyperspace import devices
from hyperspace.audio import AudioEngine

X = {"role": "x", "kind": "analyzer", "source": "mic", "taps": [[1, 1.0]]}


def rig(tmp_path, raw):
    eng = AudioEngine()
    store = analyzer_set(tmp_path, raw)
    reg = devices.DeviceRegistry(store.checked()[0], devices.Context(audio=eng), store=store)
    reg.open_all()
    return eng, store, reg


def by_role(reg):
    return {d.role: d for d in reg}


def test_a_removed_analyzer_closes_its_device_and_leaves_the_registry(tmp_path):
    _, store, reg = rig(tmp_path, [X])
    closed = []
    dev = by_role(reg)["x"]
    real = dev.close
    dev.close = lambda: (closed.append("x"), real())[1]
    assert store.remove_many(["x"]) == ["x"]
    assert reg.watch() is True
    assert "x" not in by_role(reg)
    assert closed == ["x"]


def test_an_updated_analyzer_is_opened_again_with_its_new_entry(tmp_path):
    eng, store, reg = rig(tmp_path, [X])
    before = by_role(reg)["x"]
    assert store.update("x", taps=[[2, 0.5]], name="vox")
    assert reg.watch() is True
    after = by_role(reg)["x"]
    assert after is not before
    lst = eng.analyzer("x")
    assert lst.taps == [(2, 0.5)] and lst.name == "vox"


def test_an_update_of_a_role_that_is_no_analyzer_changes_nothing(tmp_path):
    _, store, reg = rig(tmp_path, [X])
    assert store.update("mic", device="other") is False
    assert store.update("gone", name="y") is False
    assert reg.watch() is False


def test_removing_an_analyzer_drops_its_listener_from_the_engine(tmp_path):
    eng, store, reg = rig(tmp_path, [X])
    assert eng.analyzer("x") is not None
    store.remove_many(["x"])
    assert reg.watch() is True
    assert eng.analyzer("x") is None
