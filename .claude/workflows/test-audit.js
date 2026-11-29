// Test audit: cut hyperspace-python's ~10,000 tests to far fewer, faster ones that still
// fail on every bug the current ones catch.
//
// The facts come from code, the judgment from agents, and the one hard rule from code again:
//
//   1. Facts (no agents; tools/suite_audit.py, run by hand once, on the Mac if possible):
//        cd hyperspace-python
//        uv pip install --python .venv/bin/python pytest-cov
//        .venv/bin/python tools/suite_audit.py inventory <dir>   # ids, tiers, doc/conftest refs
//        .venv/bin/python tools/suite_audit.py coverage <dir>    # per-test footprint (--all, slow)
//        python3 tools/suite_audit.py clusters <dir>             # ~37 clusters of ~250 tests
//      <dir> is outside the repository, an absolute path.
//   2. mode "assess": per cluster, a Sonnet test-auditor (.claude/agents/test-auditor.md)
//      scores every test on veracity / effectiveness / relevance / gravity and proposes
//      delete / merge / parametrize / demote / speedup / rewrite. Two Sonnet test-skeptics
//      try to refute each reducing proposal, one through behavior (is every assertion and
//      branch still checked?), one through history (was it a regression test? who names it?).
//      A proposal survives only if both uphold it. Every file an agent writes is checked
//      by `suite_audit.py validate` (real test ids, one proposal per test, scores 0-3).
//      Then: cross-cluster candidates, `suite_audit.py plan`, docs/TEST-AUDIT-<yyyy-mm>.md.
//   3. Read the report. Then mode "apply": per cluster with approved cuts, a Sonnet
//      test-consolidator applies them on branch test-audit/<cluster> in its own worktree,
//      and `suite_audit.py check` must show no line of hyperspace/ the cluster reached is
//      lost. A skeptic reads each diff for lost assertions (one repair round). Last, the
//      branches are folded into test-audit/all and the fast tier runs. Nothing is pushed.
//
// The agents start with almost nothing: their definition (the rubric) and a three-line task
// naming the files. The cluster file is their whole briefing.
//
// args: { auditDir: "/abs/path", mode: "assess" | "apply", clusters?: ["c03", ...],
//         base?: "origin/main" }
// Concurrency is the host's (min(16, CPUs - 2)): run it on a machine with cores.

export const meta = {
  name: 'test-audit',
  description: 'Shrink the test suite: Sonnet auditors propose cuts per cluster, two skeptic lenses refute, then a report; or apply the approved plan per cluster under a coverage check',
  whenToUse: 'After tools/suite_audit.py inventory, coverage and clusters have filled an audit folder. args: {auditDir, mode: "assess"|"apply", clusters?, base?}',
  phases: [
    { title: 'Load', detail: 'the repository root and the cluster list' },
    { title: 'Assess', detail: 'one Sonnet auditor per cluster', model: 'sonnet' },
    { title: 'Refute', detail: 'two Sonnet skeptics per cluster: behavior, history', model: 'sonnet' },
    { title: 'Cross', detail: 'one invariant proven in several clusters', model: 'sonnet' },
    { title: 'Report', detail: 'plan.json and docs/TEST-AUDIT-<yyyy-mm>.md' },
    { title: 'Apply', detail: 'one Sonnet consolidator per cluster, on its own branch', model: 'sonnet' },
    { title: 'Review', detail: 'a Sonnet skeptic reads each branch diff', model: 'sonnet' },
    { title: 'Integrate', detail: 'fold the branches into test-audit/all, run the fast tier' },
  ],
}

const A = args || {}
if (!A.auditDir) throw new Error('args.auditDir (absolute path to the audit folder) is required')
const D = A.auditDir
const MODE = A.mode || 'assess'
const BASE = A.base || 'origin/main'
const LENSES = ['behavior', 'history']
const SONNET = { model: 'sonnet' }

