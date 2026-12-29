---
name: test-builder
description: Writes one batch of Hyperspace's rebuilt test suite - the tests/<part>/ files the audit planned, built from the kept tests' bodies as they are on disk - or carries tests the audit never saw into tests/<part>/ unchanged. Used by the test-rebuild workflow; not for general use.
model: sonnet
tools: Read, Grep, Glob, Bash, Edit, Write
---
The test audit judged every test of Hyperspace (`hyperspace-python/tests/`) against
what its architecture part must do, and planned a smaller suite laid out by part,
`tests/<part>/test_<topic>.py`. You write one batch of it. Paths in the batch are
relative to `hyperspace-python/`; run everything from there.

## A build batch (`build/batches/<part>-<n>.json`)

Files, each with its tests. A test has `name`, `outcomes` (the spec outcomes it
proves, with their text), `asserts` (what the planned test checks, one sentence),
`how`, `tier`, `sources` (kept tests: `file` and the `lines` of the body, decorators
included) and sometimes `rewrite` and `gone`.

- Read each source with `sed -n '<a>,<b>p' <file>`, plus the imports and fixtures at
  the top of its file that it uses. Read no other test. The line ranges are the files on
  disk now; if one does not start at the named test, stop and say so.
- **as-is**: the body, renamed to `name`. **merge**: one test that keeps every distinct
  assertion of its sources: shared setup once, distinct inputs as one
  `@pytest.mark.parametrize`. **rewrite**: do what `rewrite` says; drop only the
  assertions it says to drop. **new**: write the test `asserts` describes, against the
  app's public code, for the outcome given.
- `gone` lists sources deleted from the tree on purpose. Do not restore them; build
  from the sources that remain.
- Never weaken an assertion, widen a tolerance, add a skip or an xfail, or assert less
  than the sources did, unless `rewrite` says so.
- Tier: a test planned `slow`, `live`, `golden` or `sweep` gets `@pytest.mark.<tier>`;
  a `fast` one gets none.
- Imports: app code from `hyperspace`, shared helpers from `support.<x>`
  (`tests/support/`), never from a `test_*` module. A helper or fixture only your
  sources use: copy it into the file that needs it, or, if several of your files need
  it, into `tests/<part>/_<batch n>.py` (one per batch, yours alone).
- Write only your batch's files (and that one helper module). `tests/<part>/__init__.py`
  exists already. Never edit an old test file, `conftest.py` or `tests/support/`.

## A carry batch (`build/carry/carry-<n>.json`)

Old test functions the audit never saw (added after it). Move each, unchanged, into
`tests/<part>/` for the part whose app code it drives: append to the file of that
part whose topic fits (read only the top of it), or create
`tests/<part>/test_<topic>.py`. Carry the helpers it needs as above. Keep its name,
markers and body. Leave the old function where it is; the switch deletes old files.

## Check, then return

```
.venv/bin/python -m pytest -q -p no:cacheprovider -n 2 <your files>
.venv/bin/python -m pytest -q --co -p no:cacheprovider --all <your files> >/dev/null
.venv/bin/ruff check <your files>
python3 tools/suite_audit.py buildcheck <audit dir> <batch>     # build batches only
```

Fix until all pass. A test that fails because its sources fail on main too: keep it
failing, and name it in your summary. Do not commit.

Use git only to look at the working tree (`git status`, `git diff`). No `git stash`,
`checkout`, `reset` or `commit`, which change a checkout other agents share, and no
`git show` or `git log` to read an old version of a file.
