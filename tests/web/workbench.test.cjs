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
async function harness(response,options={}){
  const dom=new JSDOM(fs.readFileSync(path.join(root,'index.html'),'utf8'),{runScripts:'outside-only',url:'http://localhost/'});
  if(options.language!==undefined)dom.window.localStorage.setItem('ast-verifier-language',options.language);
  if(options.blockStorage)Object.defineProperty(dom.window,'localStorage',{get(){throw new Error('Storage blocked');}});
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
    // Logo, language selector and stage-navigation buttons are navigation,
    // counted separately from the existing five task controls.
    if(n.id==='home'||n.id==='header-language'||n.hasAttribute('data-stage'))return false;
    for(let p=n;p;p=p.parentElement){if(p.hidden)return false;if(p.tagName==='DETAILS'&&!p.open&&n!==p.querySelector('summary'))return false;}
    return true;
  });
}
const opts={skip:!JSDOM};

test('claim priority and DOM reading order follow VI/EN while preserving both original texts',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');
  const host=h.doc.getElementById('claim-wording'),vi=h.doc.getElementById('sentence-vi'),en=h.doc.getElementById('sentence-en');
  const original=[vi.textContent,en.textContent];
  assert.equal(host.firstElementChild,vi);assert.ok(vi.classList.contains('claim-primary'));assert.equal(vi.getAttribute('role'),'heading');
  h.choose('header-language','en');assert.equal(host.firstElementChild,en);assert.ok(en.classList.contains('claim-primary'));
  assert.ok(vi.classList.contains('claim-secondary'));assert.equal(en.getAttribute('role'),'heading');assert.equal(vi.getAttribute('role'),'paragraph');
  assert.deepEqual([vi.textContent,en.textContent],original);assert.equal(en.lang,'en');assert.equal(vi.lang,'vi');
  h.choose('language','vi');assert.equal(host.firstElementChild,vi);assert.equal(en.getAttribute('role'),'paragraph');h.close();
});

test('unreviewed live sentence remains the primary English claim even in VI mode',opts,async()=>{
  let controller;const h=await harness(()=>({ok:true,body:new ReadableStream({start(c){controller=c;}})}));
  h.chooseCase('loop_modulo_branches');h.doc.getElementById('technical').open=true;await tick();h.choose('mode','live');h.click('advanced-run');await tick();
  controller.enqueue(new TextEncoder().encode(JSON.stringify({schema_version:1,run_id:'untranslated',seq:1,type:'sentences',stage:'claims',data:{sentences:['Before every execution of line 9, y equals 99.']}})+'\n'));await tick();
  assert.equal(h.doc.getElementById('claim-wording').firstElementChild.id,'sentence-en');
  assert.match(h.doc.getElementById('sentence-vi').textContent,/Chưa có diễn đạt Việt/);
  h.choose('header-language','en');assert.equal(h.doc.getElementById('claim-wording').firstElementChild.id,'sentence-en');
  controller.close();await tick();h.close();
});

test('scope stays with source directly below the claim in both languages, never in the action footer',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');
  const scope=h.doc.getElementById('scope'),source=h.doc.getElementById('source-badge');
  assert.equal(scope.parentElement,source.parentElement);assert.equal(scope.parentElement.previousElementSibling.id,'claim-wording');
  assert.equal(scope.closest('.story-actions'),null);assert.equal(scope.parentElement.nextElementSibling.id,'story-stages');
  assert.match(scope.textContent,/Phạm vi: tham số nguyên −12…12/);
  h.choose('header-language','en');assert.match(scope.textContent,/Scope: integer inputs −12…12/);
  h.click('primary');await tick();h.click('stage-2');assert.equal(h.doc.querySelectorAll('#scope').length,1);assert.equal(scope.parentElement,source.parentElement);h.close();
});

test('minimal catalogue hides technical controls and keeps only titles and descriptions',opts,async()=>{
  const h=await harness();assert.equal(h.doc.getElementById('technical').hidden,true);
  assert.equal(h.doc.querySelector('.brand-caption'),null);assert.equal(h.doc.querySelector('.case-number'),null);
  assert.equal(h.doc.querySelector('.case-meta'),null);assert.match(h.doc.getElementById('page-guidance').textContent,/Chọn một ví dụ để bắt đầu/);
  for(const card of h.doc.querySelectorAll('.case-card'))assert.deepEqual([...card.children].map(n=>n.tagName),['STRONG','SMALL']);
  h.chooseCase('loop_modulo_branches');assert.equal(h.doc.getElementById('technical').hidden,false);
  assert.equal(h.doc.getElementById('code-meta'),null);assert.equal(h.doc.getElementById('claim-position').textContent,'Nhận xét 2/3');
  assert.equal(h.doc.getElementById('page-guidance').hidden,true);
  assert.deepEqual(['settings-group','evidence-group','log-group'].map(id=>h.doc.getElementById(id).open),[true,false,false]);
  h.click('home');assert.equal(h.doc.getElementById('technical').hidden,true);h.close();
});

