# Working in this repository

## Where the truth is

Read these, in this order of authority. When two disagree, the higher one
wins and the lower one is fixed in the same change.

1. **The code and its tests.** What runs is what is true.
2. [`hyperspace-python/docs/ARCHITECTURE.md`](hyperspace-python/docs/ARCHITECTURE.md):
   the parts, who owns what, which modules may import which.
3. [`hyperspace-python/docs/DECISIONS.md`](hyperspace-python/docs/DECISIONS.md):
   the decisions in force.
4. [`hyperspace-python/docs/DEBT.md`](hyperspace-python/docs/DEBT.md): every
   known shortcut, and what doing it properly would take.
5. [`hyperspace-python/docs/CHECKPOINT.md`](hyperspace-python/docs/CHECKPOINT.md)
   "Standing rules", and [`REVIEW.md`](REVIEW.md).

**`hyperspace-python/docs/plans/` is history, not truth.** A plan records
what someone intended at the time; much of it was changed, overturned or
never built. Read a plan to learn *why* something was asked for, never to
learn how the code works now or what you are allowed to do. If a plan and
the code or ARCHITECTURE disagree, the plan is out of date: do not "fix" the
code toward it. The same goes for `DECISION-REGISTER.md`, the `AUDIT-*.md`
records, and CHECKPOINT's narrative sections: check them against the code.

A fact a later agent needs goes into ARCHITECTURE, DECISIONS or DEBT. It
does not go into a plan, a source file, a test or a fixture.

**Retired files stay retired.** There is no list of devices on disk: devices
are detected against the catalog (`devicecatalog.py`, `detected.py`), the
meta controller is per Mac and saves itself in `<home>/machine.json`, and a
group in `<library>/patches/` carries what is needed to use a device. The app
reads none of `devices.json`, `devices.here.json`, `devices.last.json`,
`<library>/installs/`, `displays.json`, `surfaces.json`, `bindings.json`,
`players.json`, `hands.json`, `config.toml`, `record.here.json` or
`publish.here.json` (but for
the one look DEBT `old-file-names-in-the-app` records); only
`tools/migrate_library.py` and `tools/migration/` read them. Never build on
them, add to them or bring back their like: an old plan, a record or a stale
passage that describes them is not a reason to. ARCHITECTURE says where new
state goes, and `tests/contracts/test_retired_files.py` fails if other code
names them (its list of known exceptions, each a DEBT entry, only shrinks).

## Designing a control

Any feature a person turns, switches or picks needs a designed panel, the first
time, unasked. The rules, with what to copy, are ENGINEERING §6 "Choosing a
control". In short:

- **No sliders by default.** A continuous param is a **knob**. In an effect
  file that takes the `knob` flag on its `@param` line: without it the code
  draws a slider, so leaving it out is the mistake to look for.
- **The kind of value picks the control:** a position is an XY square, on or
  off a switch, one of a few a picker, a one-off action a button.
- **More than about five controls are grouped** by what they are for, the ones
  played live first, the set-up ones folded.
- **Look at it.** Draw the real panel (`drive-the-app`) and judge the picture
  before proposing it. Never propose the rows the panel makes by itself.

Copy `mandel.py`'s `SECTIONS`, not whichever effect is nearest: most older
strips are still sliders (DEBT `sliders-in-older-strips`).

## Checking performance

Ground a change that affects performance in a benchmark, not in a guess.
Both run from `hyperspace-python/`; ENGINEERING §16 "Benchmarks" has the rest.

- `uv run python tools/bench.py --ref main`: the engine and the panel process.
- `uv run python tools/bench_hw.py --ref main`: the on-hardware check, for the
  dream, Vision, cameras, Syphon, recording and Metal compute. It needs the
  show Mac; from a cloud session, say in the PR that it is still to run.

Don't run either on the owner's Mac without asking: other work there spoils
the numbers.

## What code, tests and fixtures may contain

Source, tests and tools describe **what the code is and why it is that
way now**. They are not a log of how it got there.

- **Comments** explain what the code can't say for itself: an invariant, a
  unit, a non-obvious reason, a trap in an API you call. Write them in the
  present tense.
- **Docstrings** may be as long as the contract needs: what it does, what
  it takes and returns, what it guarantees, what it refuses.
- **Test names and test comments** say what behaviour is checked, not which
  plan asked for it.

Never in code, tests, tools or fixtures:

- **Provenance:** plan numbers, work-package ids, decision-register rows,
  PR or issue numbers, dates, "as of", "before plan N", or who asked for
  what. `git log`/`git blame` and `docs/plans/` hold that.
- **Narration to the next agent:** "beware", "future agents", "I had to",
  "for now", "the proper fix would be".
- **Justifying a shortcut.** If you take one, say so in the PR and add an
  entry to `docs/DEBT.md`: what was done, what the proper fix is, and what
  it costs while it stays. Leave at most a one-line pointer at the site:
  `# DEBT: <slug>`. Don't argue for the shortcut in the code.
- **Prose in fixtures.** A fixture is data. If a fixture is large, generate
  it from a tool rather than committing it, or keep it under 256 KB.

`tools/prose_audit.py check` runs in CI as a ratchet. No file may gain
provenance or narration markers, and no fixture may grow past the limit
without being listed. Existing markers are being removed. When you touch a
file, leave it with fewer markers, then run
`python3 tools/prose_audit.py baseline` (from `hyperspace-python/`) to lock
the lower count in. Never raise the baseline to get a change through.
