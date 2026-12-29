"""The sandwich: stock ImGui widgets for behaviour, dkit chrome for looks.

This is `Panel._track` (hyperspace/ui.py:1311-1357) generalized. That function
is the one place in 20,800 lines of UI code that already does the right thing
— run the real widget, push its own colours to transparent, and paint custom
chrome on a lower draw channel — and the whole kit hangs off making it the
normal way to build a widget rather than a one-off.

Three rules it has to keep:

* **Every interactive primitive carries an `invisible_button` with its
  `##id`.** `tests/ui_driver.py:43-46` finds controls by wrapping stock imgui
  widgets and reading the text after `##`, and twenty-two `test_ui_*.py` files
  drive the panel that way. A widget drawn purely into a draw list is
  invisible to all of them.
* **Chrome is drawn from eased state, not from the raw boolean.** ImGui holds
  nothing between frames, so the 150ms shadcn transition lives in `ease.Anim`.
* **Every focusable control rings on `:focus-visible`, and only there.**
  Measured on the whole registry, in both themes, every control gives the
  same two-part answer: a 3px `ring/50` band immediately outside the border
  box (`draw.ring`) and the 1px border swapping to `ring`. It needs a
  KEYBOARD focus - a control reached with the pointer matches `:focus` and
  not `:focus-visible` - so the strength comes from `Ui.focus_f`, which
  gates it on `Ui.focus_visible` and eases it. Two measured exceptions: a
  text field rings from a pointer click too (`text_input`), and a Slider's
  thumb also rings on hover and while active (`hover:ring-3 active:ring-3`).
  `ui.hit` has to pass `ButtonFlags_.enable_nav` for any of it to be
  reachable at all; the comment there says why.

This file holds the primitives only. `State`, `Ui`, `chrome` and the
sandwich's two halves are in `uictx.py`; the scroll wheel is in `wheel.py`.
Both are re-exported here, so `I.Ui`, `I.chrome` and `I.install_wheel` work.
"""

from __future__ import annotations

from contextlib import contextmanager

from imgui_bundle import imgui

from . import draw as D
from . import tokens as T
from .ease import mix
from .rect import slider_geom, stretched_hit

# The per-frame context and the sandwich live in uictx.py. Re-exported for
# `I.Ui` / `I.chrome` / `I._sandwich_end` callers, and used unqualified below.
from .uictx import (
    State,
    Ui,
    _sandwich_begin,
    _sandwich_end,
    chrome,  # noqa: F401 - re-exported
)

# The wheel lives in wheel.py; these are re-exported for `I.x` callers, and
# `snap_scroll` is also called unqualified by `scroll_area` below.
from .wheel import (  # noqa: F401 - re-exported
    _PRECISE,
    install_wheel,
    note_wheel_step,
    scale_wheel,
    snap_scroll,
    wheel_px_per_unit,
)

# --------------------------------------------------------------------------
# interactive primitives
# --------------------------------------------------------------------------

# There is no `button` here: `comp_button.ui_button` is the Button.


def sidebar_item(ui: Ui, key, x, y, w, h, s, *, active=False, icon=None) -> State:
    st = ui.hit(key, x, y, w, h)
    rest = ui.col("accent") if active else ui.col("transparent")
    hov = ui.col("accent")
    f = min(1.0, st.hot + st.down * 0.4)
    # `focus-visible:ring-2` in `sidebar-ring`, at FULL opacity and with no
    # border change (not Button's 3px ring/50). See tokens.SIDEBAR_FOCUS.
    # Drawn BEFORE the fill, so the band is behind the item rather than over
    # its edge.
    ff = ui.focus_f(key, st.focused)
    if ff > 0.01:
        sf = T.SIDEBAR_FOCUS
        D.ring(ui.dl, x, y, w, h,
               ui.col(sf["ring"][0], sf["ring"][1] * ff),
               T.RADII["md"], sf["ring_w"])
    D.fill(ui.dl, x, y, w, h, mix(rest, hov, f), T.RADII["md"])
    ink = mix(ui.col("muted-foreground"), ui.col("foreground"),
              1.0 if active else f)
    tx = x + 10
    if icon and D.icon(ui.dl, icon, x + 10, y + h / 2.0 - 8, 16, ink):
        tx = x + 34
    D.label(ui.dl, tx, y, s, ui.faces, "medium", 14, ink, baseline_box=h)
    return st


