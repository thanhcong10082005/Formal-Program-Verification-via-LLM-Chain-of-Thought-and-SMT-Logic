// AST_UI_NODE_MODULES points to an external jsdom installation; no runtime dependency.
const { test, before } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { createRequire } = require('node:module');
const external = process.env.AST_UI_NODE_MODULES;
const { JSDOM } = external ? createRequire(path.resolve(external, 'package.json'))('jsdom') : { JSDOM: null };
const root = path.resolve(__dirname, '../../tools/verification_web');
let demo;
before(async () => {
  if (JSDOM) demo = await (await fetch(process.env.AST_UI_BASE_URL || 'http://127.0.0.1:8876/api/demo')).json();
});
const tick = () => new Promise(resolve => setTimeout(resolve, 10));
async function harness(analyzeResponse) {
  const dom = new JSDOM(fs.readFileSync(path.join(root, 'index.html'), 'utf8'), { runScripts: 'outside-only', url: 'http://localhost/' });
  let calls = 0;
  Object.assign(dom.window, { TextDecoder, TextEncoder, ReadableStream,
    fetch: async url => url === '/api/demo' ? { ok: true, json: async () => demo } : (calls++, analyzeResponse()),
  });
  const context = dom.getInternalVMContext();
  for (const file of ['timeline.js', 'app.js']) vm.runInContext(fs.readFileSync(path.join(root, file), 'utf8'), context, { filename: file });
  await tick();
  return { dom, context, calls: () => calls, doc: dom.window.document, eval: code => vm.runInContext(code, context), close: () => dom.window.close() };
}
test('real saved evidence, stable rows, rewind and keyboard controls need no analysis request', { skip: !JSDOM }, async () => {
  const h = await harness(() => assert.fail('Playback called analysis API'));
  assert.match(h.doc.getElementById('provenance').textContent, /judge/);
  assert.ok(h.doc.querySelectorAll('.claim').length === 3);
  const row = h.doc.querySelector('.code-line');
  h.doc.getElementById('first-step').click();
  assert.equal(h.doc.querySelectorAll('.event-item.current').length, 1);
  assert.equal(h.doc.querySelector('.event-item.current button').getAttribute('aria-current'), 'step');
  assert.equal(h.doc.querySelector('.event-log').open, true);
  assert.equal(h.doc.querySelector('.event-log .event-count').textContent, '15 bước');
  assert.equal(h.doc.querySelector('#event-history').textContent.includes('NaN'), false);
  assert.equal(h.doc.querySelector('#event-history li:last-child .event-time').textContent, '—');
  assert.equal(h.doc.querySelectorAll('.claim').length, 0);
  h.doc.getElementById('next-step').click();
  assert.equal(h.doc.querySelectorAll('.claim').length, 1);
  assert.equal(h.doc.querySelector('.code-line'), row);
  const frameIndex = h.eval('state.events.findIndex(e => e.type === "trace_frame")');
  h.eval(`seek(${frameIndex})`);
  assert.match(h.doc.getElementById('variables-title').textContent, /TRƯỚC dòng/);
  assert.ok(h.doc.querySelector('.trace-active'));
  h.doc.getElementById('last-step').click();
  assert.equal(h.doc.querySelectorAll('.event-item.future').length, 0);
  assert.equal(h.doc.querySelectorAll('.claim').length, 3);
  assert.equal(h.calls(), 0);
  h.close();
});
test('pause during streaming keeps receiving, string IDs work, rerun clears old evidence', { skip: !JSDOM }, async () => {
  let controller;
  const h = await harness(() => ({ ok: true, body: new ReadableStream({ start(c) { controller = c; } }) }));
  const send = e => controller.enqueue(new TextEncoder().encode(JSON.stringify(e) + '\n'));
  const event = (seq, type, data, stage = 'claims') => ({ schema_version: 1, run_id: 'live-test', seq, type, stage, status: 'completed', claim_id: 'assert_2', data });
  h.doc.getElementById('mode').value = 'asserts'; h.doc.getElementById('analyze').click(); await tick();
  send(event(1, 'claim_candidate', { sentence: 'assert x > 0', expression: 'x > 0' })); await tick();
  h.doc.getElementById('first-step').click();
  const position = h.eval('state.playhead');
  send(event(2, 'anchor', { line: 2, node_id: 'n2' }, 'anchor'));
  const claim = { id: 'assert_2', sentence: 'assert x > 0', expression: 'x > 0', verdict: 'COUNTEREXAMPLE', anchor_lines: [2], node_ids: ['n2'], witness: { inputs: { x: 0 }, state: { x: 0 }, method: 'replay' } };
  send(event(3, 'claim_final', claim, 'conclusion'));
  send({ ...event(4, 'result', {}, 'conclusion'), result: { mode: 'asserts', claims: [claim], provenance: 'test', events: [] } }); controller.close(); await tick();
  assert.equal(h.eval('state.playhead'), position);
  assert.equal(h.eval('state.events.length'), 4);
  assert.equal(h.eval('state.busy'), false);
  h.doc.getElementById('last-step').click();
  assert.match(h.doc.querySelector('.claim').textContent, /Có phản ví dụ/);
  assert.match(h.doc.getElementById('evidence').textContent, /x = 0/);
  h.doc.getElementById('analyze').click(); await tick();
  assert.equal(h.doc.querySelectorAll('.claim').length, 0);
  assert.equal(h.eval('state.events.length'), 0);
  controller.close(); await tick();
  assert.match(h.doc.getElementById('live-status').textContent, /ngắt/);
  assert.equal(h.calls(), 2); h.close();
});
test('HTTP 409, 422 and 503 are shown without stale witness', { skip: !JSDOM }, async () => {
  for (const status of [409, 422, 503]) {
    const h = await harness(() => ({ ok: false, status, json: async () => ({ error: 'HTTP ' + status }) }));
    h.doc.getElementById('analyze').click(); await tick();
    assert.match(h.doc.getElementById('live-status').textContent, new RegExp(String(status)));
    assert.equal(h.doc.querySelectorAll('.claim').length, 0);
    assert.equal(h.doc.getElementById('details').hidden, true); h.close();
  }
});
test('switching to fallback while live runs ignores late evidence and does not cancel or rerun', { skip: !JSDOM }, async () => {
  let controller;
  const h = await harness(() => ({ ok: true, body: new ReadableStream({ start(c) { controller = c; } }) }));
  h.doc.getElementById('analyze').click(); await tick();
  assert.equal(h.doc.getElementById('restore-sample').hidden, false);
  h.doc.getElementById('restore-sample').click();
  assert.match(h.doc.getElementById('session-source').textContent, /Hồ sơ/);
  assert.equal(h.doc.getElementById('analyze').disabled, true);
  const savedCount = h.eval('state.events.length');
  controller.enqueue(new TextEncoder().encode(JSON.stringify({schema_version:1,run_id:'old-run',seq:1,type:'result',stage:'conclusion',status:'completed',data:{},result:{claims:[]}})+'\n'));
  controller.close(); await tick();
  assert.equal(h.eval('state.events.length'), savedCount);
  assert.equal(h.doc.querySelectorAll('.claim').length, 3);
  assert.equal(h.doc.getElementById('analyze').disabled, false);
  assert.equal(h.calls(), 1); h.close();
});
