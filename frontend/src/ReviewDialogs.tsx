import { useState } from "react";
import type { Clause, ProcessingIssue, Recommendation } from "./types";
import { Dialog, ErrorBanner, Select, humanize } from "./ui";

export function ReviewConfirmationDialog({
  sendEscalation = false,
  submitOnly = false,
  busy,
  canConfirm,
  close,
  confirm,
}: {
  sendEscalation?: boolean;
  submitOnly?: boolean;
  busy: boolean;
  canConfirm: boolean;
  close: () => void;
  confirm: () => Promise<void>;
}) {
  const [error, setError] = useState("");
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
            disabled={busy || !canConfirm}
            onClick={() => {
              setError("");
              void confirm().catch((failure: Error) =>
                setError(failure.message),
              );
            }}
          >
            Confirm
          </button>
        </>
      }
    >
      {error && <ErrorBanner message={error} />}
      <p className="clause-text">
        {submitOnly
          ? "Confirm to send the escalation to the relevant sign-off roles."
          : sendEscalation
            ? "Confirm to save the review and send the escalations to the relevant sign-off roles."
            : "Confirm to save this review and its deal summary."}
      </p>
    </Dialog>
  );
}

export function OverrideDialog({
  clause,
  hasCurrentEscalation,
  busy,
  close,
  save,
}: {
  clause: Clause;
  hasCurrentEscalation: boolean;
  busy: boolean;
  close: () => void;
  save: (values: Record<string, unknown>) => Promise<void>;
}) {
  const [recommendation, setRecommendation] = useState<Recommendation>(
    clause.assessment.recommendation ?? "counter",
  );
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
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
            disabled={busy || !reason.trim()}
            onClick={() => {
              setError("");
              void save({
                recommendation,
                rationale: reason.trim(),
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
        <label htmlFor="override-reason">Comment (mandatory)</label>
        <textarea
          id="override-reason"
          rows={3}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          required
          disabled={busy}
        />
      </div>
      {hasCurrentEscalation && (
        <p className="form-hint">
          Saving resets the current escalation and any sign-offs.
        </p>
      )}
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