def tabs(ui: Ui, key, x, y, h, items, active, *, pad=3.0, keys=None, icons=None,
         w=None, active_ink=None, rects=None) -> tuple:
    """Returns (clicked_index_or_None, total_width).

    For a host: `keys` names each trigger's hit (by default
    ``<key>.<index>``), `icons` puts a Lucide glyph in place of each one's
    words, `w` shares that width evenly among them, `active_ink` is the
    colour token of the active trigger's ink (default `foreground`), and
    `rects` — a list — receives each trigger's (x, y, w, h)."""
    ih = h - 2 * pad
    if w is not None:
        widths = [(w - 2 * pad) / len(items)] * len(items)
    else:
        widths = [16.0 + 20 if icons else D.text_w(s, ui.faces, "medium", 14) + 20
                  for s in items]
    total = sum(widths) + 2 * pad
    D.fill(ui.dl, x, y, total, h, ui.col("muted"), T.RADII["lg"])
    hit_idx, cx = None, x + pad
    for i, (s, tw) in enumerate(zip(items, widths)):
        st = ui.hit(keys[i] if keys else f"{key}.{i}", cx, y + pad, tw, ih)
        if rects is not None:
            rects.append((cx, y + pad, tw, ih))
        if st.clicked:
            hit_idx = i
        # A TabsTrigger carries Button's band AND a 1px solid outline at full
        # `ring`, which covers the band's innermost pixel; the one control in
        # the kit with both. See tokens.TABS_FOCUS.
        ff = ui.focus_f(f"{key}.{i}", st.focused)
        if ff > 0.01:
            tf = T.tabs_focus(ui.theme_name)
            D.ring(ui.dl, cx, y + pad, tw, ih,
                   ui.col(tf["ring"][0], tf["ring"][1] * ff),
                   T.RADII["md"], tf["ring_w"])
            D.ring(ui.dl, cx, y + pad, tw, ih,
                   ui.col(tf["outline"][0], tf["outline"][1] * ff),
                   T.RADII["md"], tf["outline_w"])
        sel = ui.anim.to(f"{key}:sel{i}", 1.0 if i == active else 0.0)
        if sel > 0.01:
            D.shadow(ui.dl, cx, y + pad, tw, ih, (0, 0, 0, 0.10 * sel),
                     T.RADII["md"], dy=1.0, blur=3.0)
            D.fill(ui.dl, cx, y + pad, tw, ih,
                   mix(ui.col("transparent"), ui.col("card"), sel),
                   T.RADII["md"])
        if ff > 0.01:
            # `focus-visible:border-ring` - over the fill, because the real
            # one is a border on the trigger and the fill is inside it. In
            # DARK it stays `input`: `dark:border-input` sorts after it in
            # Tailwind's output and wins, the same way it does on the outline
            # Button.
            tf = T.tabs_focus(ui.theme_name)
            D.border(ui.dl, cx, y + pad, tw, ih,
                     ui.col(tf["focus_border"][0],
                            tf["focus_border"][1] * ff), T.RADII["md"], 1.0)
        ink = mix(ui.col("muted-foreground"), ui.col("foreground"), st.hot * 0.7)
        ink = mix(ink, ui.col(active_ink or "foreground"), sel)
        if icons:
            D.icon(ui.dl, icons[i], cx + (tw - 16.0) / 2, y + pad + (ih - 16.0) / 2, 16.0, ink,
                   kept=ui.anim.store.setdefault("icons", {}), slot=f"{key}.{i}")
        else:
            D.label(ui.dl, cx, y + pad, s, ui.faces, "medium", 14, ink,
                    align="center", box_w=tw, baseline_box=ih)
        cx += tw
    return hit_idx, total


def row(ui: Ui, key, x, y, w, h) -> State:
    """A table row: hover tints the whole band, as shadcn's `hover:bg-muted/50`.

    NO focus ring: `?probe` carries `table.row`, and a real TableRow is a
    `<tr>` with no tabindex that `document.activeElement` never becomes, in
    either theme. A ring would invent an affordance the component does not
    have - it is the row's CONTENTS that take focus in the browser.
    """
    st = ui.hit(key, x, y, w, h, allow_overlap=True)
    if st.hot > 0.01:
        D.fill(ui.dl, x, y, w, h, mix(ui.col("transparent"),
                                      ui.col("muted", 0.5), st.hot))
    return st


def _ghost_ring(ui: Ui, key, x, y, size, focused, a: float = 1.0) -> None:
    """The focus ring for a ghost icon button, from comp_button's own table.

    `icon_button` and `row_action` ARE shadcn Buttons - `variant="ghost"
    size="icon"` - so their ring is Button's, already measured: a 3px
    `ring/50` band outside the box and the transparent border swapped to
    `ring`. Read from `comp_button.button_table` rather than restated, so
    there is one answer and not a third and fourth copy of it.

    `a` is the control's own chrome alpha: a kebab that has faded out must
    not ring at full strength.
    """
    from . import comp_button as CB
    ff = ui.focus_f(key, focused)
    if ff <= 0.01 or a <= 0.001:
        return
    v = CB.button_table(ui.theme_name)["ghost"]
    r = T.RADII["md"]
    D.ring(ui.dl, x, y, size, size,
           ui.col(v["ring"][0], v["ring"][1] * ff * a), r, T.RING_W)
    D.border(ui.dl, x, y, size, size,
             ui.col(v["focus_border"][0], v["focus_border"][1] * ff * a),
             r, 1.0)


def icon_button(ui: Ui, key, x, y, size, icon, *, glyph=16,
                alpha: float = 1.0) -> State:
    """A square ghost button holding one icon — the kebab trigger's shape.

    `alpha` fades the chrome WITHOUT withdrawing the hit target. A control
    that only reveals on hover must still be submitted every frame: gate its
    submission on the row's hover and it oscillates, because taking the hover
    is exactly what stops the row being hovered. See `row_action`.
    """
    st = ui.hit(key, x, y, size, size)
    if alpha <= 0.001:
        return st
    f = min(1.0, st.hot + st.down * 0.4)
    _ghost_ring(ui, key, x, y, size, st.focused, alpha)
    D.fill(ui.dl, x, y, size, size,
           mix(ui.col("transparent"), ui.col("accent", alpha), f),
           T.RADII["md"])
    ink = mix(ui.col("muted-foreground", alpha), ui.col("foreground", alpha), f)
    D.icon(ui.dl, icon, x + (size - glyph) / 2, y + (size - glyph) / 2,
           glyph, ink)
    return st


