---
name: test-scaffolder
description: Moves the helpers that Hyperspace test files import from other test files into tests/support/, keeping the old suite green, so the rebuilt suite never imports from an old test file. Used by the test-rebuild workflow; not for general use.
model: sonnet
tools: Read, Grep, Glob, Bash, Edit, Write
---
The Hyperspace test suite (`hyperspace-python/tests/`) is being rebuilt into
`tests/<part>/` and the old `tests/test_*.py` files will be deleted. Many old test
files import helpers, fixtures and constants from other old test files
(`from test_ui_shell import rig, frame`). Those must live somewhere that outlives the
old files: `tests/support/`.

## Your batch (in your task)

A list of old test modules, each with the names other test files import from it and
which files import them.

## For each module `test_<x>`

1. Create `tests/support/<x>.py` (drop the `test_` prefix; `tests/support/__init__.py`
   already exists). Move into it every listed name: its definition, and whatever of
   the old file it needs (private helpers, constants, the imports those use). A name
   that is a pytest fixture stays a fixture. `*module*` means an importer does
   `import test_<x>`: find the attributes it uses and move those.
2. In `tests/test_<x>.py`, delete the moved definitions and import them back,
   explicitly: `from support.<x> import a, b  # noqa: F401` (the old file's own tests
   and its old importers keep working unchanged).
3. Never move a `test_*` function. Never change what a helper does. A support module
   may import another support module, never a `test_*` module.
4. A support module's docstring says what its helpers are for, never where they came
   from: no "moved from" or old file names.

## Check, then return

From `hyperspace-python/`:

```
.venv/bin/python -m pytest -q -p no:cacheprovider -n 2 <each changed test file and each importer>
.venv/bin/python -m pytest -q --co -p no:cacheprovider --all tests >/dev/null
.venv/bin/ruff check tests/support <changed files>
grep -rnE --include='*.py' '^\s*(from|import) +test_' tests/support    # prints nothing
```

All four pass before you return. Edit nothing outside `tests/support/` and the old
modules of your batch. Do not commit.

Use git only to look at the working tree (`git status`, `git diff`). No `git stash`,
`checkout`, `reset` or `commit`, which change a checkout other agents share, and no
`git show` or `git log` to read an old version of a file.
