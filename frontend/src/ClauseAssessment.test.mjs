import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

test("saved counter wording links to the original wording, fallback or signed agreement", async (t) => {
  const server = await createServer({
    root: fileURLToPath(new URL("../", import.meta.url)),
    optimizeDeps: { noDiscovery: true, include: [] },
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
  });
  t.after(() => server.close());
  const { ClauseAssessment } = await server.ssrLoadModule("/src/ClauseAssessment.tsx");
  const saved = JSON.parse(
    readFileSync(new URL("../../demo/reviews.json", import.meta.url), "utf8"),
  );
  const rows = new Map();
  for (const { run } of saved) {
    for (const { amendment, assessment } of run.clauses) {
      if (!assessment.counter_language) continue;
      const label = `${run.matter.matter_id}/${amendment.clause_ref}`;
      const markup = renderToStaticMarkup(
        createElement(ClauseAssessment, { result: assessment, run, showEvidence() {} }),
      );
      const row = markup.split("Proposed counter-language</span>")[1]?.split("</div>")[0];
      assert.match(row ?? "", /class="inline-citation"/, label);
      rows.set(label, row);
    }
  }
  assert.match(rows.get("M-002/15.2"), /PB-01/);
  assert.match(rows.get("M-003/7.3"), /signed.scan.*page 8/i);
  assert.match(rows.get("M-005/7.1"), /Original wording/);
});

test("Velora shows why the AI was inconclusive and identifies the recorded human action", async (t) => {
  const server = await createServer({
    root: fileURLToPath(new URL("../", import.meta.url)),
    optimizeDeps: { noDiscovery: true, include: [] },
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
  });
  t.after(() => server.close());
  const { ClauseDetail } = await server.ssrLoadModule("/src/ClauseDetail.tsx");
  const { ClauseDecisionTable } = await server.ssrLoadModule("/src/ClauseDecisionTable.tsx");
  const { OverallAssessment } = await server.ssrLoadModule("/src/OverallAssessment.tsx");
  const saved = JSON.parse(
    readFileSync(new URL("../../demo/reviews.json", import.meta.url), "utf8"),
  );
  const { run } = saved.find(({ run }) => run.matter.matter_id === "M-002");
  const cap = run.clauses.find(({ amendment }) => amendment.clause_ref === "15.2");
  const clause = { ...cap, inconclusive: true, required_evidence_ids: [] };
  const renderDetail = (clause) => renderToStaticMarkup(createElement(ClauseDetail, {
    clause, run, isCounsel: true, documentCoveredEvidenceIds: [],
    showEvidence() {}, override() {}, confirm() {}, async recordDecision() {},
  }));
  const pending = { ...clause, confirmed: false, counsel_comment: undefined };
  const pendingMarkup = renderDetail(pending);
  const reason = pendingMarkup.match(/<p class="assessment-recommendation-reason">([\s\S]*?)<\/p>/)?.[1];
  assert.match(reason ?? "", /Fees actually paid in the preceding 12 months\./);
  assert.doesNotMatch(reason ?? "", /fee-based limb cannot be determined/);
  assert.match(pendingMarkup, /fee-based limb cannot be determined/);
  assert.match(reason ?? "", /inline-citation/);
  assert.doesNotMatch(pendingMarkup, /Draft recommendation|Escalate to<|exceeds the highest fallback floor/);
  const selectedEscalation = /aria-pressed="true"[^>]*>Escalate<\/button>/;
  assert.doesNotMatch(pendingMarkup, selectedEscalation);
  const recordedMarkup = renderDetail(clause);
  assert.match(recordedMarkup, selectedEscalation);
  assert.doesNotMatch(recordedMarkup, /Counsel chose to/);
  const pendingRun = {
    ...run, escalations: [], clauses: [pending], reviewed: false,
    progress: { confirmed: 0, total: 1 }, review_blockers: [],
    document_progress: { opened: 0, total: 1, available: false },
    next_step: "escalate", next_step_reason: "Clause 15.2 needs General Counsel sign-off.",
  };
  const table = renderToStaticMarkup(createElement(ClauseDecisionTable, {
    run: pendingRun, openClause() {},
  }));
  assert.match(table, />Inconclusive<\/span><\/td><td><\/td>/);
  assert.match(table, /Awaiting counsel/);
  const overall = renderToStaticMarkup(createElement(OverallAssessment, {
    run: pendingRun, isCounsel: true, hasCurrentEscalation: false, openClause() {}, showEvidence() {},
    async saveSummary() {}, async completeReview() {},
  }));
  assert.match(overall, /Next step: Pending counsel review/);
  assert.doesNotMatch(overall, /Proposed next step: Escalate/);

  const reviewed = renderToStaticMarkup(createElement(OverallAssessment, {
    run: {
      ...pendingRun, clauses: [clause], reviewed: true,
      progress: { confirmed: 1, total: 1 },
      next_step_reason: "Clause 15.2 needs General Counsel sign-off. Reject clause 1.5 because it narrows the indemnity.",
    },
    isCounsel: true, hasCurrentEscalation: false, openClause() {}, showEvidence() {},
    async saveSummary() {}, async completeReview() {},
  }));
  assert.match(reviewed, /class="assessment-copy">Clause 15\.2 needs General Counsel sign-off\.<\/p>/);
  assert.match(reviewed, /<summary>More about the next step<\/summary><p class="clause-text">Reject clause 1\.5/);
});

test("a failed Quillstone assessment offers manual review immediately", async (t) => {
  const server = await createServer({
    root: fileURLToPath(new URL("../", import.meta.url)),
    optimizeDeps: { noDiscovery: true, include: [] },
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
  });
  t.after(() => server.close());
  const { MatterReview } = await server.ssrLoadModule("/src/MatterReview.tsx");
  const saved = JSON.parse(
    readFileSync(new URL("../../demo/reviews.json", import.meta.url), "utf8"),
  );
  const { run } = saved.find(({ run }) => run.matter.matter_id === "M-003");
  const actor = { id: "counsel-demo", role: "CC", name: "Commercial Counsel" };
  const markup = renderToStaticMarkup(createElement(MatterReview, {
    run: {
      ...run, merchant_name: "Quillstone Games Ltd", matter_status: "failed", status: "review_required",
      error: "The assessment needs correction: missing amendment.", clauses: [], events: [],
      next_step: null, next_step_reason: "", review_blockers: [], progress: { confirmed: 0, total: 5 },
      document_progress: { opened: 0, total: run.documents.length },
    },
    actor, actors: [actor], config: null, update() {}, back() {},
  }));
  assert.match(markup, /AI review inconclusive\. Your documents are saved\./);
  assert.match(markup, /Review manually<\/button>/);
  assert.match(markup, /Try again<\/button>/);
  assert.match(markup, /Extracted amendments/);
  assert.match(markup, /Clause 7\.3/);
});
