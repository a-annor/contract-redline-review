import { useState } from "react";
import type { Clause, ProcessingIssue, Recommendation } from "./types";
import { Dialog, ErrorBanner, Select, humanize, roleNames } from "./ui";

export function ReviewConfirmationDialog({
  clauses = [],
  submitOnly = false,
  busy,
  canConfirm,
  close,
  confirm,
}: {
  clauses?: Clause[];
  submitOnly?: boolean;
  busy: boolean;
  canConfirm: boolean;
  close: () => void;
  confirm: (comments: Record<string, string>) => Promise<void>;
}) {
  const [comments, setComments] = useState(() =>
    Object.fromEntries(
      clauses.map(({ amendment, assessment }) => [
        amendment.id,
        assessment.rationale.trim(),
      ]),
    ),
  );
  const [error, setError] = useState("");
  const commentsReady = clauses.every(({ amendment }) => {
    const comment = comments[amendment.id]?.trim();
    return comment && comment.length <= 2000;
  });
  return (
    <Dialog
      title={submitOnly ? "Submit escalation?" : "Save review?"}
      close={close}
      footer={
        <>
          <button
            className="button secondary"
            type="button"
            onClick={close}
            disabled={busy}
          >
            Cancel
          </button>
          <button
            className="button primary"
            type="button"
            disabled={busy || !canConfirm || !commentsReady}
            onClick={() => {
              setError("");
              void confirm(comments).catch((failure: Error) =>
                setError(failure.message),
              );
            }}
          >
            {submitOnly ? "Confirm submit" : "Confirm save"}
          </button>
        </>
      }
    >
      {error && <ErrorBanner message={error} />}
      {clauses.length > 0 ? (
        <>
          <p className="clause-text">
            Review or edit the clause comments before sending them to the
            decision owners in Verity.
          </p>
          {clauses.map(({ amendment, assessment }) => {
            const id = `escalation-comment-${amendment.id}`;
            return (
              <div className="form-field" key={amendment.id}>
                <label htmlFor={id}>
                  Clause {amendment.clause_ref} · Commercial Counsel comment
                </label>
                <p className="form-hint">
                  {assessment.approval_roles
                    .map((role) => roleNames[role] ?? role)
                    .join(" and ")}
                </p>
                <textarea
                  id={id}
                  rows={3}
                  maxLength={2000}
                  required
                  disabled={busy}
                  value={comments[amendment.id] ?? ""}
                  onChange={(event) => {
                    const value = event.target.value;
                    setComments((current) => ({
                      ...current,
                      [amendment.id]: value,
                    }));
                  }}
                />
              </div>
            );
          })}
        </>
      ) : (
        <p className="clause-text">Save this review and its deal summary.</p>
      )}
    </Dialog>
  );
}

