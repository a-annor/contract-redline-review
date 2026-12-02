export type DecisionStatus =
  | "needs_review"
  | "accepted"
  | "declined"
  | "returned";
export interface EscalationDecisionRow {
  id: string;
  submission_id: string;
  run_id: string;
  merchant_name: string;
  clause_ref: string;
  clause_title: string;
  status: DecisionStatus;
  requested_at: string | null;
  decided_at: string | null;
  version: number;
  current: boolean;
  reason: string;
  target_signature: string;
}
export interface EscalationGroup {
  id: string;
  submission_id: string;
  run_id: string;
  merchant_name: string;
  clauses: EscalationDecisionRow[];
  status: DecisionStatus;
  requested_at: string | null;
  decided_at: string | null;
  current: boolean;
}
function validDate(value: string | null): value is string {
  return Boolean(value && Number.isFinite(Date.parse(value)));
}

/** One row represents one request to this actor; clause decisions stay separate. */
export function groupEscalations(
  rows: readonly EscalationDecisionRow[],
): EscalationGroup[] {
  const packets = new Map<string, EscalationDecisionRow[]>();
  for (const row of rows) {
    const key = JSON.stringify([row.run_id, row.submission_id]);
    packets.set(key, [...(packets.get(key) ?? []), row]);
  }
  return [...packets.entries()].map(([id, clauses]) => {
    const first = clauses[0];
    const status: DecisionStatus = clauses.some(
      (row) => row.status === "needs_review",
    )
      ? "needs_review"
      : clauses.some((row) => row.status === "returned")
        ? "returned"
        : clauses.some((row) => row.status === "declined")
          ? "declined"
          : "accepted";
    const requested = clauses
      .map((row) => row.requested_at)
      .filter(validDate)
      .sort((a, b) => Date.parse(a) - Date.parse(b));
    const decided = clauses.map((row) => row.decided_at);
    const completedDates = decided
      .filter(validDate)
      .sort((a, b) => Date.parse(a) - Date.parse(b));
    return {
      id,
      submission_id: first.submission_id,
      run_id: first.run_id,
      merchant_name: first.merchant_name,
      clauses,
      status,
      requested_at: requested[0] ?? null,
      decided_at:
        status !== "needs_review" && completedDates.length === clauses.length
          ? completedDates.at(-1)!
          : null,
      current: clauses.every((row) => row.current),
    };
  });
}
