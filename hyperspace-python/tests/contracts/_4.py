"""The re-classing rule a hot reload must satisfy, handed to Python's own check."""

from __future__ import annotations

import importlib
import json
import typing
from enum import Enum

from hyperspace.hotreload import MODULES

PACKAGE = "hyperspace"


# ---- the rule: what a reload makes, handed to Python's own check

def _remake(cls: type, hot: set[str], made: dict[type, type]) -> type:
    """`cls` as a reload makes it: a new class with the same slots over its hot bases,
    themselves new; a base outside `hot` stays the same object, as an Enum does
    (`hotreload._keep_enums`). No method or field: a layout comes from neither."""
    if cls.__module__ not in hot or issubclass(cls, Enum):
        return cls
    if cls not in made:
        ns: dict[str, typing.Any] = {"__module__": cls.__module__}
        if "__slots__" in vars(cls):
            ns["__slots__"] = vars(cls)["__slots__"]
        if "__orig_bases__" in vars(cls):      # (typing refuses a plain `Generic` base)
            ns["__orig_bases__"] = vars(cls)["__orig_bases__"]
        bases = tuple(_remake(b, hot, made) for b in cls.__bases__)
        made[cls] = type(cls)(cls.__name__, bases, ns)
        if getattr(made[cls], "__abstractmethods__", None):
            made[cls].__abstractmethods__ = frozenset()    # an instance is all this needs
    return made[cls]


def refusal(cls: type, hot: set[str]) -> str | None:
    """Why a live `cls` can't be re-classed after a reload of `hot`; None when it can."""
    old, new = _remake(cls, hot, {}), _remake(cls, hot, {})
    obj = old.__new__(old)
    try:
        obj.__class__ = new
    except TypeError as e:
        return str(e)
    return None


def _classes(owner, module: str):
    """The classes `owner` (a module, or a class) defines, and any nested in them."""
    for c in list(vars(owner).values()):
        if isinstance(c, type) and c.__module__ == module and c is not owner:
            yield c
            yield from _classes(c, module)


def report(importer=importlib.import_module) -> None:
    """Every class of every hot module against `refusal`, as one line of JSON. Run in a
    process of its own: it imports all of them, torch and the media adapters included.
    Only a third-party package that isn't there is skipped: any other import error,
    and one of our own above all, fails here, so no class leaves the rule for it."""
    names = [f"{PACKAGE}.{name}" for name in MODULES]
    hot = set(names)
    wrong, unmodelled, skipped, checked = {}, {}, {}, 0
    for name in names:
        try:
            mod = importer(name)
        except ModuleNotFoundError as e:
            if (e.name or PACKAGE).split(".")[0] == PACKAGE:
                raise
            skipped[name] = str(e)
            continue
        for cls in dict.fromkeys(_classes(mod, name)):
            if issubclass(cls, Enum) or typing.is_typeddict(cls):
                continue            # kept across a reload; a dict at runtime
            where = f"{name}.{cls.__qualname__}"
            try:
                why = refusal(cls, hot)
            except Exception as e:  # noqa: BLE001 — named, and the test fails on it
                unmodelled[where] = f"{type(e).__name__}: {e}"
                continue
            checked += 1
            if why:
                wrong[where] = why
    print(json.dumps({"wrong": wrong, "unmodelled": unmodelled, "skipped": skipped,
                      "checked": checked}))
