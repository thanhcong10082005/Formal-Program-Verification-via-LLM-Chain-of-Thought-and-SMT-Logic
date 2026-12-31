const { test } = require('node:test');
const assert = require('node:assert/strict');
const T = require('../../tools/verification_web/timeline.js');
const e = (seq, type, data, extra = {}) => ({ schema_version: 1, run_id: 'one', seq, type, data, stage: 'verify', status: 'completed', claim_id: 'assert_2', ...extra });
test('rewind reconstructs string IDs without leaking a future verdict', () => {
  const events = [e(1, 'claim_candidate', { sentence: 'x is positive', expression: 'x > 0', verdict: 'COUNTEREXAMPLE' }),
    e(2, 'anchor', { line: 2, node_id: 'n2' }), e(3, 'claim_final', { id: 'assert_2', verdict: 'COUNTEREXAMPLE', anchor_lines: [2] })];
  assert.equal(T.reduce(events, 0).claims.get('assert_2').verdict, 'PENDING');
  assert.equal(T.reduce(events, 2).claims.get('assert_2').verdict, 'COUNTEREXAMPLE');
  assert.equal(T.reduce(events, 1).claims.get('assert_2').verdict, 'PENDING');
});
test('paused playhead receives new events independently, with no frame from the future', () => {
  const events = [e(1, 'claim_candidate', { expression: 'x > 0' })];
  const paused = 0;
  events.push(...T.expand(e(2, 'trace', { frames: [{ line: 2, phase: 'before_line', locals: { x: 0 } }] })));
  assert.equal(T.reduce(events, paused).frame, null);
  assert.deepEqual(T.reduce(events, events.length - 1).frame.locals, { x: 0 });
});
test('deduplicates transport events and rejects a stale run', () => {
  const seen = new Set(), event = e(1, 'stage', {});
  assert.equal(T.accept(event, seen, 'one'), true);
  assert.equal(T.accept(event, seen, 'one'), false);
  assert.equal(T.accept({ ...event, run_id: 'old' }, seen, 'one'), false);
});
test('retains paths, attempts and skipped Q2 rather than inventing a result', () => {
  const events = [e(1, 'solver_query', { solver_status: 'UNSAT' }, { stage: 'reachability', path_id: 'p1' }),
    e(2, 'solver_query', { reason: 'unreachable' }, { stage: 'validity', path_id: 'p1', status: 'skipped' }),
    e(3, 'solver_query', { solver_status: 'SAT' }, { stage: 'reachability', path_id: 'p2', attempt: 2 })];
  assert.equal(T.reduce(events, 2).queries.size, 3);
  assert.equal([...T.reduce(events, 1).queries.values()][1].status, 'skipped');
});
test('NDJSON handles split UTF-8 and a terminal line without newline', async () => {
  const bytes = new TextEncoder().encode(JSON.stringify(e(1, 'stage', { label: 'Kiểm chứng' })) + '\n{}\n' + JSON.stringify({ result: { claims: [] } }));
  const stream = new ReadableStream({ start(controller) { for (let i = 0; i < bytes.length; i++) controller.enqueue(bytes.slice(i, i + 1)); controller.close(); } });
  const events = [];
  assert.deepEqual(await T.readStream(stream, event => events.push(event)), { claims: [] });
  assert.equal(events[0].data.label, 'Kiểm chứng');
});
test('interrupted and error streams retain already received history', async () => {
  for (const ending of ['', '\n{"error":"timeout"}']) {
    const events = [], bytes = new TextEncoder().encode(JSON.stringify(e(1, 'stage', {})) + ending);
    const stream = new ReadableStream({ start(c) { c.enqueue(bytes); c.close(); } });
    await assert.rejects(T.readStream(stream, event => events.push(event)));
    assert.equal(events.length, 1);
  }
});

test('terminal result completes even when the upstream socket stays open', async () => {
  let cancelled = false;
  const stream = new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode('{"result":{"claims":[]}}\n')); }, cancel() { cancelled = true; } });
  assert.deepEqual(await T.readStream(stream, () => {}), { claims: [] });
  assert.equal(cancelled, true);
});
