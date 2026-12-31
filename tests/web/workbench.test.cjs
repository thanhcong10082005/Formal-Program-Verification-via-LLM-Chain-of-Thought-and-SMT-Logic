// Install jsdom outside the repository; see README.md.
const { test, before } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const { createRequire } = require('node:module');
const external = process.env.AST_UI_NODE_MODULES;
const { JSDOM } = external ? createRequire(path.resolve(external, 'package.json'))('jsdom') : { JSDOM: null };
const root = path.resolve(__dirname, '../../tools/verification_web');
let demo;
before(async () => { if (JSDOM) demo = await (await fetch(process.env.AST_UI_BASE_URL || 'http://127.0.0.1:8876/api/demo')).json(); });
const tick = () => new Promise(resolve => setTimeout(resolve, 20));
async function harness(analyzeResponse) {
  const dom = new JSDOM(fs.readFileSync(path.join(root, 'index.html'), 'utf8'), { runScripts: 'outside-only', url: 'http://localhost/' });
  let calls = 0;
  Object.assign(dom.window, { TextDecoder, TextEncoder, ReadableStream,
    fetch: async url => url === '/api/demo' ? { ok: true, json: async () => demo } : (calls++, analyzeResponse()),
  });
  const context = dom.getInternalVMContext();
  for (const file of ['timeline.js', 'presentation.js', 'app.js']) vm.runInContext(fs.readFileSync(path.join(root, file), 'utf8'), context, { filename: file });
  await tick();
  const doc = dom.window.document;
  return { dom, doc, calls: () => calls, eval: code => vm.runInContext(code, context),
    click: id => doc.getElementById(id).click(),
    choose: (id, value) => { const input = doc.getElementById(id); input.value = value; input.dispatchEvent(new dom.window.Event('change')); },
    close: () => dom.window.close() };
}
const opts = { skip: !JSDOM };

