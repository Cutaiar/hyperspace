"""What the suite's scripts share: the refusal to run against an engine the
runner did not start, a second client that reads what the engine holds, checks
that are noted in the panel harness's report, and where GRAPH draws its nodes
and pins.

A script of the suite is `tools/panel_harness.py`'s ``script(d, panel, h)``.
Each check is ``h.note(check=..., ok=..., detail=...)``; the runner reads them
back from ``report.json``. An outcome is checked on the engine (`Watched`, a
session of its own, so a panel that only believes a change landed fails) or on
what the panel drew (`Ui.pixels`, ``d.rects``)."""

from __future__ import annotations

import json
import os
import time
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np

from hyperspace import cli, daemon, probe

SNAPSHOT_GAP_S = 0.3                    # the engine answers a client's snapshot this far apart at the least
MARKER = "suite-engine.json"            # in the engine's folder: which engine the runner started
TOKEN_ENV = "HYPERSPACE_SUITE_TOKEN"
BASE_PATCH = "suite/base"
OTHER_PATCH = "suite/other"
OPEN_LIMIT_MS = float(os.environ.get("HYPERSPACE_SUITE_OPEN_MS", "1000"))


class Refused(RuntimeError):
    """This engine is not one the runner started: nothing is edited."""


def guard(folder: Path | str, env: dict[str, str] | None = None) -> None:
    """Raise `Refused` unless the engine serving `folder` is the runner's own:
    the folder is not the user's, its marker carries the token in this
    process's environment, and the marked pid holds the engine lock."""
    env = dict(os.environ) if env is None else env
    folder = Path(folder).expanduser()
    token = env.get(TOKEN_ENV)
    if not token:
        raise Refused(f"no {TOKEN_ENV}: run this through tools/panel_suite/run.py")
    if folder.resolve() == Path(daemon.HOME).expanduser().resolve():
        raise Refused(f"{folder} is this user's engine folder")
    try:
        marker = json.loads((folder / MARKER).read_text())
    except (OSError, ValueError):
        raise Refused(f"{folder} holds no engine the runner started") from None
    if marker.get("token") != token:
        raise Refused(f"the engine in {folder} was started by another run")
    if daemon.holder(folder) != marker.get("pid"):
        raise Refused(f"the engine in {folder} is not the one the runner started")


class Watched:
    """The engine as a client beside the panel sees it (role ``owner``)."""

    def __init__(self, folder: Path | str):
        self.eng = cli.connect(Path(folder))
        self.snapped = 0.0

    def read(self, name: str, *args: Any) -> Any:
        return probe.asked(self.eng, [[name, list(args), {}]])[0]

    def snapshot(self) -> dict[str, Any]:
        time.sleep(max(0.0, self.snapped + SNAPSHOT_GAP_S - time.monotonic()))
        self.snapped = time.monotonic()
        return self.eng.ask({"op": "snapshot"})["snapshot"]

    def value(self, pid: str) -> Any:
        """Param `pid`'s value on this client's deck (unmodulated in these runs)."""
        got = self.read("values", [pid])
        if pid not in got:
            raise KeyError(f"the engine has no param {pid!r}")
        return got[pid]["value"]

    def wires(self) -> set[tuple[str, str]]:
        graph = self.snapshot().get("graph") or {}
        return {(w["from"], w["to"]) for w in graph.get("wires", [])}

    def patches(self) -> list[tuple[bool, str | None]]:
        """(on air, loaded patch) of each deck."""
        return [(bool(d.get("on_air")), d.get("patch")) for d in probe.state(self.eng)["decks"]]

    def channels(self) -> dict[str, Any]:
        return self.read("media_channels")

    def undo_said(self) -> str:
        return str((self.read("undo_said") or {}).get("status", ""))

    def load(self, name: str) -> str:
        """`name` loaded on this client's deck, on air or not; "" or the refusal."""
        reply = self.eng.batch([cli.wire().command("load", "loadable", name=name, air=True)], label=f"load {name}")
        return "" if reply.ok else str(reply)

    def close(self) -> None:
        self.eng.close()


