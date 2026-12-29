export const meta = {
  name: 'memory-audit',
  description: 'Retire agent memories: one small agent per memory checks it against the code and aligns the docs and code so it is not needed',
  whenToUse: 'Only when the owner asks for a memory audit. Copy the memory folder to .audit/memories/ (kept out of git) first. args: {dir, memories: [file names], agentType?, model?}. It edits the working tree and commits nothing: the launching session reads the diff, runs the gate, commits, and only then removes the memories.',
  phases: [
    { title: 'Audit', detail: 'one agent per memory' },
    { title: 'Challenge', detail: 'batches: was anything dropped that is still needed?' },
    { title: 'Review', detail: 'one agent per edited doc: true, lasting, said once' },
  ],
}

const A = args || {}
if (!A.dir || !Array.isArray(A.memories) || !A.memories.length) {
  throw new Error('args.dir and args.memories (file names, without MEMORY.md) are required')
}
const MODEL = A.model || 'sonnet'
const BATCH = A.batch || 12
const PROC = 'Your procedure is .claude/agents/memory-auditor.md at the repository root. Read it before anything else if it is not already your system prompt.'

// A session that started before the agent type existed can't see it.
let TYPE = A.agentType === undefined ? 'memory-auditor' : A.agentType
if (TYPE) {
  const probe = await agent('Return ok=true.', {
    phase: 'Audit', label: `probe ${TYPE}`, agentType: TYPE, model: MODEL, effort: 'low',
    schema: { type: 'object', properties: { ok: { type: 'boolean' } }, required: ['ok'] },
  }).catch(() => null)
  if (!probe) { log(`agent type ${TYPE} unavailable here: using the default workflow agent`); TYPE = null }
}
const run = (prompt, opts) => agent(prompt, { model: MODEL, effort: 'medium', ...opts, ...(TYPE ? { agentType: TYPE } : {}) })

const CLAIMS = {
  type: 'array',
  items: {
    type: 'object',
    properties: {
      claim: { type: 'string', description: 'the claim in one line' },
      verdict: { type: 'string', enum: ['stale', 'covered', 'aligned', 'outside', 'owner'] },
      why: { type: 'string', description: 'the evidence: file and symbol or heading, or what overtook it; for aligned, what you changed' },
    },
    required: ['claim', 'verdict', 'why'],
  },
}
const FILES = { type: 'array', items: { type: 'string' }, description: 'repository-relative paths you edited' }
const AUDITED = { type: 'object', properties: { claims: CLAIMS, files: FILES }, required: ['claims', 'files'] }
const CHALLENGED = {
  type: 'object',
  properties: {
    changed: { type: 'array', items: { type: 'object', properties: { id: { type: 'string', description: 'the id of the claim, as given' }, verdict: CLAIMS.items.properties.verdict, why: { type: 'string' } }, required: ['id', 'verdict', 'why'] }, description: 'only claims whose verdict you overturned' },
    missed: { type: 'array', items: { type: 'object', properties: { memory: { type: 'string' }, ...CLAIMS.items.properties }, required: ['memory', 'claim', 'verdict', 'why'] }, description: 'claims in a memory that its audit left out, with your verdict' },
    files: FILES,
  },
  required: ['changed', 'missed', 'files'],
}
const REVIEWED = {
  type: 'object',
  properties: { seen: { type: 'array', items: { type: 'string' }, description: 'every path you were given and reviewed, spelled as given' }, kept: { type: 'integer' }, fixed: { type: 'integer' }, removed: { type: 'integer' }, files: FILES, notes: { type: 'string' } },
  required: ['seen', 'kept', 'fixed', 'removed', 'files', 'notes'],
}

phase('Audit')
const audited = (await parallel(A.memories.map(m => () => run(
  `Retire one memory. ${PROC}

Memory: ${A.dir}/${m}
Its index line: \`grep -F '(${m})' ${A.dir}/MEMORY.md\`

Return every claim with its verdict and evidence, and the files you edited.`,
  { phase: 'Audit', label: m.replace(/\.md$/, ''), schema: AUDITED },
).then(r => r && { memory: m, files: r.files, claims: r.claims.map((c, i) => ({ id: `${m}#${i + 1}`, ...c })) })))).filter(Boolean)
const failed = A.memories.filter(m => !audited.some(a => a.memory === m))
if (failed.length) log(`no result, still to audit: ${failed.join(', ')}`)