test('live sentences render while alignment is still running and errors release UI', opts, async () => {
  let controller;
  const h = await harness(() => ({ ok: true, body: new ReadableStream({ start(c) { controller = c; } }) }));
  h.choose('mode', 'live'); h.click('analyze'); await tick();
  const send = event => controller.enqueue(new TextEncoder().encode(JSON.stringify({ schema_version: 1, run_id: 'early', ...event }) + '\n'));
  send({ seq: 1, type: 'sentences', data: { sentences: ['A real generated fact', 'Second fact', 'Third fact'] } });
  send({ seq: 2, type: 'stage', stage: 'strict_nli', status: 'running', data: { label: 'Đối chiếu ngữ nghĩa' } });
  await tick();
  assert.equal(h.doc.getElementById('current-sentence').textContent, 'A real generated fact');
  assert.match(h.doc.getElementById('live-status').textContent, /Đối chiếu ngữ nghĩa/);
  assert.equal(h.eval('state.step'), 0);
  assert.equal(h.doc.getElementById('details').hidden, true);
  send({ seq: 3, type: 'error', error: 'API mô hình phản hồi quá lâu', data: {} });
  await tick();
  assert.match(h.doc.getElementById('live-status').textContent, /quá lâu/);
  assert.equal(h.doc.getElementById('analyze').disabled, false);
  assert.equal(h.doc.getElementById('current-sentence').textContent, 'A real generated fact');
  h.close();
});
test('saved run starts at phase one with one sentence, no verdict, witness or raw log', opts, async () => {
  const h = await harness(() => assert.fail('Presentation called API'));
  assert.equal(h.eval('state.step'), 0);
  assert.equal(h.doc.querySelectorAll('.claim').length, 0);
  assert.equal(h.doc.getElementById('details').hidden, true);
  assert.equal(h.doc.getElementById('variable-state').hidden, true);
  assert.equal(h.doc.getElementById('technical').open, false);
  assert.equal(h.doc.getElementById('raw-log').open, false);
  assert.equal(h.doc.getElementById('event-history').children.length, 0);
  assert.equal(h.doc.getElementById('evidence').textContent, '');
  assert.equal(h.doc.getElementById('technical-fields').textContent.includes('COUNTEREXAMPLE'), false);
  h.doc.getElementById('raw-log').open = true; await tick();
  assert.equal(h.doc.getElementById('event-history').textContent.includes('Có phản ví dụ'), false);
  assert.equal(h.doc.getElementById('event-history').textContent.includes('NaN'), false);
  assert.equal(h.calls(), 0); h.close();
});
test('one phase per Next; separate trace frames; rewinding removes final evidence', opts, async () => {
  const h = await harness(() => assert.fail('Replay called API'));
  h.choose('claim-selector', '2');
  const row = h.doc.querySelector('.code-line');
  h.click('next-step'); assert.equal(h.eval('state.step'), 1);
  assert.match(h.doc.getElementById('stage-content').textContent, /x != 1/);
  assert.equal(h.doc.querySelector('.code-line'), row);
  h.click('next-step'); assert.equal(h.eval('state.step'), 2);
  assert.match(h.doc.getElementById('query-results').textContent, /Không lưu lịch sử/);
  assert.equal(h.doc.getElementById('variable-state').hidden, true);
  h.click('next-step'); assert.equal(h.eval('state.step'), 3);
  assert.match(h.doc.getElementById('variables-title').textContent, /TRƯỚC dòng 2/);
  assert.equal(h.doc.getElementById('details').hidden, true);
  h.click('trace-next');
  assert.equal(h.eval('state.step'), 3);
  assert.match(h.doc.getElementById('variables-title').textContent, /TRƯỚC dòng 3/);
  assert.match(h.doc.getElementById('step-description').textContent, /SAI tại điểm neo/);
  h.click('next-step'); assert.match(h.doc.getElementById('evidence').textContent, /Có phản ví dụ/);
  h.click('first-step');
  assert.equal(h.doc.getElementById('evidence').textContent, '');
  assert.equal(h.doc.getElementById('variable-state').hidden, true);
  assert.equal(h.doc.querySelector('.trace-active'), null);
  assert.equal(h.calls(), 0); h.close();
});
test('switching claims resets phase and witness; results are opt-in and editing clears them', opts, async () => {
  const h = await harness(() => assert.fail('Unexpected request'));
  h.choose('claim-selector', '2'); for (let i = 0; i < 4; i++) h.click('next-step');
  h.choose('claim-selector', '3'); assert.equal(h.eval('state.step'), 0);
  assert.equal(h.doc.getElementById('variable-state').hidden, true);
  for (let i = 0; i < 3; i++) h.click('next-step');
  assert.match(h.doc.getElementById('step-description').textContent, /Không có lượt chạy tới/);
  assert.equal(h.doc.getElementById('trace-controls').hidden, true);
  h.click('next-step'); assert.match(h.doc.getElementById('evidence').textContent, /Không khả đạt/);
  h.click('all-results'); assert.equal(h.doc.querySelectorAll('.claim').length, 3);
  h.doc.getElementById('raw-log').open = true; await tick();
  assert.equal(h.doc.getElementById('event-history').children.length, h.eval('state.events.length'));
  h.doc.getElementById('editor').value = 'def changed(x):\n    return x';
  h.doc.getElementById('editor').dispatchEvent(new h.dom.window.Event('input'));
  assert.equal(h.doc.querySelectorAll('.claim').length, 0);
  assert.equal(h.doc.getElementById('variable-state').hidden, true);
  h.close();
});
test('live completion does not reveal results or move a selected phase; query updates merge', opts, async () => {
  let controller;
  const h = await harness(() => ({ ok: true, body: new ReadableStream({ start(c) { controller = c; } }) }));
  const event = (seq, type, data, extra = {}) => ({ schema_version: 1, run_id: 'run', seq, type, stage: 'verify', status: 'completed', claim_id: 'assert_2', attempt: 1, path_id: 'p1', data, ...extra });
  const send = e => controller.enqueue(new TextEncoder().encode(JSON.stringify(e) + '\n'));
  h.choose('mode', 'asserts'); h.click('analyze'); await tick();
  send(event(1, 'claim_candidate', { sentence: 'assert x > 0', expression: 'x > 0' }));
  send(event(2, 'anchor', { line: 2, node_id: 'n2' })); await tick();
  h.click('next-step'); h.click('next-step');
  send(event(3, 'solver_query', {}, { stage: 'reachability', status: 'running' })); await tick();
  assert.equal(h.doc.querySelectorAll('.grouped-query').length, 1);
  send(event(4, 'solver_query', { solver_status: 'SAT' }, { stage: 'reachability' }));
  send(event(5, 'solver_query', {}, { stage: 'validity', status: 'running' })); await tick();
  assert.equal(h.doc.querySelectorAll('.grouped-query').length, 2);
  const claim = { id: 'assert_2', sentence: 'assert x > 0', expression: 'x > 0', verdict: 'COUNTEREXAMPLE', anchor_lines: [2], node_ids: ['n2'], witness: { inputs: { x: 0 }, state: { x: 0 }, method: 'replay' } };
  send(event(6, 'solver_query', { solver_status: 'SAT' }, { stage: 'validity' }));
  send(event(7, 'claim_final', claim));
  send({ ...event(8, 'result', {}, { claim_id: null }), result: { mode: 'asserts', claims: [claim], provenance: 'test' } }); controller.close(); await tick();
  assert.equal(h.eval('state.step'), 2); assert.equal(h.eval('state.view'), 'guided');
  assert.equal(h.eval('state.busy'), false);
  assert.equal(h.doc.getElementById('evidence').textContent, '');
  assert.equal(h.doc.getElementById('variable-state').hidden, true);
  h.click('next-step'); h.click('next-step'); assert.match(h.doc.getElementById('evidence').textContent, /Có phản ví dụ/);
  assert.equal(h.calls(), 1); h.close();
});
test('waiting for a future phase neither invents success nor jumps when data arrives', opts, async () => {
  let controller;
  const h = await harness(() => ({ ok: true, body: new ReadableStream({ start(c) { controller = c; } }) }));
  h.click('analyze'); await tick(); h.click('next-step');
  assert.equal(h.eval('state.step'), 1);
  assert.match(h.doc.getElementById('step-description').textContent, /Đang chờ/);
  controller.close(); await tick();
  assert.equal(h.eval('state.step'), 1); assert.match(h.doc.getElementById('live-status').textContent, /ngắt/);
  h.close();
});
test('HTTP errors show without stale witness', opts, async () => {
  for (const status of [409, 422, 503]) {
    const h = await harness(() => ({ ok: false, json: async () => ({ error: 'HTTP ' + status }) }));
    h.click('analyze'); await tick();
    assert.match(h.doc.getElementById('live-status').textContent, new RegExp(String(status)));
    assert.equal(h.doc.getElementById('details').hidden, true); assert.equal(h.doc.getElementById('variable-state').hidden, true); h.close();
  }
});
test('fallback during live work ignores late responses and keeps the run lock', opts, async () => {
  let controller;
  const h = await harness(() => ({ ok: true, body: new ReadableStream({ start(c) { controller = c; } }) }));
  h.click('analyze'); await tick(); h.click('restore-sample');
  const count = h.eval('state.events.length');
  assert.equal(h.doc.getElementById('analyze').disabled, true);
  controller.enqueue(new TextEncoder().encode(JSON.stringify({schema_version:1,run_id:'old',seq:1,type:'result',stage:'conclusion',status:'completed',data:{},result:{claims:[]}})+'\n'));
  controller.close(); await tick();
  assert.equal(h.eval('state.events.length'), count); assert.equal(h.eval('state.step'), 0);
  assert.equal(h.doc.querySelectorAll('.claim').length, 0); assert.equal(h.doc.getElementById('analyze').disabled, false);
  assert.equal(h.calls(), 1); h.close();
});
test('trace auto-play stops at the last frame without publishing verdict', opts, async () => {
  const h = await harness(() => assert.fail('Unexpected analysis'));
  h.choose('claim-selector', '2'); for (let i = 0; i < 3; i++) h.click('next-step');
  h.doc.getElementById('playback-speed').append(new h.dom.window.Option('test', '5'));
  h.choose('playback-speed', '5'); h.click('trace-play'); await tick(); await tick();
  assert.equal(h.eval('state.tracePlaying'), false); assert.equal(h.eval('state.step'), 3);
  assert.match(h.doc.getElementById('step-description').textContent, /SAI/);
  assert.equal(h.doc.getElementById('details').hidden, true);
  h.click('first-step'); h.click('play-pause'); await new Promise(r => setTimeout(r, 100));
  assert.equal(h.eval('state.step'), 3); assert.equal(h.eval('state.playing'), false);
  assert.equal(h.calls(), 0); h.close();
});
