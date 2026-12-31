"""An analyzer device's body in GRAPH's side pane — the one place an analyzer's
bands are opened and edited, by clicking its node (its name, the channels it taps
and its delete are on its interface's pane, `ui_interface`): what it listens to, whether it is
the one a desk controls, its band patch, a meter per band, its master knobs,
the spectrogram with its bands over it, adding and removing a band, and the
selected band's strip.

The page reads and writes the engine through the panel's client (`ui_client`).
The analyzer as its pane draws it (its label, taps, whether it is live, whether
a desk controls it, its bands and its open band) is `PanelClient.analyzer`'s,
the analyzers to pick among `PanelClient.analyzers`'; every knob is its shared
meta param (`band.<id>.*`), drawn as the side pane draws any param
(`ui_graph._param_row`), so a knob's edit is undoable and the meta controller saves it.
Adding, removing and opening a band and saving a band patch are the analyzer
verbs (`surface.analyzers`): adding appends a band through `band.<id>.layout`,
so no band's number moves; removing one renumbers the bands above it; each is
one step on the analyzer's own undo stack (`deck.DeviceStacks`), ⌘Z over the
pane reaching it. A band patch is the library's (`patches/band/`), opened on
this analyzer by the ``band_patch`` verb.

The open band, per analyzer, is the engine's `Control.sel`, so a desk's band
buttons and this pane agree. The spectrogram is `ui_spectrogram`'s; its history
is kept only while this pane draws it (a feed watches it: `surface.streams`).
The meters with no `Panel.meters` are the analyzer's lanes on the fast feed
(``lane@<id>:*``).
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import tapers, ui, ui_client, ui_fields, ui_fx, ui_spectrogram
from .bandshape import N_MAX
from .surface import Command

GROUP = "analyzer"      # the analyzer devices' param group (`params.build_meta`)
STRIP_KEYS = ("f", "q", "curve", "fn", "norm", "trim", "pre", "post", "atk", "dec", "thr",
              "exp", "trn")
MASTER_KEYS = ("gain", "dyn", "trim")
NOTE_KEYS = ("notes", "floor")
NOTE_WORDS = {"floor": "note floor"}
# the words under a knob's label: short, since a knob field's room is narrow
MASTER_WORDS = {"gain": "drive", "dyn": "dynamics", "trim": "trim"}
STRIP_WORDS = {k.key: k.label.lower() for k in tapers.KNOBS}
WAITING = "waiting for {source}: its lanes rest"
NO_ENGINE = "no audio engine"
# said on the analyzer with the lowest id: the one the desk's analyzer controls
# (``band.ctl.*``, ``band.sel.*``) and the renderer's levels (`u_levels`) reach
CONTROLS = "controls: this one"
CONTROLS_TIP = ("The desk's analyzer controls (the APC40's shift faders, the band buttons, the "
                "analyzer patches) and the patterns that draw the bands follow the analyzer "
                "with the lowest id: this one.")
NO_PRESET = "no patch"


LANES = "lane@{}:*"          # the feed's id of an analyzer's lanes, a band each


def is_analyzer_node(n) -> bool:
    """Is GRAPH node `n` an analyzer device's?"""
    return n.kind == "device" and getattr(n.ref, "kind", "") == "analyzer"


def _client(panel):
    return ui_client.of(panel)


def _send(client, cmd: Command, label: str, heard=None) -> None:
    """`cmd` sent as one batch; a result it refused is kept as the client's
    `said`, as a refusal is."""
    def told(reply) -> None:
        why = next((r.get("said", "") for r in reply.results if r.get("refused")), "")
        if reply.ok and why:
            client.said = why
        if heard is not None:
            heard(reply)
    client.send(cmd, label=label, heard=told)


def read(panel, ident: str) -> dict | None:
    """Analyzer `ident` as its pane draws it (`PanelClient.analyzer`), or None."""
    client = _client(panel)
    return client.analyzer(ident) if client is not None else None


def selected(panel, ident: str) -> int:
    """The band whose strip is open on analyzer `ident` (`Control.sel`, kept
    inside its bands)."""
    got = read(panel, ident)
    return int(got["open"]) if got is not None else 0


def open_band(panel, ident: str, i: int) -> None:
    """Band `i`'s strip opened on analyzer `ident` (the ``open_band`` verb)."""
    client = _client(panel)
    if client is not None:
        _send(client, Command("open_band", ident, {"band": int(i)}), f"open band {i + 1}")


def controls_this(panel, ident: str) -> bool:
    """Is analyzer `ident` the one a desk controls (`AudioEngine.controls`)?"""
    got = read(panel, ident)
    return got is not None and bool(got["controls"])


