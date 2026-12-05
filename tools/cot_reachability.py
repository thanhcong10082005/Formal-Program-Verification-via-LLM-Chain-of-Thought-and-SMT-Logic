"""Shared input-domain and verdict rules for the reachability experiment."""

REACHABILITY_RULE = (
    "Assume integer inputs in [-12,12]. Each statement refers to the state "
    "immediately before every visit to the specified line, including the final "
    "evaluation of a while guard. Treat asserts as executable code. A correct "
    "description must refer to a line reached by at least one allowed input and "
    "must hold on every visit. It is incorrect if no allowed input reaches the "
    "line or if a reachable visit contradicts the description. If you cannot "
    "establish any of those outcomes, abstain. Missing a line in sampled traces "
    "does not establish that it is unreachable."
)


def proposed_verdict(row, labels):
    decision = labels[row["text_with_fix"]]
    selected = row.get("alternate_predicate") or row.get("predicate") or {}
    if decision == "UNKNOWN" and selected.get("status") == "UNREACHABLE":
        return "FALSE"
    return decision
