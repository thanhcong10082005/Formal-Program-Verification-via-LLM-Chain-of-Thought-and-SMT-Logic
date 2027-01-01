"use strict";
// A run may finish in the background; this model never chooses the presenter's step.
const GuidedPresentation = (() => {
  const stages = ["Đầu vào và phát biểu", "Biểu thức và điểm neo", "Kiểm chứng", "Bằng chứng", "Kết luận"];
  function build(events) {
    const claims = new Map(), global = new Map();
    let error = null, complete = false;
    for (const event of events) {
      if (event.type === "sentences") {
        (event.data?.sentences || event.sentences || []).forEach((sentence, index) => {
          const id = String(index + 1);
          if (!claims.has(id)) claims.set(id, { id, candidate: { id, sentence }, anchor: null,
            queries: new Map(), operations: new Map(), trace: null, final: null, backend: null });
        });
      }
      if (event.type === "error") {
        error = event.error || event.data?.label;
        for (const [key, stage] of global) if (stage.status === "running") global.set(key, { ...stage, status: "failed" });
        for (const claim of claims.values()) for (const operations of [claim.queries, claim.operations]) {
          for (const [key, stage] of operations) if (stage.status === "running") operations.set(key, { ...stage, status: "failed" });
        }
      }
      if (event.type === "result") complete = true;
      if (event.claim_id == null) {
        if (event.type === "stage" || event.type === "run_started") global.set(event.stage, event);
        continue;
      }
      const id = String(event.claim_id);
      if (!claims.has(id)) claims.set(id, { id, candidate: null, anchor: null, queries: new Map(), operations: new Map(), trace: null, final: null, backend: null });
      const claim = claims.get(id), data = event.data || {};
      if (event.type === "claim_candidate") claim.candidate = {
        id, sentence: data.sentence || data.expression || "", expression: data.expression,
        proposed_line: data.proposed_line,
      };
      if (event.type === "anchor") claim.anchor = data;
      if (event.type === "solver_query") claim.queries.set([event.attempt, event.path_id, event.stage].join(":"), event);
      if (event.type === "stage") claim.operations.set([event.attempt, event.stage].join(":"), event);
      if (event.type === "backend_result") claim.backend = data;
      if (event.type === "trace") {
        claim.trace = data;
        // Completion is emitted as evidence, while its start is a trace operation.
        // Reconcile the presentation model only; never rewrite the event history.
        const key = [event.attempt, "trace"].join(":"), operation = claim.operations.get(key);
        if (event.status === "completed" && operation?.status === "running") {
          claim.operations.set(key, { ...operation, status: "completed", elapsed_ms: event.elapsed_ms });
        }
      }
      if (event.type === "claim_final") {
        claim.final = { ...data, id };
        claim.candidate ||= { id, sentence: data.sentence, expression: data.expression, proposed_line: data.proposed_line };
        claim.trace ||= data.trace || null;
      }
    }
    return { claims, global, error, complete };
  }
  function ready(claim, step, saved) {
    if (!claim) return step === 0;
    return [Boolean(claim.candidate), Boolean(claim.anchor || claim.final),
      Boolean((saved && claim.final) || claim.queries.size || claim.operations.size || claim.backend || claim.final),
      Boolean(claim.trace || claim.final), Boolean(claim.final)][step];
  }
  function visibleClaim(claim, step) {
    if (!claim) return null;
    if (step === 4 && claim.final) return claim.final;
    const candidate = claim.candidate || {};
    const anchor = claim.anchor || {};
    const lines = anchor.node_id && anchor.line != null ? [anchor.line] : [];
    return { id: claim.id, sentence: candidate.sentence || "Đang chờ phát biểu…",
      expression: step >= 1 ? candidate.expression : null,
      proposed_line: step >= 1 ? candidate.proposed_line : null,
      anchor_lines: step >= 1 ? lines : [], node_ids: step >= 1 && anchor.node_id ? [anchor.node_id] : [],
      verdict: "PENDING", witness: step === 3 ? claim.final?.witness || null : null,
      trace: step === 3 ? claim.trace : null,
    };
  }
  function frames(claim) { return claim?.trace?.confirmed ? claim.trace.frames || [] : []; }
  function querySummary(claim, saved) {
    if (saved) return { kind: "missing", text: "Không lưu lịch sử truy vấn của lượt gốc. Không dựng lại Q1/Q2; xem bằng chứng đã xác nhận ở bước kế tiếp." };
    const queries = [...(claim?.queries.values() || [])];
    if (!queries.length) return { kind: "method", text: claim?.operations.size
      ? "Theo dõi phương pháp kiểm chứng thực tế bên dưới."
      : claim?.final ? "Không có truy vấn Q1/Q2 được ghi cho phát biểu này. Xem lý do ở bước Kết luận."
      : "Đang chờ dữ liệu kiểm chứng của phát biểu này…" };
    const paths = new Set(queries.map(e => `${e.attempt}:${e.path_id}`));
    if (paths.size > 1) return { kind: "multiple", text: `Đang theo dõi ${paths.size} đường/lần dịch. Chi tiết giữ riêng kết quả từng đường; chưa thể suy ra kết luận chung từ một truy vấn.` };
    return { kind: "single", queries };
  }
  return { stages, build, ready, visibleClaim, frames, querySummary };
})();
if (typeof module !== "undefined") module.exports = GuidedPresentation;
