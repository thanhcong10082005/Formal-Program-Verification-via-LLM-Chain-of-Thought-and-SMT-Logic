"use strict";
const el = id => document.getElementById(id);
const editor = el("editor"), samples = el("samples"), mode = el("mode"), analyze = el("analyze");
const T = VerificationTimeline, G = GuidedPresentation;
const statusInfo = {
  VERIFIED: { label: "Đã chứng minh", tone: "pass" }, COUNTEREXAMPLE: { label: "Có phản ví dụ", tone: "fail" },
  UNDECIDED: { label: "Chưa kết luận", tone: "pending" }, UNREACHABLE: { label: "Không khả đạt", tone: "unreachable" },
  PENDING: { label: "Chưa công bố kết luận", tone: "pending" },
};
const origins = { saved: "Hồ sơ đã lưu", live: "LLM + Z3 trực tiếp", asserts: "Assert + Z3 trực tiếp" };
const labels = { running: "Đang xử lý", completed: "Đã xử lý", skipped: "Bỏ qua", failed: "Chưa hoàn tất",
  reachability: "Q1 · Điểm neo có thể tới được?", validity: "Q2 · Có trạng thái vi phạm?",
  invariant: "Bất biến quy nạp", loop_proof: "Prover điểm đích vòng lặp", replay: "Xác nhận bằng CPython", concrete_search: "Kiểm tra cụ thể bổ sung", trace: "Thu trace CPython" };
const state = { samples: [], source: "", result: null, selected: null, busy: false, requestActive: false, error: "", liveAvailable: false,
  startedAt: 0,
  events: [], seen: new Set(), runId: null, token: 0, code: null, mode: "saved", view: "guided", step: 0,
  playing: false, tracePlaying: false, frame: 0, lastVariables: {}, model: G.build([]), animationKey: "" };
function element(tag, value, className) {
  const node = document.createElement(tag);
  node.textContent = value;
  if (className) node.className = className;
  return node;
}

function syncScroll() {
  el("backdrop").scrollTop = editor.scrollTop;
  el("backdrop").scrollLeft = editor.scrollLeft;
  el("gutter").scrollTop = editor.scrollTop;
}

