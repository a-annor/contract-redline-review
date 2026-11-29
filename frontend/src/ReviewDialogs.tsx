import { useState } from "react";
import type { Clause, ProcessingIssue, Recommendation } from "./types";
import { Dialog, ErrorBanner, Select, humanize, roleNames } from "./ui";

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
  role,
  clauseRef,
  busy,
  close,
  save,
}: {
  role: string;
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
      subtitle={`Decision by ${role} on the submitted terms.`}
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
