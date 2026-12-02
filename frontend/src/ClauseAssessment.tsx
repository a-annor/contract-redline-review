import { Fragment } from "react";
import type { Assessment, Clause, Evidence, RunDetail } from "./types";
import { InlineCitations, RecommendationReason } from "./ClauseEvidence";
import { citationLabel, policyPassage } from "./citations";
import { Pill, roleNames } from "./ui";
import { relatedClausePassage } from "./assessmentEvidence";

const clauseNumber = String.raw`\d+(?:\.\d+)+(?:\([a-z0-9]+\))?`;
const clauseMentions = new RegExp(
  String.raw`(\bclauses?\s+${clauseNumber}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+)${clauseNumber})*)`,
  "gi",
);
const clauseNumbers = new RegExp(`(${clauseNumber})`, "gi");

const normaliseWording = (wording: string) =>
  wording.trim().replace(/\s+/g, " ");

export function hasClauseOverride({
  assessment,
  original_assessment: original,
}: Clause) {
  return Boolean(
    original &&
      (assessment.recommendation !== original.recommendation ||
        assessment.rationale !== original.rationale ||
        (assessment.counter_language ?? "") !==
          (original.counter_language ?? "") ||
        assessment.approval_roles.length !== original.approval_roles.length ||
        assessment.approval_roles.some(
          (role) => !original.approval_roles.includes(role),
        )),
  );
}

export function ClauseAssessment({
  result,
  draft = false,
  heading,
  reasoningLabel = "Reasoning",
  recommendationLabel = "Recommendation",
  showRecommendation = true,
  run,
  showEvidence,
}: {
  result?: Assessment;
  draft?: boolean;
  heading?: string | null;
  reasoningLabel?: string;
  recommendationLabel?: string;
  showRecommendation?: boolean;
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
  const counterLanguage = result?.counter_language?.replace(
    /^Proposed wording:\s*/i,
    "",
  );
  const counterText = normaliseWording(counterLanguage ?? "");
  const clausePrefix = `${amendment?.clause_ref} `;
  const unnumberedCounter = counterText.startsWith(clausePrefix)
    ? counterText.slice(clausePrefix.length)
    : counterText;
  const originalSource =
    original && unnumberedCounter === normaliseWording(original)
      ? run.evidence.find(
          (source) =>
            amendment?.evidence_ids.includes(source.id) &&
            source.locator.endsWith(", original") &&
            normaliseWording(source.text).includes(unnumberedCounter),
        )
      : undefined;
  const policyRefs = result?.policy_refs ?? [];
  const clauseRules = policyRefs.filter((rule) => /^PB-\d+$/.test(rule));
  const counterRule =
    result?.fallback_id?.match(/^PB-\d+/)?.[0] ??
    result?.fallback_id ??
    (policyRefs.length === 1 ? policyRefs[0] : undefined) ??
    (clauseRules.length === 1 ? clauseRules[0] : undefined);
  const counterBasis =
    originalSource ??
    (counterRule ? policyPassage(sources, counterRule) : undefined);
  const priorScope =
    result?.fallback_id === "G4"
      ? result.conditions.find(
          (condition) => condition.prior_concession_check === "same_or_narrower_scope",
        )
      : undefined;
  const priorWordingCitations = (priorScope?.evidence_ids ?? [])
    .filter(
      (id) =>
        !amendment?.evidence_ids.includes(id) &&
        run.evidence.some((source) => source.id === id && source.filename),
    )
    .map((evidence_id) => ({ evidence_id }));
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
          {citationLabel(run, source.id)}
        </button>
      </>
    ) : (
      label
    );
  const relatedSources = new Map(
    result?.dependent_clauses.map((clause) => [
      clause,
      relatedClausePassage(run.evidence, clause),
    ]),
  );
  const linkedInReasoning = new Set<string>();
  const reasoning = (result?.rationale || "No reasoning is available.")
    .split(clauseMentions)
    .map((part, i) =>
      i % 2 === 0
        ? part
        : part.split(clauseNumbers).map((text, index) => {
            const passage = relatedSources.get(text);
            if (!passage) return text;
            const { source, quote } = passage;
            linkedInReasoning.add(source.id);
            return (
              <Fragment key={index}>{sourceLink(text, source, quote)}</Fragment>
            );
          }),
    );
  return (
    <div className="panel assessment-card">
      {heading !== null && (
        <h3 className="card-heading clause-assessment-heading">
          {heading ??
            (draft && result ? "AI assessment draft" : "AI assessment")}
        </h3>
      )}
      {!result ? (
        <div className="assessment-row">
          <span className="assessment-row-label">{reasoningLabel}</span>
          <p className="assessment-row-value">No assessment yet.</p>
        </div>
      ) : (
        <>
          <p className="assessment-copy">{result.actual_change}</p>
          {showRecommendation && (
            <div className="assessment-row">
              <span className="assessment-row-label">{recommendationLabel}</span>
              <div className="assessment-row-value">
                <Pill value={result.recommendation} />
                {result.recommendation_reason && (
                  <RecommendationReason
                    reason={result.recommendation_reason}
                    run={run}
                    showEvidence={showEvidence}
                  />
                )}
              </div>
            </div>
          )}
          <div className="assessment-row">
            <span className="assessment-row-label">{reasoningLabel}</span>
            <p className="assessment-row-value clause-text">
              {reasoning}
              <InlineCitations
                run={run}
                citations={(
                  result.rationale_citations ?? result.citations
                ).filter(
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
          {showRecommendation && result.recommendation === "escalate" &&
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
              <ul className="assessment-row-value related-clause-links">
                {result.dependent_clauses.map((clause) => {
                  const passage = relatedSources.get(clause);
                  const label = /^(?:clause|section|schedule)\b/i.test(clause)
                    ? clause
                    : `${clause.includes(".") ? "Clause" : "Section"} ${clause}`;
                  return (
                    <li key={clause}>
                      {label}{" "}
                      {passage ? (
                        <InlineCitations
                          run={run}
                          citations={[
                            {
                              evidence_id: passage.source.id,
                              quote: passage.quote,
                            },
                          ]}
                          showEvidence={showEvidence}
                        />
                      ) : (
                        <span className="source-note">
                          {" "}
                          · Source unavailable
                        </span>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
          {counterLanguage && (
            <div className="assessment-row">
              <span className="assessment-row-label">
                Proposed counter-language
              </span>
              <div className="assessment-row-value">
                <p className="clause-text">{counterLanguage}</p>
                {(counterBasis || priorWordingCitations.length > 0) && (
                  <small className="source-note">
                    {counterBasis &&
                      sourceLink(
                        originalSource ? "Original wording" : (counterRule ?? ""),
                        counterBasis,
                        originalSource ? original : counterRule,
                      )}
                    <InlineCitations
                      run={run}
                      citations={priorWordingCitations}
                      showEvidence={showEvidence}
                    />
                  </small>
                )}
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
                      <li className="clause-text" key={i}>
                        {typeof item === "string" ? item : item.text}
                        {typeof item !== "string" && (
                          <InlineCitations
                            run={run}
                            citations={item.citations}
                            showEvidence={showEvidence}
                          />
                        )}
                      </li>
                    ),
                  )}
                </ul>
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
