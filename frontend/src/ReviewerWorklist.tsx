import { groupEscalations } from "./groupEscalations";
import type { DecisionStatus, EscalationDecisionRow } from "./groupEscalations";
import { useEffect, useState } from "react";
import { request } from "./api";
import { SortHeader, useSortedRows } from "./SortHeader";
import { Empty, ErrorBanner, Icon, Loading, Pill, Select } from "./ui";
import "./reviewer-worklist.css";

interface Worklist {
  counts: Record<DecisionStatus, number>;
  decisions: EscalationDecisionRow[];
}
const labels: Record<DecisionStatus, string> = {
  needs_review: "Needs review",
  accepted: "Accepted",
  declined: "Declined",
  returned: "Returned",
};
const pillValues: Record<DecisionStatus, string> = {
  needs_review: "pending",
  accepted: "accept",
  declined: "decline",
  returned: "returned",
};
function timestamp(value: string | null): number | null {
  const time = value ? Date.parse(value) : NaN;
  return Number.isFinite(time) ? time : null;
}
function decisionDate(value: string | null, missing = "Not recorded") {
  const time = timestamp(value);
  return time === null
    ? missing
    : new Date(time).toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        year: "numeric",
      });
}

export function ReviewerWorklist({
  actorId,
  open,
  showOverview,
}: {
  actorId: string;
  open: (runId: string, submissionId: string) => void;
  showOverview?: () => void;
}) {
  const [data, setData] = useState<Worklist | null>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const controller = new AbortController();
    async function refresh() {
      try {
        const next = await request<Worklist>(
          `/decisions?actor_id=${encodeURIComponent(actorId)}`,
          { signal: controller.signal },
        );
        if (active) {
          setData(next);
          setError("");
        }
      } catch {
        if (active)
          setError("We couldn’t refresh your escalations. Please try again.");
      } finally {
        // Schedule after completion so a slow request cannot overlap the next poll.
        if (active) timer = setTimeout(refresh, 5000);
      }
    }
    void refresh();
    return () => {
      active = false;
      controller.abort();
      clearTimeout(timer);
    };
  }, [actorId, retry]);
  useEffect(() => {
    setData(null);
    setError("");
  }, [actorId]);

  const term = query.trim().toLocaleLowerCase();
  const groups = groupEscalations(data?.decisions ?? []);
  const visible = groups.filter(
    (decision) =>
      (filter === "all" || decision.status === filter) &&
      `${decision.merchant_name} ${decision.clauses.map((clause) => `${clause.clause_ref} ${clause.clause_title}`).join(" ")}`
        .toLocaleLowerCase()
        .includes(term),
  );
  const sorted = useSortedRows(visible, {
    merchant: (row) => row.merchant_name,
    clause: (row) =>
      row.clauses
        .map((clause) => `${clause.clause_ref} ${clause.clause_title}`)
        .join(" "),
    decision: (row) => labels[row.status],
    requested: (row) => timestamp(row.requested_at),
    decided: (row) => timestamp(row.decided_at),
  });
  const visibleStatuses = (Object.keys(labels) as DecisionStatus[]).filter(
    (status) =>
      status !== "returned" ||
      groups.some((group) => group.status === "returned"),
  );
  const emptyTitle = query.trim()
    ? "No matching escalations"
    : filter === "needs_review"
      ? "Nothing needs your review"
      : filter === "all"
        ? "No escalations yet"
        : `No ${filter} escalations`;

  const tableMessage =
    !data && !error ? (
      <Loading>Loading escalations…</Loading>
    ) : !visible.length ? (
      <Empty
        title={error && !data ? "Escalations are unavailable" : emptyTitle}
      >
        {error && !data
          ? "Try again to load escalations."
          : query.trim()
            ? "Try another merchant name or clause."
            : filter === "all"
              ? "Requests assigned to you and your completed decisions will appear here."
              : "Choose another decision status to see other records."}
      </Empty>
    ) : null;
  return (
    <section className="reviewer-worklist">
      <div className="page-heading">
        <h1>Escalations</h1>
        {showOverview && (
          <button className="button primary" onClick={showOverview}>
            Overview
          </button>
        )}
      </div>
      <div
        className="stats reviewer-decision-stats"
        aria-label="Your decision totals"
      >
        {visibleStatuses.map((status) => (
          <div className="stat" key={status}>
            <div className="stat-label">{labels[status]}</div>
            <div className="stat-value">
              {data
                ? groups.filter((group) => group.status === status).length
                : "…"}
            </div>
          </div>
        ))}
      </div>
      {error && (
        <div className="reviewer-refresh-error">
          <ErrorBanner message={error} />
          <button
            className="button text"
            onClick={() => setRetry((value) => value + 1)}
          >
            Try again
          </button>
        </div>
      )}
      <div className="panel">
        <div className="toolbar">
          <div className="search">
            <Icon name="search" size={15} />
            <input
              aria-label="Search merchants or escalated clauses"
              placeholder="Search merchants or escalated clauses"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>
          <Select
            label="Filter decisions"
            value={filter}
            onChange={setFilter}
            options={[
              { value: "all", label: "All decisions" },
              ...visibleStatuses.map((value) => ({
                value,
                label: labels[value],
              })),
            ]}
          />
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                {[
                  ["merchant", "Merchant"],
                  ["clause", "Escalated clauses"],
                  ["decision", "Decision"],
                  ["requested", "Requested"],
                  ["decided", "Decided"],
                ].map(([column, label]) => (
                  <SortHeader
                    key={column}
                    column={column}
                    label={label}
                    sort={sorted.sort}
                    toggle={sorted.toggle}
                  />
                ))}
              </tr>
            </thead>
            <tbody>
              {tableMessage ? (
                <tr>
                  <td colSpan={5}>{tableMessage}</td>
                </tr>
              ) : (
                sorted.rows.map((decision) => (
                  <tr
                    className="run-row"
                    key={decision.id}
                    onClick={() =>
                      open(decision.run_id, decision.submission_id)
                    }
                  >
                    <td>
                      <button
                        className="text-button"
                        aria-label={`Open escalation for ${decision.merchant_name}`}
                      >
                        <span className="row-title">
                          {decision.merchant_name}
                        </span>
                      </button>
                    </td>
                    <td>
                      <span>
                        {decision.clauses.length}{" "}
                        {decision.clauses.length === 1 ? "clause" : "clauses"}
                      </span>
                      <span className="reviewer-clause-title">
                        {[
                          ...new Set(
                            decision.clauses.map((clause) => clause.clause_ref),
                          ),
                        ].join(", ")}
                      </span>
                      {/* Completed decisions remain attached to the terms the reviewer actually decided. */}
                      {!decision.current && (
                        <span className="row-sub">Previous terms</span>
                      )}
                    </td>
                    <td>
                      <Pill value={pillValues[decision.status]}>
                        {labels[decision.status]}
                      </Pill>
                      {new Set(decision.clauses.map((clause) => clause.status))
                        .size > 1 && (
                        <span className="reviewer-clause-title">
                          {decision.clauses
                            .map(
                              (clause) =>
                                `${clause.clause_ref}: ${labels[clause.status]}`,
                            )
                            .join(" · ")}
                        </span>
                      )}
                    </td>
                    <td>{decisionDate(decision.requested_at)}</td>
                    <td>
                      {decisionDate(
                        decision.decided_at,
                        decision.status === "needs_review"
                          ? "Not yet"
                          : "Not recorded",
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
