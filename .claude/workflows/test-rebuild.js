// Test rebuild: write the suite the test audit planned (rebuild/<part>.json, on the
// test-audit/data branch) into tests/<part>/, and switch the repository over to it.
//
// The audit (.claude/workflows/test-audit.js) decided what each test protects and laid out
// a smaller suite by architecture part. This builds it, from the kept tests' bodies as they
// are on disk when it runs, and never from git history: a kept test the tree no longer has
// was deleted on purpose and is left out, and an outcome left with no test is named in the
// result.
//
//   Load      a clerk runs `suite_audit.py buildplan` (the batches, each a small task file
//             with the exact lines of every source body) and `buildinit` (tests/support/ and
//             tests/<part>/ as packages, so a part's test_keys.py never collides).
//   Scaffold  test-scaffolders, one helper batch at a time: helpers that old test files import
//             from each other move to tests/support/; the old suite stays green. A batch's
//             modules come after the helper modules they import. The clerk then runs
//             `buildplan --keep-helpers` again, since the scaffold moved the source lines.
//   Build     per batch, a test-builder writes its tests/<part>/ files, then a
//             test-build-checker compares them with their sources (nothing lost, nothing
//             weakened), breaks two guarded app lines in a private copy to see the tests fail,
//             and fixes what it finds.
//   Carry     tests added to main after the audit's snapshot move into tests/<part>/ as they
//             are, one batch at a time, for the next audit to judge.
//   Switch    a test-switcher deletes the old files `switchlist` names, repoints conftest's
//             tier lists, CI, tools and doc citations, and runs the fast tier to green.
//
// Every agent is one of .claude/agents/test-{clerk,scaffolder,builder,build-checker,switcher}.md:
// a few tools and a short role, so each starts at about 10k tokens (a default workflow agent
// starts at about 40k). The types register when a session starts, from the directory it
// starts in: start the session in this checkout. Clerk, scaffolders and builders are Sonnet;
// checkers and the switcher take the session's model.
//
// Before running, in the session's checkout (a branch off main):
//   git fetch origin test-audit/data
//   git worktree add "$HOME/audit-wt" origin/test-audit/data -b audit-data-work
//   auditDir = the absolute path of "$HOME/audit-wt/audit-data"
// Checkpoints: a clerk commits and pushes the session's branch after Scaffold, after each
// part's batches are all checked, after Carry and after Switch, so a restart loses one
// part's work at most. The first also commits the audit folder's build/ and pushes it to
// test-audit/data. Commits name only their own paths and run one at a time; only the clerk
// touches git. After: read the result; the branch holds every step.
//
// args: { auditDir: "/abs/path", batch?: 30, parts?: ["registry", ...], built?: ["registry", ...] }
//   parts: build only these (a trial); Carry and Switch then do not run, and the old suite
//   stays in place beside the new files.
//   built: parts already built and checked on this branch (by a trial); their batches are
//   not built again. Scaffold has nothing left to do on a scaffolded tree: buildplan lists
//   only helpers the old modules still define.

export const meta = {
  name: 'test-rebuild',
  description: 'Build the tests/<part>/ suite the test audit planned from the kept tests, check each batch against its sources, then delete the old suite and get the fast tier green',
  whenToUse: 'After the test audit (test-audit.js) has written rebuild/<part>.json for every part and the owner has read the report. args: {auditDir, batch?, parts?}',
  phases: [
    { title: 'Load', detail: 'buildplan and buildinit: the batches and the packages' },
    { title: 'Scaffold', detail: 'shared helpers out of old test files into tests/support/' },
    { title: 'Build', detail: 'per batch: write tests/<part>/ files, then check them against their sources' },
    { title: 'Carry', detail: 'tests the audit never saw, moved into tests/<part>/ as they are' },
    { title: 'Switch', detail: 'delete the old suite, repoint its references, fast tier green' },
    { title: 'Checkpoint', detail: 'commit and push after Scaffold, each part, Carry and Switch' },
  ],
}

const A = args || {}
if (!A.auditDir) throw new Error('args.auditDir (absolute path to the audit folder) is required')
const D = A.auditDir
const SIZE = A.batch || 30
const trial = Array.isArray(A.parts) && A.parts.length > 0

