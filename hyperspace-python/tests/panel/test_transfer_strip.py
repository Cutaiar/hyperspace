"""The Transfer effect's strip: its prompt is typed in a field of its own, which sets
it once it is left, and what is played is there without unfolding anything."""

from __future__ import annotations

from imgui_bundle import imgui

from hyperspace import ui_fields
from panel._1 import strip

N = "transfer.1"


def test_a_prompt_is_set_when_it_is_finished_and_not_before(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, N) as (r, d, _st):
        d.run(d.wait(3))
        prompt = r.reg[f"{N}.prompt"]
        d.run(d.click(f"{N}.prompt"), d.type("green ferns"), d.wait(3))
        assert prompt.get() == ""
        d.run(d.key(imgui.Key.enter), d.wait(3))
        assert prompt.get() == "green ferns" and r.panel.__dict__[ui_fields.TYPED] == {}
        d.run(d.click(f"{N}.prompt"), d.key(imgui.Key.end), d.type(" at dusk"), d.wait(1))
        d.run(d.click(f"{N}.prepare"), d.park(), d.wait(3))             # left by a click elsewhere
        assert prompt.get() == "green ferns at dusk" and r.reg[f"{N}.prepare"].get()


def test_what_is_played_is_in_view_and_what_prepares_again_folded(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, N) as (_r, d, _st):
        d.run(d.wait(3))
        shown = {k.partition(f"{N}.")[2] for k in d.rects if k.startswith(f"{N}.")}
        assert {"amount", "smoothing", "scale", "detail", "material", "follow", "prompt", "prepare"} <= shown
        assert not {"freedom", "quality"} & shown
        d.run(d.click(f"section.{N}.setup"), d.park(), d.wait(3))
        assert {f"{N}.freedom", f"{N}.quality"} <= set(d.rects)