def taps_words(a: dict) -> str:
    """``scarlett:1, scarlett:3 ×0.5`` — analyzer `a`'s taps on its source."""
    return ", ".join(f"{a['source']}:{ch}" + ("" if g == 1.0 else f" ×{g:g}")
                     for ch, g in a["taps"])


def add_band(panel, ident: str) -> None:
    """A band after the last, in the widest gap (the ``add_band`` verb): no
    band's number moves, and it becomes the open band; one step on the
    analyzer's stack."""
    client = _client(panel)
    if client is not None:
        _send(client, Command("add_band", ident), "add a band")


def remove_band(panel, ident: str, i: int, name: str = "") -> None:
    """Band `i` dropped (the ``remove_band`` verb), one step on the analyzer's
    stack; the last band stays. Its params are rebuilt."""
    client = _client(panel)
    if client is not None:
        _send(client, Command("remove_band", ident, {"band": int(i)}),
              f"remove {name or f'band {i + 1}'}")


def listed(panel) -> list[dict]:
    """Every analyzer the meta controller has, by id and label, in listed order."""
    client = _client(panel)
    got = client.analyzers() if client is not None else None
    return got or []


def _picker(panel, ident: str) -> None:
    """Which analyzer this is, among all of them: a combo of their names with ‹ › beside it,
    each selecting that analyzer's node. Nothing to pick among when it is the only one."""
    every = listed(panel)
    if len(every) < 2:
        return
    here = next((i for i, x in enumerate(every) if x["id"] == ident), 0)
    imgui.set_next_item_width(-ui.button_w("‹") - ui.button_w("›") - 16)
    changed, pick = imgui.combo("##analyzer", here, [x["label"] for x in every])
    imgui.same_line()
    if ui.button("‹"):
        pick, changed = (here - 1) % len(every), True
    imgui.same_line()
    if ui.button("›"):
        pick, changed = (here + 1) % len(every), True
    if changed and pick != here:
        panel.select_graph_node(f"device:{every[pick]['id']}")


def _name(panel, device) -> None:
    """The analyzer's name: its entry's `name`, edited here (`ui_interface.name_field`) for an
    analyzer whose source is not an interface, as its interface's pane edits the rest. Read-only
    with no analyzers to edit on this Mac."""
    from . import ui_interface
    ui_interface.prune_drafts(panel, {device.role})
    imgui.begin_disabled(not ui_interface.editable(panel))
    ui_interface.name_field(panel, device.role, str(getattr(device, "entry", {}).get("name") or ""))
    imgui.end_disabled()


def body(panel, device) -> None:
    """The side pane's view of analyzer device `device`."""
    ident = device.role
    client = _client(panel)
    a = client.analyzer(ident) if client is not None else None
    if a is not None and imgui.is_window_hovered(imgui.HoveredFlags_.child_windows):
        panel._device_under = ident        # ⌘Z here: its own stack (`Panel.in_meta_section`)
    if a is None:
        engine = client is not None and client.analyzers() is not None
        imgui.text_disabled(device.status if engine else NO_ENGINE)
        return
    _picker(panel, ident)
    _name(panel, device)
    imgui.text_disabled(ui.fit_text(f"listens to {taps_words(a)}",
                                    imgui.get_content_region_avail().x))
    if a["controls"]:
        imgui.text_colored(ui.DIM, CONTROLS)
        if imgui.is_item_hovered():
            ui.tooltip(CONTROLS_TIP)
    if not a["live"]:
        imgui.text_colored(ui.FAINT, WAITING.format(source=a["source"]))
    _presets(panel, client, ident)
    _meters(panel, client, device, a)
    imgui.separator()
    _rows(panel, client, f"band.{ident}", MASTER_KEYS, MASTER_WORDS)
    heard = client is not None and client.base(f"band.{ident}.notes")      # the floor means nothing until it listens
    _rows(panel, client, f"band.{ident}", NOTE_KEYS if heard else NOTE_KEYS[:1], NOTE_WORDS)
    imgui.separator()
    names = list(a["bands"])
    n, k = len(names), int(a["open"])
    ui_spectrogram.draw(panel, ident, k, lambda i: open_band(panel, ident, i))
    imgui.set_next_item_width(-ui.button_w("+") - ui.button_w("−") - 16)
    changed, pick = imgui.combo("##band", k, names)
    if changed:
        open_band(panel, ident, pick)
        k = pick
    imgui.same_line()
    if ui.button("+") and n < N_MAX:
        add_band(panel, ident)
        return                      # (its params are new: drawn once it lands)
    imgui.same_line()
    if ui.button("−") and n > 1:
        remove_band(panel, ident, k, names[k])
        return
    _rows(panel, client, f"band.{ident}.{k}", STRIP_KEYS, STRIP_WORDS)