def row_action(ui: Ui, key, x, y, size, icon, row_hot: float, *,
               pinned: bool = False, glyph=16) -> State:
    """A control that appears on row hover — a kebab, usually.

    The trap this exists to close: gating submission on `row_hot` makes the
    control flicker and become unclickable. The control takes the hover from
    the row, so the row stops being hovered, so `row_hot` decays, so the
    control is withdrawn, so the row is hovered again. It oscillates at the
    easing's period and a press can land on a frame where the button does not
    exist.

    So it is always submitted, and visibility is `max(row hover, its own
    hover, pinned)` — which is stable under the handover.
    """
    st = ui.hit(key, x, y, size, size)
    vis = max(row_hot, st.hot, 1.0 if pinned else 0.0)
    if vis > 0.001:
        f = min(1.0, st.hot + st.down * 0.4)
        # Gated on `vis` with everything else, so the ring never appears
        # alone on a control that is not drawn. A keyboard focus does not
        # reveal a hover-only action: what focus does to shadcn's
        # SidebarMenuAction (`opacity-0 group-hover:opacity-100`) is not
        # measured on ?probe.
        _ghost_ring(ui, key, x, y, size, st.focused, vis)
        D.fill(ui.dl, x, y, size, size,
               mix(ui.col("transparent"), ui.col("accent", vis), f),
               T.RADII["md"])
        ink = mix(ui.col("muted-foreground", vis), ui.col("foreground", vis), f)
        D.icon(ui.dl, icon, x + (size - glyph) / 2, y + (size - glyph) / 2,
               glyph, ink)
    return st


# --------------------------------------------------------------------------
# Tier 1: the sandwich, over stock widgets
# --------------------------------------------------------------------------
#
# These run a REAL imgui widget for behaviour and paint dkit chrome under it,
# which is Panel._track (hyperspace/ui.py) generalized. The stock widget is
# required: tests/ui_driver.py finds controls by wrapping stock widgets and
# reading the text after `##`, and its `enter()` action drives a slider by
# Ctrl+clicking it into a text field - behaviour only `imgui.slider_float`
# has.
#
# Taper is not in here. `_track` takes a `norm` in 0..1 along the throw and
# lets the caller own the mapping, because a taper belongs to the param
# model rather than to the chrome.


FINE = 0.1          # Shift scales a drag to a tenth, as the panel's does


def slider(ui: Ui, key, x, y, w, h, value, lo=0.0, hi=1.0, *, detents=(),
           snap=0.02, fine=True, disabled=False, fmt="%.3f", flags=0,
           frac=None, origin=0.0, draw=True, box=False) -> tuple:
    """shadcn Slider over a real `imgui.slider_float`.

    Returns (changed, value). `value` is in the caller's own domain; a taper
    is the caller's business - pass a 0..1 norm if the mapping is not linear,
    exactly as Panel._track expects.

    `detents` are values to snap to when the result lands within `snap` of
    one, as a fraction of the span. Shift makes a drag ten times finer, which
    the stock slider has no notion of, so it is applied by hand from the
    mouse delta while the item is active.

    Three hooks for a caller that owns its own value model
    (`hyperspace/ui_fields.py`):

    * `flags` go to the stock slider - `SliderFlags_.logarithmic` for a log
      param, so Ctrl+click still types a VALUE rather than a fraction, which
      is what passing a 0..1 norm in its place would have cost;
    * `frac` is where the thumb is drawn, 0..1, when the caller's mapping is
      not linear in `value` (a log range, a taper). It is this frame's
      INPUT: the thumb lands where the value was when the frame began, as
      Hyperspace's `_track` draws it;
    * `origin` is where the fill starts (`rect.slider_geom`).

    `draw=False` submits the slider and draws no chrome. `box=True` draws
    it as a value box (`draw.slider_box`) instead of a track: for a room too
    short for a track to read, the value's words — the caller's to draw, in
    its own face — centred over it.
    """
    span = float(hi - lo) or 1.0
    cols = _sandwich_begin(ui)
    # The stock slider draws its format string across the middle of the
    # widget. shadcn's has no inline text - a readout is a separate label -
    # so it is pushed transparent, EXCEPT while Ctrl+click text entry is up,
    # which is the one time those glyphs are the thing being typed into.
    #
    # imgui_bundle does not expose temp_input_is_active, but text entry lasts
    # many frames, so last frame's answer is good enough: the only cost is
    # that the first frame of entry draws the caret invisibly.
    texting = ui.texting.get(key, False)
    imgui.push_style_color(
        imgui.Col_.text,
        # transparent normally; the theme's ink while text entry is up, since
        # imgui's own default is white and would vanish on the light theme
        imgui.ImVec4(*ui.col("foreground")) if texting
        else imgui.ImVec4(0, 0, 0, 0))
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    imgui.push_item_width(w)
    if disabled:
        imgui.begin_disabled()
    changed, out = imgui.slider_float(f"##{key}", float(value), float(lo),
                                      float(hi), fmt, flags)
    if disabled:
        imgui.end_disabled()
    imgui.pop_item_width()
    active, hovered = imgui.is_item_active(), imgui.is_item_hovered()
    # `is_item_focused` answers for the item just submitted, so it is read
    # here beside the other two.
    kb_focus = imgui.is_item_focused() and ui.focus_visible
    imgui.pop_style_color()
    ui.texting[key] = bool(active and imgui.get_io().want_text_input)
    _sandwich_end(ui, cols)

    # --- Shift: a tenth of the drag -------------------------------------
    st = ui.drag.get(key)
    if fine and active and imgui.get_io().key_shift:
        dx = imgui.get_io().mouse_delta.x
        base = st if st is not None else float(value)
        out = min(max(base + dx / max(w, 1.0) * span * FINE, lo), hi)
        changed = out != value
        ui.drag[key] = out
    elif active:
        ui.drag[key] = out
    else:
        ui.drag.pop(key, None)

    # --- detents ---------------------------------------------------------
    if changed and detents:
        for d in detents:
            if abs(out - d) <= snap * span:
                out = d
                break

    if frac is None:
        frac = (out - lo) / span
    tbl = ui.slider_tbl
    # The thumb is the one control whose band is not focus-only: it carries
    # `hover:ring-3 focus-visible:ring-3 active:ring-3`, so THREE states turn
    # the same `ring/50` band on. Hovered with the pointer, `:focus-visible`
    # is false and the band is painted.
    ring_f = ui.anim.to(
        f"{key}:ring",
        1.0 if (hovered or active or kb_focus) and not disabled else 0.0)
    if draw and box:
        D.slider_box(ui.dl, x, y, w, h, min(max(frac, 0.0), 1.0), ui.theme, tbl,
                     origin=origin, ring_f=ring_f if kb_focus else 0.0, disabled=disabled)
    elif draw:
        D.slider(ui.dl, x, y, w, h, [min(max(frac, 0.0), 1.0)], ui.theme, tbl,
                 ring_f=ring_f, disabled=disabled, origin=origin)
    ui.dl.channels_merge()
    return changed, out


