import { citationLabel } from "./citations";
import { useState, useCallback, useEffect } from "react";
import type { Actor, EscalationClause, RunDetail } from "./types";
import type { Mutate } from "./api";
import { DecisionDialog } from "./ReviewDialogs";
import { Empty, Icon, Pill, humanize, roleNames } from "./ui";

export function Escalations({
  run,
  actor,
  busy,
  mutate,
  submit,
  showEvidence,
  viewedEvidenceIds,
  documentCoveredEvidenceIds,
  focusedEscalationId,
}: {
  run: RunDetail;
  actor: Actor;
  busy: boolean;
  mutate: Mutate;
  submit: () => void;
  showEvidence: (id: string, quote?: string) => void;
  viewedEvidenceIds: string[];
  documentCoveredEvidenceIds: string[];
  focusedEscalationId?: string | null;
}) {
  useEffect(() => {
    if (focusedEscalationId)
      document
        .getElementById(`escalation-${focusedEscalationId}`)
        ?.scrollIntoView({ block: "start" });
  }, [focusedEscalationId]);
  const [decision, setDecision] = useState<{
    submissionId: string;
    clause: EscalationClause;
  } | null>(null);
  const closeDecision = useCallback(() => setDecision(null), []);
  return (
    <>
      <div className="review-banner">
        <div>
          <h3>Escalation</h3>
          <p>
            Complete the user review before submitting. Decisions apply only to
            the submitted terms.
          </p>
        </div>
        <button
          className="button primary"
          disabled={busy || actor.role !== "CC" || !run.can_submit}
          onClick={submit}
        >
          <Icon name="flag" size={13} />
          Submit escalation
        </button>
      </div>
      {!run.escalations.length ? (
        <div className="panel">
          <Empty title="No escalation submitted">
            {run.required_roles.length
              ? `Current review identifies ${run.required_roles.map((r) => roleNames[r] ?? r).join(" and ")}. Complete the review to submit the proposed terms.`
              : "Any exception requiring sign-off will identify the relevant role and cited policy."}
          </Empty>
        </div>
      ) : (
        [...run.escalations].reverse().map((submission) => (
          <div
            className="panel escalation-card"
            key={submission.id}
            id={`escalation-${submission.id}`}
          >
            <div className="escalation-head">
              <div>
                <p className="source-note">Submitted terms</p>
                <h3>
                  {submission.stale
                    ? "Superseded terms"
                    : "Escalation decision packet"}
                </h3>
              </div>
              <Pill value={submission.stale ? "review_required" : "escalate"}>
                {submission.stale ? "Superseded" : "Submitted"}
              </Pill>
            </div>
            {submission.review_decision && (
              <div className="context-section">
                <h3>Counsel’s reason for escalation</h3>
                <p className="assessment-copy">
                  {submission.review_decision.reason}
                </p>
              </div>
            )}
            {submission.clauses.map((clause) => {
              const requiredEvidenceIds = [
                ...new Set([
                  ...(clause.citations ?? []).map(
                    (citation) => citation.evidence_id,
                  ),
                  ...(clause.assessment?.conditions ?? []).flatMap(
                    (condition) => condition.evidence_ids,
                  ),
                ]),
              ];
              return (
                <div className="context-section" key={clause.amendment_id}>
                  <h3>Clause {clause.clause_ref}</h3>
                  <p className="clause-text" style={{ marginTop: 12 }}>
                    {clause.terms}
                  </p>
                  <p className="assessment-copy" style={{ marginTop: 12 }}>
                    {clause.rationale}
                  </p>
                  <div className="citations">
                    {requiredEvidenceIds.map((id) => {
                      const opened = viewedEvidenceIds.includes(id);
                      const quote = (clause.citations ?? []).find(
                        (citation) => citation.evidence_id === id,
                      )?.quote;
                      return (
                        <button
                          className={`citation ${opened ? "viewed" : ""}`}
                          key={id}
                          onClick={() => showEvidence(id, quote)}
                        >
                          <Icon name={opened ? "check" : "file"} size={12} />
                          {citationLabel(run, id)}
                        </button>
                      );
                    })}
                  </div>
                  <p className="source-note">
                    Open the submitted source documents as the selected decision
                    owner before recording sign-off.
                  </p>
                  <div style={{ marginTop: 10 }}>
                    {clause.roles.map((role) => (
                      <span className="role-chip" key={role}>
                        {roleNames[role] ?? role}:{" "}
                        {clause.decisions[role]
                          ? humanize(clause.decisions[role].decision)
                          : "Needs review"}
                      </span>
                    ))}
                  </div>
                  {Object.entries(clause.decisions).map(([role, value]) => (
                    <p className="source-note" key={role}>
                      {roleNames[role] ?? role} · {humanize(value.decision)}:{" "}
                      {value.reason}
                    </p>
                  ))}
                  {!submission.stale &&
                    clause.roles.includes(actor.role) &&
                    !clause.decisions[actor.role] &&
                    actor.id !== submission.submitted_by && (
                      <button
                        className="button secondary small"
                        style={{ marginTop: 12 }}
                        disabled={
                          busy ||
                          !requiredEvidenceIds.every(
                            (id) =>
                              run.evidence.some(
                                (evidence) => evidence.id === id,
                              ) && documentCoveredEvidenceIds.includes(id),
                          )
                        }
                        onClick={() =>
                          setDecision({ submissionId: submission.id, clause })
                        }
                      >
                        Record decision as {roleNames[actor.role] ?? actor.role}
                      </button>
                    )}
                </div>
              );
            })}
          </div>
        ))
      )}
      {decision && (
        <DecisionDialog
          busy={busy}
          close={closeDecision}
          role={roleNames[actor.role] ?? actor.role}
          clauseRef={decision.clause.clause_ref}
          save={async (values) => {
            await mutate(
              `/escalations/${encodeURIComponent(decision.submissionId)}/decisions`,
              { amendment_id: decision.clause.amendment_id, ...values },
            );
            setDecision(null);
          }}
        />
      )}
    </>
  );
}