def _rows(panel, client, pre: str, keys, words: dict) -> None:
    """Params `<pre>.<key>` for `keys`, each a side-pane row, except that a
    run of knob params (`Param.widget`) is one form of knob fields, as many to
    a row as the pane's width holds (`ui_fx.knob_rows`)."""
    from . import ui_graph
    shown = [(k, [k]) for k in keys if client.describe(f"{pre}.{k}") is not None]
    shown = ui_fx.knob_runs(shown, lambda k: ui_fields.is_knob(panel, f"{pre}.{k}"))
    for label, ks in shown:
        if label == ui_fx.KNOBS:
            ui_fx.knob_rows(panel, pre, ks, words)
        else:
            ui_graph._param_row(panel, f"{pre}.{ks[0]}")


def _presets(panel, client, ident: str) -> None:
    """The analyzer's band patch: a combo of the library's band patches (a pick
    opens it on this analyzer), reload, and save over it or as a new one."""
    names = client.band_patches()
    on = client.band_patch(ident)
    if names is None or on is None:
        return
    from . import ui_loadable
    key = f"band.{ident}"
    if ui_loadable._name_field(panel, key, lambda n: _save(panel, client, ident, n, naming=key),
                               hint="patch name"):
        return
    cur = on["patch"]
    words = ["reload", "save", "as"]
    shown = (cur + (" ●" if on["moved"] else "")) if cur else NO_PRESET
    width = -(sum(ui.chip_w(w) for w in words) + 3 * imgui.get_style().item_spacing.x)
    pick = preset_picker(panel, f"preset.{ident}", width, shown, cur)
    if pick is not None:
        _open(client, ident, pick)
    imgui.same_line()
    if ui.chip(f"reload##{ident}") and cur:
        _open(client, ident, cur)
    imgui.same_line()
    if ui.chip(f"save##{ident}"):
        if cur:
            _save(panel, client, ident, cur)
        else:
            ui_loadable._begin_naming(panel, key, "")
    imgui.same_line()
    if ui.chip(f"as##{ident}"):
        now = client.band_patch(ident, now=True)       # the field's name, read at once
        ui_loadable._begin_naming(panel, key, (now["patch"] if now is not None else cur) or "")


def _open(client, ident: str, name: str) -> None:
    """Band patch `name` opened on analyzer `ident` (the ``band_patch`` verb)."""
    _send(client, Command("band_patch", ident, {"patch": name}), f"load {name}")


def preset_picker(panel, key: str, width: float, shown: str, chosen: str | None = None) -> str | None:
    """A combo of the library's band patches under the control id `key`, `shown` on its face
    and `chosen` marked in its list, `width` wide (imgui's rule: negative leaves that much
    room on the right). The name picked this frame, or None; landing it is the caller's."""
    client = _client(panel)
    names = client.band_patches() if client is not None else None
    if names is None:
        return None
    pick = None
    imgui.set_next_item_width(width)
    if imgui.begin_combo(f"##{key}", shown):
        for name in names:
            if imgui.selectable(f"{name}##{key}", name == chosen)[0]:
                pick = name
        imgui.end_combo()
    return pick


def _save(panel, client, ident: str, name: str, naming: str | None = None) -> bool:
    """Band patch `name` written from analyzer `ident` (the ``save_band_patch``
    verb); a refusal is the library's to say. A name field `naming` stays open
    until it lands, and stays open when the library refuses the name, to type
    another; False: the field is not shut here."""
    from . import ui_loadable

    def heard(reply) -> None:
        refused = not reply.ok or any(r.get("refused") for r in reply.results)
        if naming is not None and not refused and ui_loadable._state(panel)["naming"] == naming:
            ui_loadable.cancel_naming(panel)
    _send(client, Command("save_band_patch", ident, {"patch": name}), f"save {name}", heard)
    return False


def _meters(panel, client, device, a: dict) -> None:
    """The panel's meters for the analyzer (`Panel.meters`, off the meters
    feed), else one bar per band: its lane as a route reads it, on the fast
    feed (resting while its source is not live)."""
    draw = getattr(panel, "meters", None)
    if draw is not None and draw(imgui.get_io().delta_time, device.role, a):
        return
    got = client.entry(LANES.format(device.role))
    values = (got or {}).get("values") or []
    w = imgui.get_content_region_avail().x
    for i, name in enumerate(a["bands"]):
        v = values[i] if i < len(values) else None
        u = float(v) if v is not None and a["live"] else 0.0
        imgui.progress_bar(min(max(u, 0.0), 1.0), imgui.ImVec2(w, 0), name)
