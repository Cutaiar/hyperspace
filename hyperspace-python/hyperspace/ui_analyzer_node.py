"""An analyzer node's body in GRAPH's side pane (its node selected): its name,
its source, the channels it taps, its band preset, and the bands themselves —
meters, master knobs, the spectrogram with its bands over it, adding and
removing a band, and the selected band's strip.

The node is an entry of the loaded patch's graph section (`graph.AnalyzerAt`):
its name, source and taps are the entry's, and every edit of them lands the
section again (`graphview.analyzer_set`), one undo step on the deck's stack,
which its deck settles (`deck.AnalyzerNodes`: the analysis updated in place,
its trackers and tuning kept). Its bands and tuning are patch params
(``band.<id>.*``) in the deck's registry, drawn as the side pane draws any
param, so every knob is undoable on the deck's stack and saved with the
loadable; adding or removing a band is a step there that holds the layout.

The sources offered are the ones this Mac has now: the engine's own
(`graph.ANALYZER_SOURCES`) and every bus the engine holds (this Mac's inputs,
`inputs.Inputs`). A source this Mac does not have is still shown as the
node's ("— not on this Mac") and the node rests: nothing stands in for it.

Control ids (the text after ``##``): ``analyzer.<id>.name``,
``analyzer.<id>.source``, ``analyzer.<id>.ch.<n>``, ``analyzer.<id>.preset``,
``analyzer.<id>.band``, ``analyzer.<id>.add_band``, ``analyzer.<id>.remove_band``.
"""

from __future__ import annotations

import json

from imgui_bundle import imgui

from . import graph as rgraph
from . import graphview, interface_map, ui, ui_analyzers, ui_spectrogram, undo
from .analyzer import N_MAX

NOT_HERE = "— not on this Mac"
RESTS = "{source} is not on this Mac: it rests"
NOT_RUNNING = "not running: no audio engine runs this deck's analyzers"
NO_CHANNELS = "listens to {channels}"
NAME_TIP = "What this analyzer is called on the canvas and in the route picker. Enter keeps it."
SOURCE_TIP = ("What it listens to: an input of this Mac, or the engine's own (audio is "
              "AUDIO's pick). Saved with the patch; on a Mac without it, it rests.")
CHANNELS_TIP = ("The channels it listens to, summed to one. An even share stays even as you "
                "pick; gains set by hand stay as they are. One channel stays.")
GONE_TIP = "{source} has no channel {c}: click to drop it."
NOT_OPENED = "{name} was not opened on {ident}"


def is_node(n) -> bool:
    """Is GRAPH node `n` an analyzer node of the loadable patch?"""
    return n.kind == graphview.ANALYZER


def _section(panel):
    return getattr(getattr(getattr(panel, "library", None), "loaded_patch", None), "graph", None)


def listener(panel, ident: str):
    """The running analysis of this deck's analyzer node `ident`, or None."""
    nodes = getattr(_section(panel), "analyzers", None)
    return (getattr(nodes, "held", None) or {}).get(ident)


def running(panel) -> list:
    """This deck's analyzer nodes' analyses."""
    return list((getattr(getattr(_section(panel), "analyzers", None), "held", None) or {}).values())


def sources(audio) -> list[str]:
    """The sources an analyzer may listen to on this Mac now: the engine's own,
    then every other bus the engine holds, by name."""
    buses = getattr(audio, "buses", None) or {}
    return [*rgraph.ANALYZER_SOURCES, *sorted(b for b in buses if b not in rgraph.ANALYZER_SOURCES)]


def here(audio, source: str) -> bool:
    """Does this Mac have `source`: an engine source, or a bus the engine holds?"""
    return source in rgraph.ANALYZER_SOURCES or source in (getattr(audio, "buses", None) or {})


def channel_count(audio, source: str) -> int:
    """How many channels `source` has now (``audio`` is one: AUDIO's mono); 0
    while it isn't running or isn't here."""
    if source == rgraph.ANALYZER_DEFAULT_SOURCE:
        return 1
    bus = (getattr(audio, "buses", None) or {}).get(source)
    return int(getattr(bus, "channels", 0) or 0) if bus is not None else 0


# ---- the edits (each one undo step through the section) ----

def _said(panel, why: str | None) -> str | None:
    from . import ui_graph
    st = ui_graph._state(panel)
    ui_graph._note(st, why)
    return why


def _edit(panel, fn) -> str | None:
    from . import ui_graph
    return ui_graph._render_said(panel, ui_graph.render_edit(panel), fn)


