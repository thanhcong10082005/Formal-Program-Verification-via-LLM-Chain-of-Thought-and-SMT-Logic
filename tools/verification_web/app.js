"use strict";
const el=id=>document.getElementById(id), T=VerificationTimeline, G=GuidedPresentation;
const state={samples:[],case:null,claimId:null,lang:"vi",catalog:true,phase:0,frame:0,events:[],seen:new Set(),runId:null,model:G.build([]),result:null,error:"",errorCode:"",busy:false,requestActive:false,token:0,sourceMode:"verify_saved",playing:false,startedAt:0,codeId:null,variableFrame:"",lastValues:{}};
const tr=key=>DemoText.text(key,state.lang);
const LANGUAGE_KEY="ast-verifier-language";
try{const saved=localStorage.getItem(LANGUAGE_KEY);if(["vi","en"].includes(saved))state.lang=saved;}catch(_){}
function setLanguage(lang){
  if(!["vi","en"].includes(lang))return;
  state.lang=lang;try{localStorage.setItem(LANGUAGE_KEY,lang);}catch(_){}render();
}
let playbackTimer;
function node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=String(text);if(cls)n.className=cls;return n;}
function setText(id,text){el(id).textContent=text;}
function hide(id,hidden){el(id).hidden=hidden;}
function modelClaim(){return state.model.claims.get(String(state.claimId));}
function finalClaim(){return modelClaim()?.final;}
function frames(){return finalClaim()?.verdict==="COUNTEREXAMPLE"?G.frames(modelClaim()):[];}
function currentFrame(){return state.phase===1?frames()[state.frame]:null;}
function metadata(){return state.case?.claims[String(state.claimId)];}
function wording(){
  const candidate=modelClaim()?.candidate;
  if(candidate){
    if(state.sourceMode==="asserts")return {en:candidate.sentence,vi:state.lang==="vi"?"Điều kiện assert lấy trực tiếp từ mã; không gọi AI.":"Điều kiện lấy từ assert trong mã."};
    const reviewed=Object.values(state.case.claims).find(c=>c.en===candidate.sentence);
    const translation=reviewed?.vi||finalClaim()?.sentence_vi;
    return {en:candidate.sentence,vi:translation||tr("noTranslation"),untranslated:!translation};
  }
  if(state.sourceMode==="verify_saved"||state.sourceMode==="saved")return metadata()||{en:"",vi:""};
  return {en:"",vi:tr(state.sourceMode==="live"?"newAI":"waiting")};
}
function stop(){state.playing=false;clearTimeout(playbackTimer);}
function detailContext(){
  const selected=state.phase===0?"settings-group":"evidence-group";
  for(const id of ["settings-group","evidence-group","log-group"])el(id).open=id===selected;
  el("log-events").open=false;
}
function goHome(){stop();state.catalog=true;el("technical").open=false;render();el("catalog-title").setAttribute("tabindex","-1");el("catalog-title").focus();}
function resetRun(mode="verify_saved",id=state.case?.featured_claim_id){
  stop();state.token++;state.claimId=id;state.phase=0;state.frame=0;state.events=[];state.seen=new Set();state.runId=null;state.model=G.build([]);state.result=null;state.error="";state.errorCode="";state.busy=false;state.sourceMode=mode;state.variableFrame="";state.lastValues={};el("technical").open=false;setText("announcement","");
  el("mode").value=mode==="saved"?"verify_saved":mode;el("log-events").open=false;
  detailContext();
}
function chooseCase(id){
  const item=state.samples.find(s=>s.case_id===id);if(!item)return;
  state.case=item;state.catalog=false;resetRun();el("mode").value="verify_saved";render();
}
function claimIds(){
  return ["live","asserts","saved"].includes(state.sourceMode)?[...state.model.claims.keys()]:Object.keys(state.case?.claims||{});
}
function chooseClaim(id){
  id=String(id);if(!claimIds().includes(id))return;
  if(["live","asserts","saved"].includes(state.sourceMode)){
    // Browse the current run, retaining its identity, evidence and in-flight stream.
    stop();state.claimId=id;state.phase=0;state.frame=0;state.variableFrame="";state.lastValues={};
    el("technical").open=false;el("log-events").open=false;setText("announcement","");
    detailContext();
  }else resetRun("verify_saved",id);
  render();
}
function receive(event,draw=true){
  if(!T.accept(event,state.seen,state.runId))return;
  state.runId ||= event.run_id;state.events.push(event);state.model=G.build(state.events);
  if(state.claimId==null&&state.model.claims.size)state.claimId=state.model.claims.keys().next().value;
  if(event.type==="error")state.errorCode=event.data?.code||"";
  if(draw)render();
}
function loadSaved(){
  if(!state.case?.result)return;
  const id=state.claimId&&state.case.claims[state.claimId]?state.claimId:state.case.featured_claim_id;
  resetRun("saved",id);state.result=state.case.result;
  for(const event of state.result.events||[])receive(event,false);
  render();
}
function highlightSyntax(text,parent){
  const regex=/(#.*)|("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(\b(?:def|return|if|elif|else|while|for|in|assert|and|or|not|True|False|None|pass|break|continue)\b)|(\b\d+\b)/g;
  let cursor=0;
  for(const m of text.matchAll(regex)){parent.append(text.slice(cursor,m.index));parent.append(node("span",m[0],"token-"+(m[1]?"comment":m[2]?"string":m[3]?"key":"number")));cursor=m.index+m[0].length;}
  parent.append(text.slice(cursor));
}
function renderCode(){
  if(!state.case)return;
  if(state.codeId!==state.case.case_id){
    state.codeId=state.case.case_id;el("code-lines").replaceChildren();
    state.case.source.trimEnd().split("\n").forEach((text,i)=>{
      const row=node("div",undefined,"code-line"),code=node("span",undefined,"code-text");row.dataset.line=i+1;
      const number=node("span",i+1,"line-number");number.setAttribute("aria-hidden","true");highlightSyntax(text,code);row.append(number,code);el("code-lines").append(row);
    });
  }
  const frame=currentFrame(),claim=modelClaim(),line=frame?.line||claim?.anchor?.line||claim?.candidate?.proposed_line||finalClaim()?.proposed_line||(["verify_saved","saved"].includes(state.sourceMode)?metadata()?.line:null);
  for(const row of el("code-lines").children){row.classList.toggle("active",Number(row.dataset.line)===line);row.classList.toggle("violation",Number(row.dataset.line)===line&&frame?.predicate_result===false);}
  setText("filename",state.case.program_id.split("/").pop());
}
function renderCatalog(){
  const cards=el("case-cards");cards.replaceChildren();
  state.samples.filter(s=>s.featured).forEach(sample=>{
    const card=node("button",undefined,"case-card");card.type="button";card.dataset.case=sample.case_id;
    card.append(node("strong",sample["title_"+state.lang]),node("small",sample["description_"+state.lang]));
    card.addEventListener("click",()=>chooseCase(sample.case_id));cards.append(card);
  });
  hide("load-status",Boolean(state.samples.length));
}
function sourceText(){
  if(state.sourceMode==="saved")return tr("saved");
  if(!state.result)return state.sourceMode==="verify_saved"?(state.busy?(state.lang==="vi"?"AI đã lưu · Đang kiểm chứng":"Saved AI · Verification running"):tr("savedInput")):state.error?tr("noResult"):state.sourceMode==="live"?(state.lang==="vi"?"AI mới · Đang xử lý":"Live AI · Processing"):(state.lang==="vi"?"Assert trong mã · Đang kiểm chứng":"Code assertion · Verification running");
  return tr(state.sourceMode==="verify_saved"?"fresh":state.sourceMode==="live"?"live":"asserts");
}
function updateStatus(){
  const active=[...state.model.global.values()].filter(e=>e.status==="running").at(-1);
  let status="";
  if(state.error)status=state.errorCode&&["provider_unavailable","provider_timeout"].includes(state.errorCode)?tr(state.errorCode):state.error;
  else if(state.busy){
    const stage=active?.stage||"",key=stage.includes("nli")||stage.includes("reverse")||stage.includes("translation")?"alignment":stage.startsWith("joint")?"generation":stage==="prepare"?"preparation":"verification";
    const seconds=Math.floor((Date.now()-state.startedAt)/1000);
    status=tr(key)+" · "+seconds+"s"+(seconds>=30?" · "+tr("slow"):"");
  }else if(state.requestActive)status=tr("locked");
  else if(state.result&&state.phase===0)status=tr("ready");
  setText("live-status",status);el("live-status").className="live-status"+(state.busy?" running":"")+(state.error?" error":"");
}
function methodName(stage){
  const labels={reachability:["Khả đạt / Reachability","Reachability / Khả đạt"],validity:["Tìm vi phạm / Violation search","Violation search / Tìm vi phạm"],invariant:["Bất biến quy nạp / Inductive invariant","Inductive invariant / Bất biến quy nạp"],loop_proof:["Chứng minh đích vòng lặp / Loop-target prover","Loop-target prover / Chứng minh đích vòng lặp"],replay:["Tái chạy CPython / CPython replay","CPython replay / Tái chạy CPython"],concrete_search:["Kiểm tra cụ thể bổ sung / Concrete checks","Concrete checks / Kiểm tra cụ thể bổ sung"],trace:["Trace CPython","CPython trace"]};
  return (labels[stage]||[stage,stage])[state.lang==="en"?1:0];
}
function renderMethods(host,technical=false){
  host.replaceChildren();const claim=modelClaim();
  const events=[...(claim?.queries.values()||[]),...(claim?.operations.values()||[])];
  if(!technical){
    const groups=[
      {vi:"Xác định dòng cần kiểm tra",en:"Locate the program statement",items:claim?.anchor?.node_id?[{status:"completed"}]:[]},
      {vi:"Đối chiếu quan hệ qua chương trình",en:"Check the claim against program states",items:events.filter(e=>["reachability","validity","invariant","loop_proof"].includes(e.stage))},
      {vi:"Đối chiếu với thực thi",en:"Cross-check concrete execution",items:events.filter(e=>["replay","concrete_search"].includes(e.stage))},
    ];
    for(const group of groups){
      if(!group.items.length)continue;
      const status=group.items.some(e=>e.status==="running")?"running":group.items.some(e=>e.status==="failed")?"failed":group.items.every(e=>e.status==="skipped")?"skipped":"completed";
      const row=node("div",undefined,"method-row");row.append(node("strong",group[state.lang]),node("div",tr(status)));host.append(row);
    }
    if(!host.children.length)host.append(node("p",tr("noQueries")));
    return;
  }
  for(const e of events){
    if(!technical&&e.stage==="trace")continue;
    const row=node("div",undefined,technical?"technical-query "+e.status:"method-row");
    row.append(node("strong",methodName(e.stage)),node("div",tr(e.status)));
    if(technical){row.append(structuredData({attempt:e.attempt,path_id:e.path_id,...e.data}));row.append(rawJSON(e.data));}
    host.append(row);
  }
  if(!events.length)host.append(node("p",tr("noQueries")));
}
function renderVariables(frame){
  hide("variables",!frame);hide("facts",!frame?.facts?.length);hide("witness-inputs",!frame);
  el("variables").replaceChildren();el("facts").replaceChildren();if(!frame)return;
  let focus=state.case.focus_variables.filter(name=>name in frame.locals);
  if(!focus.length)focus=Object.keys(frame.locals).filter(k=>!k.startsWith("_initial_")).slice(0,3);
  const key=state.token+":"+state.frame;const moved=key!==state.variableFrame;
  for(const name of focus.slice(0,3)){
    const changed=moved&&name in state.lastValues&&state.lastValues[name]!==frame.locals[name];
    el("variables").append(node("span",name+" = "+frame.locals[name],"variable"+(changed?" changed":"")));
  }
  if(moved){state.lastValues={...frame.locals};state.variableFrame=key;}
  for(const fact of frame.facts||[]){
    const row=node("div",undefined,"fact "+(fact.holds?"true":"false"));
    const truth=fact.holds?(state.lang==="vi"?"Đúng (TRUE)":"True (TRUE)"):(state.lang==="vi"?"Sai (FALSE)":"False (FALSE)");
    row.append(node("code",fact.expression),node("span",String(fact.left)+" "+fact.operator+" "+String(fact.right)+" → "+truth));el("facts").append(row);
  }
  const inputs=modelClaim()?.trace?.inputs||finalClaim()?.witness?.inputs||{};
  setText("witness-inputs",tr("inputLabel")+": "+Object.entries(inputs).map(([k,v])=>k+" = "+v).join(", "));
}
function conclusionHelp(code){
  return tr(code==="VERIFIED"?"proofScope":code==="COUNTEREXAMPLE"?"mismatch":code==="UNREACHABLE"?"unreachableHelp":"unknownHelp");
}
const detailLabels={
  line:"Dòng neo / Anchor line",node_id:"Node ID",binding_status:"Trạng thái gắn kết / Binding status",
  node_ids:"Node ID",source_lines:"Dòng nguồn / Source lines",has_grounding:"Đã gắn mã / Grounded",
  alignment:"Cấu hình đối chiếu nghĩa / Alignment",llm_called:"Gọi LLM / LLM called",verification:"Loại kiểm chứng / Verification",
  source_sha256:"Mã băm nguồn / Source hash",input_sha256:"Mã băm nhận xét / Claim hash",profile_created_at:"Ngày tạo hồ sơ / Profile created",
  mode:"Chế độ / Mode",attempt:"Lần thử / Attempt",duration_ms:"Thời gian / Duration",path_id:"Đường đi / Path",solver_status:"Kết quả solver / Solver result",
  method:"Phương pháp / Method",valid:"Hợp lệ / Valid",verdict:"Phán quyết / Verdict",reason:"Lý do / Reason",
  confirmed:"Đã xác nhận / Confirmed",violation_found:"Tìm thấy vi phạm / Violation found",backend_status:"Kết quả trung gian / Backend result",
  inputs:"Đầu vào / Inputs",state:"Trạng thái biến / Variable state",visit:"Lần ghé / Visit",label:"Diễn giải / Description",
  domain:"Miền đầu vào / Input domain",case_id:"Ví dụ / Example",status:"Trạng thái / Status",line_number:"Dòng / Line",
  sentence:"Câu gốc / Original claim",sentence_vi:"Diễn đạt Việt / Vietnamese wording",expression:"Biểu thức / Predicate",
  proposed_line:"Dòng được đề xuất / Proposed line",anchor_lines:"Dòng neo / Anchor lines",aligned:"Khớp nghĩa / Aligned",
  alignment_reason:"Đối chiếu nghĩa / Alignment reason",unsupported_reason:"Lý do chưa hỗ trợ / Unsupported reason",
  witness:"Phản ví dụ / Counterexample",trace:"Vết thực thi / Execution trace",frames:"Các frame / Frames",locals:"Giá trị biến / Variables",
  frame_count:"Số frame / Frame count",truncated:"Trace bị cắt / Truncated",phase:"Thời điểm / Phase",note:"Ghi chú / Note",
  index:"Chỉ số / Index",predicate_result:"Giá trị vị từ / Predicate result",facts:"Các vế kiểm tra / Predicate facts",
};
function displayScalar(value){
  if(typeof value==="boolean")return value?"Có / Yes":"Không / No";
  if(value===null||value===undefined)return "—";
  const names={saved_single_judge:"Judge đơn đã lưu / Saved single judge",fresh:"Vừa chạy / Fresh",saved:"Đã lưu / Saved",verify_saved:"Kiểm chứng câu đã lưu / Verify saved claim",live:"AI mới / Live AI",asserts:"Assert trong mã / Code assertions",before_line:"Trước dòng / Before line",replay:"Tái chạy CPython / CPython replay",concrete:"Thực thi cụ thể / Concrete execution"};
  return names[value]||String(value);
}
function rawJSON(value){const box=node("details",undefined,"raw-json"),summary=node("summary",tr("rawJSON"));box.append(summary,node("pre",JSON.stringify(value,null,2)));return box;}
function structuredData(value,depth=0,variables=false){
  const list=node("dl",undefined,"detail-kv");
  if(!value||typeof value!=="object"){list.append(node("dt",tr("raw")),node("dd",displayScalar(value)));return list;}
  for(const [key,content] of Object.entries(value)){
    if(content===null||content===undefined)continue;
    const label=variables?key:detailLabels[key]||key.replaceAll("_"," ");const cell=node("dd");
    if(!variables&&key==="duration_ms"&&typeof content==="number"&&Number.isFinite(content)){
      cell.append(node("span",new Intl.NumberFormat(state.lang,{maximumFractionDigits:2}).format(content)+" ms","detail-value"));
    }else if(!variables&&/sha256$/.test(key)&&typeof content==="string"){
      const code=node("code",content.slice(0,12)+"…"+content.slice(-8),"hash-value");code.title=content;
      const copy=node("button",tr("copy"),"copy-hash");copy.type="button";copy.setAttribute("aria-label",tr("copy")+" "+label);
      copy.addEventListener("click",async()=>{try{await navigator.clipboard.writeText(content);copy.textContent=tr("copied");setText("announcement",tr("copied"));}catch(_){code.textContent=content;setText("announcement",tr("copyFailed"));}});
      cell.append(code,copy);
    }else if(key==="frames"&&Array.isArray(content)){
      cell.append(node("span",content.length+" frame","detail-badge"));
    }else if(Array.isArray(content)&&content.every(x=>x===null||typeof x!=="object")){
      cell.append(node("span",content.map(displayScalar).join(", "),"detail-value"));
    }else if(typeof content==="object"){
      if(depth<3)cell.append(structuredData(content,depth+1,variables||["inputs","state","locals"].includes(key)));else cell.append(node("span",Object.keys(content).length+" "+(state.lang==="vi"?"mục":"items")));
    }else cell.append(node("span",displayScalar(content),typeof content==="boolean"||["alignment","verification","mode","status"].includes(key)?"detail-badge":"detail-value"));
    const term=node("dt");term.append(variables?node("code",key,"variable-name"):label);list.append(term,cell);
  }
  return list;
}
function renderTechnical(){
  if(!el("technical").open)return;
  const caseSelect=el("samples");caseSelect.replaceChildren();
  for(const featured of [true,false]){
    const group=node("optgroup");group.label=featured?tr("choose"):tr("moreCases");
    for(const item of state.samples.filter(s=>s.featured===featured)){const option=node("option",item["title_"+state.lang]+" · "+item.program_id);option.value=item.case_id;group.append(option);}
    caseSelect.append(group);
  }
  caseSelect.disabled=!state.samples.length;caseSelect.value=state.case?.case_id||"";
  const ids=claimIds();
  el("claim-selector").replaceChildren(...ids.map(id=>{const o=node("option",tr("claimPosition")+" "+id);o.value=id;return o;}));
  el("claim-selector").value=state.claimId||"";el("claim-selector").disabled=!ids.length;
  el("mode").querySelector('option[value="live"]').disabled=!state.liveAvailable;
  el("advanced-run").disabled=!state.case||state.requestActive;el("restore-sample").disabled=!state.case;
  setText("provenance",sourceText()+" · "+tr(state.sourceMode==="asserts"?"asserts":state.sourceMode==="live"?"alignmentLive":"alignmentSaved"));
  const fields=el("technical-fields");fields.replaceChildren();
  const candidate=modelClaim()?.candidate,final=finalClaim();
  function field(label,value){if(value!==undefined&&value!==null){const cell=node("dd");if(typeof value==="object")cell.append(structuredData(value),rawJSON(value));else cell.textContent=displayScalar(value);fields.append(node("dt",label),cell);}}
  field(tr("source"),state.case?.program_id);field("Claim ID",state.claimId);field("Run ID",state.runId);
  field("English",wording().en);field("Tiếng Việt",wording().vi);
  field(tr("predicate"),candidate?.expression||final?.expression);field("Gắn với mã / Code anchor",modelClaim()?.anchor);
  if(state.phase===2){field("Phán quyết / Verdict",final?.verdict);field("Lý do / Reason",final?.reason);field("Phản ví dụ / Counterexample",final?.witness);}
  field("Nguồn và cấu hình / Provenance",state.result?.source_info||{mode:state.sourceMode,source_sha256:state.case?.source_sha256});
  if(state.phase>=1)renderMethods(el("technical-queries"),true);else el("technical-queries").replaceChildren();
  const log=el("event-history"),groups=new Map();log.replaceChildren();
  for(const e of state.events){
    if(e.claim_id!=null&&String(e.claim_id)!==String(state.claimId))continue;
    if(state.phase<2&&["result","claim_final","backend_result"].includes(e.type))continue;
    if(state.phase===0&&!["prepare","claims"].includes(e.stage))continue;
    const stage=e.type==="trace"?"trace":e.stage;
    const group=groups.get(stage)||{count:0};groups.set(stage,{count:group.count+1,event:e});
    const row=node("li",e.seq+" · "+e.type+" · "+e.stage+" · "+tr(e.status||"completed"));
    if(state.phase>=1){row.append(structuredData(e.data),rawJSON(e.data));}
    log.append(row);
  }
  const summary=el("log-summary");summary.replaceChildren();
  const names={prepare:tr("preparationNoun"),claims:tr("claimsNoun"),anchor:state.lang==="vi"?"Gắn dòng mã / Code anchor":"Code anchor / Gắn dòng mã",conclusion:tr("conclusion"),verify:tr("verificationNoun")};
  for(const [stage,{count,event}] of groups){
    const row=node("div",undefined,"log-stage "+(event.status||"completed"));
    row.append(node("strong",names[stage]||methodName(stage)),node("span",tr(event.status||"completed")),node("small",count+" "+tr(count===1?"eventSingle":"eventCount")));summary.append(row);
  }
  if(!groups.size)summary.append(node("p",tr("noEvents")));
}
function render(){
  document.documentElement.lang=state.lang;document.querySelectorAll("[data-text]").forEach(n=>n.textContent=tr(n.dataset.text));
  el("language").value=state.lang;el("header-language").value=state.lang;
  el("home").setAttribute("aria-label",tr("home"));
  hide("catalog",!state.catalog);hide("workspace",state.catalog||!state.case);hide("change-case",state.catalog||!state.case);hide("technical",state.catalog||!state.case);
  document.querySelector("main").classList.toggle("catalog-layout",state.catalog);
  setText("page-guidance",state.catalog?tr("chooseHelp"):"");hide("page-guidance",!state.catalog);
  renderCatalog();if(!state.case){renderTechnical();return;}
  const words=wording();setText("sentence-vi",words.vi);setText("sentence-en",words.en);hide("sentence-en",!words.en);
  const englishFirst=Boolean(words.en)&&(state.lang==="en"||words.untranslated);
  const primary=el(englishFirst?"sentence-en":"sentence-vi"),secondary=el(englishFirst?"sentence-vi":"sentence-en");
  primary.className="claim-primary";secondary.className="claim-secondary";
  // Actual DOM order follows reading order, including assistive technology.
  const wordingHost=el("claim-wording");
  if(wordingHost.firstElementChild!==primary)wordingHost.replaceChildren(primary,secondary);
  primary.setAttribute("role","heading");primary.setAttribute("aria-level","2");
  secondary.setAttribute("role","paragraph");secondary.removeAttribute("aria-level");
  const ids=claimIds(),position=ids.indexOf(String(state.claimId));
  setText("source-badge",sourceText());setText("claim-position",ids.length>1&&position>=0?tr("claimPosition")+" "+(position+1)+"/"+ids.length:"");
  if(!el("story-stages").children.length)["intro","evidence","conclusion"].forEach((name,index)=>{
    const li=node("li"),button=node("button");button.type="button";button.id="stage-"+index;button.dataset.stage=index;button.setAttribute("aria-controls","stage-card");
    button.addEventListener("click",()=>setPhase(index));li.append(button);el("story-stages").append(li);
  });
  [...el("story-stages").children].forEach((li,index)=>{
    li.className=index===state.phase?"current":index<state.phase?"past":"";const button=li.firstElementChild;
    button.textContent=(index+1)+". "+tr(["intro","evidence","conclusion"][index]);button.disabled=index>0&&!finalClaim();
    button.setAttribute("aria-pressed",String(index===state.phase));if(index===state.phase)button.setAttribute("aria-current","step");else button.removeAttribute("aria-current");
  });
  const frame=currentFrame(),available=Boolean(finalClaim()),allFrames=frames();state.frame=Math.min(state.frame,Math.max(0,allFrames.length-1));
  hide("conclusion",state.phase!==2);hide("method-summary",state.phase!==1||Boolean(frame));
  const anchorLine=modelClaim()?.anchor?.line||modelClaim()?.candidate?.proposed_line||metadata()?.line;
  const description=state.phase===0&&anchorLine?tr("inspectLocation")+" "+anchorLine+".":state.phase===1&&frame?.predicate_result===false?tr("mismatch"):"";
  hide("frame-position",!frame);setText("step-description",description);hide("step-description",!description);
  if(frame)setText("frame-position",tr("before")+" "+frame.line+" · "+tr("visit")+" "+frame.visit+" · "+(state.frame+1)+"/"+allFrames.length+(modelClaim()?.trace?.truncated?" · "+tr("truncated"):""));
  renderVariables(frame);if(state.phase===1&&!frame)renderMethods(el("method-summary"));
  if(state.phase===2){const code=finalClaim()?.verdict;setText("verdict",DemoText.status(code,state.lang));el("verdict").className="verdict "+(["VERIFIED","COUNTEREXAMPLE","UNREACHABLE"].includes(code)?code:"UNKNOWN");setText("conclusion-help",conclusionHelp(code));}
  else{setText("verdict","");setText("conclusion-help","");}
  for(const id of ["previous","play","next","primary","fallback"])hide(id,true);
  if(state.error){hide("primary",false);setText("primary",tr("retry"));hide("fallback",!state.case.result);}
  else if(state.phase===0){hide("primary",false);setText("primary",tr(available?"seeEvidence":"check"));}
  else if(state.phase===1){
    hide("previous",false);setText("previous",tr(frame?"previousLine":"previous"));
    hide("next",false);setText("next",tr(frame&&state.frame<allFrames.length-1?"nextLine":"seeConclusion"));
    hide("play",!frame);setText("play",tr(state.playing?"pause":"play"));
  }else{hide("previous",false);setText("previous",tr("review"));hide("primary",false);setText("primary",tr(ids.length>1?"nextClaim":"change"));}
  for(const id of ["previous","play","next"])el(id).classList.remove("primary");
  if(state.phase===1)el(frame&&state.frame<allFrames.length-1?"play":"next").classList.add("primary");
  el("primary").disabled=state.busy||(!available&&state.requestActive);
  if(state.busy&&!el("primary").hidden)setText("primary",tr(state.sourceMode==="live"?"generatingButton":"checkingButton"));
  el("next").disabled=!available;el("play").setAttribute("aria-pressed",String(state.playing));el("story").setAttribute("aria-busy",String(state.busy));
  if(state.busy&&(Date.now()-state.startedAt>30000))hide("fallback",false);
  renderCode();updateStatus();renderTechnical();
}
function setPhase(phase){
  if(!Number.isInteger(phase)||phase<0||phase>2||(phase>0&&!finalClaim()))return;
  stop();state.phase=phase;state.frame=0;state.variableFrame="";state.lastValues={};el("technical").open=false;detailContext();render();
  el("stage-card").classList.remove("stage-enter");void el("stage-card").offsetWidth;el("stage-card").classList.add("stage-enter");
  setText("announcement",tr(["intro","evidence","conclusion"][phase]));
}
function advance(){
  stop();if(state.phase===1&&frames().length&&state.frame<frames().length-1){state.frame++;render();}
  else if(finalClaim())setPhase(2);
}
function back(){
  stop();if(state.phase===2)setPhase(1);else if(state.phase===1&&state.frame>0){state.frame--;render();}else setPhase(0);
}
function schedule(){
  clearTimeout(playbackTimer);if(!state.playing)return;
  playbackTimer=setTimeout(()=>{
    if(!state.playing)return;
    if(state.frame>=frames().length-1){stop();render();return;}
    state.frame++;if(state.frame>=frames().length-1||currentFrame()?.predicate_result===false)stop();render();schedule();
  },Number(el("playback-speed").value));
}
function nextClaim(){
  const ids=claimIds(),i=ids.indexOf(String(state.claimId));
  if(ids.length)chooseClaim(ids[(i+1)%ids.length]);
}
async function request(mode="verify_saved"){
  if(state.requestActive||!state.case)return;
  const desired=state.claimId&&state.case.claims[state.claimId]?state.claimId:state.case.featured_claim_id;
  resetRun(mode,mode==="verify_saved"?desired:null);
  const token=state.token;state.requestActive=state.busy=true;state.startedAt=Date.now();render();
  const abort=new AbortController(),deadline=setTimeout(()=>abort.abort(),260000);
  const clock=setInterval(()=>{if(token===state.token){updateStatus();if(state.busy&&Date.now()-state.startedAt>30000)hide("fallback",false);}},1000);
  try{
    const payload=mode==="verify_saved"?{mode,case_id:state.case.case_id,claim_id:desired}:{mode,source:state.case.source};
    const response=await fetch("/api/analyze",{method:"POST",signal:abort.signal,headers:{"Content-Type":"application/json",Accept:"application/x-ndjson"},body:JSON.stringify(payload)});
    if(!response.ok){const data=await response.json();throw new Error(data.error||tr("transport"));}
    const result=await T.readStream(response.body,e=>{if(token===state.token)receive(e);});
    if(token===state.token){state.result=result;setText("announcement",tr("ready"));}
  }catch(error){
    if(token===state.token){
      state.error=error.name==="AbortError"?tr("transport"):error.message;
      if(!state.model.error)receive({schema_version:1,run_id:state.runId||"transport-"+token,seq:Math.max(0,...state.events.map(e=>e.seq))+1,type:"error",stage:"connection",status:"failed",error:state.error,data:{label:state.error}},false);
      setText("announcement",state.error);
    }
  }finally{clearTimeout(deadline);clearInterval(clock);state.requestActive=false;if(token===state.token)state.busy=false;render();}
}
el("primary").addEventListener("click",()=>{if(state.error)return request(state.sourceMode==="saved"?"verify_saved":state.sourceMode);if(state.phase===2)return claimIds().length>1?nextClaim():goHome();if(finalClaim())return setPhase(1);request();});
el("previous").addEventListener("click",back);el("next").addEventListener("click",advance);
el("play").addEventListener("click",()=>{if(state.playing)stop();else{if(state.frame>=frames().length-1)state.frame=0;state.playing=true;schedule();}render();});
el("change-case").addEventListener("click",goHome);el("home").addEventListener("click",goHome);
el("samples").addEventListener("change",e=>chooseCase(e.target.value));el("claim-selector").addEventListener("change",e=>chooseClaim(e.target.value));
el("language").addEventListener("change",e=>setLanguage(e.target.value));el("header-language").addEventListener("change",e=>setLanguage(e.target.value));
el("playback-speed").addEventListener("change",()=>{if(state.playing)schedule();});
el("advanced-run").addEventListener("click",()=>request(el("mode").value));el("restore-sample").addEventListener("click",loadSaved);el("fallback").addEventListener("click",loadSaved);
el("technical").addEventListener("toggle",renderTechnical);
(async()=>{
  render();
  try{const response=await fetch("/api/demo");if(!response.ok)throw new Error(tr("loadError"));const data=await response.json();state.samples=data.samples;state.liveAvailable=data.live_available;render();}
  catch(_){setText("load-status",tr("loadError"));el("technical").open=false;}
})();
