"use strict";
// Pure replay state. Receiving events and moving the playhead are independent.
const VerificationTimeline = (() => {
  const groups = ["prepare", "claims", "anchor", "verify", "conclusion"];
  function group(stage) {
    if (groups.includes(stage)) return stage;
    return ["reachability", "validity", "invariant", "loop_proof", "replay", "concrete_search"].includes(stage)
      ? "verify" : ["trace", "evidence"].includes(stage) ? "conclusion" : "claims";
  }
  function expand(event) {
    return event.type === "trace" ? [event, ...(event.data.frames || []).map(frame => ({
      ...event, type: "trace_frame", data: frame,
    }))] : [event];
  }
  function reduce(events, end) {
    const view = { claims: new Map(), stages: {}, queries: new Map(), frame: null, current: null, final: false };
    for (const event of events.slice(0, end + 1)) {
      view.current = event;
      view.frame = event.type === "trace_frame" ? event.data : null;
      view.stages[group(event.stage)] = event.status;
      const id = event.claim_id == null ? null : String(event.claim_id);
      if (id !== null) view.active = id;
      const claim = view.claims.get(id) || { id, sentence: "", expression: "", verdict: "PENDING", anchor_lines: [], node_ids: [] };
      if (event.type === "claim_candidate") {
        const { sentence, expression, proposed_line } = event.data;
        view.claims.set(id, { ...claim, sentence, expression, proposed_line });
      }
      if (event.type === "anchor") view.claims.set(id, { ...claim,
        anchor_lines: event.data.node_id && event.data.line != null ? [event.data.line] : [],
        node_ids: event.data.node_id ? [event.data.node_id] : [],
        proposed_line: event.data.line,
      });
      if (event.type === "claim_final") view.claims.set(id, { ...event.data, id });
      if (event.type === "trace") view.claims.set(id, { ...claim, trace: event.data,
        witness: event.data.confirmed ? { method: "replay", inputs: event.data.inputs } : null,
      });
      if (event.type === "solver_query") view.queries.set([id, event.attempt, event.path_id, event.stage].join(":"), event);
      if (event.type === "result") view.final = true;
    }
    return view;
  }
  function accept(event, seen, runId) {
    if (event.schema_version !== 1 || (runId && event.run_id !== runId)) return false;
    const key = event.run_id + ":" + event.seq;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  }
  async function readStream(body, receive) {
    const reader = body.getReader(), decoder = new TextDecoder();
    let buffer = "", result;
    function line(value) {
      if (!value.trim()) return;
      const event = JSON.parse(value);
      if (event.error) {
        if (event.schema_version === 1) receive(event);
        throw new Error(event.error);
      }
      if (event.result) result = event.result;
      receive(event);
    }
    try {
      while (true) {
        const { done, value } = await reader.read();
        buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop();
        lines.forEach(line);
        if (result) break;
        if (done) { line(buffer); break; }
      }
      if (!result) throw new Error("Kết nối bị ngắt trước khi nhận đủ kết quả. Nhật ký đã nhận vẫn được giữ lại.");
      return result;
    } finally {
      // A terminal event is enough; do not wait for a proxy to close the socket.
      try { await reader.cancel(); } catch (_) { /* Preserve the actual analysis error. */ }
      reader.releaseLock();
    }
  }
  return { group, expand, reduce, accept, readStream };
})();
if (typeof module !== "undefined") module.exports = VerificationTimeline;