def add(panel, at=None, source: str = rgraph.ANALYZER_DEFAULT_SOURCE,
        taps=((1, 1.0),)) -> str | None:
    """A new analyzer node (`graphview.analyzer_add`), put where the menu opened
    and selected. Its canvas id, or None (refused, said)."""
    from . import ui_graph
    e = ui_graph.render_edit(panel)
    why = ui_graph._render_said(panel, e, lambda e: graphview.analyzer_add(e, source, taps))
    if why is not None:
        return None
    ui_graph._place_new(panel, e.added, at)
    return e.added


def delete(panel, ident: str) -> str | None:
    """Analyzer node `ident` deleted, one undo step. The refusal, or None."""
    return _edit(panel, lambda e: graphview.analyzer_drop(e, ident))


def rename(panel, ident: str, name: str) -> str | None:
    """Analyzer node `ident` named `name` (`interface_map.validate_name`)."""
    try:
        text = interface_map.validate_name(name)
    except ValueError as e:
        return _said(panel, str(e))
    return _edit(panel, lambda e: graphview.analyzer_set(e, ident, name=text))


def set_source(panel, a, source: str) -> str | None:
    """Analyzer node `a` listening to `source`: its taps that fit the new
    source's channels kept, else its first channel; a source this Mac lacks
    keeps them all."""
    n = channel_count(getattr(panel, "audio", None), source)
    taps = [list(t) for t in a.taps]
    if n >= 1:
        try:
            taps = interface_map.retaps(taps, interface_map.channels_of(taps), n)
        except ValueError:
            taps = interface_map.taps_for([1], n)
    return _edit(panel, lambda e: graphview.analyzer_set(e, a.id, source=source, taps=taps))


def set_channels(panel, a, channels, n_channels: int) -> str | None:
    """Analyzer node `a` listening to `channels` of its source
    (`interface_map.retaps`: gains of the channels that stay are kept)."""
    try:
        taps = interface_map.retaps([list(t) for t in a.taps], list(channels), n_channels)
    except ValueError as e:
        return _said(panel, str(e))
    return _edit(panel, lambda e: graphview.analyzer_set(e, a.id, taps=taps))


def add_band(panel, lst) -> bool:
    """Append a band in the widest gap through the layout param (no band's
    number moves), one step on the deck's stack. False at `N_MAX`."""
    if lst.chain.n >= N_MAX:
        return False
    undo.push("add a band", load=True)
    layout = lst.chain.layout()
    layout["bands"].append({"f": lst.chain._widest_gap(), "q": 1.0, "curve": "rect"})
    panel.reg[f"band.{lst.id}.layout"].set(json.dumps(layout, sort_keys=True))
    ui_analyzers.select(panel, lst, lst.chain.n - 1)
    return True


def remove_band(panel, lst, i: int) -> bool:
    """Drop band `i`, one step on the deck's stack; the last band stays. The
    bands above it are renumbered and the node's params rebuilt."""
    if lst.chain.n <= 1:
        return False
    undo.push(f"remove {lst.chain.band_names[i]}", load=True)
    lst.chain.remove_band(i)
    nodes = getattr(_section(panel), "analyzers", None)
    if nodes is not None:
        nodes.relayout(lst.id)
    return True


def land_preset(panel, ident: str, name: str) -> bool:
    """Open band preset `name` on this deck's analyzer node `ident`
    (`Control.load_preset`). False, said, when it does not open there."""
    control = getattr(panel, "control", None)
    lst = listener(panel, ident)
    if (control is None or lst is None or not hasattr(control, "load_preset")
            or not control.load_preset(name, ident, lst.owner)):
        _said(panel, NOT_OPENED.format(name=name, ident=ident))
        return False
    return True


# ---- drawing ----

def _drafts(panel) -> dict:
    return panel.__dict__.setdefault("_analyzer_node_drafts", {})


def _name(panel, a) -> None:
    """The node's name field: what is typed stays until Enter or leaving it keeps it."""
    drafts = _drafts(panel)
    for k in [k for k in drafts if k != a.id]:
        del drafts[k]
    draft = drafts.get(a.id, a.name)
    imgui.set_next_item_width(-1)
    changed, text = ui.input_text_with_hint(f"##analyzer.{a.id}.name", a.id, draft,
                                            imgui.InputTextFlags_.enter_returns_true)
    if changed:
        drafts.pop(a.id, None)
        if text != a.name:
            rename(panel, a.id, text)
    elif imgui.is_item_active():
        drafts[a.id] = text
    else:
        kept = drafts.pop(a.id, None)
        if imgui.is_item_deactivated() and kept is not None and kept != a.name:
            rename(panel, a.id, kept)
    if imgui.is_item_hovered():
        ui.tooltip(NAME_TIP)


def source_label(audio, source: str) -> str:
    """`source` as the combo shows it: its name, and "— not on this Mac" when it isn't here."""
    return source if here(audio, source) else f"{source} {NOT_HERE}"