// The costly mistake is a lasting fact called stale or covered: a second reader tries to prove one.
const batches = []
for (let i = 0; i < audited.length; i += BATCH) batches.push(audited.slice(i, i + BATCH))
const challenged = (await parallel(batches.map((b, i) => () => run(
  `Challenge a batch of finished memory audits. ${PROC}

You did not do these audits. For each claim marked stale, covered, outside or owner, ask: would a person or agent with only the repository now make a mistake this memory would have prevented? Check the named place for each covered claim that states a rule, trap or decision. Overturn a verdict only with evidence from the code; then act on the new verdict as the procedure says. Pure run history needs no check. Claims marked aligned are listed only so you know they are done: another agent reviews those edits. Act on a claim that is not in the list at all, and return it under missed. Read the memory itself (${A.dir}/<name>) wherever the claim list looks thinner than the memory could be.

${JSON.stringify(b.map(a => ({ memory: a.memory, claims: a.claims })))}`,
  { phase: 'Challenge', label: `challenge ${i + 1}/${batches.length}`, schema: CHALLENGED },
)))).filter(Boolean)
if (challenged.length < batches.length) log(`${batches.length - challenged.length} challenge batches did not finish`)

const norm = f => f.replace(/^\/.*?\/hyperspace\/(?=hyperspace-python\/|\.claude\/|[A-Z]+\.md)/, '').replace(/^\.\//, '')
const files = [...new Set([...audited, ...challenged].flatMap(r => r.files).map(norm))]
const doc = f => (/ARCHITECTURE\.(md|html)$/.test(f) ? 'ARCHITECTURE' : /\.md$/.test(f) ? f : 'code and tests')
const groups = [...new Set(files.map(doc))].map(g => ({ g, files: files.filter(f => doc(f) === g) }))
const reviewed = (await parallel(groups.map(({ g, files: fs }) => () => run(
  `Review what a memory audit wrote in: ${fs.join(', ')}. ${PROC}

You are the only agent editing these files. Read \`git diff HEAD -- ${fs.join(' ')}\` and judge every hunk from the diff and the code, not from anyone's account. The diff leaves out a new file: run \`git status --short -- ${fs.join(' ')}\` and read each one marked ?? whole.
1. Is it true of the code now? Open the code. Fix or remove what isn't.
2. Does it pass "The test for every sentence you add"? Cut what will go stale.
3. Is it said once? Many agents wrote here, each blind to the others: merge duplicates, with each other and with what the file already said.
4. Does it match the file's format and voice, and sit under the right heading?
5. Was anything removed that was still true? Put it back.
For code: is each behaviour change small and right, and does the nearest test file pass?

Edit only these files. Return the counts of hunks and short notes.`,
  { phase: 'Review', label: `review ${g.split('/').pop()}`, schema: REVIEWED },
).then(r => r && { group: g, ...r })))).filter(Boolean)
const unreviewed = groups.flatMap(({ g, files: fs }) => {
  const seen = (reviewed.find(r => r.group === g)?.seen || []).map(norm)
  return fs.filter(f => !seen.includes(f))
})
if (unreviewed.length) log(`not reviewed: ${unreviewed.join(', ')}`)

const overturned = challenged.flatMap(c => c.changed)
const final = new Map(overturned.map(c => [c.id, c]))
const all = [
  ...audited.flatMap(a => a.claims.map(c => ({ memory: a.memory, ...c, ...final.get(c.id) }))),
  ...challenged.flatMap(c => c.missed),
]
const tally = all.reduce((t, c) => ({ ...t, [c.verdict]: (t[c.verdict] || 0) + 1 }), {})
return {
  audited: audited.length, failed, tally, files, unreviewed,
  aligned: all.filter(c => c.verdict === 'aligned'),
  for_owner: all.filter(c => c.verdict === 'outside' || c.verdict === 'owner'),
  overturned, reviewed,
}
