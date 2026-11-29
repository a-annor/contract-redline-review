import { Fragment } from "react";
import type { Assessment, Evidence, RunDetail } from "./types";
import { InlineCitations } from "./ClauseEvidence";
import { citationLabel, inlineCitationLabel } from "./citations";
import { Pill, roleNames } from "./ui";

const clauseNumber = String.raw`\d+(?:\.\d+)+(?:\([a-z0-9]+\))?`;
const clauseMentions = new RegExp(
  String.raw`(\bclauses?\s+${clauseNumber}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+)${clauseNumber})*)`,
  "gi",
);
const clauseNumbers = new RegExp(`(${clauseNumber})`, "gi");

function policyPassage(sources: Evidence[], rule: string) {
  return sources.find(
    (source) =>
      source.kind === "policy" &&
      (source.locator.startsWith(`${rule} `) ||
        source.text.split("\n").some((line) => line.startsWith(`**${rule} `))),
  );
}

function relatedClausePassage(sources: Evidence[], clause: string) {
  return sources.find(
    (source) =>
      (source.kind === "baseline" &&
        source.text
          .split("\n")
          .some((line) => line.trimStart().startsWith(`**${clause}**`))) ||
      (source.kind === "docx" &&
        source.locator
          .toLowerCase()
          .startsWith(`clause ${clause.toLowerCase()},`)),
  );
}

