import { citationLabel, citationDocumentKey } from "./citations";
import type { Clause, RunDetail } from "./types";
import { Icon, Pill, humanize, roleNames, formatDate } from "./ui";

export function ClauseDetail({
  clause,
  run,
  showEvidence,
  override,
  confirm,
  busy,
  isCounsel,
  viewedEvidenceIds,
  documentCoveredEvidenceIds,
}: {
  clause: Clause;
  run: RunDetail;
  showEvidence: (id: string, quote?: string) => void;
  override: () => void;
  confirm: () => void;
  busy: boolean;
  isCounsel: boolean;
  viewedEvidenceIds: string[];
  documentCoveredEvidenceIds: string[];
}) {
  const { amendment: a, assessment: result } = clause;
  const refs = [
    ...new Set([
      ...clause.required_evidence_ids,
      ...a.evidence_ids,
      ...result.citations.map((citation) => citation.evidence_id),
      ...result.conditions.flatMap((condition) => condition.evidence_ids),
    ]),
  ];
  const requiredDocuments = new Map<string, string[]>();
  for (const id of clause.required_evidence_ids) {
    const evidence = run.evidence.find((item) => item.id === id);
    const key = evidence ? citationDocumentKey(evidence) : `missing:${id}`;
    requiredDocuments.set(key, [...(requiredDocuments.get(key) ?? []), id]);
  }
  const covered = (id: string) =>
    run.evidence.some((item) => item.id === id) &&
    documentCoveredEvidenceIds.includes(id);
  const openedDocuments = [...requiredDocuments.values()].filter((ids) =>
    ids.every(covered),
  ).length;
  const allRequiredDocumentsOpened =
    clause.required_evidence_ids.every(covered);
  const changed =
    result.recommendation !== clause.original_assessment.recommendation ||
    result.rationale !== clause.original_assessment.rationale;
  return (
    <section className="clause-content" aria-label={`Clause ${a.clause_ref}`}>
      <div className="clause-head">
        <div>
          <h2>
            Clause {a.clause_ref}: {a.clause_title || "Proposed amendment"}
          </h2>
          <p>
            {humanize(result.materiality)} materiality
            {changed ? " · User override" : ""}
          </p>
        </div>
        <div aria-label="Playbook assessment">
          <div className="source-note" style={{ marginBottom: 6 }}>
            Playbook assessment
          </div>
          <Pill value={result.classification} />
        </div>
      </div>
      <div className="diff-grid">
        <div className="diff-pane">
          <div className="diff-title">Original wording</div>
          <p className="clause-text">
            {a.original_text || "No original wording supplied."}
          </p>
        </div>
        <div className="diff-pane">
          <div className="diff-title">Merchant proposal</div>
          <p className="clause-text">
            {a.proposed_text || "Deleted in the merchant proposal."}
          </p>
        </div>
      </div>
      {a.revisions.length > 0 && (
        <details className="revision-details">
          <summary>
            View tracked changes <span>{a.revisions.length} revisions</span>
          </summary>
          <div>
            {a.revisions.map((revision, i) => (
              <p key={i}>
                <span
                  className={
                    revision.type.includes("del")
                      ? "deleted-text"
                      : "inserted-text"
                  }
                >
                  {revision.type.includes("del") ? "− " : "+ "}
                  {revision.text}
                </span>
                <small>
                  {revision.author}
                  {revision.date ? ` · ${formatDate(revision.date)}` : ""}
                </small>
              </p>
            ))}
          </div>
        </details>
      )}
      {a.discrepancies.length > 0 && (
        <div className="inline-alert">
          <strong>Markup and tracker differ.</strong>
          <ul className="flag-list">
            {a.discrepancies.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="panel assessment-card">
        <div className="card-heading">
          <Icon name="layers" size={13} />
          Assessment
        </div>
        <p className="assessment-copy">{result.actual_change}</p>
        <div className="assessment-row">
          <span className="assessment-row-label">Recommendation</span>
          <div className="assessment-row-value">
            <Pill value={result.recommendation} />
            <p style={{ marginTop: 9 }}>{result.rationale}</p>
          </div>
        </div>
        {result.policy_refs.length > 0 && (
          <div className="assessment-row">
            <span className="assessment-row-label">Playbook</span>
            <span className="assessment-row-value">
              {result.policy_refs.join(" · ")}
            </span>
          </div>
        )}
        {result.conditions.length > 0 && (
          <div className="assessment-row">
            <span className="assessment-row-label">Conditions</span>
            <div className="assessment-row-value">
              {result.conditions.map((condition, i) => (
                <p key={i}>
                  <span
                    className={`condition-dot ${condition.met === true ? "met" : condition.met === false ? "unmet" : ""}`}
                  />
                  {condition.description}{" "}
                  <small className="form-hint">
                    (
                    {condition.met === null
                      ? "unknown"
                      : condition.met
                        ? "met"
                        : "not met"}
                    )
                  </small>
                </p>
              ))}
            </div>
          </div>
        )}
        {result.approval_roles.length > 0 && (
          <div className="assessment-row">
            <span className="assessment-row-label">Escalate to</span>
            <span className="assessment-row-value">
              {result.approval_roles
                .map((role) => roleNames[role] ?? role)
                .join(" + ")}
            </span>
          </div>
        )}
        {result.dependent_clauses.length > 0 && (
          <div className="assessment-row">
            <span className="assessment-row-label">Related clauses</span>
            <span className="assessment-row-value">
              {result.dependent_clauses.join(", ")}
            </span>
          </div>
        )}
        {result.counter_language && (
          <div className="assessment-row">
            <span className="assessment-row-label">Counter-language</span>
            <div className="assessment-row-value">
              <p className="clause-text">{result.counter_language}</p>
              <small className="source-note">
                Proposed wording for counsel review; not a quotation unless
                identified in the cited source.
              </small>
            </div>
          </div>
        )}
        {(result.cross_document_flags.length > 0 ||
          result.uncertainty.length > 0) && (
          <div className="assessment-row">
            <span className="assessment-row-label">Findings & gaps</span>
            <ul className="flag-list" style={{ margin: 0 }}>
              {[...result.cross_document_flags, ...result.uncertainty].map(
                (item, i) => (
                  <li key={i}>{item}</li>
                ),
              )}
            </ul>
          </div>
        )}
        {result.hard_line && (
          <div
            className="inline-alert"
            style={{ marginTop: 16, marginBottom: 0 }}
          >
            <strong>Non-negotiable protection.</strong> Review or escalation
            cannot waive this playbook restriction.
          </div>
        )}
      </div>
      <div className="panel assessment-card">
        <div className="card-heading">
          <Icon name="file" size={13} />
          Supporting evidence
        </div>
        <p className="assessment-copy">
          Open the cited passages and check their applicability before
          confirming this assessment.
        </p>
        <div className="citations">
          {refs.map((id) => {
            const viewed = viewedEvidenceIds.includes(id);
            return (
              <button
                key={id}
                className={`citation ${viewed ? "viewed" : ""}`}
                onClick={() =>
                  showEvidence(
                    id,
                    result.citations.find((item) => item.evidence_id === id)
                      ?.quote,
                  )
                }
              >
                <Icon name={viewed ? "check" : "file"} size={12} />
                {citationLabel(run, id)}
              </button>
            );
          })}
        </div>
        {refs.length === 0 && (
          <p className="source-note">
            No supporting citations were returned. This assessment needs
            attention.
          </p>
        )}
        <p className="source-note">
          {openedDocuments} of {requiredDocuments.size} source documents opened
        </p>
      </div>
      <div className="panel review-actions">
        <div>
          <strong style={{ fontSize: "var(--text-xs)" }}>
            {clause.confirmed
              ? "You have reviewed this assessment"
              : "Your judgement"}
          </strong>
          <p>
            {isCounsel
              ? "Confirm the evidence-led position or record a reasoned override."
              : "Switch to Commercial Counsel to confirm or amend this assessment."}
          </p>
        </div>
        <div className="button-row">
          <button
            className="button secondary"
            disabled={busy || !isCounsel}
            onClick={override}
          >
            <Icon name="edit" size={13} />
            Override
          </button>
          <button
            className="button primary"
            disabled={
              busy ||
              !isCounsel ||
              clause.confirmed ||
              !allRequiredDocumentsOpened
            }
            onClick={confirm}
          >
            <Icon name="check" size={13} />
            {clause.confirmed ? "Confirmed" : "Confirm assessment"}
          </button>
        </div>
      </div>
    </section>
  );
}
