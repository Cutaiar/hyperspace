// Test audit: replace hyperspace-python's accreted suite with one that proves what the
// app does now, laid out the way the app is built.
//
// A test is kept when it protects an outcome that matters, and for no other reason.
// What matters is written down first, from the code and the docs, never from the tests.
//
//   1. Facts (no agents; tools/suite_audit.py, by hand, on the Mac):
//        cd hyperspace-python
//        uv pip install --python .venv/bin/python pytest-cov
//        .venv/bin/python tools/suite_audit.py inventory <dir>   # ids, tiers, doc refs
//        .venv/bin/python tools/suite_audit.py coverage <dir>    # per-test footprint (--all, slow)
//        python3 tools/suite_audit.py areas <dir>                # each test under its part, in units
//      <dir> is outside the repository, an absolute path.
//   2. Per architecture part (ARCHITECTURE §1, plus "contracts": tests of the repo itself):
//        Spec      a test-spec agent writes spec/<part>.json, the outcomes that matter,
//                  each with a severity, from the code and docs; it does not read tests.
//        Read      per unit, a test-reader judges every test function: keep (names the
//                  outcomes), cut (dead, history, detail, duplicate, insolvent), rewrite.
//        Challenge two test-challengers per unit: "cuts" restores a cut only by naming a
//                  concrete break that matters and gets past the kept tests; "keeps" cuts
//                  a keep whose body doesn't protect what it claims.
//        Design    after `suite_audit.py tally`, a test-designer lays out tests/<part>/:
//                  files by topic, one test per outcome where it can, every survivor in
//                  exactly one new test, the gaps named.
//      Every file goes through `suite_audit.py validate`; the tally decides the verdicts.
//   3. Report: docs/TEST-AUDIT-<yyyy-mm>.md. Building the new suite is a later step,
//      after the owner has read the report.
//
// The roles are .claude/agents/test-{spec,reader,challenger,designer}.md, read by each agent
// from its prompt. Readers and challengers, the many, run on Sonnet as the Explore type: it
// starts at about 20k tokens where a default workflow agent starts at about 42k, and it
// can write its file through Bash. Spec, design and report, three a part, run on the
// session's model.
//
// args: { auditDir: "/abs/path", areas?: ["library", ...] }

export const meta = {
  name: 'test-audit',
  description: 'Judge every test against a spec of what its architecture part must do, challenge both sides, design the rebuilt suite per part, report',
  whenToUse: 'After tools/suite_audit.py inventory, coverage and areas have filled an audit folder. args: {auditDir, areas?}',
  phases: [
    { title: 'Load', detail: 'the repository root, the parts and their units' },
    { title: 'Spec', detail: 'one agent per part: what it must do, from the code' },
    { title: 'Read', detail: 'one reader per unit: keep, cut or rewrite every test' },
    { title: 'Challenge', detail: 'two challengers per unit: cuts and keeps' },
    { title: 'Design', detail: 'one designer per part: the rebuilt tests/<part>/' },
    { title: 'Report', detail: 'docs/TEST-AUDIT-<yyyy-mm>.md' },
  ],
}

const A = args || {}
if (!A.auditDir) throw new Error('args.auditDir (absolute path to the audit folder) is required')
if (A.mode && A.mode !== 'assess') throw new Error('only the assessment is built; the rebuild comes after the report is read')
const D = A.auditDir
const LEAN = { agentType: 'Explore', model: 'sonnet' }

const LOAD = {
  type: 'object',
  properties: {
    repo: { type: 'string' },
    areas: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          area: { type: 'string' },
          units: { type: 'array', items: { type: 'string' } },
          cases: { type: 'integer' },
          modules: { type: 'array', items: { type: 'string' } },
        },
        required: ['area', 'units', 'cases', 'modules'],
      },
    },
  },
  required: ['repo', 'areas'],
}
const DONE = {
  type: 'object',
  properties: {
    file: { type: 'string' },
    validated: { type: 'boolean' },
    summary: { type: 'string', description: 'counts: outcomes; or keep/cut/rewrite; or overturned' },
  },
  required: ['file', 'validated', 'summary'],
}

phase('Load')
const loaded = await agent(
  `Run \`git rev-parse --show-toplevel\` (the repository root), \`cat ${D}/areas.json\`, and from ` +
  `the root: \`python3 -c "import sys,json; sys.path.insert(0,'hyperspace-python/tools'); ` +
  `import suite_audit as s; print(json.dumps(dict(s.AREAS)))"\`. Return repo, and for every ` +
  `entry of areas.json's "areas": area, units, cases, and modules (that area's prefixes from ` +
  `the AREAS dict; [] for "contracts"). If areas.json is missing, return an empty list.`,
  { label: 'load', schema: LOAD, effort: 'low', model: 'sonnet' })
