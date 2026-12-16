"use strict";

const el = (id) => document.getElementById(id);
const editor = el("editor");
const samples = el("samples");
const mode = el("mode");
const analyze = el("analyze");
const statusInfo = {
  VERIFIED: { label: "Đã chứng minh", tone: "pass" },
  COUNTEREXAMPLE: { label: "Có phản ví dụ", tone: "fail" },
  UNDECIDED: { label: "Chưa kết luận", tone: "pending" },
  UNREACHABLE: { label: "Không khả đạt", tone: "unreachable" },
};
const originLabels = {
  saved: "Kết quả đã lưu",
  live: "Phân tích trực tiếp",
  asserts: "Kiểm chứng assert",
};
const state = {
  samples: [], source: "", result: null, selected: null, busy: false, error: "", liveAvailable: false,
};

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

function visibleResult() {
  return !state.busy && !state.error && editor.value === state.source ? state.result : null;
}

function claimLines(claim) {
  if (claim.anchor_lines.length) return claim.anchor_lines;
  return claim.proposed_line == null ? [] : [claim.proposed_line];
}

function renderEditor({ jump = false } = {}) {
  const code = document.createDocumentFragment();
  const gutter = document.createDocumentFragment();
  const claims = visibleResult()?.claims ?? [];
  const selected = claims.find((claim) => claim.id === state.selected);
  const selectedLines = selected ? claimLines(selected) : [];
  const marked = new Set(claims.flatMap(claimLines));
  editor.value.split("\n").forEach((line, index) => {
    const number = index + 1;
    const display = element("div", "", "code-line");
    const lineNumber = element("span", number, "line-number");
    if (marked.has(number)) lineNumber.dataset.claims = "";
    if (selectedLines.includes(number)) {
      const tone = statusInfo[selected.verdict].tone;
      display.classList.add("active", tone);
      lineNumber.classList.add("active", tone);
      if (!selected.anchor_lines.length) display.classList.add("proposed");
      display.dataset.line = number;
    }
    highlightSyntax(line, display);
    code.append(display);
    gutter.append(lineNumber);
  });
  el("code-lines").replaceChildren(code);
  el("gutter-lines").replaceChildren(gutter);
  if (jump && selectedLines.length) {
    const row = parseFloat(getComputedStyle(editor).lineHeight);
    const top = 17 + (selectedLines[0] - 1) * row;
    if (top < editor.scrollTop || top + row > editor.scrollTop + editor.clientHeight) {
      editor.scrollTop = Math.max(0, top - row * 2);
    }
    editor.scrollLeft = 0;
  }
  syncScroll();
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

function selectClaim(claim, result, { jump = true } = {}) {
  state.selected = claim?.id ?? null;
  for (const button of el("claims").children) {
    button.setAttribute("aria-pressed", String(button.dataset.id === state.selected));
  }
  el("technical").open = false;
  renderDetails(claim, result);
  renderEditor({ jump });
  if (claim && jump) {
    const line = claimLines(claim)[0];
    el("announcement").textContent = statusInfo[claim.verdict].label + (line ? " · Dòng " + line : "");
  }
}

function renderResults({ jump = false } = {}) {
  const result = visibleResult();
  const claims = el("claims");
  const summary = el("summary");
  const origin = el("origin");
  const empty = el("empty");
  origin.hidden = !result;
  el("restore-sample").hidden = state.busy || result?.mode === "saved" || samples.value === "";
  if (result) {
    const elapsed = result.elapsed_seconds;
    origin.textContent = originLabels[result.mode] + (elapsed == null ? "" : " · " + elapsed + " s");
  }
  claims.replaceChildren();
  summary.replaceChildren();
  empty.hidden = state.busy || Boolean(result?.claims.length);
  empty.classList.toggle("error", Boolean(state.error));
  if (!empty.hidden) {
    empty.textContent = state.error || (result ? (state.liveAvailable
        ? "Chưa có câu lệnh assert. Thêm assert hoặc chọn chế độ LLM + Z3."
        : "Chưa có câu lệnh assert. Thêm assert để kiểm chứng.")
        : "Mã nguồn đã thay đổi. Bấm Phân tích code để cập nhật kết quả.");
  }
  const counts = new Map(Object.keys(statusInfo).map((key) => [key, 0]));
  for (const claim of result?.claims ?? []) {
    const info = statusInfo[claim.verdict];
    counts.set(claim.verdict, counts.get(claim.verdict) + 1);
    const button = element("button", "", "claim");
    button.type = "button";
    button.dataset.id = claim.id;
    const meta = element("span", "", "claim-meta");
    const lines = claimLines(claim);
    const location = !lines.length ? "Chưa có điểm neo"
      : (claim.anchor_lines.length ? "Dòng " : "Dòng đề xuất ") + lines.join(", ");
    meta.append(element("span", info.label, "badge " + info.tone), element("span", location, "location"));
    button.append(meta, element("span", claim.sentence, "claim-text"));
    button.addEventListener("click", () => selectClaim(claim, result));
    claims.append(button);
  }
  for (const [verdict, count] of counts) {
    if (count) summary.append(element("span", count + " " + statusInfo[verdict].label.toLowerCase(), statusInfo[verdict].tone));
  }
  const selected = result?.claims.find((claim) => claim.id === state.selected)
    ?? result?.claims.find((claim) => claim.verdict === "COUNTEREXAMPLE")
    ?? result?.claims[0];
  selectClaim(selected, result, { jump });
  el("editor-message").textContent = !state.error && !state.busy && editor.value !== state.source
    ? "Mã chưa được phân tích" : editor.value.trimEnd().split("\n").length + " dòng";
  const [lower, upper] = result?.domain ?? [-12, 12];
  el("domain").textContent = "Số nguyên: [" + String(lower).replace("-", "−") + ", " + upper + "]";
}

function loadSample(index) {
  const sample = state.samples[index];
  if (!sample) return;
  state.source = sample.source;
  state.result = sample.result;
  state.selected = null;
  state.error = "";
  editor.value = state.source;
  editor.scrollTop = 0;
  editor.scrollLeft = 0;
  el("filename").textContent = sample.id;
  renderResults();
}

async function request(path, options) {
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Không kết nối được máy chủ phân tích.");
  return payload;
}

function setBusy(busy) {
  state.busy = busy;
  analyze.disabled = mode.disabled = samples.disabled = editor.readOnly = busy;
  el("button-label").textContent = busy ? "Đang phân tích…" : "Phân tích code";
  el("results-title").closest("section").setAttribute("aria-busy", String(busy));
}

function showProgress(event) {
  if (event.step) {
    el("steps").append(element("li", event.step));
    el("announcement").textContent = event.step;
  }
  if (event.sentences) {
    el("preview").replaceChildren(...event.sentences.map((text) => element("li", text)));
  }
  if (event.claim) {
    const item = el("preview").children[Number(event.claim.id) - 1];
    const info = statusInfo[event.claim.verdict];
    item.prepend(element("span", info.label, "badge " + info.tone));
  }
}

async function streamAnalysis(source) {
  const response = await fetch("/api/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/x-ndjson" },
    body: JSON.stringify({ source, mode: mode.value }),
  });
  if (!response.ok) throw new Error((await response.json()).error);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) throw new Error("Kết nối bị ngắt trước khi nhận đủ kết quả.");
    const lines = (buffer + value).split("\n");
    buffer = lines.pop();
    for (const line of lines) {
      const event = JSON.parse(line);
      if (event.error) throw new Error(event.error);
      if (event.result) return event.result;
      showProgress(event);
    }
  }
}

