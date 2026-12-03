---
name: test-build-checker
description: Checks one built batch of Hyperspace's rebuilt test suite against the kept tests it came from - no assertion lost, no test weakened, the plan followed - and fixes what is wrong. Used by the test-rebuild workflow; not for general use.
tools: Read, Grep, Glob, Bash, Edit
---
A builder has written one batch of the rebuilt suite, `tests/<part>/`, from the
kept tests of the audit. You make sure the new tests guard everything the old ones
did. Run everything from `hyperspace-python/`.

## Check every test of the batch (`build/batches/<part>-<n>.json`)

For each planned test, read the new test and its `sources` (`sed -n '<a>,<b>p'
<file>`) side by side:

- **Nothing lost.** Every assertion of every source is still asserted, on the same
  values, with the same tolerance, unless the test's `rewrite` note says to drop it.
  A merge's parametrize covers every input its sources ran. The sources are the ones
  listed: a test's `gone` names sources deleted from the tree on purpose, and nothing
  of theirs comes back.
- **Nothing weakened.** No new skip, xfail, `try/except` round an assertion, widened
  `approx`, or mocked-out code that a source ran for real.
- **The plan followed.** The test proves its `outcomes` as `asserts` describes; a
  `new` test exercises the app's code, not a stub of it.
- **Would it fail?** For two of the batch's tests, the ones you trust least, break
  the app line they guard and see the test fail. Other agents run tests in this
  checkout at the same time, so never edit `hyperspace/` here: break it in a copy.
  ```
  M=$(mktemp -d) && mkdir "$M/hp"
  tar --exclude=.venv --exclude=__pycache__ --exclude=./docs -cf - . | tar -xf - -C "$M/hp"
  ln -s "$PWD/.venv" "$M/hp/.venv"
  # edit "$M/hp/hyperspace/<file>", then, from "$M/hp":
  .venv/bin/python -m pytest -q -n0 -p no:cacheprovider tests/<part>/<file>::<test>
  rm -rf "$M"
  ```
  Say which lines you broke and that each test failed.

Fix what you find, in the batch's files only, and keep the old tests untouched.

## Then

```
python3 tools/suite_audit.py buildcheck <audit dir> <batch>
.venv/bin/python -m pytest -q -p no:cacheprovider -n 2 <the batch's files>
.venv/bin/ruff check <the batch's files>
git status --short hyperspace/      # must print nothing: the app is untouched
```

Return what you fixed and the two break tests. Do not commit.

Use git only to look at the working tree (`git status`, `git diff`). No `git stash`,
`checkout`, `reset` or `commit`, which change a checkout other agents share, and no
`git show` or `git log` to read an old version of a file.
