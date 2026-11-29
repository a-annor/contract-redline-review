import type { Amendment, RunDetail } from "./types";
import { InlineCitations } from "./ClauseEvidence";

export function ClauseWording({
  amendment,
  run,
  showEvidence,
}: {
  amendment: Amendment;
  run: RunDetail;
  showEvidence: (id: string, quote?: string) => void;
}) {
  const ids = new Set(amendment.evidence_ids);
  const passages = run.evidence.filter((item) => ids.has(item.id));
  const versions = [
    {
      version: "original",
      title: "Original wording",
      text: amendment.original_text,
      empty: "No original wording supplied.",
    },
    {
      version: "proposed",
      title: "Merchant proposal",
      text: amendment.proposed_text,
      empty: "Deleted in the merchant proposal.",
    },
  ];
  return (
    <div className="diff-grid">
      {versions.map(({ version, title, text, empty }) => {
        const refs = passages.filter((passage) => {
          const match = /,\s*(original|proposed)\s*$/i.exec(passage.locator);
          if (match) return match[1].toLowerCase() === version;
          return (
            text &&
            passage.text
              .replace(/\s+/g, " ")
              .includes(text.replace(/\s+/g, " ").trim())
          );
        });
        return (
          <div className="diff-pane" key={version}>
            <div className="diff-title">{title}</div>
            <p className="clause-text">
              {text || empty}
              <InlineCitations
                run={run}
                citations={refs.map(({ id }) => ({ evidence_id: id }))}
                showEvidence={showEvidence}
              />
            </p>
          </div>
        );
      })}
    </div>
  );
}
