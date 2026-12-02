import { useState } from "react";
import type { Clause, Recommendation } from "./types";
import { ErrorBanner, humanize } from "./ui";

export function InconclusiveDecision({
  clause,
  disabled,
  documentsOpened,
  save,
}: {
  clause: Clause;
  disabled: boolean;
  documentsOpened: boolean;
  save: (values: Record<string, unknown>) => Promise<void>;
}) {
  const [decision, setDecision] = useState<Recommendation | "">(
    clause.counsel_comment ? (clause.assessment.recommendation ?? "") : "",
  );
  const [comment, setComment] = useState(clause.counsel_comment ?? "");
  const [error, setError] = useState("");
  return (
    <section className="panel" aria-label="Your decision">
      <h3 className="review-actions-title">Your decision</h3>
      {clause.confirmed && clause.assessment.recommendation && (
        <p className="form-hint">
          Counsel chose to{" "}
          {humanize(clause.assessment.recommendation).toLowerCase()}.
        </p>
      )}
      <div className="button-row" role="group" aria-label="Decision">
        {(["counter", "escalate", "reject"] as const).map((action) => (
          <button
            key={action}
            type="button"
            className={`button ${decision === action ? "primary" : "secondary"}`}
            aria-pressed={decision === action}
            disabled={
              disabled ||
              (action === "escalate" && !clause.can_escalate_inconclusive)
            }
            onClick={() => setDecision(action)}
          >
            {humanize(action)}
          </button>
        ))}
      </div>
      <p className="form-hint">
        The available actions follow the playbook. Non-negotiable terms cannot
        be waived.
      </p>
      <div className="form-field">
        <label htmlFor="inconclusive-comment">Comment (mandatory)</label>
        <textarea
          id="inconclusive-comment"
          rows={3}
          required
          value={comment}
          disabled={disabled}
          onChange={(event) => setComment(event.target.value)}
        />
      </div>
      {!documentsOpened && (
        <p className="form-hint">
          Open the remaining required documents to record your decision.
        </p>
      )}
      {error && <ErrorBanner message={error} />}
      <button
        type="button"
        className="button primary"
        disabled={disabled || !documentsOpened || !decision || !comment.trim()}
        onClick={() => {
          setError("");
          void save({
            recommendation: decision,
            rationale: comment.trim(),
          }).catch((failure: Error) => setError(failure.message));
        }}
      >
        Record decision
      </button>
    </section>
  );
}