class Ui:
    """A script's hands and eyes: `d` and `h` of the harness, the checks, and
    the engine's own account of what happened."""

    def __init__(self, d: Any, panel: Any, h: Any):
        guard(h.host.folder)
        self.d, self.panel, self.h = d, panel, h
        self.engine = Watched(h.host.folder)
        self.failed = 0
        self.said_error = ""
        self.nodes: dict[str, tuple[float, float, float, float]] = {}
        self.pins: dict[str, tuple[float, float]] = {}
        self._watch_canvas()

    # ---- checks ----

    def check(self, name: str, ok: bool, detail: Any = "") -> bool:
        if not ok:
            self.failed += 1
        self.h.note(check=name, ok=bool(ok), detail="" if ok else str(detail)[:600])
        return bool(ok)

    def step(self, name: str, gen: Iterator[None]) -> Iterator[None]:
        """`gen`, its exception a failed check rather than the script's end, then
        a check that no page raised while it ran."""
        self.release_keyboard()
        try:
            yield from gen
        except Exception:  # noqa: BLE001 — a step that raises is one failure, the rest still run
            self.check(name, False, traceback.format_exc()[-600:])
        said = self.panel.hot_error or ""
        if said and said != self.said_error:
            self.said_error = said
            self.check(f"{name}: no page raised", False, said)

    def need(self, name: str, ok: Any, detail: Any = "") -> None:
        """`check`, and the step ends here when it fails."""
        if not self.check(name, bool(ok), detail):
            raise LookupError(name)

    def release_keyboard(self) -> None:
        """Keyboard navigation off again. `Driver.key` turns it on, and with it on
        imgui keeps the keyboard, so a chord after one is read as typing."""
        from imgui_bundle import imgui
        imgui.get_io().config_flags &= ~imgui.ConfigFlags_.nav_enable_keyboard

    def chord(self, chord: str) -> Iterator[None]:
        """A chord as the panel's key reader hears it outside a text field."""
        self.release_keyboard()
        yield from self.d.wait(3)
        yield from self.h.chord(chord)

    def until(self, name: str, ok: Callable[[], Any], detail: Callable[[], Any] | str = "",
              seconds: float = 4.0) -> Iterator[None]:
        """Check `name` once `ok()` is truthy, or fail it after `seconds`."""
        end = time.monotonic() + seconds
        while True:
            got = ok()
            if got or time.monotonic() > end:
                break
            yield from self.d.wait(3)
        said = detail() if callable(detail) else detail
        self.check(name, bool(got), said)

    def drawn(self, name: str, *keys: str, seconds: float = 4.0) -> Iterator[None]:
        """Check that the controls `keys` are drawn."""
        yield from self.until(
            name, lambda: all(k in self.d.rects for k in keys),
            lambda: f"not drawn: {[k for k in keys if k not in self.d.rects]}; "
                    f"drawn: {sorted(k for k in self.d.rects if '##' not in k)}", seconds)

    def changes(self, name: str, pid: str, act: Iterator[None]) -> Iterator[None]:
        """`act`, then check the engine's `pid` moved off what it was."""
        before = self.engine.value(pid)
        yield from act
        yield from self.d.park()
        yield from self.until(name, lambda: self.engine.value(pid) != before,
                              lambda: f"{pid} still {before!r}")

    # ---- the engine's state ----

    def fresh(self) -> Iterator[None]:
        """The base patch loaded, and the panel drawing it."""
        why = self.engine.load(BASE_PATCH)
        self.check("the base patch loads", not why, why)
        yield from self.d.wait(45)

    # ---- the canvas ----

    def _watch_canvas(self) -> None:
        """Where each node and pin of GRAPH's canvas is on the screen, read while
        the editor draws them."""
        from imgui_bundle import imgui
        from imgui_bundle import imgui_node_editor as ed

        from hyperspace import ui_graph

        real = ui_graph._moved

        def moved(panel: Any, st: dict, view: Any) -> Any:
            nodes: dict[str, tuple[float, float, float, float]] = {}
            for n in view.nodes:
                if not ui_graph.drawn_node(st, n):
                    continue
                k = ed.NodeId(ui_graph._id(st, "n:" + n.id))
                p, size = ed.get_node_position(k), ed.get_node_size(k)
                a = ed.canvas_to_screen(p)
                b = ed.canvas_to_screen(imgui.ImVec2(p.x + size.x, p.y + size.y))
                nodes[n.id] = (a.x, a.y, b.x, b.y)
            self.nodes = nodes
            self.pins = {}
            for pin, (x, y) in st.get("pin_xy", {}).items():
                q = ed.canvas_to_screen(imgui.ImVec2(x, y))
                self.pins[pin] = (q.x, q.y)
            return real(panel, st, view)

        ui_graph._moved = moved

    def view_nodes(self) -> set[str]:
        """The ids of the nodes in the view the panel holds."""
        from hyperspace import ui_graph
        view = ui_graph._state(self.panel).get("view")
        return set() if view is None else {n.id for n in view.nodes}

    def canvas_box(self) -> tuple[float, float, float, float]:
        """The part of the window the canvas is clear in: right of the rail, left
        of the side pane, under the top bar."""
        from imgui_bundle import imgui

        from hyperspace import ui_graph
        st = ui_graph._state(self.panel)
        size = imgui.get_io().display_size
        (px, _), _ = st.get("details_rect") or ((size.x, 0.0), (0.0, 0.0))
        left = float(st.get("rail_takes") or 0.0) + 16.0
        return left, 80.0, min(px, size.x) - 16.0, size.y - 80.0

    def on_canvas(self, node: str) -> tuple[float, float] | None:
        """A point in `node`'s title, inside the clear canvas; None if it has none."""
        got = self.nodes.get(node)
        if got is None:
            return None
        x0, y0, x1, _ = got
        x, y = x0 + (x1 - x0) * 0.35, y0 + 8.0
        left, top, right, bottom = self.canvas_box()
        return (x, y) if left < x < right and top < y < bottom else None

    def empty_point(self) -> tuple[float, float]:
        """A point of the clear canvas no node covers."""
        left, top, right, bottom = self.canvas_box()
        for fy in (0.85, 0.7, 0.92, 0.55, 0.4, 0.25, 0.1):
            for fx in (0.5, 0.35, 0.65, 0.2, 0.8, 0.05, 0.95):
                x, y = left + (right - left) * fx, top + (bottom - top) * fy
                if not any(a - 24 < x < c + 24 and b - 24 < y < d + 24
                           for a, b, c, d in self.nodes.values()):
                    return x, y
        raise LookupError("no empty point on the canvas")

    # ---- pictures ----

    def pixels(self, rect: tuple[float, float, float, float]) -> Iterator[None]:
        """What the window shows inside `rect` (window points) in ``self.seen``."""
        yield from self.h.look()
        self.seen = self.h.region(rect)

    def shows(self, name: str, key: str, least: float = 4.0) -> Iterator[None]:
        """Check that control `key` draws a picture: more than a flat colour."""
        yield from self.pixels(self.d.rect(key))
        spread = float(np.asarray(self.seen, np.float32).std()) if self.seen.size else 0.0
        self.check(name, spread >= least, f"{key} is flat (std {spread:.1f})")

    def still(self, name: str, keys: list[str], frames: int = 120) -> Iterator[None]:
        """Check that nothing of the controls `keys` flickers over `frames`."""
        yield from self.h.watch(name.replace(" ", "-").replace("/", "-").replace(":", ""),
                                frames=frames, over=keys)
        got = self.h.notes[-1]
        self.check(name, got["frames"] > 0 and got["blocks"] == 0,
                   f"{got['blocks']} blocks flicker in {got['box']}, {got['frames']} frames seen")

    # ---- the pane ----

    def pane(self, key: str) -> Iterator[None]:
        """Section `key` shown, checked for its time to open (`OPEN_LIMIT_MS`)
        the first time."""
        yield from self.h.section(key)
        got = self.h.notes[-1]
        self.check(f"{key} opens within {OPEN_LIMIT_MS:.0f} ms", got["settled_ms"] <= OPEN_LIMIT_MS,
                   f"settled in {got['settled_ms']} ms, longest frame {got['longest_ms']} ms")

    def done(self) -> None:
        self.engine.close()