const DONE = {
  type: 'object',
  properties: {
    ok: { type: 'boolean', description: 'every check your task names passed' },
    summary: { type: 'string', description: 'what you wrote or changed, in counts; what you fixed' },
    failing: { type: 'array', items: { type: 'string' }, description: 'tests or checks still failing, with why' },
  },
  required: ['ok', 'summary', 'failing'],
}
const PLAN = {
  type: 'object',
  properties: {
    root: { type: 'string', description: 'the hyperspace-python directory buildplan printed' },
    parts: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          area: { type: 'string' },
          batches: { type: 'array', items: { type: 'string' } },
          tests: { type: 'integer' },
          files: { type: 'integer' },
          dropped: { type: 'integer' },
          outcomes_lost: { type: 'array', items: { type: 'string' } },
        },
        required: ['area', 'batches', 'tests', 'files', 'dropped', 'outcomes_lost'],
      },
    },
    helper_batches: { type: 'array', items: { type: 'string' } },
    carry_batches: { type: 'array', items: { type: 'string' } },
    unaudited: { type: 'integer' },
    error: { type: 'string', description: 'empty unless a command failed: its exit code and output' },
  },
  required: ['root', 'parts', 'helper_batches', 'carry_batches', 'unaudited', 'error'],
}

phase('Load')
const loaded = await agent(
  `From the repository root (\`git rev-parse --show-toplevel\`), cd hyperspace-python and run:\n` +
  `  python3 tools/suite_audit.py buildplan ${D} --batch ${SIZE}\n` +
  `  python3 tools/suite_audit.py buildinit ${D}\n` +
  `Return buildplan's printed JSON as it is (its root, parts, helper_batches, carry_batches, ` +
  `unaudited), and error empty. If a command fails, return error and empty lists.`,
  { label: 'load', phase: 'Load', schema: PLAN, agentType: 'test-clerk', effort: 'low' })
if (!loaded || loaded.error) throw new Error(`buildplan failed: ${loaded ? loaded.error : 'no result'}`)
const P = loaded.root
const TOOL = `python3 ${P}/tools/suite_audit.py`

const SAVED = {
  type: 'object',
  properties: {
    ok: { type: 'boolean', description: 'the commit (or nothing to commit) and every push succeeded' },
    commits: { type: 'array', items: { type: 'string' }, description: 'short hash and subject of each commit made' },
    error: { type: 'string', description: 'empty unless a command failed: which, its exit code and output' },
  },
  required: ['ok', 'commits', 'error'],
}
let saving = Promise.resolve()
// One commit at a time, of `paths` only (relative to the project), pushed to the session's
// branch; with `audit`, the audit folder's build/ is committed and pushed too. A failed
// checkpoint is logged and the run goes on: the work is still on disk.
function checkpoint(label, subject, paths, audit = false) {
  const push = 'for i in 1 2 3 4; do git push -u origin HEAD && break; done'
  let cmds =
    `cd ${P}\n` +
    `git add -A -- ${paths.join(' ')}\n` +
    `git diff --cached --quiet -- ${paths.join(' ')} || git commit -q -m "${subject}" -- ${paths.join(' ')}\n` +
    `${push}\n`
  if (audit) cmds +=
    `cd "$(git -C ${D} rev-parse --show-toplevel)"\n` +
    `git add -A -- ${D}/build\n` +
    `git diff --cached --quiet -- ${D}/build || git commit -q -m "Test rebuild: build/ for the run" -- ${D}/build\n` +
    `for i in 1 2 3 4; do git push origin HEAD:test-audit/data && break; done\n`
  saving = saving.then(() => agent(
    `Run these commands in order, each in the same shell, and stop at the first that fails ` +
    `(a push loop fails only if all four tries fail):\n${cmds}` +
    `Return the commits made (\`git log --oneline -1\` after each commit), and error empty unless one failed.`,
    { label: `save:${label}`, phase: 'Checkpoint', schema: SAVED, agentType: 'test-clerk', effort: 'low' })
    .then(r => { if (!r || !r.ok) log(`checkpoint ${label} failed: ${r ? r.error : 'no result'}`); return r }))
  return saving
}

phase('Scaffold')
const scaffold = []
for (const h of loaded.helper_batches) {       // one at a time, in order: a batch imports earlier ones
  const r = await agent(
    `Helper batch: ${D}/build/helpers/${h}.json\nProject: ${P} (run from here)\n`,
    { label: `scaffold:${h}`, phase: 'Scaffold', schema: DONE, agentType: 'test-scaffolder' })
  scaffold.push({ batch: h, ...(r || { ok: false, summary: 'no result', failing: [] }) })
  if (!r || !r.ok) throw new Error(`${h} did not finish green; the old suite must pass before building. ` +
    `${r ? r.summary + ' ' + r.failing.join('; ') : ''}`)
}

// The scaffold took helpers out of the old files, so every source line range moved.
const plan = await agent(
  `From the repository root (\`git rev-parse --show-toplevel\`), cd hyperspace-python and run:\n` +
  `  python3 tools/suite_audit.py buildplan ${D} --batch ${SIZE} --keep-helpers\n` +
  `Return its printed JSON as it is (its root, parts, helper_batches, carry_batches, ` +
  `unaudited), and error empty. If it fails, return error and empty lists.`,
  { label: 'replan', phase: 'Scaffold', schema: PLAN, agentType: 'test-clerk', effort: 'low' })