export function ClauseAssessment({
  result,
  draft = false,
  run,
  showEvidence,
}: {
  result?: Assessment;
  draft?: boolean;
  run: RunDetail;
  showEvidence: (id: string, quote?: string) => void;
}) {
  const citedIds = new Set(
    result?.citations.map((citation) => citation.evidence_id),
  );
  const sources = run.evidence.filter((source) => citedIds.has(source.id));
  const amendment = run.amendments.find(
    (item) => item.id === result?.amendment_id,
  );
  const original = amendment?.original_text.trim();
  const originalSource =
    original && result?.counter_language?.trim() === original
      ? run.evidence.find(
          (source) =>
            amendment?.evidence_ids.includes(source.id) &&
            source.locator.endsWith(", original") &&
            source.text.includes(original),
        )
      : undefined;
  const counterRule =
    result?.fallback_id?.match(/^PB-\d+/)?.[0] ??
    result?.fallback_id ??
    (result?.policy_refs.length === 1 ? result.policy_refs[0] : undefined);
  const counterBasis =
    originalSource ??
    (counterRule ? policyPassage(sources, counterRule) : undefined);
  const findingSources = result?.citations.filter((citation) =>
    sources.some(
      (source) =>
        source.id === citation.evidence_id &&
        ["pdf", "pdf_scanned", "image", "context"].includes(source.kind),
    ),
  );
  const sourceLink = (label: string, source?: Evidence, quote?: string) =>
    source ? (
      <>
        {label}
        {"\u00a0"}
        <button
          type="button"
          className="inline-citation"
          aria-label={`${label} · ${citationLabel(run, source.id)}`}
          title={citationLabel(run, source.id)}
          onClick={() => showEvidence(source.id, quote)}
        >
          {inlineCitationLabel(run, source)}
        </button>
      </>
    ) : (
      label
    );
  const relatedSources = new Map(
    result?.dependent_clauses.map((clause) => [
      clause,
      relatedClausePassage(sources, clause),
    ]),
  );
  const linkedInReasoning = new Set<string>();
  const reasoning = (result?.rationale || "No reasoning is available.")
    .split(clauseMentions)
    .map((part, i) =>
      i % 2 === 0
        ? part
        : part.split(clauseNumbers).map((text, index) => {
            const source = relatedSources.get(text);
            if (!source) return text;
            linkedInReasoning.add(source.id);
            return (
              <Fragment key={index}>{sourceLink(text, source, text)}</Fragment>
            );
          }),
    );
  return (
    <div className="panel assessment-card">
      <h3 className="card-heading clause-assessment-heading">
        {draft && result ? "AI assessment draft" : "AI assessment"}
      </h3>
      {!result ? (
        <div className="assessment-row">
          <span className="assessment-row-label">Reasoning</span>
          <p className="assessment-row-value">No assessment yet.</p>
        </div>
      ) : (
        <>
          <p className="assessment-copy">{result.actual_change}</p>
          <div className="assessment-row">
            <span className="assessment-row-label">Recommendation</span>
            <div className="assessment-row-value">
              <Pill value={result.recommendation} />
            </div>
          </div>
          <div className="assessment-row">
            <span className="assessment-row-label">Reasoning</span>
            <p className="assessment-row-value clause-text">
              {reasoning}
              <InlineCitations
                run={run}
                citations={result.citations.filter(
                  (citation) => !linkedInReasoning.has(citation.evidence_id),
                )}
                showEvidence={showEvidence}
              />
            </p>
          </div>
          {(result.classification || result.policy_refs.length > 0) && (
            <div className="assessment-row">
              <span className="assessment-row-label">Playbook</span>
              <div className="assessment-row-value">
                {result.classification && (
                  <Pill value={result.classification} />
                )}
                {result.policy_refs.length > 0 && (
                  <div className="assessment-reference-links">
                    {result.policy_refs.map((rule) => (
                      <span key={rule}>
                        {sourceLink(rule, policyPassage(sources, rule), rule)}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
          {result.conditions.length > 0 && (
            <div className="assessment-row">
              <span className="assessment-row-label">Conditions</span>
              <div className="assessment-row-value">
                {result.conditions.map((condition, i) => (
                  <div className="assessment-condition" key={i}>
                    <span className="pill blue">
                      {condition.met === true
                        ? "Met"
                        : condition.met === false
                          ? "Not met"
                          : "Unknown"}
                    </span>
                    <p>
                      {condition.description}
                      <InlineCitations
                        run={run}
                        citations={condition.evidence_ids.map(
                          (evidence_id) => ({
                            evidence_id,
                          }),
                        )}
                        showEvidence={showEvidence}
                      />
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
          {result.recommendation === "escalate" &&
            result.approval_roles.length > 0 && (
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
              <div className="assessment-row-value assessment-reference-links">
                {result.dependent_clauses.map((clause) => (
                  <span key={clause}>
                    {sourceLink(clause, relatedSources.get(clause), clause)}
                  </span>
                ))}
              </div>
            </div>
          )}
          {result.counter_language && (
            <div className="assessment-row">
              <span className="assessment-row-label">Counter-language</span>
              <div className="assessment-row-value">
                <p className="clause-text">{result.counter_language}</p>
                <small className="source-note">
                  Draft for counsel review.{" "}
                  {counterBasis &&
                    sourceLink(
                      originalSource ? "Original wording" : (counterRule ?? ""),
                      counterBasis,
                      originalSource ? original : counterRule,
                    )}
                </small>
              </div>
            </div>
          )}
          {(result.cross_document_flags.length > 0 ||
            result.uncertainty.length > 0) && (
            <div className="assessment-row">
              <span className="assessment-row-label">Findings & gaps</span>
              <div className="assessment-row-value">
                <ul className="flag-list" style={{ margin: 0 }}>
                  {[...result.cross_document_flags, ...result.uncertainty].map(
                    (item, i) => (
                      <li key={i}>{item}</li>
                    ),
                  )}
                </ul>
                {result.cross_document_flags.length > 0 && findingSources && (
                  <InlineCitations
                    run={run}
                    citations={findingSources}
                    showEvidence={showEvidence}
                    showSourceNames
                  />
                )}
              </div>
            </div>
          )}
          {result.hard_line && result.classification !== "non_negotiable" && (
            <div
              className="inline-alert"
              style={{ marginTop: 16, marginBottom: 0 }}
            >
              <strong>Non-negotiable protection.</strong> Review or escalation
              cannot waive this playbook restriction.
            </div>
          )}
        </>
      )}
    </div>
  );
}