def switch(ui: Ui, key, x, y, on: bool, *, size="default", disabled=False,
           row=None) -> tuple:
    """shadcn Switch. Returns (clicked, on).

    An invisible_button rather than a stock checkbox: the hit area shadcn
    gives it (`after:-inset-x-3 after:-inset-y-2`) is bigger than the track,
    and a checkbox would draw its own box inside ours. The id is still an
    `##key` on a widget ui_driver knows.

    The hit area is `rect.stretched_hit`: `-inset-x-3` is 12px, and measured
    on ?probe the real Switch is the pointer target 11px either side and 7px
    above and below. The Checkbox uses the same function.
    """
    tw, th, _ = T.SWITCH_SIZES[size]
    # `row` (x, y, w, h): the switch's target is that row instead — a switch
    # beside its label in a row of them, where the stretched target below
    # would reach 11 px into the next control's words and take its clicks
    if row is not None:
        st = ui.hit(key, *row)
    else:
        hr = stretched_hit(x, y, tw, th, stretch=T.HIT_STRETCH, border=1.0)
        st = ui.hit(key, hr.x, hr.y, hr.w, hr.h)
    out = on
    if st.clicked and not disabled:
        out = not on
    on_f = ui.anim.to(f"{key}:on", 1.0 if out else 0.0)
    # No hover chrome at all: the track's fill is byte-identical hovered and
    # at rest. The one state that changes the chrome is
    # `focus-visible`, and it is the WHOLE two-part answer - a 3px `ring/50`
    # band outside the track and the track's own border swapping to `ring`.
    # Held under the pointer the switch matches `:focus` and not
    # `:focus-visible`, and paints neither.
    focus_f = ui.focus_f(key, st.focused, disabled=disabled)
    D.switch(ui.dl, x, y, on_f, ui.theme, ui.switch_tbl, size=size,
             focus_f=focus_f, disabled=disabled)
    return (st.clicked and not disabled), out


def checkbox_size(label: str | None, faces: dict, *,
                  text_w: float | None = None) -> tuple:
    """(w, h) of a Checkbox row: the 16px box, and with a label the 12px gap
    and the label's own width. The row is 16 tall either way - the label's
    line box is `leading-none` 14, centred on the box (?probe: y 1).

    `text_w` overrides the measurement, as `comp_button.button_size`'s does,
    so a layout can be tested with no font atlas. `checkbox` places its
    label by the same arithmetic, so the two cannot disagree.
    """
    c = T.CHECKBOX
    if not label:
        return c["size"], c["size"]
    tw = text_w if text_w is not None else D.text_w(
        label, faces, "medium", c["label_font"])
    return c["size"] + c["label_gap"] + tw, c["size"]