if (!plan || plan.error) throw new Error(`buildplan after the scaffold failed: ${plan ? plan.error : 'no result'}`)
await checkpoint('scaffold', 'Test rebuild: shared helpers in tests/support/', ['tests'], true)

let parts = plan.parts
if (trial) parts = parts.filter(p => A.parts.includes(p.area))
const already = Array.isArray(A.built) ? A.built : []
if (already.length) {
  log(`not built again: ${already.join(', ')}`)
  parts = parts.filter(p => !already.includes(p.area))
}
const batches = parts.flatMap(p => p.batches.map(b => ({ area: p.area, batch: b })))
log(`${parts.length} parts, ${batches.length} batches, ${parts.reduce((n, p) => n + p.tests, 0)} tests; ` +
    `${parts.reduce((n, p) => n + p.dropped, 0)} planned tests left out (built only from tests gone from main); ` +
    `${plan.unaudited} tests on main the audit never saw`)
for (const p of parts) {
  if (p.outcomes_lost.length) log(`${p.area}: no test left for ${p.outcomes_lost.join(', ')} (its sources are gone)`)
}

const left = Object.fromEntries(parts.map(p => [p.area, p.batches.length]))
const parted = []
const built = await pipeline(batches,
  b => agent(
    `Build batch: ${D}/build/batches/${b.batch}.json\nPart: ${b.area}\nProject: ${P} (run from here)\n` +
    `Audit dir: ${D}\nCheck with: ${TOOL} buildcheck ${D} ${b.batch}\n`,
    { label: `build:${b.batch}`, phase: 'Build', schema: DONE, agentType: 'test-builder' }),
  (r, b) => agent(
    `Batch: ${D}/build/batches/${b.batch}.json\nPart: ${b.area}\nProject: ${P} (run from here)\n` +
    `Audit dir: ${D}\nCheck with: ${TOOL} buildcheck ${D} ${b.batch}\nThe builder said: ${r ? r.summary + (r.failing.length ? ' Failing: ' + r.failing.join('; ') : '') : 'nothing (it did not finish)'}\n`,
    { label: `check:${b.batch}`, phase: 'Build', schema: DONE, agentType: 'test-build-checker' })
    .then(c => {
      if (--left[b.area] === 0) parted.push(checkpoint(b.area, `Test rebuild: tests/${b.area}/ built`, [`tests/${b.area}`]))
      return { ...b, build: r, check: c }
    }))
await Promise.all(parted)
const results = built.filter(Boolean)
const red = results.filter(r => !r.check || !r.check.ok)
if (red.length) log(`not green after checking: ${red.map(r => r.batch).join(', ')}`)

if (trial) {
  log('trial run: Carry and Switch skipped; the old suite is still in place')
  return { plan, parts: parts.map(p => p.area), scaffold, batches: results }
}

phase('Carry')
const carried = []
for (const c of plan.carry_batches) {          // one at a time: they append to the same part files
  const r = await agent(
    `Carry batch: ${D}/build/carry/${c}.json\nProject: ${P} (run from here)\nAudit dir: ${D}\n`,
    { label: `carry:${c}`, phase: 'Carry', schema: DONE, agentType: 'test-builder' })
  carried.push({ batch: c, ...(r || { ok: false, summary: 'no result', failing: [] }) })
}
await checkpoint('carry', 'Test rebuild: tests added since the audit carried into tests/<part>/', ['tests'])

if (red.length) {
  log('Switch skipped: some batches are not green; fix them, then resume this run')
  return { plan, scaffold, batches: results, carried, switched: null }
}

phase('Switch')
const switched = await agent(
  `Project: ${P} (run from here)\nAudit dir: ${D}\n` +
  `Check with: ${TOOL} buildcheck ${D} all\nOld files to delete: ${TOOL} switchlist ${D}\n` +
  `The rebuild plans: ${D}/rebuild/<part>.json (each new test's "from" names the old tests it holds).\n`,
  { label: 'switch', phase: 'Switch', schema: DONE, agentType: 'test-switcher' })
await checkpoint('switch', 'Test rebuild: the old suite deleted; the fast tier runs tests/<part>/', [':/'])

return {
  plan,
  scaffold,
  batches: results.map(r => ({ batch: r.batch, built: r.build && r.build.summary, checked: r.check && r.check.summary,
                               ok: !!(r.check && r.check.ok), failing: r.check ? r.check.failing : [] })),
  carried,
  switched,
}
