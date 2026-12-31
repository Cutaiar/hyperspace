"""What a write to a setting says: that there was one (undo's subscription).

`mark()` moves one process-wide number, `serial()`. Every road that moves a
param's **base** or a row of the table marks; a performer's offset, written
each frame through `Param.apply`, does not. `undo.Undo.tick` reads the number
and takes its fingerprint only when it moved, so an idle frame costs a
comparison instead of a read of every setting.

A param's base with no source on it *is* its object's attribute, and not
everything that writes the object goes through `Param.set` (the mouse's
reset, a look's load, a fractal's dive, an integrator). So the objects
themselves say they were written:

- `Observed`: a base class. Writing an attribute that a param reads (a
  **cell**) marks; any other attribute is an ordinary write.
- `ObservedDict`: the same for a dict, whatever method changes it.

`cell` and `key` are the (get, put) pair of a param on one. `get` carries the
cell's name (`get.cell`), which is what tells undo it need not be read every
frame. `put` writes round the hook: `Param.set` marks for itself, and
`Param.apply` calls the same `put` for an offset, which is no edit. A param
whose getter carries no cell (a list's item, the analyzer's live chain, a
value worked out from others) is read every frame by undo, as all were.

**The graph epoch.** `landed()` moves a second process-wide number,
`epoch()`, each time a loadable patch's graph section lands (an edit on
GRAPH, a load, an undo that puts a section back: every road goes through
`loadable.GraphSection.land`), and the section keeps the number it landed
under (`GraphSection.epoch`). A node id read under one epoch may name
another node under the next (an id is reused once its node is deleted), so a
client of the control API stamps what it read with its deck's section's
epoch, and a command carrying another is refused. One counter for every
section keeps two decks' epochs apart.

**The tap.** `tap`, when set, is told each write through `Param.set`
(``wrote(param)``, before it) and each trigger fired (``pressed(param)``):
how the action log hears a key or a controller (`surface.actions`).

A leaf: imports nothing from the package."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

# kept across a hot reload of this module, which re-executes it over the same
# globals: the number must never go back, and a class executed again must
# still know the cells its live objects' params read
_serial: int = globals().get("_serial", 0)
_names: dict[tuple[str, str], set[str]] = globals().get("_names", {})
_epoch: int = globals().get("_epoch", 0)
_edits: dict[tuple[str, str], int] = globals().get("_edits", {})
_MISSING = object()

# who is told of each write through `Param.set` and each trigger fired, or
# None: ``wrote(p)`` before the write, ``pressed(p)`` before the trigger
tap: Any = globals().get("tap")


def mark() -> None:
    """A setting was, or may have been, written. Called **after** the write:
    another thread's fingerprint taken between the two would see the mark
    and not the value."""
    global _serial
    _serial += 1


def serial() -> int:
    """Moves with every `mark`. Only ever compared with an earlier reading."""
    return _serial


def landed() -> int:
    """A graph section landed: the ids a client read before may name other
    nodes. Returns the new epoch, the section's own."""
    global _epoch
    _epoch += 1
    return _epoch


def epoch() -> int:
    """Moves with every `landed`. Only ever compared with an earlier reading."""
    return _epoch


class Observed:
    """An object whose cells mark when they are written."""

    _cells: set[str] = set()       # noqa: RUF012 — each class's own (`__init_subclass__`)

    def __init_subclass__(cls, **kw) -> None:
        super().__init_subclass__(**kw)
        own = _names.setdefault((cls.__module__, cls.__qualname__), set())
        for base in cls.__mro__[1:]:
            own |= getattr(base, "_cells", set())
        cls._cells = own

    def __setattr__(self, name: str, value: Any) -> None:
        if name not in self._cells:
            object.__setattr__(self, name, value)
            return
        old = vars(self).get(name, _MISSING)
        object.__setattr__(self, name, value)
        if old is not value and old is not _MISSING:     # (missing: being built)
            try:
                same = bool(old == value)
            except Exception:  # noqa: BLE001 — values that will not compare: a write
                same = False
            if not same:
                k = (type(self).__module__, type(self).__qualname__)
                _edits[k] = _edits.get(k, 0) + 1
                mark()

    def __delattr__(self, name: str) -> None:
        object.__delattr__(self, name)
        if name in self._cells:
            mark()


def _marked(name: str, of: type = dict) -> Callable:
    inner = getattr(of, name)

    def method(self, *a, **kw):
        try:
            return inner(self, *a, **kw)
        finally:
            mark()

    method.__name__ = name
    return method


class ObservedDict(dict):
    """A dict whose every change marks."""

    for _m in ("__setitem__", "__delitem__", "__ior__", "clear", "pop", "popitem",
               "setdefault", "update"):
        locals()[_m] = _marked(_m)
    del _m


class ObservedList(list):
    """A list whose every change marks."""

    for _m in ("__setitem__", "__delitem__", "__iadd__", "__imul__", "append", "clear",
               "extend", "insert", "pop", "remove", "reverse", "sort"):
        locals()[_m] = _marked(_m, list)
    del _m


def edits(cls: type[Observed]) -> int:
    """Moves with every change to a cell of a `cls` object (not of a subclass's).
    Only ever compared with an earlier reading."""
    return _edits.get((cls.__module__, cls.__qualname__), 0)


def watch(cls: type[Observed], *names: str) -> None:
    """`names` are cells of `cls` and of every class made from it after this."""
    cls._cells.update(names)


def getter(obj: Any, name: str, of: Callable[[Any], Any] | None = None) -> Callable[[], Any]:
    """A read of `obj.name` (with `of`, what it makes of that and of nothing
    that changes), a cell when `obj` can say it was written: an
    `Observed`, and a plain attribute of its own (a property reads other
    things; a class's default is not yet the object's)."""
    get: Any = ((lambda: getattr(obj, name)) if of is None else
                (lambda: of(getattr(obj, name))))
    static = next((vars(c)[name] for c in type(obj).__mro__ if name in vars(c)), None)
    if (isinstance(obj, Observed) and name in vars(obj) and not hasattr(type(static), "__set__")
            and not hasattr(type(static), "__get__")):
        type(obj)._cells.add(name)
        get.cell = (id(obj), name)
    return get


def cell(obj: Any, name: str, cast: Callable[[Any], Any] | None = None
         ) -> tuple[Callable[[], Any], Callable[[Any], None]]:
    """The (get, put) of a param on `obj.name`, `cast` on the way in. On no
    `Observed` they are a plain getattr and setattr."""
    get = getter(obj, name)
    write = object.__setattr__ if hasattr(get, "cell") else setattr
    if cast is None:
        return get, lambda v: write(obj, name, v)
    return get, lambda v: write(obj, name, cast(v))


def item(obj: Any, name: str, i: int, of: Callable[[Any], Any]) -> Callable[[], Any]:
    """A read of `of(obj.name[i])`, a cell when the attribute is one and holds an
    `ObservedList`: for an `obj` that keeps it one whatever is assigned."""
    get: Any = lambda: of(getattr(obj, name)[i])
    if hasattr(getter(obj, name), "cell") and isinstance(getattr(obj, name), ObservedList):
        get.cell = (id(obj), name, i)
    return get


def key(d: dict, k: str) -> tuple[Callable[[], Any], Callable[[Any], None]]:
    """The (get, put) of a param on `d[k]`: a cell on an `ObservedDict`."""
    get: Any = lambda: d[k]
    if isinstance(d, ObservedDict):
        get.cell = (id(d), k)
    return get, lambda v: dict.__setitem__(d, k, v)