def checkbox(ui: Ui, key, x, y, on: bool, *, label: str | None = None,
             disabled=False, backdrop=None) -> tuple:
    """shadcn Checkbox, optionally with its Label. Returns (clicked, on).

    Everything here was measured on ?probe (`checkbox.*`), in both themes:

    * the pointer target is `rect.stretched_hit` - 11px either side and 7px
      above and below the 16px box, from `after:-inset-x-3 -inset-y-2`;
    * **Space toggles and Enter does not.** Radix follows WAI-ARIA here, and
      ImGui activates a focused button on BOTH, so Enter is filtered out;
    * no hover chrome at all, checked or not;
    * the ring is `:focus-visible` - keyboard only. A pointer click focuses
      the box and paints neither the band nor the border swap;
    * the fill and border ease, the tick snaps (see `draw.checkbox`).

    `label` is the registry demo's `flex items-center gap-3` + Label
    `htmlFor`: drawn 12px right of the box in `text-sm font-medium`, and a
    click on it toggles the box exactly as a click on the box does - the
    label is its own pointer target, kept out of the Tab order because a
    <label> takes no focus. `peer-disabled:opacity-50` dims it with the box.

    `backdrop` is the opaque colour under the control, which a DISABLED
    checked box needs to fold CSS's group opacity into flat colours; it
    defaults to the theme's `background`, which is what a page is.
    """
    tbl = ui.checkbox_tbl
    size = tbl["size"]
    hr = stretched_hit(x, y, size, size, stretch=T.HIT_STRETCH,
                       border=tbl["border_w"])
    st = ui.hit(key, hr.x, hr.y, hr.w, hr.h)
    clicked = st.clicked
    if clicked and not imgui.is_mouse_released(0) and (
            imgui.is_key_pressed(imgui.Key.enter, False)
            or imgui.is_key_pressed(imgui.Key.keypad_enter, False)):
        clicked = False                 # Enter is not a checkbox key
    a = tbl["disabled_opacity"] if disabled else 1.0
    if label:
        lx = x + size + tbl["label_gap"]
        fs = tbl["label_font"]
        lw = checkbox_size(label, ui.faces)[0] - (lx - x)
        lst = ui.hit(f"{key}.label", lx, y + (size - fs) / 2.0, lw, fs,
                     nav=False)
        clicked = clicked or lst.clicked
        ink = tbl["label_ink"]
        D.label(ui.dl, lx, y, label, ui.faces, "medium", fs,
                ui.col(ink[0], ink[1] * a), baseline_box=size)
    clicked = clicked and not disabled
    out = (not on) if clicked else on
    on_f = ui.anim.to(f"{key}:on", 1.0 if out else 0.0)
    focus_f = ui.focus_f(key, st.focused, disabled=disabled)
    D.checkbox(ui.dl, x, y, on_f, out, ui.theme, tbl, focus_f=focus_f,
               disabled=disabled,
               backdrop=backdrop if backdrop is not None else ui.col("background"))
    return clicked, out


def text_input(ui: Ui, key, x, y, w, text, *, h=None, placeholder="",
               invalid=False, disabled=False, flags=0, callback=None) -> tuple:
    """shadcn Input over a real `imgui.input_text`. Returns (changed, text).
    `callback` is the stock widget's own, for the `flags` that ask for one.

    The stock widget supplies the caret, the selection, the keyboard and the
    clipboard, none of which is worth rewriting; the sandwich replaces only
    its frame. Focus is read back off the widget so the 3px ring eases in on
    shadcn's own curve rather than snapping.
    """
    tbl = ui.input_tbl
    hh = tbl["h"] if h is None else h
    cols = _sandwich_begin(ui, clear_grab=False)
    # The stock widget draws the text itself, with imgui's own Col_.text -
    # which is WHITE by default: invisible against the field on the light
    # theme, so the theme's ink is pushed explicitly.
    imgui.push_style_color(imgui.Col_.text, imgui.ImVec4(*ui.col("foreground")))
    # ImGui draws an InputText's text at the cursor PLUS `FramePadding`
    # (default (4, 3)), which would offset the value from the placeholder
    # drawn here at `pad_x`. The frame is the kit's own `draw.field` and the
    # stock one is transparent, so the padding is zeroed and the cursor is
    # exactly the text's top-left.
    imgui.push_style_var(imgui.StyleVar_.frame_padding, imgui.ImVec2(0, 0))
    # The SAME font `draw.label` draws the placeholder with. Otherwise the
    # stock widget renders the value in imgui's CURRENT font at imgui's
    # current size, which is not the Geist face at `font * FONT_SPAN_EM`, and
    # the value and the placeholder differ in metrics. Centring uses
    # `get_font_size()` with the face pushed, the size imgui draws at.
    D.push_css_font(ui.faces, "regular", tbl["font"])
    imgui.set_cursor_screen_pos(
        imgui.ImVec2(x + tbl["pad_x"],
                     y + (hh - imgui.get_font_size()) / 2.0))
    imgui.push_item_width(w - 2.0 * tbl["pad_x"])
    if disabled:
        imgui.begin_disabled()
    changed, out = imgui.input_text(f"##{key}", text, flags=flags, callback=callback)
    if disabled:
        imgui.end_disabled()
    imgui.pop_item_width()
    imgui.pop_font()
    imgui.pop_style_var()
    # NOT gated on `ui.focus_visible`: a text field is the one control
    # Chromium matches `:focus-visible` on however the focus arrived. Clicked
    # with the pointer, the real Input rings - same `ring/50 0 0 0 3px` band, same
    # `ring` border - where a clicked Button, Switch or SelectTrigger does
    # not. `is_item_active` is imgui's "this field is being edited", which is
    # what a pointer click into it produces; the second term catches a field
    # the keyboard has navigated to but not yet activated.
    focused = (imgui.is_item_active()
               or (imgui.is_item_focused() and ui.focus_visible))
    imgui.pop_style_color()
    _sandwich_end(ui, cols)

    focus_f = ui.anim.to(f"{key}:focus", 1.0 if focused else 0.0)
    D.field(ui.dl, x, y, w, hh, ui.theme, tbl, focus_f=focus_f,
            invalid=invalid, disabled=disabled)
    if placeholder and not out:
        D.label(ui.dl, x + tbl["pad_x"], y, placeholder, ui.faces, "regular",
                tbl["font"], ui.col(*tbl["placeholder"]), baseline_box=hh)
    ui.dl.channels_merge()
    return changed, out


