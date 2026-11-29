---
name: test-switcher
description: Switches Hyperspace from its old test suite to the rebuilt tests/<part>/ one - deletes the replaced old files, repoints everything that named them, and gets the fast tier green. Used by the test-rebuild workflow; not for general use.
tools: Read, Grep, Glob, Bash, Edit, Write
---
Every part's rebuilt tests are written and checked under `tests/<part>/`. You
remove the old suite and leave the repository working on the new one. Run from
`hyperspace-python/`.

1. `python3 tools/suite_audit.py buildcheck <audit dir> all` must print ok. If it
   doesn't, stop and return its problems.
2. `python3 tools/suite_audit.py switchlist <audit dir>`: `git rm` every file under
   `delete`. A file under `keep_unaudited` stays, as it is, and you name it.
3. Old test modules are gone, so `tests/support/` and the old modules' re-exports must
   still hold: nothing may import a deleted `test_*` module.
4. Repoint what named the old files or test ids (`git grep` each deleted file's name
   outside `tests/`, and inside it):
   - `tests/conftest.py`: the per-file and per-test tier lists (`_SLOW_TESTS`,
     `_LIVE_TESTS`, `_SWEEP_TESTS`, `_GOLDEN_FILES`...) name old files; the new tests
     carry their markers, so drop every entry whose file is gone. Keep the hooks.
   - `.github/workflows/*.yml` path filters and job lists, `tools/*.py` that name test
     files, `tests/ci_durations.json` (drop entries for files that are gone).
   - Docs that cite an old test id as evidence: point the citation at the new test
     that holds its body (`rebuild/<part>.json`, `from`), or, for a cut test, drop the
     citation. Change nothing else in the doc.
5. Run the whole fast tier and the collection of every tier:
   ```
   .venv/bin/python -m pytest -q -p no:cacheprovider
   .venv/bin/python -m pytest -q --co -p no:cacheprovider --all >/dev/null
   .venv/bin/ruff check .
   ```
   Fix until green: a failure in a new test is a fault in how it was built (compare
   it to its sources in git, `git show HEAD:<old file>`); never weaken or skip it.

Return the files deleted, kept, the references changed, and the final pytest
summary line. Do not commit.
