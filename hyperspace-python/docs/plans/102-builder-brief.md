# Plan 102 builder brief (shared by every PR)

You build one PR of plan 102 (`docs/plans/102-analyzers-in-patches.md`) as one PR to `main`. The orchestrator
reads, briefs, reviews and merges. The Python app is `hyperspace-python/`. Your message gives your PR (§4.x),
the files you own, your row and check numbers, and the commit trailer lines.

## Read first
- Plan 102 in full: §1–§3 say why and what was decided; your §4.x is your scope; §5 is how you test.
- The root `CLAUDE.md` (what code, tests and fixtures may contain; docs land with the code).
- `REVIEW.md`, `docs/ARCHITECTURE.md` (the Audio source, Devices and Routing table rows), `docs/DECISIONS.md`
  rows on analyzers (search "analyzer"), `docs/ENGINEERING.md` §15 (hot reload) and §16 (testing).

## The rules that matter most
- **Two layers.** The meta controller: what is set or tuned for a performance or install. The patch: anything can
  change anything. `Deck` is a loaded patch inside the meta controller.
- **No loadable patch can affect another.** That is why analyzers move into the patch. A path by which one deck's
  analyzer reaches the other deck is a bug.
- **The graph is what runs**: no default graph, no hidden edges, no hidden fallback.
- **`main` stays whole.** The old casting (analyzer and audio-in devices in the shared list) keeps working until §4.6
  removes it. Your PR adds beside it; it does not break a loadable in the library today.
- Keep the spellings `lane@<id>:<i>` and `band.<id>.<i>.<key>`.

## Branch and PR
- You are in your own worktree. Base it on `origin/main` (`git fetch && git reset --hard origin/main` before you
  start if it isn't). Branch `plan102/<letter>` (your builder letter, lowercase). Push it. Open a DRAFT PR to `main`
  with `gh pr create --draft --repo Cutaiar/hyperspace`.
- PR body headings: **Why**, **What**, **Testing** (counts verbatim from the run, and the live-audio run's output),
  **Restart or hot reload**, and an empty `## Review fixes`. End it with the lines you were given.

## Hard limits
- Do NOT merge, and do not mark the PR ready.
- Do NOT run any tool against `~/Hyperspace` or `/Users/dallman/My Drive/Hyperspace`. Tests and tools never touch the
  real library or this Mac's home. What must run there goes in the PR body as a command for the owner.
- Do not modify `.github/workflows/`.
- A change to an existing saved format is §4.6's alone. Any other PR that would change one: stop and report.
- **Goldens must not move.** Anything that moves one: stop and report. `tests/fixtures/` needs `git add -f`.

## Testing
- Fast tier at most twice, when built: from your worktree's `hyperspace-python/`,
  `/Users/dallman/.claude/handoffs/wave4/fast-tier.sh` (waits for a machine-wide slot; timeout 600000 ms).
  Targeted tests freely: `uv run pytest -q -p no:cacheprovider tests/<part>/test_x.py`. `uv sync` first.
- Never run `--all`.
- **Real audio** (§5): BlackHole 16ch loops each output channel back to the same input channel. Play tones with
  `tools/tone.py` (once §4.1 has landed; before that, `sounddevice` directly) and check the right lanes rise and
  others stay down. **Only channels 13–16** — the owner's live rig listens on 1–12 and BlackHole mixes every client.
  Live tests carry `@pytest.mark.live_audio` and run only with `HYPERSPACE_LIVE_AUDIO=1`.
- Report faithfully: failures with their output; a skipped step as skipped; a flake re-run alone before it is
  called one. A failure that also fails on unchanged `origin/main` is said as such, with the command that showed it.

## Docs land with the code
- `DECISIONS.md`: a line for what you decided; the analyzer rows your PR changes, rewritten to what is now true.
- `DECISION-REGISTER.md`: your rows, a table row and a `### <n>.` section each; unanswered ones
  "(rec) — pending the owner".
- `plans/11-hand-checks.md`: group GP, your check numbers — what only a person at the machine can verify.
- `ARCHITECTURE.md` for a new module or a moved owner; `DEBT.md` for any shortcut (`# DEBT: <slug>` at the site).
- `python3 tools/prose_audit.py check` and `uv run ruff check hyperspace tests` pass.

## When you finish
Reply with: PR number and URL, branch, head commit, files changed, test counts verbatim, the live-audio result,
which goldens could move, rows and checks used, questions for the owner with your recommendation, and anything
left undone.