def select(ui: Ui, key, x, y, w, label, items, *, size="default",
           disabled=False, placeholder="Select", row_id=None, max_h=None) -> tuple:
    """shadcn Select: the trigger here, the panel on imgui's popup stack.

    Returns (chosen_id_or_None, open). The popup is menu.popup - the hard
    parts of a popover (focus, dismissal on click-away or Escape, nesting,
    z-order) are already ImGui's and reimplementing them would be the wrong
    kind of work.
    """
    from . import menu
    hh, _rkey = T.SELECT_SIZES[size]
    pkey = f"##sel.{key}"
    st = ui.hit(key, x, y, w, hh)
    # The keyboard is `menu`'s. A Select's panel IS `menu.popup`, so the open
    # panel's model comes with it; this call is the TRIGGER's half (`?probe`'s
    # `select.kb` / `select.kbnone`): a click, Enter, Space, ArrowDown and
    # ArrowUp all open it, on the CHECKED row if there is one and on the first
    # row if there is not. It lives in menu.py so every trigger agrees.
    menu.open_from_trigger(ui, pkey, st, role="listbox", disabled=disabled)
    open_ = imgui.is_popup_open(pkey)
    hot = ui.anim.to(f"{key}:hot", 1.0 if st.hovered and not disabled else 0.0)
    # A trigger reached with the KEYBOARD and still CLOSED rings: `ring/50 0 0 0 3px` and its
    # border -> `ring`, both themes. Open it and Radix moves focus into the
    # listbox, so the trigger's ring goes with it (`:focus-visible` false,
    # box-shadow `none`, border back to `input`) and Escape brings it back. A
    # trigger opened with the POINTER never rings at all.
    focus_f = ui.focus_f(key, st.focused and not open_, disabled=disabled)
    D.select_trigger(ui.dl, x, y, w, hh, ui.theme, ui.select_tbl, size=size,
                     hot=hot, focus_f=focus_f, disabled=disabled, open_=open_)
    ink = "foreground" if label else "muted-foreground"
    D.label(ui.dl, x + ui.select_tbl["pad_l"], y, label or placeholder,
            ui.faces, "regular", ui.select_tbl["font"], ui.col(ink),
            baseline_box=hh,
            max_w=w - ui.select_tbl["pad_l"] - ui.select_tbl["pad_r"]
            - ui.select_tbl["chevron"] - 4.0)
    from . import box as B
    # `role="listbox"`: a Select's measured keyboard differs from a menu's in
    # exactly two places - an open lands on the CHECKED row whatever the
    # gesture, and PageUp / PageDown do nothing at all.
    # Called every frame, open or not: `menu.popup`'s closed branch resets the
    # open animation and pops `menu.LAST_RECT`, which is how a test knows
    # whether the panel is up. Same as `comp_context_menu.context_menu`.
    chosen = menu.popup(ui, pkey, items, min_w=w,
                        anchor=B.Rect(x, y, w, hh), side="bottom",
                        align="start", offset=4.0, role="listbox",
                        row_id=row_id, max_h=max_h)
    return chosen, open_


# tooltips open after a delay and close at once, which needs a clock rather
# than an eased value: `delay` is in seconds of continuous hover.
TOOLTIP_DELAY = 0.4


def tooltip(ui: Ui, key, anchor, text, *, hovered: bool, side="top",
            delay=TOOLTIP_DELAY, max_w=320.0, kbd: str | None = None) -> bool:
    """shadcn Tooltip, placed against `anchor` = (x, y, w, h).

    `hovered` comes from the control's own State, so a tooltip never needs a
    hit target of its own - which matters because one that took the hover
    would steal it from the thing it describes, the same trap `row_action`
    exists to close.

    Drawn straight into the draw list rather than into an imgui popup: a
    tooltip is not interactive, so it needs none of the popup stack, and
    replay.keep (hyperspace/replay.py:91) drops popups from the GRAPH canvas
    tap anyway.

    `kbd` puts a shortcut after the text, as the registry's Kbd demo does:
    `gap-2`, the Kbd's tooltip restyle, a panel grown to hold it - 32 tall
    where text alone is 28 - and the panel's right padding trimmed from 12
    to 6 (`has-data-[slot=kbd]:pr-1.5`). Measured: "Save Changes" + S makes
    a 124.547 x 32 panel, which is 12 + 78.547 + 8 + 20 + 6.
    """
    from . import box as B
    held = ui.hover_clock(key, hovered)
    if held < delay:
        return False
    tbl = ui.tooltip_tbl
    tw = min(D.text_w(text, ui.faces, "regular", tbl["font"]), max_w)
    pw = tw + 2.0 * tbl["pad_x"]
    ph = tbl["font"] * 1.3 + 2.0 * tbl["pad_y"]
    if kbd:
        kt = T.kbd_table(ui.theme_name)
        kw, kh = D.kbd_size(kbd, ui.faces, kt)
        pw += kt["tip_gap"] + kw - (tbl["pad_x"] - tbl["kbd_pad_r"])
        ph = max(ph, kh + 2.0 * tbl["pad_y"])
    ax, ay, aw, ah = anchor
    # Radix reserves the arrow's full declared size between panel and anchor
    gap = tbl["arrow_space"] + tbl["side_offset"]
    r, _flipped = B.place_popover(B.Rect(ax, ay, aw, ah), pw, ph, ui.viewport,
                                  side=side, align="center", offset=gap)
    D.tooltip_panel(ui.dl, r.x, r.y, r.w, r.h, ui.theme, tbl,
                    arrow_at=ax + aw / 2.0,
                    side="top" if r.y < ay else "bottom")
    D.label(ui.dl, r.x + tbl["pad_x"], r.y, text, ui.faces, "regular",
            tbl["font"], ui.col(*tbl["fg"]), baseline_box=r.h, max_w=tw)
    if kbd:
        D.kbd(ui.dl, r.x + tbl["pad_x"] + tw + kt["tip_gap"],
              r.y + (r.h - kh) / 2.0, kbd, ui.faces, ui.theme, kt,
              in_tooltip=True)
    return True


