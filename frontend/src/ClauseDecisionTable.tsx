import type { Clause, EscalationClause, RunDetail } from "./types";
import { humanize, Pill, roleNames } from "./ui";
import "./clause-decision-table.css";

const signOffStatus: Record<string, string> = {
  approve: "Accepted",
  decline: "Declined",
  return: "Returned",
};

function ClauseSignOffs({
  clause,
  submitted,
  negotiationSaved,
}: {
  clause: Clause;
  submitted?: EscalationClause;
  negotiationSaved: boolean;
}) {
  if (!submitted && clause.inconclusive && !clause.confirmed) {
    return <span className="clause-decision-note">Awaiting counsel</span>;
  }
  const escalates = clause.assessment.recommendation === "escalate";
  const roles =
    submitted?.roles ??
    (escalates
      ? clause.assessment.approval_roles
      : (clause.conditional_approval_roles ?? []));

  if (!roles.length) {
    return <span className="clause-decision-note">N/A</span>;
  }

  const beforeSubmission = escalates
    ? negotiationSaved
      ? "If escalated later"
      : clause.confirmed
        ? "To submit"
        : "If confirmed"
    : "If merchant keeps proposed terms";
  return (
    <>
      <ul className="clause-sign-offs" role="list">
        {roles.map((role) => (
          <li key={role}>
            {roleNames[role] ?? role}
            {submitted && (
              <small className="clause-decision-note">
                {signOffStatus[submitted.decisions[role]?.decision] ??
                  "Awaiting decision"}
              </small>
            )}
          </li>
        ))}
      </ul>
      {!submitted && (
        <small className="clause-decision-note">{beforeSubmission}</small>
      )}
    </>
  );
}

export function ClauseDecisionTable({
  run,
  openClause,
}: {
  run: RunDetail;
  openClause: (id: string) => void;
}) {
  const activeSubmission = [...run.escalations]
    .reverse()
    .find(
      (submission) => !submission.stale && submission.version === run.version,
    );
  const submittedByClause = new Map(
    activeSubmission?.clauses.map((clause) => [clause.amendment_id, clause]),
  );
  const negotiationSaved =
    run.reviewed &&
    run.review_decision?.version === run.version &&
    run.review_decision.action === "negotiate";
  const clausesById = new Map(
    run.clauses.map((clause) => [clause.amendment.id, clause]),
  );
  const amendments = run.clauses.length
    ? run.clauses.map((clause) => clause.amendment)
    : run.amendments;

  return (
    <div className="table-wrap">
      <table className="clause-decision-table" aria-label="Clause decisions">
        <thead>
          <tr>
            <th scope="col">Clause</th>
            <th scope="col">Review status</th>
            <th scope="col">Decision</th>
            <th scope="col">Escalation sign-off</th>
          </tr>
        </thead>
        <tbody>
          {!amendments.length && (
            <tr>
              <td colSpan={4}>
                <span className="clause-decision-note">
                  Pending clause details
                </span>
              </td>
            </tr>
          )}
          {amendments.map(
            ({ id, clause_ref: reference, clause_title: title }) => {
              const clause = clausesById.get(id);
              const decision = clause?.assessment.recommendation;
              const outcome =
                clause?.effective_action !== decision
                  ? clause?.effective_action
                  : null;
              const label = (
                <>
                  <span className={clause ? "clause-decision-link" : undefined}>
                    Clause {reference}
                  </span>
                  {title && (
                    <small className="clause-decision-note">{title}</small>
                  )}
                </>
              );
              return (
                <tr key={id}>
                  <td>
                    {clause ? (
                      <button
                        className="text-button"
                        type="button"
                        onClick={() => openClause(id)}
                      >
                        {label}
                      </button>
                    ) : (
                      label
                    )}
                  </td>
                  <td>
                    <Pill value={clause?.confirmed ? "reviewed" : "pending"}>
                      {clause?.confirmed
                        ? "Confirmed"
                        : clause?.inconclusive
                          ? "Inconclusive"
                          : "Pending"}
                    </Pill>
                  </td>
                  <td>
                    {clause?.confirmed && (
                      <>
                        <Pill value={decision} />
                        {outcome && (
                          <small className="clause-decision-note">
                            Current outcome: {humanize(outcome)}
                          </small>
                        )}
                      </>
                    )}
                  </td>
                  <td>
                    {clause ? (
                      <ClauseSignOffs
                        clause={clause}
                        submitted={submittedByClause.get(id)}
                        negotiationSaved={negotiationSaved}
                      />
                    ) : (
                      <span className="clause-decision-note">Pending</span>
                    )}
                  </td>
                </tr>
              );
            },
          )}
        </tbody>
      </table>
    </div>
  );
}
