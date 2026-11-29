import type { RunDetail } from "./types";
import { ClauseAssessment } from "./ClauseAssessment";
import { ClauseEvidence } from "./ClauseEvidence";
import { ClauseWording } from "./ClauseWording";
import { Icon } from "./ui";

export function ExtractedReview({
  run,
  showEvidence,
}: {
  run: RunDetail;
  showEvidence: (id: string, quote?: string, wholeDocument?: boolean) => void;
}) {
  const draft =
    run.assessment_draft?.version === run.version ? run.assessment_draft : null;
  const assessments = new Map(
    draft?.output.clauses.map((clause) => [clause.amendment_id, clause]),
  );

  return (
    <section className="panel panel-pad" aria-label="Extracted review">
      <div className="section-title">
        <h2>{draft ? "Draft findings" : "Extracted amendments"}</h2>
      </div>
      {run.amendments.map((amendment) => {
        const assessment = assessments.get(amendment.id);
        return (
          <details className="extracted-clause" key={amendment.id} open>
            <summary className="disclosure-heading">
              <span>
                Clause {amendment.clause_ref}
                {amendment.clause_title ? ` · ${amendment.clause_title}` : ""}
              </span>
              <Icon name="arrow" size={16} />
            </summary>
            <ClauseWording
              amendment={amendment}
              run={run}
              showEvidence={showEvidence}
            />
            <ClauseAssessment
              result={assessment}
              draft
              run={run}
              showEvidence={showEvidence}
            />
            <ClauseEvidence
              run={run}
              amendment={amendment}
              assessment={assessment}
              showEvidence={showEvidence}
            />
          </details>
        );
      })}
    </section>
  );
}