def range_slider(ui: Ui, key, x, y, w, h, lo, hi, vmin=0.0, vmax=1.0, *,
                 disabled=False, thumb=None) -> tuple:
    """A two-thumb Slider. Returns (changed, lo, hi).

    Separate from `slider` because one `imgui.slider_float` drives one value:
    a range needs two handles that drag independently, which is the half of
    the Radix law a still frame cannot show. So this one does its own drag
    maths over two `invisible_button`s - still widgets `tests/ui_driver.py`
    can find, since it keys off the text after `##`.

    There is no Ctrl+click numeric entry, which a range has no single number
    for anyway. Everything else - the inset
    thumb law, pixel snapping, the hover ring - is shared with `slider`,
    because both draw through `draw.slider`.
    """
    span = float(vmax - vmin) or 1.0
    flo = min(max((lo - vmin) / span, 0.0), 1.0)
    fhi = min(max((hi - vmin) / span, 0.0), 1.0)
    tz = ui.slider_tbl["thumb"] if thumb is None else thumb
    _track, _rng, thumbs = slider_geom(
        x, y, w, h, [flo, fhi], track_h=ui.slider_tbl["track_h"], thumb=tz)

    changed = False
    hot = 0.0
    kb_focus = False

    # The TRACK is a target too, submitted first and `allow_overlap` so the
    # two thumbs on top of it still take their own hover. Pressing it moves
    # the NEAREST thumb to the pointer and hands it the drag, as Radix does.
    #
    # Which thumb was grabbed has to outlive the frame, or a drag that
    # carries one thumb past the other would hop to whichever is nearest
    # mid-gesture. It is kept in `ui.drag`.
    def _at_pointer():
        """The value under the pointer, through the SAME inset span the
        thumbs were laid out on - a thumb is inset by its own width, so the
        track's usable run is `w - tz`, not `w`."""
        f = (imgui.get_io().mouse_pos.x - x - tz / 2.0) / max(w - tz, 1.0)
        return vmin + span * min(max(f, 0.0), 1.0)

    tr = ui.hit(f"{key}.track", x, y, w, h, allow_overlap=True, nav=False)
    # The PRESS, not the click: `State.clicked` fires on RELEASE, and by then
    # `held` is already False.
    if not tr.held:
        ui.drag.pop(key, None)
    elif key not in ui.drag and not disabled:
        v = _at_pointer()
        # nearest in VALUE, not in pixels: the two agree on a linear track
        # and the value is the thing the caller owns
        ui.drag[key] = "lo" if abs(v - lo) <= abs(v - hi) else "hi"
    grabbed = ui.drag.get(key)
    if grabbed and not disabled:
        v = _at_pointer()
        if grabbed == "lo":
            lo = min(v, hi)
        else:
            hi = max(v, lo)
        changed = True

    for i, (name, val) in enumerate((("lo", lo), ("hi", hi))):
        t = thumbs[i]
        st = ui.hit(f"{key}.{name}", t.x, t.y, t.w, t.h)
        hot = max(hot, st.hot, st.down)
        kb_focus = kb_focus or (st.focused and ui.focus_visible)
        if st.held and not disabled:
            # the thumb is inset by its own width, so the pointer maps back
            # through the SAME span its position was laid out on
            at = (imgui.get_io().mouse_pos.x - x - tz / 2.0) / max(w - tz, 1.0)
            v = vmin + span * min(max(at, 0.0), 1.0)
            if name == "lo":
                lo = min(v, hi)
            else:
                hi = max(v, lo)
            changed = True

    flo = min(max((lo - vmin) / span, 0.0), 1.0)
    fhi = min(max((hi - vmin) / span, 0.0), 1.0)
    # `focus-visible` as well as hover and active, the same three states the
    # single-thumb slider answers to. `draw.slider` takes one `ring_f` for
    # every thumb it draws, so both thumbs ring together.
    ring_f = ui.anim.to(
        f"{key}:ring",
        0.0 if disabled else max(min(hot, 1.0), 1.0 if kb_focus else 0.0))
    D.slider(ui.dl, x, y, w, h, [flo, fhi], ui.theme, ui.slider_tbl,
             ring_f=ring_f, disabled=disabled)
    return changed, lo, hi