if (!loaded || !loaded.areas.length) throw new Error(`nothing to do: no ${D}/areas.json (run tools/suite_audit.py areas)`)
const R = loaded.repo
const TOOL = `${R}/hyperspace-python/tools/suite_audit.py`
const role = r => `Your role is defined in ${R}/.claude/agents/test-${r}.md: read it first and follow it.\n`
const check = f => `Validate with: python3 ${TOOL} validate ${D} ${f}\n`
let areas = loaded.areas
if (A.areas && A.areas.length) areas = areas.filter(a => A.areas.includes(a.area))
log(`${areas.length} parts, ${areas.reduce((n, a) => n + a.units.length, 0)} units, ` +
    `${areas.reduce((n, a) => n + a.cases, 0)} tests`)

const results = await pipeline(areas,
  a => agent(
    role('spec') +
    `Part: ${a.area}. Its modules (path prefixes): ${a.modules.length ? a.modules.join(', ') :
      'none: these tests run no line of hyperspace/; they check the repository itself (docs, tools, ' +
      'CI, the type ratchet, test helpers). Write the outcomes the repository must hold for the app ' +
      'to stay changeable, from docs/ENGINEERING.md, REVIEW.md and tools/'}.\n` +
    `Repository: ${R}\nAudit dir: ${D}\nWrite: ${D}/spec/${a.area}.json\n` + check(`${D}/spec/${a.area}.json`),
    { phase: 'Spec', label: `spec:${a.area}`, schema: DONE }),
  (spec, a) => {
    if (!spec || !spec.validated) {
      log(`${a.area}: no valid spec, so its tests were not read`)
      return null
    }
    return parallel(a.units.map(u => () => agent(
      role('reader') +
      `Unit: ${u}. Unit file: ${D}/units/${u}.json\nSpec: ${D}/spec/${a.area}.json\n` +
      `Repository: ${R}\nAudit dir: ${D}\nWrite: ${D}/readings/${u}.json\n` + check(`${D}/readings/${u}.json`),
      { phase: 'Read', label: `read:${u}`, schema: DONE, ...LEAN })
      .then(rd => {
        if (!rd || !rd.validated) {
          log(`${u}: the readings did not validate; the unit counts as unread`)
          return { unit: u, read: rd, challenged: [] }
        }
        return parallel(['cuts', 'keeps'].map(lens => () => agent(
          role('challenger') +
          `Lens: ${lens}. Unit: ${u}. Readings: ${D}/readings/${u}.json\nUnit file: ${D}/units/${u}.json\n` +
          `Spec: ${D}/spec/${a.area}.json\nRepository: ${R}\nAudit dir: ${D}\n` +
          `Write: ${D}/challenges/${u}.${lens}.json\n` + check(`${D}/challenges/${u}.${lens}.json`),
          { phase: 'Challenge', label: `${lens}:${u}`, schema: DONE, ...LEAN })))
          .then(ch => ({ unit: u, read: rd, challenged: ch.filter(Boolean) }))
      })))
      .then(units => ({ area: a.area, spec, units: units.filter(Boolean) }))
  },
  (r, a) => !r ? null : agent(
    role('designer') +
    `Part: ${a.area}. First run \`python3 ${TOOL} tally ${D}\` (it writes ${D}/verdicts.json).\n` +
    `Spec: ${D}/spec/${a.area}.json\nVerdicts: ${D}/verdicts.json (areas.${a.area}.tests)\n` +
    `Unit files: ${a.units.map(u => `${D}/units/${u}.json`).join(', ')}\n` +
    `Repository: ${R}\nAudit dir: ${D}\nWrite: ${D}/rebuild/${a.area}.json and ${D}/rebuild/${a.area}.md\n` +
    check(`${D}/rebuild/${a.area}.json`),
    { phase: 'Design', label: `design:${a.area}`, schema: DONE })
    .then(design => ({ ...r, design })))

const done = results.filter(Boolean)

phase('Report')
const report = await agent(
  `Run \`python3 ${TOOL} tally ${D}\`. Read ${D}/verdicts.json, ${D}/spec/*.json and ` +
  `${D}/rebuild/*.json and *.md: every part with a rebuild file, whether this pass ` +
  `(${done.map(r => r.area).join(', ')}) or an earlier one designed it. Rewrite the report whole.\n` +
  `Write ${R}/hyperspace-python/docs/TEST-AUDIT-<yyyy-mm>.md (\`date +%Y-%m\`). It is for the ` +
  `owner, who believes most of the suite is baggage and wants the tests rebuilt around the ` +
  `app as it is. Open with the numbers: tests before, kept, rewritten, cut, by part and in ` +
  `total, and the cuts by reason (dead, history, detail, duplicate, insolvent). Then per part: ` +
  `its spec in a few lines (the severity-3 outcomes by name), the rebuilt layout (files and ` +
  `what each proves, test counts before and after), the gaps (outcomes nothing proves), and ` +
  `the cuts grouped by reason with three or four telling examples each. Then what the ` +
  `challengers changed: cuts restored with the break they named, keeps cut. Say plainly ` +
  `which parts were not audited in this pass. State as fact only what the files say. ` +
  `Do not edit any other doc and do not commit. Return the report's path and the totals.`,
  { phase: 'Report', label: 'report' })

return { parts: done.map(r => ({ area: r.area, spec: r.spec, units: r.units, design: r.design })), report }
