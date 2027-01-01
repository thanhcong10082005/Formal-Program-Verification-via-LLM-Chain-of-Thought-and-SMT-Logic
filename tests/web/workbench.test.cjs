const {test,before}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {createRequire}=require('node:module');
const external=process.env.AST_UI_NODE_MODULES;
const {JSDOM}=external?createRequire(path.resolve(external,'package.json'))('jsdom'):{JSDOM:null};
const root=path.resolve(__dirname,'../../tools/verification_web');
let demo;
before(async()=>{if(JSDOM)demo=await(await fetch(process.env.AST_UI_BASE_URL||'http://127.0.0.1:8876/api/demo')).json();});
const tick=(ms=25)=>new Promise(r=>setTimeout(r,ms));
function streamResult(sample,overrides={}){
  const result=structuredClone(sample.result);result.mode='verify_saved';result.source_info.verification='fresh';Object.assign(result,overrides);
  const last=result.events.at(-1);
  const terminal={schema_version:1,run_id:last.run_id,seq:last.seq+1,type:'result',stage:'conclusion',status:'completed',data:{},result};
  return {ok:true,body:new ReadableStream({start(c){c.enqueue(new TextEncoder().encode([...result.events,terminal].map(e=>JSON.stringify(e)).join('\n')+'\n'));c.close();}})};
}
async function harness(response){
  const dom=new JSDOM(fs.readFileSync(path.join(root,'index.html'),'utf8'),{runScripts:'outside-only',url:'http://localhost/'});
  const calls=[];
  Object.assign(dom.window,{TextDecoder,TextEncoder,ReadableStream,fetch:async(url,options)=>url==='/api/demo'?{ok:true,json:async()=>demo}:(calls.push(JSON.parse(options.body)),response?response(calls.at(-1)):streamResult(demo.samples.find(s=>s.case_id===calls.at(-1).case_id)||demo.samples[0]))});
  const context=dom.getInternalVMContext();
  for(const file of ['timeline.js','presentation.js','i18n.js','app.js'])vm.runInContext(fs.readFileSync(path.join(root,file),'utf8'),context,{filename:file});
  await tick();
  const doc=dom.window.document;
  return{dom,doc,calls,eval:code=>vm.runInContext(code,context),
    click:id=>doc.getElementById(id).click(),
    chooseCase:id=>doc.querySelector('[data-case="'+id+'"]').click(),
    choose:(id,value)=>{const n=doc.getElementById(id);n.value=value;n.dispatchEvent(new dom.window.Event('change'));},
    close:()=>dom.window.close()};
}
function visibleControls(doc){
  return [...doc.querySelectorAll('button,select,summary')].filter(n=>{
    // Logo and the newly requested stage-navigation buttons are navigation,
    // counted separately from the existing five task controls.
    if(n.id==='home'||n.hasAttribute('data-stage'))return false;
    for(let p=n;p;p=p.parentElement){if(p.hidden)return false;if(p.tagName==='DETAILS'&&!p.open&&n!==p.querySelector('summary'))return false;}
    return true;
  });
}
const opts={skip:!JSDOM};