test('single-claim live and assertion runs replace Next claim with Change example',opts,async()=>{
  for(const mode of ['live','asserts']){
    const sample=structuredClone(demo.samples[0]);
    sample.result.events=sample.result.events.filter(e=>e.claim_id==null||String(e.claim_id)==='2');
    sample.result.claims=sample.result.claims.filter(c=>String(c.id)==='2');
    for(const e of sample.result.events)if(e.claim_id!=null)e.claim_id='assert_L9_#2';
    const h=await harness(()=>streamResult(sample,{mode}));h.chooseCase('loop_modulo_branches');h.doc.getElementById('technical').open=true;await tick();h.choose('mode',mode);h.click('advanced-run');await tick();
    assert.equal(h.doc.getElementById('claim-position').textContent,'');h.click('stage-2');
    assert.equal(h.doc.getElementById('primary').textContent,'Đổi ví dụ');
    assert.doesNotMatch(h.doc.getElementById('story').textContent,/assert_L9_#2|Xem nhận xét tiếp theo/);
    h.doc.getElementById('technical').open=true;await tick();const detail=h.doc.getElementById('technical-fields').textContent;
    assert.match(detail,/Claim IDassert_L9_#2/);assert.match(detail,/Run ID/);assert.match(detail,/Mã băm nguồn/);
    h.click('primary');assert.equal(h.doc.getElementById('catalog').hidden,false);assert.equal(h.calls.length,1);h.close();
  }
});

test('journal uses neutral stage nouns and singular English event count',opts,async()=>{
  const h=await harness();h.choose('header-language','en');h.chooseCase('loop_modulo_branches');h.click('primary');await tick();h.click('stage-2');
  h.doc.getElementById('technical').open=true;await tick();const summary=h.doc.getElementById('log-summary');
  const counts=[...summary.querySelectorAll('small')].map(n=>n.textContent);
  assert.ok(counts.includes('1 event'));assert.ok(counts.some(x=>/^[2-9] events$/.test(x)));assert.ok(!counts.includes('1 events'));
  assert.ok([...summary.querySelectorAll('strong')].some(n=>n.textContent==='Verification'));
  assert.doesNotMatch([...summary.querySelectorAll('strong')].map(n=>n.textContent).join(' '),/Running|Đang/);
  const evidence=h.doc.getElementById('evidence-group');evidence.open=false;h.eval('render()');assert.equal(evidence.open,false);
  h.click('stage-0');assert.deepEqual(['settings-group','evidence-group','log-group'].map(id=>h.doc.getElementById(id).open),[true,false,false]);h.close();
});

test('autoplay stops on an actual violating frame before a later confirmed frame',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');h.click('primary');await tick();
  h.eval('globalThis.traceClaim=modelClaim();traceClaim.trace={confirmed:true,frames:[{line:2,visit:1,locals:{}},{line:9,visit:1,locals:{x:7,y:9},predicate_result:false},{line:9,visit:2,locals:{x:10,y:11},predicate_result:false}]}');
  h.click('stage-1');h.doc.getElementById('playback-speed').append(new h.dom.window.Option('test','1'));h.choose('playback-speed','1');h.click('play');await tick(60);
  assert.equal(h.eval('state.frame'),1);assert.equal(h.eval('state.playing'),false);assert.equal(h.eval('state.phase'),1);assert.equal(h.doc.getElementById('verdict').textContent,'');h.close();
});

test('Next claim and selector browse live/assert runs without resetting evidence or requesting again',opts,async()=>{
  for(const mode of ['live','asserts']){
    const sample=structuredClone(demo.samples[0]);
    const ids=mode==='live'?['11','22','33']:['assert_L7_#1','assert_L9_#2','assert_L21_#3'];
    const remap=id=>ids[Number(id)-1];
    for(const event of sample.result.events)if(event.claim_id!=null){event.claim_id=remap(event.claim_id);if(event.data?.id!=null)event.data.id=remap(event.data.id);}
    for(const claim of sample.result.claims)claim.id=remap(claim.id);
    const h=await harness(()=>streamResult(sample,{mode}));h.chooseCase('loop_modulo_branches');h.doc.getElementById('technical').open=true;await tick();h.choose('mode',mode);h.click('advanced-run');await tick();
    h.eval('globalThis.held={result:state.result,events:state.events,model:state.model,runId:state.runId,token:state.token}');
    assert.equal(h.eval('state.claimId'),ids[0]);h.click('stage-2');h.click('primary');
    assert.equal(h.eval('state.claimId'),ids[1]);assert.equal(h.eval('state.sourceMode'),mode);
    assert.equal(h.doc.getElementById('mode').value,mode);
    assert.equal(h.eval('state.result===held.result&&state.events===held.events&&state.model===held.model&&state.runId===held.runId&&state.token===held.token'),true);
    assert.equal(h.eval('state.phase'),0);assert.equal(h.doc.getElementById('stage-2').disabled,false);
    assert.equal(h.doc.getElementById('verdict').textContent,'');
    h.click('stage-1');h.click('play');assert.equal(h.eval('state.playing'),true);
    h.doc.getElementById('technical').open=true;await tick();
    assert.deepEqual([...h.doc.getElementById('claim-selector').options].map(o=>o.value),ids);
    h.choose('claim-selector',ids[2]);assert.equal(h.eval('state.playing'),false);
    assert.equal(h.eval('state.result===held.result&&state.events===held.events'),true);assert.equal(h.calls.length,1);
    h.click('stage-2');h.click('primary');assert.equal(h.eval('state.claimId'),ids[0]);
    // Choosing the catalogue explicitly starts a fresh saved-claim context.
    h.chooseCase('loop_synchronized');assert.equal(h.eval('state.sourceMode'),'verify_saved');
    assert.equal(h.doc.getElementById('mode').value,'verify_saved');assert.equal(h.eval('state.result'),null);h.close();
  }
});

test('Next claim in verify_saved resets to trusted catalogue and requires fresh verification',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');h.click('primary');await tick();
  h.choose('mode','live');h.click('stage-2');h.click('primary');
  assert.equal(h.eval('state.claimId'),'3');assert.equal(h.eval('state.sourceMode'),'verify_saved');
  assert.equal(h.doc.getElementById('mode').value,'verify_saved');assert.equal(h.eval('state.result'),null);
  assert.equal(h.eval('state.events.length'),0);assert.equal(h.doc.getElementById('stage-2').disabled,true);
  h.click('primary');await tick();assert.deepEqual(h.calls[1],{mode:'verify_saved',case_id:'loop_modulo_branches',claim_id:'3'});h.close();
});

