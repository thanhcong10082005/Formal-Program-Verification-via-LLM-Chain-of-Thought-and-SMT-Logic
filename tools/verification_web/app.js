"use strict";
const el = id => document.getElementById(id);
const editor = el("editor"), samples = el("samples"), mode = el("mode"), analyze = el("analyze");
const T = VerificationTimeline;
const statusInfo = {
  VERIFIED: { label: "Đã chứng minh", tone: "pass" }, COUNTEREXAMPLE: { label: "Có phản ví dụ", tone: "fail" },
  UNDECIDED: { label: "Chưa kết luận", tone: "pending" }, UNREACHABLE: { label: "Không khả đạt", tone: "unreachable" },
  PENDING: { label: "Đang kiểm tra", tone: "pending" },
};
const origins = { saved: "Hồ sơ đã lưu", live: "LLM + Z3 trực tiếp", asserts: "Assert + Z3 trực tiếp" };
const labels = {
  running: "Đang xử lý", completed: "Đã xử lý", skipped: "Bỏ qua", failed: "Chưa hoàn tất",
  prepare: "Chuẩn bị", claims: "Tạo phát biểu", anchor: "Gắn vào mã", verify: "Kiểm tra", conclusion: "Bằng chứng và kết luận",
  reachability: "Q1 · Điểm neo có thể tới được?", validity: "Q2 · Có trạng thái vi phạm?",
  invariant: "Kiểm chứng bất biến quy nạp", loop_proof: "Điểm đích vòng lặp · Spacer / bất biến",
  replay: "Chạy lại phản ví dụ bằng CPython", concrete_search: "Tìm vi phạm bổ sung bằng chạy cụ thể",
  trace: "Thu trace CPython", evidence: "Bằng chứng thực thi",
};
const state = { samples: [], source: "", result: null, selected: null, busy: false, requestActive: false, error: "", liveAvailable: false,
  events: [], seen: new Set(), runId: null, playhead: -1, playing: false, follow: true, token: 0, code: null,
  mode: "saved", claimNodes: new Map(), lastVariables: {} };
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

function renderDetails(claim, result) {
  const target = el("details");
  target.hidden = !claim;
  if (!claim) return;
  const evidence = el("evidence");
  const technical = el("technical-fields");
  evidence.replaceChildren();
  technical.replaceChildren();
  if (claim.expression) evidence.append(element("code", claim.expression, "predicate"));

  if (claim.witness) {
    appendBinding(evidence, "Đầu vào", claim.witness.inputs, "Hàm không có tham số.");
    appendBinding(evidence, "Trạng thái tại dòng kiểm chứng", claim.witness.state, "Không có biến.");
    const caption = claim.witness.method === "replay"
      ? "CPython đã tái hiện vi phạm."
      : "Vi phạm được ghi nhận khi chạy Python với đầu vào này.";
    const visit = claim.witness.visit;
    evidence.append(element("p", caption + (visit > 0 ? " Lần đi qua điểm neo: " + visit + "." : ""), "evidence-note"));
  } else if (claim.verdict === "VERIFIED") {
    evidence.append(element("p", "Z3 chứng minh biểu thức đúng tại điểm neo trong miền đầu vào đã xét.", "evidence-note"));
  } else if (claim.verdict === "UNREACHABLE" || claim.solver_status === "UNREACHABLE") {
    evidence.append(element("p", "Z3 xác định không thể tới điểm neo trong miền đã xét.", "evidence-note"));
  } else if (claim.aligned === false) {
    evidence.append(element("p", "Bản dịch chưa qua bước đối chiếu ngữ nghĩa.", "evidence-note"));
  } else if (!claim.anchor_lines.length) {
    evidence.append(element("p", "Claim chưa được gắn vào một nút AST hợp lệ.", "evidence-note"));
  } else {
    evidence.append(element("p", "Chưa có chứng minh hoặc phản ví dụ đã xác nhận.", "evidence-note"));
  }

  function field(name, value) {
    if (value) technical.append(element("dt", name), element("dd", value));
  }
  field("Điểm neo AST", claim.node_ids.join(", "));
  field("Đối chiếu nghĩa", claim.aligned === true ? "Đạt" : claim.aligned === false ? "Chưa đạt" : "");
  field("Ghi chú đối chiếu", claim.alignment_reason);
  field("Trạng thái solver", claim.solver_status);
  field("Lý do", claim.unsupported_reason || claim.reason);
  field("Mô hình", result.model);
  el("technical").hidden = !technical.childElementCount;
}


