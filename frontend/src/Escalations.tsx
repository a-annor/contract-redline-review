import { useState, useCallback, useEffect } from "react";
import type { Actor, Escalation, EscalationClause, RunDetail } from "./types";
import type { Mutate } from "./api";
import { EvidenceDocuments, InlineCitations } from "./ClauseEvidence";
import { policyPassage } from "./citations";
import { DecisionDialog, ReviewConfirmationDialog } from "./ReviewDialogs";
import { Icon, Pill, humanize, roleNames } from "./ui";

const decisionOutcomes: Record<string, string> = {
  approve: "Accepted",
  decline: "Declined",
  return: "Returned",
};

function decisionOutcome(decision: string) {
  return decisionOutcomes[decision] ?? humanize(decision);
}

export function Escalations({
  run,
  actor,
  busy,
  mutate,
  submit,
  showEvidence,
  documentCoveredEvidenceIds,
  focusedEscalationId,
  openClause,
}: {
  run: RunDetail;
  actor: Actor;
  busy: boolean;
  mutate: Mutate;
  submit: () => Promise<void>;
  showEvidence: (id: string, quote?: string, wholeDocument?: boolean) => void;
  documentCoveredEvidenceIds: string[];
  focusedEscalationId?: string | null;
  openClause: (id: string) => void;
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
  const [confirmSubmit, setConfirmSubmit] = useState(false);
  const closeSubmit = useCallback(() => {
    if (!busy) setConfirmSubmit(false);
  }, [busy]);
  const canSubmit = actor.role === "CC" && run.can_submit;
  const isCurrent = (submission: Escalation) =>
    !submission.stale && submission.version === run.version;
  return (
    <>
      {canSubmit && (
        <div className="review-banner">
          <h3>Escalation ready to submit</h3>
          <button
            className="button primary"
            disabled={busy}
            onClick={() => setConfirmSubmit(true)}
          >
            <Icon name="flag" size={13} />
            Submit escalation
          </button>
        </div>
      )}
      {[...run.escalations].reverse().map((submission) => (
        <div
          className="panel escalation-card"
          key={submission.id}
          id={`escalation-${submission.id}`}
        >
          <div className="escalation-head">
            <h2>
              {isCurrent(submission)
                ? "Escalation request"
                : "Superseded terms"}
            </h2>
            <Pill
              value={isCurrent(submission) ? "escalate" : "review_required"}
            >
              {isCurrent(submission) ? "Submitted" : "Superseded"}
            </Pill>
          </div>
          {actor.role === "CC" &&
            submission.review_decision?.reason &&
            !submission.clauses.some((clause) => clause.counsel_comment) && (
              <div className="context-section">
                <h3>Counsel’s reason for escalation</h3>
                <p className="assessment-copy">
                  {submission.review_decision.reason}
                </p>
              </div>
            )}
          {submission.clauses.map((clause) => {
            const citations = clause.citations ?? [];
            const requiredEvidenceIds = [
              ...new Set([
                ...citations.map((citation) => citation.evidence_id),
                ...(clause.assessment?.conditions ?? []).flatMap(
                  (condition) => condition.evidence_ids,
                ),
              ]),
            ];
            const citedIds = new Set(
              citations.map(({ evidence_id }) => evidence_id),
            );
            const citedSources = run.evidence.filter((source) =>
              citedIds.has(source.id),
            );
            const terms = clause.terms.trim().replace(/\s+/g, " ");
            const termsSource = terms
              ? citedSources.find(
                  (source) =>
                    (source.kind === "docx" || source.kind === "tracker") &&
                    source.text.replace(/\s+/g, " ").includes(terms),
                )
              : undefined;
            const note = clause.counsel_comment ?? clause.rationale;
            const policyRefs =
              note.match(/\b(?:PB-\d+|G\d+)\b/g) ??
              clause.assessment?.policy_refs ??
              [];
            const policyBasis = policyRefs.flatMap((rule) => {
              const source = policyPassage(citedSources, rule);
              return source ? [{ evidence_id: source.id, quote: rule }] : [];
            });
            const current = isCurrent(submission);
            const assigned =
              current &&
              clause.roles.includes(actor.role) &&
              !clause.decisions[actor.role] &&
              actor.id !== submission.submitted_by;
            const canDecide = assigned && !run.archived;
            const missingEvidence = requiredEvidenceIds.some(
              (id) => !run.evidence.some((source) => source.id === id),
            );
            const evidenceHintId = `escalation-evidence-${submission.id}-${clause.amendment_id}`;
            return (
              <div className="context-section" key={clause.amendment_id}>
                <h3>
                  {current &&
                  run.clauses.some(
                    (item) => item.amendment.id === clause.amendment_id,
                  ) ? (
                    <button
                      type="button"
                      className="text-button clause-decision-link"
                      onClick={() => openClause(clause.amendment_id)}
                    >
                      Clause {clause.clause_ref}
                    </button>
                  ) : (
                    <>Clause {clause.clause_ref}</>
                  )}
                </h3>
                {actor.role === "CC" && (
                  <>
                    <p>
                      <strong>Submitted wording</strong>
                    </p>
                    <p className="clause-text">
                      {clause.terms}
                      {termsSource && (
                        <InlineCitations
                          run={run}
                          citations={[
                            {
                              evidence_id: termsSource.id,
                              quote: clause.terms,
                            },
                          ]}
                          showEvidence={showEvidence}
                        />
                      )}
                    </p>
                    <p className="escalation-reason-label">
                      <strong>
                        {clause.counsel_comment
                          ? "Commercial Counsel’s comment"
                          : "Escalation rationale"}
                      </strong>
                    </p>
                    <p className="clause-text">
                      {note}
                      <InlineCitations
                        run={run}
                        citations={policyBasis}
                        showEvidence={showEvidence}
                      />
                    </p>
                    <EvidenceDocuments
                      run={run}
                      evidenceIds={requiredEvidenceIds}
                      documentCoveredEvidenceIds={documentCoveredEvidenceIds}
                      showEvidence={showEvidence}
                    />
                  </>
                )}
                <div>
                  {clause.roles.map((role) => (
                    <span className="role-chip" key={role}>
                      {roleNames[role] ?? role}:{" "}
                      {clause.decisions[role]
                        ? decisionOutcome(clause.decisions[role].decision)
                        : current
                          ? "Needs review"
                          : "No decision recorded"}
                    </span>
                  ))}
                </div>
                {Object.entries(clause.decisions).map(([role, value]) => (
                  <p className="source-note" key={role}>
                    {roleNames[role] ?? role} ·{" "}
                    {decisionOutcome(value.decision)}: {value.reason}
                  </p>
                ))}
                {assigned && run.archived && (
                  <p className="source-note">
                    Commercial Counsel can restore this matter for review.
                  </p>
                )}
                {canDecide && (
                  <div className="escalation-decision-action">
                    {missingEvidence && (
                      <p className="source-note" id={evidenceHintId}>
                        Some submitted evidence is unavailable.
                      </p>
                    )}
                    <button
                      className="button secondary decision-button"
                      type="button"
                      disabled={busy || missingEvidence}
                      aria-describedby={
                        missingEvidence ? evidenceHintId : undefined
                      }
                      onClick={() =>
                        setDecision({ submissionId: submission.id, clause })
                      }
                    >
                      Record decision
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      ))}
      {confirmSubmit && (
        <ReviewConfirmationDialog
          key={run.version}
          submitOnly
          busy={busy}
          canConfirm={canSubmit}
          close={closeSubmit}
          confirm={async () => {
            await submit();
            setConfirmSubmit(false);
          }}
        />
      )}
      {decision && (
        <DecisionDialog
          busy={busy}
          close={closeDecision}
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