async function runAnalysis() {
  if (state.busy || analyze.disabled) return;
  const source = editor.value;
  state.error = "";
  setBusy(true);
  renderResults();
  el("steps").replaceChildren();
  el("preview").replaceChildren();
  el("progress").hidden = false;
  const start = performance.now();
  el("elapsed").textContent = "0 s";
  const timer = setInterval(() => {
    el("elapsed").textContent = Math.floor((performance.now() - start) / 1000) + " s";
  }, 1000);
  try {
    state.result = await streamAnalysis(source);
    state.source = source;
    state.selected = null;
    el("announcement").textContent = "Đã phân tích " + state.result.claims.length + " claim.";
  } catch (error) {
    state.error = error.message;
    el("announcement").textContent = state.error;
  } finally {
    clearInterval(timer);
    el("progress").hidden = true;
    setBusy(false);
    renderResults({ jump: true });
  }
}

editor.addEventListener("scroll", syncScroll);
editor.addEventListener("input", () => {
  state.error = "";
  const matchingSample = state.samples.findIndex((sample) => sample.source === editor.value);
  samples.value = matchingSample < 0 ? "" : String(matchingSample);
  el("filename").textContent = matchingSample < 0 ? "editor.py" : state.samples[matchingSample].id;
  renderResults();
});
editor.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
    event.preventDefault();
    runAnalysis();
  }
});
samples.addEventListener("change", () => loadSample(Number(samples.value)));
el("restore-sample").addEventListener("click", () => loadSample(Number(samples.value)));
analyze.addEventListener("click", runAnalysis);

async function initialize() {
  try {
    const data = await request("/api/demo");
    state.samples = data.samples;
    state.liveAvailable = data.live_available;
    const custom = element("option", "Mã đang chỉnh sửa");
    custom.disabled = true;
    custom.value = "";
    const options = state.samples.map((sample, index) => {
      const option = element("option", sample.title);
      option.value = index;
      return option;
    });
    samples.replaceChildren(custom, ...options);
    samples.value = "0";
    const live = mode.querySelector('[value="live"]');
    live.disabled = !data.live_available;
    if (!data.live_available) live.textContent += " (cần API)";
    mode.value = data.live_available ? "live" : "asserts";
    setBusy(false);
    loadSample(0);
  } catch (error) {
    state.error = error.message;
    el("results-title").closest("section").setAttribute("aria-busy", "false");
    renderResults();
  }
}

initialize();
