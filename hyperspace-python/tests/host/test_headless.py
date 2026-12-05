"""The headless rig the tools resave patches through."""

from __future__ import annotations

import json
import os

from hyperspace import headless, loadable


def _tree(root):
    return {p.relative_to(root).as_posix() for p in root.rglob("*")}


def test_resave_returns_the_apps_own_save_bytes_and_writes_nothing_outside_the_scratch(
        tmp_path, monkeypatch):
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "kept"))
    # the rig is wired as the app wires it
    app = headless.make_app(tmp_path / "home")
    ids = {p.id for p in app.reg}
    assert {"grip.on", "env.1.decay", "seq.1.1", "tempo.bpm", "lfo.1.rate",
            "desk.shift", "desk.save", "desk.slew"} <= ids
    assert app.loaded_patch.reg is app.reg and app.router.reg is app.reg
    assert app.loaded_patch.lib.base is app.lib and app.loaded_patch.router is app.router
    assert app.lib.reg is app.reg
    assert app.router.lfos is app.lfos and app.router.banks[app.envs.SCHEME] is app.envs
    assert app.router.sequencer is app.seq and app.router.seq_envs is app.envs
    bare_app = headless.make_app(tmp_path / "bare", env_seq=False)
    assert not {"env.1.decay", "seq.1.1"} & {p.id for p in bare_app.reg}
    assert "lfo.1.rate" in {p.id for p in bare_app.reg}
    assert app.envs.SCHEME not in bare_app.router.banks
    assert "sequencer" not in vars(bare_app.router)

    # a user's patch file, carrying a pose
    saved = app.loaded_patch.save_as("MINE")
    assert loadable.POSE_KEY in loadable.shape_state(json.loads(saved.read_text()))
    src = tmp_path / "outside" / "mine.json"
    src.parent.mkdir()
    src.write_bytes(saved.read_bytes())

    # what the app's own save writes for that file, in a library of its own
    (tmp_path / "ref" / loadable.GROUP).mkdir(parents=True)
    ref = headless.make_app(tmp_path / "ref", machine=tmp_path / "ref_machine")
    (tmp_path / "ref" / loadable.GROUP / "mine.json").write_bytes(src.read_bytes())
    ref.lib.load(loadable.GROUP, "mine")
    expected = ref.loaded_patch.save_as(ref.lib.current(loadable.GROUP)).read_bytes()

    before = _tree(tmp_path)
    data, notes, name, unknown = headless.resave(src, tmp_path / "scratch")
    # (nothing is wired in it: the empty frame, said)
    assert data == expected and notes == [loadable.NO_GRAPH_SAID] and unknown == []
    assert name == ref.lib.current(loadable.GROUP)
    assert loadable.POSE_KEY in loadable.shape_state(json.loads(data))
    assert os.environ["HYPERSPACE_HOME"] == str(tmp_path / "kept")
    added = _tree(tmp_path) - before
    assert added and all(a == "scratch" or a.startswith("scratch/") for a in added)
    assert src.read_bytes() == saved.read_bytes()

    # the pose only where the file had one
    doc = json.loads(src.read_text())
    loadable.shape_state(doc).pop(loadable.POSE_KEY)
    bare = tmp_path / "outside" / "bare.json"
    bare.write_text(json.dumps(doc))
    data, *_ = headless.resave(bare, tmp_path / "scratch2")
    assert loadable.POSE_KEY not in loadable.shape_state(json.loads(data))
    monkeypatch.delenv("HYPERSPACE_HOME")
    headless.resave(bare, tmp_path / "scratch3")
    assert "HYPERSPACE_HOME" not in os.environ