const LOAD = {
  type: 'object',
  properties: {
    repo: { type: 'string' },
    clusters: {
      type: 'array',
      items: {
        type: 'object',
        properties: { id: { type: 'string' }, tests: { type: 'integer' }, approved: { type: 'integer' } },
        required: ['id', 'tests'],
      },
    },
  },
  required: ['repo', 'clusters'],
}
const AUDITED = {
  type: 'object',
  properties: {
    cluster: { type: 'string' },
    validated: { type: 'boolean' },
    reviewed: { type: 'integer' },
    proposals: { type: 'integer' },
    reducing: { type: 'integer', description: 'delete + merge + parametrize + demote proposals' },
    tests_cut_if_upheld: { type: 'integer' },
    weak: { type: 'integer' },
  },
  required: ['cluster', 'validated', 'reviewed', 'proposals', 'reducing', 'tests_cut_if_upheld', 'weak'],
}
const JUDGED = {
  type: 'object',
  properties: {
    cluster: { type: 'string' }, lens: { type: 'string' }, validated: { type: 'boolean' },
    upheld: { type: 'integer' }, refuted: { type: 'integer' },
  },
  required: ['cluster', 'lens', 'validated', 'upheld', 'refuted'],
}
const APPLIED = {
  type: 'object',
  properties: {
    cluster: { type: 'string' }, branch: { type: 'string' }, committed: { type: 'boolean' },
    applied: { type: 'array', items: { type: 'string' } },
    reverted: { type: 'array', items: { type: 'object', properties: { id: { type: 'string' }, why: { type: 'string' } }, required: ['id', 'why'] } },
    tests_before: { type: 'integer' }, tests_after: { type: 'integer' },
    lines_lost: { type: 'integer', description: 'from suite_audit.py check, after the order-dependent ones' },
  },
  required: ['cluster', 'branch', 'committed', 'applied', 'reverted', 'tests_before', 'tests_after', 'lines_lost'],
}
const DIFF_REVIEW = {
  type: 'object',
  properties: {
    cluster: { type: 'string' }, ok: { type: 'boolean' },
    lost: { type: 'array', items: { type: 'object', properties: { from_test: { type: 'string' }, assertion: { type: 'string' } }, required: ['from_test', 'assertion'] } },
  },
  required: ['cluster', 'ok', 'lost'],
}

// ------------------------------------------------------------------ Load
phase('Load')
const loaded = await agent(
  `Run \`git rev-parse --show-toplevel\` and \`cat ${D}/clusters.json\`` +
  (MODE === 'apply' ? ` and \`cat ${D}/plan.json\`` : '') +
  `. Return the repository root as repo, and every cluster's id and tests` +
  (MODE === 'apply' ? `; for apply, approved = the number of that cluster's approved proposals in plan.json` +
    ` (plan.clusters[id].approved.length, 0 if absent)` : '') +
  `. If a file is missing, return an empty clusters list.`,
  { label: 'load', schema: LOAD, effort: 'low', ...SONNET })
if (!loaded || !loaded.clusters.length) throw new Error(`nothing to do: no clusters in ${D} (run tools/suite_audit.py clusters)`)
const R = loaded.repo
const PY = `${R}/hyperspace-python/.venv/bin/python`
const TOOL = `${R}/hyperspace-python/tools/suite_audit.py`
let clusters = loaded.clusters
if (A.clusters && A.clusters.length) clusters = clusters.filter(c => A.clusters.includes(c.id))
log(`${clusters.length} clusters, ${clusters.reduce((n, c) => n + c.tests, 0)} tests, mode ${MODE}`)

// ------------------------------------------------------------------ assess
if (MODE === 'assess') {
  const rows = await pipeline(clusters,
    c => agent(
      `Cluster ${c.id} (${c.tests} tests). Cluster file: ${D}/clusters/${c.id}.json\n` +
      `Audit dir: ${D}\nRepository: ${R}\nValidate with: python3 ${TOOL} validate ${D} ${D}/proposals/${c.id}.json`,
      { agentType: 'test-auditor', ...SONNET, phase: 'Assess', label: `audit:${c.id}`, schema: AUDITED }),
    (s, c) => {
      if (!s) return null
      if (!s.validated) log(`${c.id}: the proposals file did not validate; its cuts will be rejected`)
      if (!s.reducing) return { cluster: c.id, audited: s, judged: [] }
      return parallel(LENSES.map(lens => () => agent(
        `Lens: ${lens}. Cluster ${c.id}.\nProposals: ${D}/proposals/${c.id}.json\n` +
        `Cluster file: ${D}/clusters/${c.id}.json\nAudit dir: ${D}\nRepository: ${R}\n` +
        `Write ${D}/verdicts/${c.id}.${lens}.json; validate with: python3 ${TOOL} validate ${D} ${D}/verdicts/${c.id}.${lens}.json`,
        { agentType: 'test-skeptic', ...SONNET, phase: 'Refute', label: `${lens}:${c.id}`, schema: JUDGED })))
        .then(judged => ({ cluster: c.id, audited: s, judged: judged.filter(Boolean) }))
    })
  const done = rows.filter(Boolean)
  const skipped = clusters.filter(c => !done.find(r => r.cluster === c.id)).map(c => c.id)
  if (skipped.length) log(`no result for ${skipped.join(', ')}: they count as missing in the plan`)

  phase('Cross')
  await agent(
    `Each ${D}/proposals/c*.json has a cross_cluster list: invariants its auditor saw proven ` +
    `by tests in other clusters too. Gather them all, read the tests they name ` +
    `(${D}/clusters/*.json maps ids to files), and write ${D}/cross.json: ` +
    `[{"invariant", "tests": [ids], "keep": id, "why", "risk"}], only where one test plainly ` +
    `proves what the others do. Advisory: nothing applies it. Change nothing in ${R}.`,
    { ...SONNET, phase: 'Cross', label: 'cross-cluster' })

  phase('Report')
  const report = await agent(
    `Run \`python3 ${TOOL} plan ${D}\`, then read ${D}/plan.json and ${D}/cross.json.\n` +
    `Write ${R}/hyperspace-python/docs/TEST-AUDIT-<yyyy-mm>.md (\`date +%Y-%m\`), in the form of ` +
    `docs/AUDIT-2026-09.md (read its opening): the numbers before and after (plan.json totals: ` +
    `seconds are under coverage, so give shares, not wall time); per cluster, the approved cuts ` +
    `as a table (id, action, tests, after, why); the weak tests, which are findings in their own ` +
    `right (a test that cannot fail); the rejected cuts with the skeptic's reason; the cross-cluster ` +
    `candidates; what each area of the app must keep proving, as the auditors found it; and how to ` +
    `apply (the test-audit workflow, mode "apply", args.auditDir ${D}). ` +
    `State as fact only what the files say. Do not edit any other doc and do not commit. ` +
    `Return the report's path and the totals line.`,
    { phase: 'Report', label: 'report' })
  return { mode: MODE, clusters: done, skipped, report }
}

