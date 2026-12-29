"""Retired words stay out of what a person reads.

Every string literal in `hyperspace/` is scanned, docstrings excluded: an f-string's pieces
are read one by one, and comments are not read at all. The README is read whole. `LEFT` is
what stays and why: each is a saved key or an attribute's name, so no person ever sees it.
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from pathlib import Path

import pytest

import hyperspace

ROOT = Path(hyperspace.__file__).parent
WORDS = re.compile(r"\bsessions?\b", re.IGNORECASE)

SAVED_SHOW_KEY = "a key of a saved show file; goes with the one migration"
# (file, the whole string): how many times it stands in that file, and why it stays.
LEFT: dict[tuple[str, str], tuple[int, str]] = {
    ("library.py", "session"): (2, SAVED_SHOW_KEY),
}

PRESET = re.compile(r"(?<![._/#\w])presets?(?![/_\w]|\.\w)", re.IGNORECASE)
# an id: all lowercase id characters (`preset.select`, the desk layer `preset`, a group): saved
# names, which stay as they are.
ID = re.compile(r"[a-z_.0-9{}]*")
PRESET_LEFT: dict[tuple[str, str], tuple[int, str]] = {}


def said_by(source: str) -> list[str]:
    """Every string in `source` a person could read: all but the docstrings."""
    tree = ast.parse(source)
    docs = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs
    ]


def _found() -> Counter:
    return Counter(
        (path.relative_to(ROOT).as_posix(), text)
        for path in sorted(ROOT.rglob("*.py"))
        for text in said_by(path.read_text(encoding="utf-8"))
        if WORDS.search(text)
    )


def _presets() -> Counter:
    return Counter(
        (path.relative_to(ROOT).as_posix(), text)
        for path in sorted(ROOT.rglob("*.py"))
        for text in said_by(path.read_text(encoding="utf-8"))
        if PRESET.search(text) and not ID.fullmatch(text)
    )


@pytest.mark.parametrize(
    ("found", "left", "advice"),
    [
        (
            _found,
            LEFT,
            ("say these as what they mean (the meta controller's, the bus cable), or, "
             "if no person reads them, count them in LEFT and say why"),
        ),
        (
            _presets,
            PRESET_LEFT,
            ("say these as what they mean, using docs/GLOSSARY.md (a patch, a loadable "
             "patch where a spawned patch is in the same breath)"),
        ),
    ],
    ids=["session", "preset"],
)
def test_a_retired_word_leaves_every_string_a_person_reads(found, left, advice):
    want = Counter({key: n for key, (n, _why) in left.items()})
    extra = sorted((found() - want).items())
    assert not extra, f"{advice}: {extra}"


def test_the_readme_never_says_session():
    lines = (ROOT.parent / "README.md").read_text(encoding="utf-8").splitlines()
    assert not [line for line in lines if WORDS.search(line)]


def test_the_allow_list_falls_when_a_kept_use_goes():
    """So the list shrinks as the migration and the cleanup take these keys away."""
    want = Counter({key: n for key, (n, _why) in LEFT.items()})
    gone = sorted((want - _found()).items())
    assert not gone, f"fewer in the code than LEFT counts, so lower LEFT: {gone}"


def test_the_scan_finds_the_word_in_every_readable_shape():
    source = '''
"""A session's docstring is not read."""
# a session's comment is not read
TIP = "the session's cable"
LABEL = "Session"
MICRO = "session"
SPLIT = ("not in this "
         "session")
def f(x):
    """A session's docstring is not read."""
    return f"{x} is the session's"
'''
    said = [text for text in said_by(source) if WORDS.search(text)]
    assert sorted(said) == sorted(
        ["the session's cable", "Session", "session", "not in this session", " is the session's"]
    )