export function OverrideDialog({
  clause,
  reviewCompleted,
  hasCurrentEscalation,
  busy,
  close,
  save,
}: {
  clause: Clause;
  reviewCompleted: boolean;
  hasCurrentEscalation: boolean;
  busy: boolean;
  close: () => void;
  save: (values: Record<string, unknown>) => Promise<void>;
}) {
  const [recommendation, setRecommendation] = useState<Recommendation>(
    clause.assessment.recommendation ?? "counter",
  );
  const [reason, setReason] = useState("");
  const [counter, setCounter] = useState(
    clause.assessment.counter_language ?? "",
  );
  const [roles, setRoles] = useState(clause.assessment.approval_roles);
  const [error, setError] = useState("");
  const impact = hasCurrentEscalation
    ? "Saving resets the current escalation and any sign-offs."
    : reviewCompleted
      ? "Saving reopens the review."
      : clause.confirmed
        ? "Confirm this clause again after saving."
        : "";
  return (
    <Dialog
      title={`Override clause ${clause.amendment.clause_ref}`}
      close={close}
      footer={
        <>
          <button className="button secondary" onClick={close} disabled={busy}>
            Cancel
          </button>
          <button
            className="button primary"
            disabled={
              busy ||
              !reason.trim() ||
              (recommendation === "counter" && !counter.trim()) ||
              (recommendation === "escalate" && !roles.length)
            }
            onClick={() => {
              setError("");
              void save({
                recommendation,
                rationale: reason.trim(),
                counter_language:
                  recommendation === "counter" || recommendation === "escalate"
                    ? counter.trim() || null
                    : null,
                approval_roles: recommendation === "escalate" ? roles : [],
              }).catch((e: Error) => setError(e.message));
            }}
          >
            Save override
          </button>
        </>
      }
    >
      {error && <ErrorBanner message={error} />}
      <div className="form-field">
        <label htmlFor="override-action">Recommendation</label>
        <Select
          id="override-action"
          label="Recommendation"
          value={recommendation}
          disabled={busy}
          onChange={(value) => setRecommendation(value as Recommendation)}
          options={["accept", "counter", "escalate", "reject"].map(
            (action) => ({
              value: action,
              label: humanize(action),
            }),
          )}
        />
      </div>
      <div className="form-field">
        <label htmlFor="override-reason">Reason for override (mandatory)</label>
        <textarea
          id="override-reason"
          rows={3}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          required
          disabled={busy}
        />
      </div>
      {(recommendation === "counter" || recommendation === "escalate") && (
        <div className="form-field">
          <label htmlFor="counter-language">
            {recommendation === "escalate"
              ? "Terms to escalate (optional)"
              : "Counter-language (mandatory)"}
          </label>
          <textarea
            id="counter-language"
            rows={4}
            value={counter}
            onChange={(event) => setCounter(event.target.value)}
            required={recommendation === "counter"}
            disabled={busy}
            placeholder={
              recommendation === "escalate"
                ? "Leave blank to use the merchant’s wording."
                : undefined
            }
          />
        </div>
      )}
      {recommendation === "escalate" && (
        <fieldset className="role-options" disabled={busy}>
          <legend>Required sign-off roles</legend>
          {Object.entries(roleNames)
            .filter(([role]) => role !== "CC")
            .map(([role, name]) => (
              <label key={role}>
                <input
                  type="checkbox"
                  checked={roles.includes(role)}
                  onChange={(event) =>
                    setRoles(
                      event.target.checked
                        ? [...roles, role]
                        : roles.filter((r) => r !== role),
                    )
                  }
                />
                {name}
              </label>
            ))}
        </fieldset>
      )}
      {impact && <p className="form-hint">{impact}</p>}
    </Dialog>
  );
}
export function DispositionDialog({
  issue,
  busy,
  close,
  save,
}: {
  issue: ProcessingIssue;
  busy: boolean;
  close: () => void;
  save: (values: Record<string, unknown>) => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  const [owner, setOwner] = useState("");
  const [error, setError] = useState("");
  return (
    <Dialog
      title="Record an evidence disposition"
      subtitle="Missing evidence remains visible; it cannot support clearance."
      close={close}
      footer={
        <>
          <button className="button secondary" onClick={close} disabled={busy}>
            Cancel
          </button>
          <button
            className="button primary"
            disabled={busy || !reason.trim() || !owner.trim()}
            onClick={() => {
              void save({ reason: reason.trim(), owner: owner.trim() }).catch(
                (e: Error) => setError(e.message),
              );
            }}
          >
            Save disposition
          </button>
        </>
      }
    >
      <p className="assessment-copy" style={{ marginBottom: 18 }}>
        {issue.message}
      </p>
      {error && <ErrorBanner message={error} />}
      <div className="form-field">
        <label htmlFor="issue-owner">Resolution owner</label>
        <input
          id="issue-owner"
          value={owner}
          onChange={(event) => setOwner(event.target.value)}
        />
      </div>
      <div className="form-field">
        <label htmlFor="issue-reason">Disposition and next action</label>
        <textarea
          id="issue-reason"
          rows={4}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      </div>
    </Dialog>
  );
}
export function DecisionDialog({
  clauseRef,
  busy,
  close,
  save,
}: {
  clauseRef: string;
  busy: boolean;
  close: () => void;
  save: (values: Record<string, unknown>) => Promise<void>;
}) {
  const [decision, setDecision] = useState("approve");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  return (
    <Dialog
      title={`Decision on clause ${clauseRef}`}
      close={close}
      footer={
        <>
          <button className="button secondary" onClick={close} disabled={busy}>
            Cancel
          </button>
          <button
            className="button primary decision-button"
            disabled={busy || !reason.trim()}
            onClick={() => {
              void save({ decision, reason: reason.trim() }).catch((e: Error) =>
                setError(e.message),
              );
            }}
          >
            Record decision
          </button>
        </>
      }
    >
      {error && <ErrorBanner message={error} />}
      <div className="form-field">
        <label htmlFor="escalation-decision">Decision</label>
        <Select
          id="escalation-decision"
          label="Decision"
          value={decision}
          disabled={busy}
          onChange={setDecision}
          options={[
            { value: "approve", label: "Accept" },
            { value: "decline", label: "Decline" },
            { value: "return", label: "Return" },
          ]}
        />
      </div>
      <div className="form-field">
        <label htmlFor="decision-reason">Comment (mandatory)</label>
        <textarea
          id="decision-reason"
          rows={4}
          required
          maxLength={2000}
          disabled={busy}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      </div>
      <p className="form-hint">
        {decision === "approve"
          ? "Accepts the exception for these terms."
          : decision === "decline"
            ? "Declines the exception and returns the matter to counsel."
            : "Returns the matter to counsel with your comment."}
      </p>
    </Dialog>
  );
}