// ------------------------------------------------------------------ apply
if (MODE === 'apply') {
  const work = clusters.filter(c => (c.approved || 0) > 0)
  log(`${work.length} clusters have approved cuts; ${clusters.length - work.length} have none`)
  const task = (c, extra) =>
    `Cluster ${c.id}. Plan: ${D}/plan.json (clusters.${c.id}.approved).\n` +
    `Cluster file: ${D}/clusters/${c.id}.json\nAudit dir: ${D}\nRepository: ${R}\nBase: ${BASE}\n` +
    `Venv python: ${PY}\nWorktree: ${D}/wt/${c.id}, branch test-audit/${c.id}` + (extra || '')

  const applied = await pipeline(work,
    c => agent(task(c), { agentType: 'test-consolidator', ...SONNET, phase: 'Apply', label: `apply:${c.id}`, schema: APPLIED }),
    (a, c) => !a || !a.committed ? a : agent(
      `Lens: diff. Cluster ${c.id}. Base: ${BASE}. Branch: test-audit/${c.id}. Repository: ${R}.\n` +
      `Plan: ${D}/plan.json (clusters.${c.id}.approved). Cluster file: ${D}/clusters/${c.id}.json`,
      { agentType: 'test-skeptic', ...SONNET, phase: 'Review', label: `diff:${c.id}`, schema: DIFF_REVIEW })
      .then(r => ({ a, r })),
    (x, c) => {
      if (!x || !x.r) return x
      if (x.r.ok) return x.a
      return agent(task(c,
        `\nThe branch exists: add the worktree on it, don't create it. A review of its diff found ` +
        `these checks lost; restore each (in a kept test, or keep the test), run the check, ` +
        `and commit on top:\n${JSON.stringify(x.r.lost, null, 1)}`),
        { agentType: 'test-consolidator', ...SONNET, phase: 'Review', label: `repair:${c.id}`, schema: APPLIED })
    })
  const ok = applied.filter(a => a && a.committed && a.lines_lost === 0)
  const bad = applied.filter(a => a && !(a.committed && a.lines_lost === 0))
  if (bad.length) log(`left out of the fold: ${bad.map(a => `${a.cluster} (${a.committed ? a.lines_lost + ' lines lost' : 'not committed'})`).join(', ')}`)
  if (!ok.length) return { mode: MODE, applied, folded: null }

  phase('Integrate')
  const folded = await agent(
    `In ${R}: \`git checkout -B test-audit/all ${BASE}\`, then merge these branches in order with ` +
    `--no-ff: ${ok.map(a => a.branch).join(' ')}. Conflicts will be in tests/conftest.py's tier ` +
    `tables and docs that name tests: keep both sides' edits. Nothing under ` +
    `hyperspace-python/hyperspace/ may change (\`git diff --stat ${BASE} -- hyperspace-python/hyperspace\` empty). ` +
    `Then in hyperspace-python: \`${PY} -m pytest --collect-only -q --all | tail -1\` for the count, ` +
    `and \`${PY} -m pytest -q -n 4 -p no:cacheprovider\` (the fast tier) on this branch and on ${BASE}: ` +
    `report the failures this branch has that the base hasn't. Do not push. Return the branch, ` +
    `the collected count before and after, the fast tier's wall time on both, and any new failures.`,
    { phase: 'Integrate', label: 'integrate' })
  return { mode: MODE, applied, folded }
}

throw new Error(`unknown mode ${MODE}: "assess" or "apply"`)
