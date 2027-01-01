const { test } = require('node:test');
const assert = require('node:assert/strict');
const G = require('../../tools/verification_web/presentation.js');
const e = (type, data, extra = {}) => ({ type, data, claim_id: 'assert_L2_#4', stage: 'verify', status: 'completed', attempt: 1, path_id: 'path-1', ...extra });
const candidate = e('claim_candidate', { sentence: 'x is positive', expression: 'x > 0', verdict: 'COUNTEREXAMPLE', witness: { inputs: { x: 0 } } });
const anchor = e('anchor', { line: 2, node_id: 'node-2' });
const final = e('claim_final', { id: 'assert_L2_#4', sentence: 'x is positive', expression: 'x > 0', verdict: 'COUNTEREXAMPLE', anchor_lines: [2], node_ids: ['node-2'], witness: { inputs: { x: 0 }, state: { x: 0 } } });

test('generated sentences appear before alignment without inventing predicates or verdicts', () => {
  const event = { type: 'sentences', data: { sentences: ['first fact', 'second fact', 'third fact'] } };
  const model = G.build([event]);
  assert.equal(model.claims.size, 3);
  const claim = model.claims.get('1');
  assert.equal(G.visibleClaim(claim, 0).sentence, 'first fact');
  assert.equal(G.visibleClaim(claim, 0).verdict, 'PENDING');
  assert.equal(G.ready(claim, 1, false), false);
  const updated = G.build([event, e('claim_candidate', { sentence: 'first fact', expression: 'x > 0' }, { claim_id: '1' })]);
  assert.equal(updated.claims.size, 3);
  assert.equal(updated.claims.get('1').candidate.expression, 'x > 0');
});
test('cached final payload never leaks through candidate or earlier phases', () => {
  const claim = G.build([candidate, anchor, final]).claims.values().next().value;
  assert.equal('verdict' in claim.candidate, false);
  for (let step = 0; step < 4; step++) assert.equal(G.visibleClaim(claim, step).verdict, 'PENDING');
  assert.equal(G.visibleClaim(claim, 0).expression, null);
  assert.deepEqual(G.visibleClaim(claim, 0).anchor_lines, []);
  assert.equal(G.visibleClaim(claim, 2).witness, null);
  assert.equal(G.visibleClaim(claim, 4).verdict, 'COUNTEREXAMPLE');
});
test('queries merge starts and completions, preserving each path and attempt', () => {
  const events = [candidate, anchor,
    e('solver_query', {}, { stage: 'reachability', status: 'running' }),
    e('solver_query', { solver_status: 'SAT' }, { stage: 'reachability' }),
    e('solver_query', {}, { stage: 'validity', status: 'running' }),
    e('solver_query', { solver_status: 'UNSAT' }, { stage: 'validity' }),
  ];
  const claim = G.build(events).claims.values().next().value;
  assert.equal(claim.queries.size, 2);
  assert.equal(G.querySummary(claim, false).kind, 'single');
  events.push(e('solver_query', { solver_status: 'SAT' }, { stage: 'validity', attempt: 2 }));
  const revised = G.build(events).claims.values().next().value;
  assert.equal(revised.queries.size, 3);
  assert.equal(G.querySummary(revised, false).kind, 'multiple');
});
test('saved histories stay missing; loop methods do not synthesize Q1 or Q2', () => {
  const saved = G.build([candidate, final]).claims.values().next().value;
  assert.equal(G.querySummary(saved, true).kind, 'missing');
  const loop = G.build([candidate, e('stage', { method: 'loop_target_prover' }, { stage: 'loop_proof' })]).claims.values().next().value;
  assert.equal(G.querySummary(loop, false).kind, 'method');
  assert.equal(loop.queries.size, 0);
});
test('only confirmed trace frames can be played', () => {
  const claim = G.build([candidate, e('trace', { confirmed: false, frames: [{ line: 2 }] })]).claims.values().next().value;
  assert.deepEqual(G.frames(claim), []);
  assert.equal(G.ready(claim, 4, false), false);
});

test('trace completion closes only the matching claim and attempt without rewriting history',()=>{
  const start=e('stage',{label:'Collect CPython trace'},{stage:'trace',status:'running',attempt:2});
  const otherAttempt=e('stage',{}, {stage:'trace',status:'running',attempt:1});
  const otherClaim=e('stage',{}, {stage:'trace',status:'running',attempt:2,claim_id:'other'});
  const done=e('trace',{confirmed:true,frames:[{line:2}]},{stage:'evidence',attempt:2});
  const events=[start,otherAttempt,otherClaim,done];const before=structuredClone(events);
  const model=G.build(events),claim=model.claims.get(start.claim_id);
  assert.equal(claim.operations.get('2:trace').status,'completed');
  assert.equal(claim.operations.get('1:trace').status,'running');
  assert.equal(model.claims.get('other').operations.get('2:trace').status,'running');
  assert.deepEqual(events,before);assert.equal(start.status,'running');
  assert.equal(G.build([done]).claims.get(done.claim_id).operations.size,0);
  const failed=e('trace',{}, {stage:'evidence',status:'failed',attempt:2});
  assert.equal(G.build([start,failed]).claims.get(start.claim_id).operations.get('2:trace').status,'running');
});
test('backend result remains separate from revised final verdict', () => {
  const claim = G.build([candidate, e('backend_result', { solver_status: 'VERIFIED' }), final]).claims.values().next().value;
  assert.equal(claim.backend.solver_status, 'VERIFIED');
  assert.equal(G.visibleClaim(claim, 2).verdict, 'PENDING');
  assert.equal(G.visibleClaim(claim, 4).verdict, 'COUNTEREXAMPLE');
});