def _source(panel, a) -> None:
    audio = getattr(panel, "audio", None)
    every = sources(audio)
    if a.source not in every:
        every.append(a.source)
    imgui.set_next_item_width(-1)
    if imgui.begin_combo(f"##analyzer.{a.id}.source", source_label(audio, a.source)):
        for s in every:
            if imgui.selectable(f"{source_label(audio, s)}##analyzer.{a.id}.source.{s}",
                                s == a.source)[0] and s != a.source:
                set_source(panel, a, s)
        imgui.end_combo()
    if imgui.is_item_hovered():
        ui.tooltip(SOURCE_TIP)


def toggled(have, channel: int) -> list[int]:
    """`have` with `channel` picked if it was not, dropped if it was."""
    out = list(dict.fromkeys(have))
    if channel in out:
        out.remove(channel)
    else:
        out.append(channel)
    return out


def _wrapped(items) -> list[bool]:
    """Chips `items` (``(label, lit, tip, colour)``, the label ``<words>##<id>``) side by
    side, wrapping to a new line where the next would pass the pane's right edge. Which were
    clicked, in order."""
    right = imgui.get_cursor_screen_pos().x + imgui.get_content_region_avail().x
    gap = imgui.get_style().item_spacing.x
    hits = []
    for i, (label, lit, tip, colour) in enumerate(items):
        if i and imgui.get_item_rect_max().x + gap + ui.chip_w(label) <= right:
            imgui.same_line()
        hits.append(ui.lit_chip(label, lit, colour))
        if tip and imgui.is_item_hovered():
            ui.tooltip(tip)
    return hits


def _channels(panel, a) -> None:
    n = channel_count(getattr(panel, "audio", None), a.source)
    have = interface_map.channels_of(a.taps)
    if n < 1:
        imgui.text_disabled(NO_CHANNELS.format(
            channels=", ".join(str(c) for c in have) or "nothing"))
        return
    shown = [*range(1, n + 1), *(c for c in sorted(have) if c > n)]
    hits = _wrapped([
        (f"{c}##analyzer.{a.id}.ch.{c}", c in have,
         GONE_TIP.format(source=a.source, c=c) if c > n else CHANNELS_TIP,
         ui.WARN if c > n else None) for c in shown])
    for c, hit in zip(shown, hits):
        if hit:
            set_channels(panel, a, toggled(have, c), n)


def _bands(panel, lst) -> None:
    """Meters, master knobs, the spectrogram and the selected band's strip."""
    ui_analyzers._meters(panel, lst)
    imgui.separator()
    ui_analyzers._rows(panel, f"band.{lst.id}", ui_analyzers.MASTER_KEYS,
                       ui_analyzers.MASTER_WORDS)
    imgui.separator()
    k = ui_analyzers.selected(panel, lst)
    ui_spectrogram.draw(panel, lst, k, lambda i: ui_analyzers.select(panel, lst, i))
    imgui.set_next_item_width(-ui.button_w("+") - ui.button_w("−") - 16)
    changed, pick = imgui.combo(f"##analyzer.{lst.id}.band", k, lst.chain.band_names)
    if changed:
        ui_analyzers.select(panel, lst, pick)
        k = pick
    imgui.same_line()
    if ui.button(f"+##analyzer.{lst.id}.add_band") and add_band(panel, lst):
        return                      # (its params are new: drawn next frame)
    imgui.same_line()
    if ui.button(f"−##analyzer.{lst.id}.remove_band") and remove_band(panel, lst, k):
        return
    ui_analyzers._rows(panel, f"band.{lst.id}.{k}", ui_analyzers.STRIP_KEYS,
                       ui_analyzers.STRIP_WORDS)


def body(panel, n) -> None:
    """The side pane's view of analyzer node `n` (a `graphview.VNode`, its
    `ref` the section's entry)."""
    a = n.ref
    audio = getattr(panel, "audio", None)
    lst = listener(panel, a.id)
    imgui.push_id(f"analyzer.{a.id}")
    try:
        _name(panel, a)
        _source(panel, a)
        _channels(panel, a)
        if not here(audio, a.source):
            imgui.text_colored(ui.FAINT, RESTS.format(source=a.source))
        elif lst is None:
            imgui.text_disabled(NOT_RUNNING)
        if lst is None:
            return
        if ui_analyzers.controls_this(panel, lst):
            imgui.text_colored(ui.DIM, ui_analyzers.CONTROLS)
            if imgui.is_item_hovered():
                ui.tooltip(ui_analyzers.CONTROLS_TIP)
        ui_analyzers._presets(panel, lst)
        _bands(panel, lst)
    finally:
        imgui.pop_id()