test('header and details language selectors sync and persist across page initialization',opts,async()=>{
  const h=await harness();assert.equal(h.doc.getElementById('header-language').value,'vi');
  h.choose('header-language','en');assert.equal(h.doc.getElementById('language').value,'en');
  assert.equal(h.doc.querySelector('h1').textContent,'Check an AI explanation');
  const persisted=h.dom.window.localStorage.getItem('ast-verifier-language');assert.equal(persisted,'en');h.close();
  const reloaded=await harness(undefined,{language:persisted});
  assert.equal(reloaded.doc.documentElement.lang,'en');assert.equal(reloaded.doc.getElementById('header-language').value,'en');
  assert.equal(reloaded.doc.getElementById('language').value,'en');
  reloaded.doc.getElementById('technical').open=true;await tick();reloaded.choose('language','vi');
  assert.equal(reloaded.doc.getElementById('header-language').value,'vi');
  assert.equal(reloaded.dom.window.localStorage.getItem('ast-verifier-language'),'vi');reloaded.close();
  for(const options of [{language:'invalid'},{blockStorage:true}]){
    const safe=await harness(undefined,options);assert.equal(safe.doc.documentElement.lang,'vi');
    safe.choose('header-language','en');assert.equal(safe.doc.documentElement.lang,'en');safe.close();
  }
});

