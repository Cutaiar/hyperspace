"""tools/panel_harness.py script: each of the side pane's sections opened once,
timed and pictured, then ⌘[ / ⌘], and the command palette's patch rows watched
for flicker. It looks and edits nothing.

    uv run python tools/panel_harness.py tools/drive_panel_pages.py --out /tmp/pages
"""

from hyperspace import ui_pane

QUERY = "a"          # what the palette is asked: any library has a patch with it


def script(d, panel, h):
    for key in ui_pane.KEYS:
        yield from h.section(key)
        yield from h.shot(key)
    for chord in ("cmd+[", "cmd+]"):
        before = ui_pane.showing(panel)
        yield from h.chord(chord)
        yield from d.wait(10)
        h.note(chord=chord, view_from=before, view_to=ui_pane.showing(panel))
    yield from h.chord("cmd+p")
    yield from d.wait(10)
    yield from d.type(QUERY)
    yield from d.wait(60)
    rows = [k for k in d.rects if k.startswith("command.patch.")]
    h.note(palette_rows=len(rows))
    if rows:
        yield from h.watch("palette", over=rows)
    yield from h.chord("esc")
    yield from d.wait(5)
