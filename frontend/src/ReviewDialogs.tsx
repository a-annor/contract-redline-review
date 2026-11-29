import { useState } from "react";
import type { Clause, ProcessingIssue, Recommendation } from "./types";
import { Dialog, ErrorBanner, Select, humanize, roleNames } from "./ui";

export function OverrideDialog({
  clause,
  busy,
  close,
  save,
}: {
  clause: Clause;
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
  return (
    <Dialog
      title={`Override clause ${clause.amendment.clause_ref}`}
      subtitle="Keep a clear record of your decision and why it differs."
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
        <label htmlFor="override-reason">Reason for override</label>
        <textarea
          id="override-reason"
          rows={3}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          placeholder="Explain your position and the evidence relied on…"
        />
      </div>
      {(recommendation === "counter" || recommendation === "escalate") && (
        <div className="form-field">
          <label htmlFor="counter-language">
            {recommendation === "escalate"
              ? "Terms to escalate"
              : "Proposed counter-language"}
          </label>
          <textarea
            id="counter-language"
            rows={4}
            value={counter}
            onChange={(event) => setCounter(event.target.value)}
          />
          <p className="form-hint">
            {recommendation === "escalate"
              ? "Leave blank to escalate the merchant proposal."
              : "Use the sourced fallback or standard position."}
          </p>
        </div>
      )}
      {recommendation === "escalate" && (
        <fieldset className="role-options">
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
      <p className="form-hint">
        The original AI proposal is preserved. Changes reset affected review
        confirmations and sign-offs.
      </p>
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
      subtitle={`Simulated sign-off as ${role}. Applies only to these submitted terms.`}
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
        <label htmlFor="decision-reason">Reason</label>
        <textarea
          id="decision-reason"
          rows={4}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      </div>
      <p className="form-hint">
        {decision === "approve"
          ? "Approves only the submitted exception and terms."
          : decision === "decline"
            ? "The exception is not approved. Counsel must choose another position."
            : "Ask counsel for revised terms or evidence, then review the resubmission."}
      </p>
    </Dialog>
  );
}