function highlightSyntax(line, node) {
  const token = /(#.*)|("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(\b(?:def|return|if|elif|else|while|for|in|assert|and|or|not|True|False|None|pass|break|continue)\b)|(\b\d+\b)/g;
  let cursor = 0;
  for (const match of line.matchAll(token)) {
    node.append(line.slice(cursor, match.index));
    const kind = match[1] ? "comment" : match[2] ? "string" : match[3] ? "key" : "number";
    node.append(element("span", match[0], "token-" + kind));
    cursor = match.index + match[0].length;
  }
  node.append(line.slice(cursor));
}

function appendBinding(list, label, values, emptyLabel) {
  if (!values) return;
  const line = element("p", label + " ");
  const bindings = Object.entries(values);
  if (bindings.length) {
    line.append(element("code", bindings.map(([name, value]) => name + " = " + value).join(", "), "binding"));
  } else {
    line.append(emptyLabel);
  }
  list.append(line);
}


function renderEditor(claim, frame) {
  if (state.code !== editor.value) {
    state.code = editor.value; el("code-lines").replaceChildren(); el("gutter-lines").replaceChildren();
    editor.value.split("\n").forEach((line, i) => {
      const row = element("div", "", "code-line"); row.dataset.line = i + 1; highlightSyntax(line, row);
      el("code-lines").append(row); el("gutter-lines").append(element("span", i + 1, "line-number"));
    });
  }
  const lines = frame ? [frame.line] : claim ? claimLines(claim) : [];
  [...el("code-lines").children].forEach((row, i) => {
    const active = lines.includes(i + 1);
    row.className = "code-line" + (active ? " active " + (frame ? "trace-active" : statusInfo[claim.verdict].tone) : "");
    el("gutter-lines").children[i].className = "line-number" + (active ? " active" : "");
  });
  if (frame) {
    const h = parseFloat(getComputedStyle(editor).lineHeight), top = (frame.line - 1) * h;
    if (top < editor.scrollTop || top + h > editor.scrollTop + editor.clientHeight) editor.scrollTop = Math.max(0, top - h * 2);
  }
  syncScroll();
}
function renderVariables(claim, frame) {
  const values = frame?.locals || claim?.witness?.state; el("variable-state").hidden = !values;
  if (!values) { state.lastVariables = {}; return; }
  el("variables-title").textContent = frame ? `Trạng thái TRƯỚC dòng ${frame.line} · lần ghé ${frame.visit}` : "Trạng thái vi phạm tại điểm neo";
  const host = el("variables"), keep = new Set(Object.keys(values));
  for (const node of [...host.children]) if (!keep.has(node.dataset.name)) node.remove();
  for (const [name, value] of Object.entries(values)) {
    let node = [...host.children].find(n => n.dataset.name === name);
    if (!node) { node = element("span", "", "variable"); node.dataset.name = name; host.append(node); }
    node.textContent = name + " = " + value;
    node.classList.toggle("changed", name in state.lastVariables && state.lastVariables[name] !== value);
  }
  state.lastVariables = { ...values };
  el("trace-note").textContent = frame ? "Con trỏ và bảng biến cùng thời điểm trước khi thực thi dòng tô sáng."
    : claim?.trace?.note || "Hồ sơ này chưa có trace theo từng dòng.";
  if (claim?.trace?.truncated) el("trace-note").textContent += " Trace có giới hạn 150 frame / 128 KiB; không nối tắt các bước bị cắt.";
}

function claimLines(claim) { return claim.anchor_lines?.length ? claim.anchor_lines : claim.proposed_line == null ? [] : [claim.proposed_line]; }
function selectedModel() { return state.model.claims.get(String(state.selected)); }
function isMatching() { return editor.value === state.source; }
function stopPlayback() { state.playing = false; state.tracePlaying = false; clearTimeout(playTimer); clearTimeout(traceTimer); }
function collapseDetails() { for (const id of ["technical", "raw-log", "query-details"]) el(id).open = false; }
function setBusy(busy) {
  state.busy = busy; analyze.disabled = busy || state.requestActive;
  mode.disabled = editor.readOnly = busy; samples.disabled = false;
  el("results-title").closest("section").setAttribute("aria-busy", String(busy));
}
function resetSession() {
  stopPlayback(); state.token++; state.events = []; state.seen = new Set(); state.runId = null;
  state.selected = null; state.result = null; state.error = ""; state.view = "guided"; state.step = 0; state.frame = 0;
  state.model = G.build([]); state.lastVariables = {}; state.animationKey = ""; collapseDetails();
  el("claims").replaceChildren(); el("event-history").replaceChildren();
}
function receive(event, draw = true) {
  if (!T.accept(event, state.seen, state.runId)) return;
  state.runId ||= event.run_id; state.events.push(event);
  state.model = G.build(state.events);
  if (!state.selected && state.model.claims.size) state.selected = state.model.claims.keys().next().value;
  if (draw) render();
}
function line(text, className = "") { return element("p", text, className); }
function traceText(frame) {
  const c = frame.comparison, operators = { Eq: "=", NotEq: "≠", Lt: "<", LtE: "≤", Gt: ">", GtE: "≥" };
  return `Trước dòng ${frame.line} · lần ghé ${frame.visit}`
    + (c ? ` · ${c.left} ${operators[c.operator] || c.operator} ${c.right}` : "")
    + (frame.predicate_result == null ? "" : frame.predicate_result ? " → Đúng" : " → SAI tại điểm neo");
}
function queryNode(event) {
  const node = element("div", "", "grouped-query " + event.status), d = event.data || {};
  node.dataset.query = event.stage;
  node.append(element("strong", labels[event.stage] || event.stage), element("span", labels[event.status] || event.status, "query-state"));
  if (d.solver_status) node.append(element("code", d.solver_status));
  if (d.reason) node.append(line(d.reason));
  if (d.confirmed != null) node.append(line(d.confirmed ? "CPython đã tái hiện vi phạm." : "CPython chưa xác nhận vi phạm."));
  if (d.violation_found != null) node.append(line(d.violation_found ? "Tìm thấy vi phạm trong lượt chạy cụ thể." : "Không tìm thấy vi phạm trong các đầu vào đã thử; đây không phải chứng minh."));
  if (d.verdict) node.append(line("Kết quả khâu này: " + d.verdict + ". Chờ kết luận tổng hợp."));
  return node;
}
function renderQueries(claim) {
  const target = el("query-results"), summary = G.querySummary(claim, state.mode === "saved");
  target.replaceChildren(); el("path-results").replaceChildren(); el("query-details").hidden = true;
  if (summary.kind === "single") {
    target.append(...summary.queries.map(queryNode));
    target.append(line("Kết quả trên một đường chưa phải verdict cuối. Bấm Tiếp để xem bằng chứng và kết luận tổng hợp.", "evidence-note"));
  } else target.append(line(summary.text));
  if (summary.kind === "multiple") {
    el("query-details").hidden = false;
    for (const event of claim.queries.values()) {
      const node = queryNode(event); node.prepend(line(`Lần dịch ${event.attempt} · ${event.path_id}`, "path-label"));
      el("path-results").append(node);
    }
  }
  if (state.mode !== "saved") for (const event of claim?.operations.values() || []) {
    if (event.stage !== "trace") target.append(queryNode(event));
  }
}
function renderTechnical(claim, visible) {
  const host = el("technical-fields"); host.replaceChildren();
  function field(label, text) { if (text != null && text !== "") host.append(element("dt", label), element("dd", String(text))); }
  field("Nguồn", origins[state.mode]);
  if (state.view === "results" || state.step >= 1) {
    field("Vị từ", visible?.expression); field("Điểm neo AST", visible?.node_ids?.join(", "));
    field("Trạng thái neo", claim?.anchor?.binding_status);
  }
  if (state.view === "results" || state.step === 4) {
    field("Trạng thái solver", claim?.final?.solver_status); field("Lý do", claim?.final?.unsupported_reason || claim?.final?.reason);
    field("Đối chiếu nghĩa", claim?.final?.aligned === true ? "Đạt" : claim?.final?.aligned === false ? "Chưa đạt" : null);
    field("Ghi chú đối chiếu", claim?.final?.alignment_reason);
  }
  field("Mô hình", state.result?.model || (state.mode === "live" ? "MiniCPM; judge đơn" : null));
}
function renderConclusion(claim) {
  const host = el("evidence"); host.replaceChildren();
  if (!claim) return;
  const info = statusInfo[claim.verdict] || statusInfo.UNDECIDED;
  host.append(element("span", info.label, "verdict " + info.tone));
  if (claim.expression) host.append(element("code", claim.expression, "predicate"));
  if (claim.witness) {
    appendBinding(host, "Đầu vào", claim.witness.inputs, "Hàm không có tham số.");
    appendBinding(host, "Trạng thái vi phạm", claim.witness.state, "Không có biến.");
    host.append(line(claim.witness.method === "replay" ? "CPython đã tái hiện vi phạm tại điểm neo." : "Vi phạm được ghi nhận khi chạy Python với đầu vào này."));
  } else if (claim.verdict === "UNREACHABLE") host.append(line("Không có đường khả đạt tới điểm neo trong mô hình và miền đã xét. Không có trace chạy tới dòng này."));
  else if (claim.verdict === "VERIFIED") host.append(line("Đã chứng minh trên miền và phạm vi đường đi được bộ kiểm chứng bao quát; một trace đơn lẻ không phải chứng minh cho mọi đầu vào."));
  else host.append(line(claim.unsupported_reason || claim.reason || "Chưa có đủ bằng chứng để kết luận."));
}
function renderResults() {
  const host = el("claims"); host.replaceChildren();
  if (!isMatching()) { el("summary").replaceChildren(); return; }
  const counts = {};
  for (const [id, model] of state.model.claims) {
    const claim = model.final;
    const button = element("button", "", "claim"); button.type = "button";
    const info = statusInfo[claim?.verdict] || statusInfo.PENDING;
    button.append(element("span", info.label, "badge " + info.tone), element("span", model.candidate?.sentence || "Đang chờ phát biểu…", "claim-text"));
    button.setAttribute("aria-pressed", String(state.selected === id));
    button.addEventListener("click", () => { stopPlayback(); state.selected = id; state.frame = 0; collapseDetails(); render(); });
    host.append(button); counts[claim?.verdict || "PENDING"] = (counts[claim?.verdict || "PENDING"] || 0) + 1;
  }
  el("summary").replaceChildren(...Object.entries(counts).map(([v, n]) => element("span", n + " " + statusInfo[v].label.toLowerCase(), statusInfo[v].tone)));
}
function rawStage(event) {
  if (event.type === "claim_candidate" || event.type === "sentences" || event.type === "run_started") return 0;
  if (event.type === "anchor") return 1;
  if (event.type === "claim_final" || event.type === "result" || event.type === "backend_result" || event.type === "error") return 4;
  if (event.type === "trace" || event.stage === "trace") return 3;
  return 2;
}
function renderLog() {
  // Raw payloads are intentionally created only after the user opens the log.
  const target = el("event-history"); target.replaceChildren();
  el("event-count").textContent = state.events.length + " sự kiện đã nhận";
  if (!el("raw-log").open || !isMatching()) return;
  for (const event of state.events) {
    const phase = rawStage(event);
    if (state.view === "guided" && (phase > state.step || (event.claim_id != null && String(event.claim_id) !== state.selected))) continue;
    const data = event.data || {}, item = element("li", "", "event-item"), button = element("button", "", "event-button");
    button.type = "button"; item.dataset.status = event.status;
    button.append(element("span", event.seq, "event-marker"));
    const content = element("span", "", "event-content");
    const text = event.type === "trace" ? data.note : event.type === "claim_candidate" ? data.sentence
      : event.type === "claim_final" ? statusInfo[data.verdict]?.label + " · " + data.sentence
      : data.label || labels[event.stage] || event.type;
    content.append(element("span", labels[event.status] || event.status, "event-status"), element("span", text || event.type, "event-description"));
    button.append(content, element("span", Number.isFinite(event.elapsed_ms) ? (event.elapsed_ms / 1000).toFixed(1) + " s" : "—", "event-time"));
    button.addEventListener("click", () => {
      stopPlayback(); if (event.claim_id != null) state.selected = String(event.claim_id);
      state.view = "guided"; state.step = phase; state.frame = 0; collapseDetails(); render();
    });
    item.append(button); target.append(item);
  }
}
function render() {
  const matching = isMatching(), results = state.view === "results";
  const model = matching ? selectedModel() : null;
  const visible = model ? G.visibleClaim(model, results ? 4 : state.step) : null;
  const frames = G.frames(model); state.frame = Math.min(state.frame, Math.max(0, frames.length - 1));
  const frame = !results && state.step === 3 ? frames[state.frame] : null;
  el("guided-panel").hidden = results; el("claims").hidden = !results; el("summary").hidden = !results;
  el("all-results").hidden = results; el("guided-view").hidden = !results;
  el("view-label").textContent = el("results-title").textContent = results ? "Kết quả toàn lượt" : "Trình bày từng bước";
  el("current-sentence").textContent = model?.candidate?.sentence || (state.error ? "Chưa nhận đủ dữ liệu. Có thể chạy lại hoặc mở kết quả đã lưu."
    : state.mode === "asserts" ? "Đang lấy phát biểu từ assert…" : "Đang chờ LLM sinh phát biểu…");
  const ids = [...state.model.claims.keys()];
  const selector = el("claim-selector");
  if ([...selector.options].map(o => o.value).join("\n") !== ids.join("\n")) selector.replaceChildren(...ids.map((id, i) => {
    const option = element("option", "Phát biểu " + (i + 1)); option.value = id; return option;
  }));
  selector.value = state.selected || ""; selector.disabled = !ids.length || !matching;
  el("claim-position").textContent = ids.length ? `${ids.indexOf(state.selected) + 1}/${ids.length}` : "Chưa có phát biểu";
  el("pipeline-stages").replaceChildren(...G.stages.map((name, i) => {
    const item = element("li", ""); item.dataset.status = i < state.step ? "past" : i === state.step ? "current" : "future";
    item.append(element("span", `${i + 1}. ${name}`));
    if (i === state.step) item.setAttribute("aria-current", "step");
    return item;
  }));
  const key = `${state.token}:${state.view}:${state.selected}:${state.step}`;
  if (key !== state.animationKey) {
    el("step-explanation").classList.remove("stage-enter"); void el("step-explanation").offsetWidth;
    el("step-explanation").classList.add("stage-enter"); state.animationKey = key;
  }
  const content = el("stage-content"); content.replaceChildren(); el("query-results").replaceChildren();
  el("query-details").hidden = true; el("trace-controls").hidden = true;
  el("step-title").textContent = `${state.step + 1}/5 · ${G.stages[state.step]}`;
  let description = "";
  if (!matching) description = "Mã đã thay đổi. Chạy một mẫu được duyệt để có dữ liệu mới.";
  else if (!model || !G.ready(model, state.step, state.mode === "saved")) {
    description = state.error || "Đang chờ dữ liệu của bước này…";
    if (!model) for (const event of state.model.global.values()) {
      const node = line((event.data?.label || event.stage) + " · " + (labels[event.status] || event.status), "global-progress " + event.status); content.append(node);
    }
  } else if (state.step === 0) description = state.mode === "asserts" ? "Phát biểu lấy trực tiếp từ assert; không gọi LLM. Bấm Tiếp để xem biểu thức và neo mã."
    : "Đây là câu đang xét. Bấm Tiếp để xem cách câu được biểu diễn và gắn vào mã; kết luận chưa được công bố.";
  else if (state.step === 1) {
    description = model.anchor?.node_id ? `Điểm neo: dòng ${model.anchor.line}, quan sát trạng thái trước khi thực thi dòng này.`
      : !model.final ? "LLM đã sinh phát biểu; đang đối chiếu ngữ nghĩa và chuẩn bị điểm neo. Chưa có kết luận kiểm chứng."
      : "Chưa có điểm neo hợp lệ; xem lý do được ghi nhận ở bước Kết luận.";
    if (visible.expression) content.append(element("code", visible.expression, "predicate"));
  } else if (state.step === 2) { description = "Các sự kiện chạy/xong của cùng truy vấn được cập nhật trong một hàng."; renderQueries(model); }
  else if (state.step === 3) {
    if (frame) {
      description = traceText(frame); content.append(line("Một frame CPython tại một thời điểm. Bảng biến là trạng thái TRƯỚC dòng tô sáng.", "evidence-note"));
      appendBinding(content, "Đầu vào", model.trace.inputs || model.final?.witness?.inputs, "Hàm không có tham số.");
      el("trace-controls").hidden = false;
    } else description = model.trace?.note || (model.final?.verdict === "UNREACHABLE" ? "Không có lượt chạy tới điểm neo; không phát trace giả."
      : model.final?.verdict === "VERIFIED" ? "Không có trace phản ví dụ. Căn cứ chứng minh được trình bày ở bước Kết luận."
      : "Không có trace khớp đã xác nhận. Bấm Tiếp để đọc bằng chứng cuối và giới hạn của kết quả.");
    if (model.trace?.truncated) content.append(line("Trace bị giới hạn 150 frame / 128 KiB; không nối tắt đoạn bị cắt.", "evidence-note"));
  } else description = model.final ? "Kết luận cuối cho phát biểu đang xét, sau các bước kiểm tra bổ sung đã thực hiện." : "Đang chờ kết luận cuối…";
  if (state.busy && model) {
    const running = [...state.model.global.values()].filter(e => e.status === "running").at(-1);
    if (running) content.append(line((running.data?.label || running.stage) + " · Đang xử lý", "global-progress running"));
  }
  el("step-description").textContent = description;
  el("details").hidden = !model?.final || !(results || state.step === 4);
  if (!el("details").hidden) renderConclusion(model.final); else el("evidence").replaceChildren();
  if (results) renderResults(); else { el("claims").replaceChildren(); el("summary").replaceChildren(); }
  renderTechnical(model, visible);
  renderEditor(visible, frame);
  // No final witness leaks back into earlier presentation steps.
  renderVariables(results || state.step === 4 ? model?.final : null, frame);
  el("empty").hidden = !results || Boolean(state.model.claims.size);
  el("empty").textContent = state.error || "Chưa nhận được phát biểu để tổng kết.";
  el("session-source").textContent = origins[state.mode];
  el("provenance").textContent = state.result?.provenance || (state.mode === "live" ? "MiniCPM trực tiếp; judge đơn, không dùng bỏ phiếu 2/3." : "Assert lấy từ mã; không gọi LLM.");
  renderLiveStatus();
  el("live-status").classList.toggle("error", Boolean(state.error));
  el("step-position").textContent = `Giai đoạn ${state.step + 1}/5`;
  el("previous-step").disabled = state.step === 0 || !matching;
  el("next-step").disabled = state.step === 4 || !matching;
  el("first-step").disabled = !matching;
  el("play-pause").disabled = !matching || !model;
  el("play-pause").textContent = state.playing ? "Ⅱ Dừng các bước" : "▶ Phát các bước";
  el("play-pause").setAttribute("aria-pressed", String(state.playing));
  el("trace-play").textContent = state.tracePlaying ? "Ⅱ Dừng trace" : "▶ Phát trace";
  el("trace-play").setAttribute("aria-pressed", String(state.tracePlaying));
  el("trace-position").textContent = `Frame ${state.frame + 1}/${frames.length}`;
  el("trace-previous").disabled = state.frame === 0;
  el("trace-next").disabled = state.frame >= frames.length - 1;
  el("restore-sample").hidden = state.mode === "saved" || samples.value === "";
  el("editor-message").textContent = editor.value.trimEnd().split("\n").length + " dòng";
  renderLog();
}
function renderLiveStatus() {
  const elapsed = state.startedAt ? Math.floor((Date.now() - state.startedAt) / 1000) : 0;
  const running = [...state.model.global.values()].filter(e => e.status === "running").at(-1);
  el("live-status").textContent = state.error || (state.busy
    ? `${running?.data?.label || "Máy chủ đang xử lý"} · ${elapsed}s` + (elapsed >= 30 ? " · API đang chậm; có thể mở kết quả đã lưu để tiếp tục demo" : "")
    : state.requestActive ? "Đang xem dự phòng · lượt trước vẫn chạy trên máy chủ"
    : "Đã có dữ liệu · tiếp tục bấm Tiếp để xem");
}
function seekStep(step) {
  stopPlayback(); state.step = Math.max(0, Math.min(step, 4)); state.frame = 0; collapseDetails(); render();
  el("announcement").textContent = G.stages[state.step];
}
function loadSample(index) {
  const sample = state.samples[index]; if (!sample) return;
  resetSession(); state.mode = "saved"; state.source = sample.source; editor.value = sample.source; state.result = sample.result;
  el("filename").textContent = sample.id;
  for (const event of sample.result.events || []) receive(event, false);
  state.model = G.build(state.events); setBusy(false); render();
}
async function runAnalysis() {
  if (state.requestActive || state.busy || analyze.disabled) return;
  const source = editor.value; resetSession(); state.source = source; state.mode = mode.value;
  const token = state.token; state.requestActive = true; state.startedAt = Date.now(); setBusy(true); render();
  const abort = new AbortController();
  const deadlineTimer = setTimeout(() => abort.abort(), 260000);
  const statusTimer = setInterval(() => { if (token === state.token) renderLiveStatus(); }, 1000);
  try {
    const response = await fetch("/api/analyze", { method: "POST", signal: abort.signal, headers: { "Content-Type": "application/json", Accept: "application/x-ndjson" }, body: JSON.stringify({ source, mode: state.mode }) });
    if (!response.ok) throw new Error((await response.json()).error || "Máy chủ từ chối lượt phân tích.");
    const result = await T.readStream(response.body, event => { if (token === state.token && source === state.source) receive(event); });
    if (token !== state.token) return;
    state.result = result; el("announcement").textContent = "Đã có kết quả; vị trí trình bày giữ nguyên.";
  } catch (error) { if (token === state.token) {
    state.error = error.name === "AbortError" ? "Kết nối đã quá thời gian chờ. Hãy chạy lại hoặc mở kết quả đã lưu." : error.message;
    if (!state.model.error) receive({ schema_version: 1, run_id: state.runId || `transport-${token}`,
      seq: Math.max(0, ...state.events.map(e => e.seq)) + 1, type: "error", stage: "connection",
      status: "failed", error: state.error, data: { label: state.error } }, false);
    el("announcement").textContent = state.error;
  } }
  finally { clearTimeout(deadlineTimer); clearInterval(statusTimer); state.requestActive = false; setBusy(false); render(); }
}
let playTimer, traceTimer;
function scheduleSteps() {
  clearTimeout(playTimer); if (!state.playing) return;
  playTimer = setTimeout(() => {
    if (!state.playing) return;
    const claim = selectedModel();
    // Evidence is a deliberate stop; the presenter plays trace separately and
    // explicitly presses Next to publish the final verdict.
    if (state.step >= 3) { state.playing = false; render(); return; }
    if (G.ready(claim, state.step + 1, state.mode === "saved")) { state.step++; state.frame = 0; collapseDetails(); }
    else if (!state.busy) state.playing = false;
    render(); scheduleSteps();
  }, Number(el("playback-speed").value) * 2);
}
function scheduleTrace() {
  clearTimeout(traceTimer); if (!state.tracePlaying) return;
  traceTimer = setTimeout(() => {
    if (!state.tracePlaying) return;
    const frames = G.frames(selectedModel());
    if (state.frame < frames.length - 1) state.frame++;
    if (state.frame >= frames.length - 1) state.tracePlaying = false;
    render(); scheduleTrace();
  }, Number(el("playback-speed").value));
}
el("first-step").addEventListener("click", () => seekStep(0));
el("previous-step").addEventListener("click", () => seekStep(state.step - 1));
el("next-step").addEventListener("click", () => seekStep(state.step + 1));
el("play-pause").addEventListener("click", () => { state.tracePlaying = false; state.playing = !state.playing; if (state.playing && state.step >= 3) { state.step = 0; state.frame = 0; } render(); scheduleSteps(); });
el("trace-play").addEventListener("click", () => { state.playing = false; state.tracePlaying = !state.tracePlaying; if (state.tracePlaying && state.frame === G.frames(selectedModel()).length - 1) state.frame = 0; render(); scheduleTrace(); });
for (const [id, delta] of [["trace-previous", -1], ["trace-next", 1]]) el(id).addEventListener("click", () => { stopPlayback(); state.frame = Math.max(0, Math.min(state.frame + delta, G.frames(selectedModel()).length - 1)); render(); });
el("playback-speed").addEventListener("change", () => { scheduleSteps(); scheduleTrace(); });
el("all-results").addEventListener("click", () => { stopPlayback(); state.view = "results"; collapseDetails(); render(); });
el("guided-view").addEventListener("click", () => { state.view = "guided"; seekStep(0); });
el("claim-selector").addEventListener("change", () => { state.selected = el("claim-selector").value; state.lastVariables = {}; seekStep(0); });
el("raw-log").addEventListener("toggle", renderLog);
editor.addEventListener("scroll", syncScroll);
editor.addEventListener("input", () => { stopPlayback(); state.error = ""; const i = state.samples.findIndex(s => s.source === editor.value); samples.value = i < 0 ? "" : String(i); render(); });
editor.addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); runAnalysis(); } });
samples.addEventListener("change", () => loadSample(Number(samples.value)));
el("restore-sample").addEventListener("click", () => loadSample(Number(samples.value)));
analyze.addEventListener("click", runAnalysis);
async function initialize() {
  try {
    const response = await fetch("/api/demo"); if (!response.ok) throw new Error("Không tải được hồ sơ mẫu.");
    const data = await response.json(); state.samples = data.samples; state.liveAvailable = data.live_available;
    const custom = element("option", "Mã đang chỉnh sửa"); custom.value = ""; custom.disabled = true;
    samples.replaceChildren(custom, ...data.samples.map((s, i) => { const option = element("option", s.title); option.value = i; return option; }));
    samples.value = "0"; mode.querySelector('[value="live"]').disabled = !data.live_available;
    mode.value = data.live_available ? "live" : "asserts"; setBusy(false); loadSample(0);
  } catch (error) { state.error = error.message; render(); }
}
initialize();
