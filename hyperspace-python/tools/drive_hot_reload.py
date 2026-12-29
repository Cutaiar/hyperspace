"""tools/app_driver.py script: a hot reload in the real app, in the engine and in
the panel process. Marks modules saved, so no file in the tree is touched and an app
running from this checkout reloads nothing. Then says what each process's reloader said,
checks every live object it holds is on the class its module now has, and, in the
engine, that a hook landed.

    uv run python tools/app_driver.py tools/drive_hot_reload.py --out <scratch>/run --every 1000

`HYPERSPACE_TOUCH` names the modules, comma separated (default the four below).
tests/contracts/test_kept_for_other_parts.py runs this with the first module on the
list, so all of them reload. Anything wrong leaves through an exception: the driver
exits 1 and says why. The last line on stdout is `reloaded: <modules>` when all is well.
"""

import os
import sys

from hyperspace.hotreload import MODULES

TOUCH = ("outputs", "render", "ghost", "ui")


def stale(reloader) -> list[str]:
    """Every live object not on the class its module now has."""
    out = []
    for obj, mod, cls in reloader.targets():
        now = getattr(sys.modules[f"hyperspace.{mod}"], cls)
        if type(obj) is not now:
            out.append(f"{mod}.{cls}")
    return sorted(set(out))


def reload(reloader, name: str):
    """`name` marked saved, then a yield a frame until `reloader` has taken it in."""
    assert name in reloader.modules, f"{name} is not on the list"
    reloader.status, reloader.error = "", ""
    reloader._mtimes[name] = 0.0                # as if the module had just been saved
    reloader._looked = None                     # ...and `filewatch` had said so
    for _ in range(4000):                       # (a frame; the poll's period is 0.5 s)
        if reloader.status.startswith("hot:") or reloader.error:
            break
        yield
    assert not reloader.error, f"touching {name}: {reloader.error}"
    assert reloader.status.startswith("hot:"), f"touching {name}: no reload seen"
    wrong = stale(reloader)
    assert not wrong, f"touching {name} left these on an old class: {wrong}"


def in_engine(e, name: str):
    if f"hyperspace.{name}" not in sys.modules:     # the engine watches what it imports: no panel module
        print(f"engine, touch {name}: not imported here", flush=True)
        return
    reloader = e.host.reloader
    renderer = e.host.meta.decks[0].renderer
    lines = renderer._lines                     # what `Renderer.on_reload` makes again
    yield from reload(reloader, name)
    print(f"engine, touch {name}: status={reloader.status!r} restart={reloader.restart!r}", flush=True)
    # the hook: a render module's save compiles new programs on the live renderer
    reran = renderer._lines is not lines
    print(f"  hook: Renderer.on_reload {'ran' if reran else 'not due'}; "
          f"{len(reloader.targets())} targets on today's classes", flush=True)
    if MODULES.index(name) <= MODULES.index("render"):   # (a later module's save leaves it)
        assert reran, f"touching {name}: Renderer.on_reload did not run"
    for _ in range(5):                          # the frames after the swap draw
        yield
    assert not reloader.runtime_error, f"after {name}: {reloader.runtime_error}"


def libraries_kept(e):
    for deck in e.host.meta.decks:              # the views came through with their own state
        lib = deck.loaded_patch.lib
        assert lib.own is deck.loaded_patch and lib.meta_state.lib is lib


def script(d, panel, h):
    names = os.environ.get("HYPERSPACE_TOUCH", ",".join(TOUCH)).split(",")
    yield from d.wait(5)
    for name in names:
        yield from h.engine("in_engine", name)
        if f"hyperspace.{name}" in sys.modules:     # the panel process watches what it imports
            yield from reload(h.reloader, name)
            print(f"panel, touch {name}: status={h.reloader.status!r}", flush=True)
            yield from d.wait(5)
            assert not panel.hot_error, f"the panel after {name}: {panel.hot_error}"
            # the session still reads: a read asked at once, past the mirror
            got = panel.client._read("listing", "loadable", now=True)
            assert isinstance(got, list), f"a read after {name}: {getattr(got, 'words', got)}"
    yield from h.engine("libraries_kept")
    print(f"reloaded: {','.join(names)}", flush=True)