test('technical groups toggle independently and journal defaults to stage summaries',opts,async()=>{
  const h=await harness();h.chooseCase('loop_modulo_branches');h.click('primary');await tick();h.click('stage-2');
  h.doc.getElementById('technical').open=true;await tick();
  for(const id of ['settings-group','evidence-group','log-group'])assert.equal(h.doc.getElementById(id).tagName,'DETAILS');
  assert.deepEqual(['settings-group','evidence-group','log-group'].map(id=>h.doc.getElementById(id).open),[false,true,false]);
  assert.equal(h.doc.getElementById('log-events').open,false);assert.ok(h.doc.querySelectorAll('#log-summary .log-stage').length>0);
  for(const id of ['settings-group','evidence-group','log-group'])h.doc.getElementById(id).open=true;
  for(const id of ['settings-group','evidence-group','log-group']){
    const group=h.doc.getElementById(id);group.open=false;h.eval('render()');assert.equal(group.open,false);
    for(const other of ['settings-group','evidence-group','log-group'].filter(k=>k!==id))assert.equal(h.doc.getElementById(other).open,true);
    group.open=true;
  }
  h.doc.getElementById('log-events').open=true;h.eval('render()');assert.equal(h.doc.getElementById('log-events').open,true);
  const trace=[...h.doc.querySelectorAll('.technical-query')].find(n=>n.querySelector('strong')?.textContent==='Trace CPython');
  assert.ok(trace);assert.ok(!trace.classList.contains('running'));assert.match(trace.textContent,/COMPLETED/);
  assert.match(h.doc.getElementById('event-history').textContent,/stage · trace · Đang xử lý \(RUNNING\)/);
  const summary=[...h.doc.querySelectorAll('.log-stage')].find(n=>n.querySelector('strong').textContent==='Trace CPython');
  assert.ok(summary.classList.contains('completed'));h.close();
});

test('technical variable keys retain underscores and duration formatting leaves raw data intact',opts,async()=>{
  const h=await harness();
  h.eval('globalThis.sampleDetails={inputs:{_initial_x:1,step_1:2,duration_ms:5},state:{_initial_bound_1:3},locals:{step_1:4},attempt:2,duration_ms:3.441824000001148};globalThis.detailNode=structuredData(sampleDetails);globalThis.originalNode=rawJSON(sampleDetails)');
  const detail=h.eval('detailNode'),raw=h.eval('originalNode');
  assert.deepEqual([...detail.querySelectorAll('dt code')].map(n=>n.textContent),['_initial_x','step_1','duration_ms','_initial_bound_1','step_1']);
  assert.match(detail.textContent,/Lần thử \/ Attempt/);assert.match(detail.textContent,/Thời gian \/ Duration/);
  assert.match(detail.textContent,/3,44 ms/);assert.doesNotMatch(detail.textContent,/3\.441824000001148/);
  assert.equal(JSON.parse(raw.querySelector('pre').textContent).duration_ms,3.441824000001148);h.close();
});

test('pending advanced run buttons name the real mode in both languages',opts,async()=>{
  for(const mode of ['live','asserts'])for(const lang of ['vi','en']){
    let controller;const h=await harness(()=>({ok:true,body:new ReadableStream({start(c){controller=c;}})}));
    h.choose('header-language',lang);h.chooseCase('loop_modulo_branches');h.doc.getElementById('technical').open=true;await tick();h.choose('mode',mode);h.click('advanced-run');await tick();
    assert.equal(h.doc.getElementById('primary').disabled,true);
    assert.match(h.doc.getElementById('primary').textContent,mode==='live'?(lang==='vi'?/AI đang tạo nhận xét/:/Generating claims/):(lang==='vi'?/Đang kiểm tra/:/Checking/));
    assert.doesNotMatch(h.doc.getElementById('primary').textContent,/Verify saved|Kiểm tra lại nhận xét/);
    controller.close();await tick();h.close();
  }
});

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
  h.click('fallback');assert.match(h.doc.getElementById('source-badge').textContent,/hồ sơ đã lưu/);
  assert.equal(h.doc.getElementById('verdict').textContent,'');h.close();
});
test('fallback ignores late responses and preserves the in-flight request lock',opts,async()=>{
  let controller;const h=await harness(()=>({ok:true,body:new ReadableStream({start(c){controller=c;}})}));
  h.chooseCase('loop_modulo_branches');h.click('primary');await tick();h.doc.getElementById('technical').open=true;await tick();h.click('restore-sample');
  const count=h.eval('state.events.length');assert.equal(h.eval('state.requestActive'),true);
  h.click('primary');assert.equal(h.eval('state.phase'),1);
  controller.enqueue(new TextEncoder().encode(JSON.stringify({schema_version:1,run_id:'late',seq:1,type:'result',stage:'conclusion',status:'completed',data:{},result:{claims:[]}})+'\n'));controller.close();await tick();
  assert.equal(h.eval('state.events.length'),count);assert.equal(h.eval('state.requestActive'),false);
  assert.match(h.doc.getElementById('source-badge').textContent,/hồ sơ đã lưu/);h.close();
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