function claimLines(claim) { return claim.anchor_lines?.length ? claim.anchor_lines : claim.proposed_line == null ? [] : [claim.proposed_line]; }
function setBusy(busy) {
  state.busy = busy; analyze.disabled = busy || state.requestActive;
  mode.disabled = editor.readOnly = busy; samples.disabled = false;
  el("results-title").closest("section").setAttribute("aria-busy", String(busy));
}
function resetSession() {
  state.token++; state.events = []; state.seen = new Set(); state.runId = null; state.playhead = -1;
  state.playing = false; state.follow = true; state.selected = null; state.result = null; state.error = "";
  state.claimNodes.clear(); el("claims").replaceChildren(); el("event-history").replaceChildren(); state.lastVariables = {};
}
function eventText(e) {
  if (!e) return "Chọn một bước để xem diễn giải.";
  const d = e.data || {};
  if (e.type === "trace_frame") {
    const operators = { Eq: "=", NotEq: "≠", Lt: "<", LtE: "≤", Gt: ">", GtE: "≥" }, c = d.comparison;
    return `CPython · Trước dòng ${d.line} · lần ghé ${d.visit}`
      + (c ? ` · ${c.left} ${operators[c.operator] || c.operator} ${c.right}` : "")
      + (d.predicate_result == null ? "" : d.predicate_result ? " → Đúng" : " → SAI tại điểm neo");
  }
  if (e.type === "claim_final") return statusInfo[d.verdict].label + " · " + d.sentence;
  if (e.type === "backend_result") return "Kết quả backend ban đầu: " + d.solver_status + ". " + (d.reason || "");
  if (e.type === "claim_candidate") return "Phát biểu: " + (d.sentence || d.expression);
  if (e.type === "anchor") return d.node_id ? "Neo vào dòng " + d.line + " · " + d.node_id : "Không có điểm neo hợp lệ.";
  if (e.type === "sentences") return "LLM đã trả " + (d.sentences || []).length + " phát biểu; chờ đối chiếu và kiểm chứng.";
  if (e.type === "result") return "Đã hoàn tất. Chọn phát biểu hoặc xem lại từng bước.";
  if (e.type === "trace") return d.note;
  return (d.label || labels[e.stage] || e.step || e.stage) + " · " + (labels[e.status] || e.status)
    + (d.solver_status ? " · " + d.solver_status : "") + (d.reason ? ". " + d.reason : "")
    + (d.violation_found != null ? (d.violation_found ? " · Tìm thấy vi phạm" : " · Không tìm thấy vi phạm trong các đầu vào đã thử") : "")
    + (d.confirmed != null ? (d.confirmed ? " · Đã tái hiện vi phạm" : " · Chưa tái hiện vi phạm") : "") + (d.verdict ? " · " + d.verdict : "");
}
function receive(event) {
  if (!T.accept(event, state.seen, state.runId)) return;
  state.runId ||= event.run_id;
  for (const e of T.expand(event)) {
    state.events.push(e); const index = state.events.length - 1, li = element("li", "");
    li.className = "event-item";
    li.dataset.status = e.status;
    const button = element("button", "", "event-button"); button.type = "button";
    const marker = element("span", String(index + 1), "event-marker"); marker.setAttribute("aria-hidden", "true");
    const content = element("span", "", "event-content");
    const meta = element("span", "", "event-meta");
    const stage = element("span", labels[e.stage] || "Tạo và đối chiếu phát biểu", "event-stage");
    const status = element("span", labels[e.status] || e.status, "event-status");
    const icon = element("span", e.status === "running" ? "" : e.status === "skipped" ? "↷" : e.status === "failed" ? "!" : "✓", "event-status-icon");
    icon.setAttribute("aria-hidden", "true"); status.prepend(icon);
    meta.append(stage, status);
    content.append(meta, element("span", eventText(e), "event-description"));
    const time = element("span", Number.isFinite(e.elapsed_ms) ? (e.elapsed_ms / 1000).toFixed(1) + " s" : "—", "event-time");
    button.append(marker, content, time);
    button.addEventListener("click", () => seek(index)); li.append(button); el("event-history").append(li);
  }
  if (state.follow) state.playhead = state.events.length - 1;
  render();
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
function renderClaims(view) {
  for (const [id, node] of state.claimNodes) if (!view.claims.has(id)) { node.remove(); state.claimNodes.delete(id); }
  for (const [id, claim] of view.claims) {
    let button = state.claimNodes.get(id);
    if (!button) {
      button = element("button", "", "claim"); button.type = "button"; button.dataset.id = id;
      const meta = element("span", "", "claim-meta"); meta.append(element("span", "", "badge"), element("span", "", "location"));
      button.append(meta, element("span", "", "claim-text"));
      button.addEventListener("click", () => {
        const index = state.events.findLastIndex(e => String(e.claim_id) === id && e.type === "claim_final");
        if (index >= 0) seek(index, id); else { state.selected = id; state.manualSelection = true; render(); }
      });
      state.claimNodes.set(id, button); el("claims").append(button);
    }
    const info = statusInfo[claim.verdict]; button.firstChild.firstChild.textContent = info.label;
    button.firstChild.firstChild.className = "badge " + info.tone;
    button.firstChild.lastChild.textContent = claimLines(claim).length ? "Dòng " + claimLines(claim).join(", ") : "Chưa có điểm neo";
    button.lastChild.textContent = claim.sentence || claim.expression;
    button.setAttribute("aria-pressed", String(id === state.selected));
  }
}
function render() {
  const matching = editor.value === state.source, view = T.reduce(matching ? state.events : [], matching ? state.playhead : -1);
  if (!view.claims.has(state.selected)) state.selected = view.active || view.claims.keys().next().value;
  if (view.current?.claim_id != null && !state.manualSelection) state.selected = String(view.current.claim_id);
  const claim = view.claims.get(String(state.selected));
  for (const [index, item] of [...el("event-history").children].entries()) {
    const current = matching && index === state.playhead;
    const wasCurrent = item.classList.contains("current");
    item.classList.toggle("current", current);
    item.classList.toggle("future", !matching || index > state.playhead);
    item.classList.toggle("past", matching && index < state.playhead);
    item.firstChild.setAttribute("aria-current", current ? "step" : "false");
    if (current && !wasCurrent) {
      item.classList.remove("event-arrived");
      void item.offsetWidth;
      item.classList.add("event-arrived");
    }
  }
  el("event-count").textContent = state.events.length + " bước";
  renderClaims(view); renderDetails(claim, state.result || {}); renderEditor(claim, view.frame); renderVariables(claim, view.frame);
  for (const item of el("pipeline-stages").children) {
    const status = view.stages[item.dataset.stage]; item.dataset.status = status || "pending";
    item.classList.toggle("current", Boolean(view.current) && item.dataset.stage === T.group(view.current.stage));
    item.querySelector("small").textContent = status ? labels[status] : state.mode === "saved" && item.dataset.stage === "verify" ? "Không có lịch sử" : "Chưa có dữ liệu";
  }
  el("step-title").textContent = view.current?.type === "trace_frame" ? "Phát lại CPython · trước dòng" : labels[view.current?.stage] || "Từng bước kiểm chứng";
  el("step-description").textContent = eventText(view.current);
  el("query-results").replaceChildren(...[...view.queries.values()].filter(e => String(e.claim_id) === String(state.selected)).map(e => {
    const d = e.data, suffix = e.stage === "validity" && d.solver_status === "UNSAT" ? " · Đường này không có vi phạm; chờ kết luận tổng hợp."
      : e.stage === "validity" && d.solver_status === "SAT" ? " · Có ứng viên vi phạm; cần xác nhận Python."
      : e.stage === "reachability" && d.solver_status === "SAT" ? " · Đường này tới được điểm neo." : "";
    return element("p", "Lần " + e.attempt + " · " + e.path_id + " · " + eventText(e) + suffix, "query " + e.status);
  }));
  el("provenance").textContent = state.result?.provenance || (state.mode === "live" ? "MiniCPM trực tiếp; judge đơn, không dùng bỏ phiếu 2/3." : "Assert lấy từ mã Python; không gọi LLM.");
  el("session-source").textContent = origins[state.mode];
  el("live-status").textContent = state.busy ? "Máy chủ đang chạy · " + eventText(state.events.at(-1))
    : state.error || (state.requestActive ? "Đang xem hồ sơ dự phòng · lượt trước vẫn đang chạy ở máy chủ" : "Đã nhận xong dữ liệu");
  el("live-status").classList.toggle("error", Boolean(state.error));
  el("step-position").textContent = `Bước ${Math.max(0, state.playhead + 1)} / ${state.events.length}` + (state.follow ? " · Theo dõi mới nhất" : " · Xem lại");
  el("play-pause").textContent = state.playing ? "Ⅱ Dừng" : "▶ Phát"; el("play-pause").setAttribute("aria-pressed", String(state.playing));
  el("previous-step").disabled = state.playhead <= 0 || !matching;
  el("next-step").disabled = state.playhead >= state.events.length - 1 || !matching;
  el("first-step").disabled = el("play-pause").disabled = el("last-step").disabled = !state.events.length || !matching;
  const counts = {}; for (const c of view.claims.values()) counts[c.verdict] = (counts[c.verdict] || 0) + 1;
  el("summary").replaceChildren(...Object.entries(counts).map(([v, n]) => element("span", n + " " + statusInfo[v].label.toLowerCase(), statusInfo[v].tone)));
  el("empty").hidden = Boolean(view.claims.size);
  el("empty").textContent = state.error || (!matching ? "Mã đã thay đổi. Chạy lại trên mẫu được duyệt để nhận bằng chứng mới." : "Chọn Tiếp để theo dõi phát biểu và điểm neo.");
  el("restore-sample").hidden = state.mode === "saved" || samples.value === "";
  el("editor-message").textContent = editor.value.trimEnd().split("\n").length + " dòng"; el("progress").hidden = true;
}
function seek(index, selected = null) {
  state.playhead = Math.max(0, Math.min(index, state.events.length - 1)); state.follow = false; state.playing = false;
  state.selected = selected; state.manualSelection = Boolean(selected); render(); el("announcement").textContent = eventText(state.events[state.playhead]);
}
function loadSample(index) {
  const sample = state.samples[index]; if (!sample) return;
  resetSession(); state.mode = "saved"; state.source = sample.source; editor.value = sample.source; state.result = sample.result; el("filename").textContent = sample.id;
  for (const event of sample.result.events || []) receive(event);
  receive({ schema_version: 1, run_id: state.runId, seq: (sample.result.events?.at(-1)?.seq || 0) + 1, type: "result", stage: "conclusion", status: "completed", data: {} });
  state.selected = sample.result.claims.find(c => c.verdict === "COUNTEREXAMPLE")?.id; state.manualSelection = true; setBusy(false); render();
}
async function runAnalysis() {
  if (state.requestActive || state.busy || analyze.disabled) return;
  const source = editor.value; resetSession(); state.manualSelection = false; state.source = source; state.mode = mode.value;
  const token = state.token; state.requestActive = true; setBusy(true); render();
  try {
    const response = await fetch("/api/analyze", { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/x-ndjson" }, body: JSON.stringify({ source, mode: state.mode }) });
    if (!response.ok) throw new Error((await response.json()).error || "Máy chủ từ chối lượt phân tích.");
    const result = await T.readStream(response.body, e => { if (token === state.token && source === state.source) receive(e); });
    if (token !== state.token) return; state.result = result; el("announcement").textContent = "Đã hoàn tất " + result.claims.length + " phát biểu.";
  } catch (error) { if (token === state.token) { state.error = error.message; el("announcement").textContent = state.error; } }
  finally { state.requestActive = false; setBusy(false); render(); }
}
el("first-step").addEventListener("click", () => seek(0));
el("previous-step").addEventListener("click", () => seek(state.playhead - 1));
el("next-step").addEventListener("click", () => seek(state.playhead + 1));
el("last-step").addEventListener("click", () => { state.playing = false; state.follow = true; state.manualSelection = false; state.playhead = state.events.length - 1; render(); });
let playbackTimer;
function schedulePlayback() {
  clearTimeout(playbackTimer); if (!state.playing) return;
  playbackTimer = setTimeout(() => {
    if (!state.playing) return;
    if (state.playhead < state.events.length - 1) { state.playhead++; state.manualSelection = false; render(); }
    else if (!state.busy) { state.playing = false; render(); }
    schedulePlayback();
  }, Number(el("playback-speed").value));
}
el("play-pause").addEventListener("click", () => {
  state.playing = !state.playing; state.follow = false; state.manualSelection = false;
  if (state.playing && state.playhead === state.events.length - 1 && !state.busy) state.playhead = 0;
  render(); schedulePlayback();
});
el("playback-speed").addEventListener("change", schedulePlayback);
editor.addEventListener("scroll", syncScroll);
editor.addEventListener("input", () => { state.playing = false; state.error = ""; const i = state.samples.findIndex(s => s.source === editor.value); samples.value = i < 0 ? "" : String(i); render(); });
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