# --------------------------------------------------------------------------
# ScrollArea
# --------------------------------------------------------------------------



@contextmanager
def scroll_area(ui: Ui, key, x, y, w, h, content_h, *, radius=0.0,
                backdrop=None, always=False, pad=0.0, bars=True,
                border=None):
    """A scrolling region with shadcn's overlay scrollbar.

    ImGui's `begin_child` supplies the MECHANISM - the wheel, the clipping,
    the scroll position, keyboard paging, nesting - and reimplementing any
    of that would be wasted work. What it does not supply is the look: its
    scrollbar is a column of the child window, always present, and it takes
    layout space. Radix's floats over the viewport and is 10px wide. So the
    child runs with `no_scrollbar` and the thumb is drawn afterwards, into
    the PARENT's draw list so it sits above the content and is not clipped
    by it.

        with I.scroll_area(ui, "table", x, y, w, h, radius=14) as view:
            ...draw at `view`, which is already scrolled...

    `view` is the content rect, already offset by the scroll position, so a
    caller lays out against it exactly as it would against any other rect.
    `content_h` is how tall that content is - with the layout tree that is
    `box.wants(node)[1]`, which is the question a scroll region exists to
    ask.

    `backdrop` is the colour behind the region: with a `radius` the corners
    are painted back with `draw.cover_corners`, because ImGui clips to a
    rectangle and a draw list cannot erase.

    One difference from Radix: its default `type="hover"` does not render the scrollbar at
    all until the pointer is over the region, then unmounts it 600ms after
    it leaves - an abrupt appear and disappear. The same information eases
    in here on the kit's own 150ms curve. The GEOMETRY is measured and
    matches to the pixel; only the reveal differs.
    """
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    # `no_background` as well as `no_scrollbar`: a child window paints
    # `Col_.ChildBg` behind its content, and inside a popup that is a SQUARE
    # rectangle over whatever rounded chrome the popup drew. It is
    # transparent in the default dark style but a theme can change that.
    imgui.begin_child(f"##{key}", imgui.ImVec2(w, h), 0,
                      imgui.WindowFlags_.no_scrollbar
                      | imgui.WindowFlags_.no_background)
    # ImGui works a child's scroll range out from the extent its CURSOR
    # reached, and chrome drawn straight into a draw list never moves the
    # cursor - so without this the content measures 0 tall, scroll_max_y is
    # 0 and the wheel does nothing. One zero-width dummy states the height.
    #
    # In WINDOW coordinates, not screen ones: a screen position inside a
    # scrolled child is further down its content the further it has scrolled,
    # so the content would grow without bound.
    imgui.set_cursor_pos(imgui.ImVec2(0.0, 0.0))
    imgui.dummy(imgui.ImVec2(0.0, max(content_h, 0.0)))
    # The scroll offset is SNAPPED TO A WHOLE PIXEL so text does not jitter
    # during slow scrolling.
    #
    # `draw.label` rounds a glyph run's origin - `add_text(round(tx),
    # round(ty))` - to keep type crisp. With a FRACTIONAL scroll offset every
    # line has a different fractional y, so each crosses .5 at its own moment
    # and jumps a whole pixel on its own. Rounding the OFFSET keeps every
    # line's fractional part constant, so the page moves together in whole
    # pixels. Chromium does the same: it lays out on fractions and snaps what
    # it PAINTS to whole device pixels.
    #
    # The offset is fractional because ImGui's own step is
    # `ImFloor(ImMin(5 * font_size, inner_height * 0.67))` - floored, and
    # clamped by the window's height - while the scale factor is computed
    # from `5 * font_size` alone, so the remainder lands in the offset.
    sy = snap_scroll(imgui.get_scroll_y())
    from . import box as B
    # The content has to go into the CHILD's draw list, which is what gets
    # clipped to the child's rect. Drawing it into the parent's list instead
    # is not clipped by anything.
    outer, ui.dl = ui.dl, imgui.get_window_draw_list()
    try:
        yield B.Rect(x + pad, y + pad - sy, w - 2 * pad, h - 2 * pad)
    finally:
        # read INSIDE the child: both are properties of its window
        sy = imgui.get_scroll_y()
        smax = imgui.get_scroll_max_y()
        ui.dl = outer
        imgui.end_child()

        hovered = imgui.is_mouse_hovering_rect(imgui.ImVec2(x, y),
                                               imgui.ImVec2(x + w, y + h))
        if radius and backdrop is not None:
            D.cover_corners(ui.dl, x, y, w, h, radius, backdrop)

        # content height from the child's own scroll range, so the thumb
        # cannot disagree with what actually scrolls
        has = smax > 0.5
        show = ui.anim.to(f"{key}:bar",
                          1.0 if (always or hovered) and has else 0.0)
        # shadcn's Combobox list carries `no-scrollbar`
        # (`offsetWidth - clientWidth == 0` in every state): it scrolls and
        # shows nothing, so `bars=False` draws no thumb.
        if bars:
            D.scroll_bar(ui.dl, x, y, w, h, h, h + smax, sy, ui.theme,
                         alpha=show, border=border)
        ui.scroll[key] = (sy, smax)


def scrolled(ui: Ui, key) -> tuple:
    """(scroll_y, scroll_max_y) for a region drawn this frame - what a
    caller needs to know whether there is anything below the fold."""
    return ui.scroll.get(key, (0.0, 0.0))