test('header home returns to examples and stops playback without starting another request',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');h.click('primary');await tick();h.click('stage-1');h.click('play');
  assert.equal(h.eval('state.playing'),true);
  assert.match(h.doc.getElementById('home').getAttribute('aria-label'),/Về trang chọn ví dụ.*Back to examples/);
  h.click('home');const frame=h.eval('state.frame');await tick(60);
  assert.equal(h.eval('state.playing'),false);assert.equal(h.eval('state.frame'),frame);
  assert.equal(h.doc.getElementById('catalog').hidden,false);assert.equal(h.doc.getElementById('workspace').hidden,true);
  assert.equal(h.doc.activeElement.id,'catalog-title');assert.equal(h.calls.length,1);h.close();
});
test('stage buttons gate missing evidence and allow direct jumps after verification',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');
  for(const id of ['stage-1','stage-2']){assert.equal(h.doc.getElementById(id).disabled,true);h.click(id);assert.equal(h.eval('state.phase'),0);}
  h.eval('setPhase(2)');assert.equal(h.eval('state.phase'),0);
  h.click('primary');await tick();
  h.click('stage-2');assert.equal(h.eval('state.phase'),2);assert.match(h.doc.getElementById('verdict').textContent,/COUNTEREXAMPLE/);
  h.click('stage-0');assert.equal(h.eval('state.phase'),0);assert.equal(h.doc.getElementById('verdict').textContent,'');
  h.click('stage-1');h.click('play');h.click('stage-0');assert.equal(h.eval('state.playing'),false);
  assert.equal(h.doc.getElementById('stage-0').getAttribute('aria-pressed'),'true');
  h.doc.getElementById('stage-0').focus();h.eval('render()');assert.equal(h.doc.activeElement.id,'stage-0');
  h.chooseCase('loop_synchronized');assert.equal(h.doc.getElementById('stage-2').disabled,true);h.close();
});
test('details format structured objects, hide raw JSON and copy the complete hash',opts,async()=>{
  const h=await harness();let copied;
  Object.defineProperty(h.dom.window.navigator,'clipboard',{value:{writeText:async value=>{copied=value;}}});
  h.chooseCase('loop_modulo_branches');h.click('primary');await tick();h.click('stage-2');
  h.doc.getElementById('technical').open=true;await tick();
  const content=h.doc.getElementById('technical-fields');
  assert.match(content.textContent,/Dòng neo \/ Anchor line/);assert.match(content.textContent,/Node ID/);
  assert.match(content.textContent,/Gọi LLM \/ LLM called/);assert.match(content.textContent,/Không \/ No/);
  assert.match(content.textContent,/Vừa chạy \/ Fresh/);
  assert.ok(content.querySelector('.hash-value').textContent.length<64);
  assert.ok(content.querySelectorAll('.detail-kv').length>=2);
  for(const raw of h.doc.querySelectorAll('.raw-json')){assert.equal(raw.open,false);assert.ok(raw.querySelector('pre'));}
  for(const pre of h.doc.querySelectorAll('pre'))assert.ok(pre.closest('.raw-json'));
  content.querySelector('.copy-hash').click();await tick();assert.equal(copied,demo.samples[0].source_sha256);
  assert.match(content.querySelector('.copy-hash').textContent,/Đã sao chép/);
  h.choose('language','en');assert.match(h.doc.getElementById('home').getAttribute('aria-label'),/^Back to examples/);
  assert.match(h.doc.querySelector('.raw-json summary').textContent,/Raw JSON/);h.close();
});

test('three approved primary cases; at most five controls; no analysis on page load',opts,async()=>{
  const h=await harness(()=>assert.fail('load called analysis'));
  assert.deepEqual([...h.doc.querySelectorAll('[data-case]')].map(n=>n.dataset.case),['loop_modulo_branches','loop_delayed_error','loop_synchronized']);
  assert.ok(visibleControls(h.doc).length<=5);
  assert.equal(h.doc.getElementById('workspace').hidden,true);
  assert.equal(h.doc.getElementById('technical').open,false);
  assert.equal(h.calls.length,0);h.close();
});
test('claim starts bilingual and read-only without leaking a cached witness or verdict',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');
  assert.match(h.doc.getElementById('sentence-vi').textContent,/chia 3 dư 1/);
  assert.equal(h.doc.getElementById('sentence-en').textContent,demo.samples[0].claims['2'].en);
  assert.equal(h.doc.querySelector('textarea'),null);
  assert.equal(h.doc.getElementById('variables').hidden,true);
  assert.equal(h.doc.getElementById('verdict').textContent,'');
  assert.ok(visibleControls(h.doc).length<=5);assert.equal(h.calls.length,0);h.close();
});
test('default request is verify_saved by trusted IDs; completion stays at stage one',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');h.click('primary');await tick();
  assert.deepEqual(h.calls[0],{mode:'verify_saved',case_id:'loop_modulo_branches',claim_id:'2'});
  assert.equal(h.eval('state.phase'),0);assert.equal(h.doc.getElementById('variables').hidden,true);
  assert.match(h.doc.getElementById('source-badge').textContent,/Kiểm chứng vừa chạy/);
  assert.equal(h.doc.getElementById('verdict').textContent,'');
  assert.equal(h.doc.getElementById('primary').disabled,false);h.close();
});
test('one contextual player advances real frames and reveals verdict only on request',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');h.click('primary');await tick();h.click('primary');
  assert.equal(h.eval('state.phase'),1);
  const expected=h.eval('frames().length');assert.ok(expected>1);assert.ok(visibleControls(h.doc).length<=5);
  const row=h.doc.querySelector('.code-line');
  for(let i=1;i<expected;i++)h.click('next');
  assert.equal(h.doc.querySelector('.code-line'),row);
  assert.equal(h.eval('state.phase'),1);
  assert.match(h.doc.getElementById('step-description').textContent,/làm nhận xét sai/);
  assert.equal(h.doc.getElementById('verdict').textContent,'');
  h.click('next');assert.equal(h.eval('state.phase'),2);
  assert.match(h.doc.getElementById('verdict').textContent,/Tìm thấy phản ví dụ \(COUNTEREXAMPLE\)/);
  h.click('previous');assert.equal(h.doc.getElementById('verdict').textContent,'');
  assert.equal(h.eval('state.phase'),1);h.close();
});
test('autoplay stops at actual final frame and never publishes final verdict',opts,async()=>{
  const h=await harness();h.chooseCase('loop_delayed_error');h.click('primary');await tick();h.click('primary');
  h.doc.getElementById('playback-speed').append(new h.dom.window.Option('test','1'));h.choose('playback-speed','1');h.click('play');
  await tick(500);
  assert.equal(h.eval('state.playing'),false);assert.equal(h.eval('state.phase'),1);
  assert.equal(h.eval('state.frame'),h.eval('frames().length-1'));
  assert.equal(h.doc.getElementById('verdict').textContent,'');
  assert.ok(visibleControls(h.doc).length<=5);h.close();
});
test('VERIFIED has a real method summary without invented frames or trace buttons',opts,async()=>{
  const h=await harness();h.chooseCase('loop_synchronized');h.click('primary');await tick();h.click('primary');
  assert.equal(h.eval('frames().length'),0);assert.equal(h.doc.getElementById('play').hidden,true);
  assert.equal(h.doc.getElementById('variables').hidden,true);
  assert.match(h.doc.getElementById('method-summary').textContent,/Đối chiếu quan hệ qua chương trình/);
  assert.doesNotMatch(h.doc.getElementById('method-summary').textContent,/Loop-target prover|Inductive invariant/);
  h.click('next');assert.match(h.doc.getElementById('verdict').textContent,/Đã chứng minh \(VERIFIED\)/);h.close();
});
test('English interface retains Vietnamese wording and bilingual professional verdicts',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');
  h.doc.getElementById('technical').open=true;await tick();h.choose('language','en');
  assert.equal(h.doc.documentElement.lang,'en');
  assert.equal(h.doc.querySelector('h1').textContent,'Check an AI explanation');
  assert.match(h.doc.getElementById('sentence-vi').textContent,/Trước mỗi lần/);
  assert.match(h.doc.getElementById('sentence-en').textContent,/Before every execution/);
  h.click('primary');await tick();h.click('primary');for(let i=0;i<200&&h.eval('state.phase')!==2;i++)h.click('next');
  assert.match(h.doc.getElementById('verdict').textContent,/COUNTEREXAMPLE/);
  assert.match(h.doc.getElementById('verdict').textContent,/Phản ví dụ/);
  assert.match(h.doc.getElementById('scope').textContent,/Scope/);h.close();
});
test('changing claim or case clears witness, verdict, timers and previous events',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');h.click('primary');await tick();h.click('primary');h.click('play');
  h.doc.getElementById('technical').open=true;await tick();h.choose('claim-selector','3');
  assert.equal(h.eval('state.phase'),0);assert.equal(h.eval('state.playing'),false);
  assert.equal(h.doc.getElementById('variables').hidden,true);assert.equal(h.doc.getElementById('verdict').textContent,'');
  h.click('change-case');h.chooseCase('loop_synchronized');
  assert.match(h.doc.getElementById('sentence-en').textContent,/w equals x/);
  assert.equal(h.eval('state.events.length'),0);h.close();
});
test('display uses backend witness and arithmetic facts, not the rehearsal numbers',opts,async()=>{
  const sample=structuredClone(demo.samples[0]);
  const final=sample.result.events.find(e=>e.type==='claim_final'&&e.claim_id==='2').data;
  final.trace={confirmed:true,inputs:{_initial_x:3},frames:[{line:9,visit:2,phase:'before_line',locals:{x:7,y:9,step_1:2},predicate_result:false,facts:[{expression:'x % 3 == 1',left:1,right:1,operator:'=',holds:true},{expression:'y == 0',left:9,right:0,operator:'=',holds:false}]}]};
  for(const e of sample.result.events)if(e.claim_id==='2'&&e.type==='trace')e.data=final.trace;
  const h=await harness(()=>streamResult(sample));h.chooseCase('loop_modulo_branches');h.click('primary');await tick();h.click('primary');
  assert.match(h.doc.getElementById('variables').textContent,/x = 7/);assert.match(h.doc.getElementById('variables').textContent,/y = 9/);
  assert.match(h.doc.getElementById('facts').textContent,/9 = 0/);
  assert.match(h.doc.getElementById('facts').textContent,/Sai \(FALSE\)/);
  assert.doesNotMatch(h.doc.getElementById('variables').textContent,/x = 4|y = 1/);h.close();
});
test('pending live generation shows received English sentence without an invented translation',opts,async()=>{
  let controller;
  const h=await harness(()=>({ok:true,body:new ReadableStream({start(c){controller=c;}})}));h.chooseCase('loop_modulo_branches');
  h.doc.getElementById('technical').open=true;await tick();h.choose('mode','live');h.click('advanced-run');await tick();
  controller.enqueue(new TextEncoder().encode(JSON.stringify({schema_version:1,run_id:'new',seq:1,type:'sentences',stage:'claims',data:{sentences:['Before every execution of line 9, y equals 99.']}})+'\n'));await tick();
  assert.equal(h.doc.getElementById('sentence-en').textContent,'Before every execution of line 9, y equals 99.');
  assert.match(h.doc.getElementById('sentence-vi').textContent,/Chưa có diễn đạt Việt/);
  assert.equal(h.eval('state.phase'),0);controller.close();await tick();h.close();
});
test('HTTP 409, 422 and 503 errors release UI without leaking cached evidence',opts,async()=>{
  for(const status of [409,422,503]){
    const h=await harness(()=>({ok:false,json:async()=>({error:'HTTP '+status})}));h.chooseCase('loop_modulo_branches');h.click('primary');await tick();
    assert.match(h.doc.getElementById('live-status').textContent,new RegExp(String(status)));
    assert.equal(h.doc.getElementById('primary').disabled,false);
    assert.equal(h.doc.getElementById('variables').hidden,true);
    assert.equal(h.doc.getElementById('verdict').textContent,'');h.close();
  }
});
test('structured upstream failure stops running presentation and can open truthful fallback',opts,async()=>{
  const h=await harness(()=>({ok:true,body:new ReadableStream({start(c){c.enqueue(new TextEncoder().encode(JSON.stringify({schema_version:1,run_id:'bad',seq:1,type:'error',stage:'strict_nli',status:'failed',data:{code:'provider_unavailable'},error:'API error'})+'\n'));c.close();}})}));
  h.chooseCase('loop_modulo_branches');h.click('primary');await tick();
  assert.match(h.doc.getElementById('live-status').textContent,/Dịch vụ AI/);
  assert.equal(h.doc.querySelector('.live-status.running'),null);
  h.click('fallback');assert.match(h.doc.getElementById('source-badge').textContent,/kết quả đã lưu/);
  assert.equal(h.doc.getElementById('verdict').textContent,'');h.close();
});
test('fallback ignores late responses and preserves the in-flight request lock',opts,async()=>{
  let controller;const h=await harness(()=>({ok:true,body:new ReadableStream({start(c){controller=c;}})}));
  h.chooseCase('loop_modulo_branches');h.click('primary');await tick();h.doc.getElementById('technical').open=true;await tick();h.click('restore-sample');
  const count=h.eval('state.events.length');assert.equal(h.eval('state.requestActive'),true);
  h.click('primary');assert.equal(h.eval('state.phase'),1);
  controller.enqueue(new TextEncoder().encode(JSON.stringify({schema_version:1,run_id:'late',seq:1,type:'result',stage:'conclusion',status:'completed',data:{},result:{claims:[]}})+'\n'));controller.close();await tick();
  assert.equal(h.eval('state.events.length'),count);assert.equal(h.eval('state.requestActive'),false);
  assert.match(h.doc.getElementById('source-badge').textContent,/kết quả đã lưu/);h.close();
});
test('technical log is opt-in and does not expose final payloads before Conclusion',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');h.doc.getElementById('technical').open=true;await tick();h.click('restore-sample');
  assert.equal(h.doc.getElementById('technical').open,false);
  h.doc.getElementById('technical').open=true;await tick();
  assert.doesNotMatch(h.doc.getElementById('event-history').textContent,/claim_final|backend_result|COUNTEREXAMPLE/);
  h.click('primary');for(let i=0;i<200&&h.eval('state.phase')!==2;i++)h.click('next');
  h.doc.getElementById('technical').open=true;await tick();
  assert.match(h.doc.getElementById('event-history').textContent,/claim_final/);h.close();
});
test('UNREACHABLE and UNKNOWN show bilingual labels without fake traces',opts,async()=>{
  for(const [code,label]of[['UNREACHABLE','Không khả đạt'],['UNDECIDED','Chưa đủ căn cứ']]){
    const sample=structuredClone(demo.samples[0]);
    sample.result.events=sample.result.events.filter(e=>e.type!=='trace');
    for(const e of sample.result.events)if(e.type==='claim_final'&&e.claim_id==='2'){e.data.verdict=code;delete e.data.trace;e.data.witness=null;}
    const h=await harness(()=>streamResult(sample));h.chooseCase('loop_modulo_branches');h.click('primary');await tick();h.click('primary');
    assert.equal(h.doc.getElementById('play').hidden,true);h.click('next');
    assert.match(h.doc.getElementById('verdict').textContent,new RegExp(label));
    if(code==='UNDECIDED')assert.match(h.doc.getElementById('verdict').textContent,/UNKNOWN/);h.close();
  }
});
