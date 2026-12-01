import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

let server;
let DealSummary;
let CoverNoteReview;
before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL("../", import.meta.url)),
    optimizeDeps: { noDiscovery: true, include: [] },
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
  });
  ({ DealSummary } = await server.ssrLoadModule("/src/DealSummary.tsx"));
  ({ CoverNoteReview } = await server.ssrLoadModule(
    "/src/CoverNoteReview.tsx",
  ));
});
after(async () => server?.close());

const findings = [
  {
    text: "The first change needs negotiation.",
    citations: [{ evidence_id: "markup", quote: "Proposed terms." }],
  },
  {
    text: "A separate source supports the second finding.",
    citations: [{ evidence_id: "attachment", quote: "Prior terms." }],
  },
];
const draft = {
  text: findings.map((finding) => finding.text).join(" "),
  evidence_ids: ["markup", "attachment"],
  findings,
};
const run = {
  matter: {},
  version: 1,
  evidence: [
    {
      id: "markup",
      source_id: "markup",
      source_name: "markup.docx",
      kind: "docx",
      locator: "clause 4.1, paragraph 2, proposed",
      text: "Proposed terms.",
    },
    {
      id: "attachment",
      source_id: "attachment",
      source_name: "agreement.pdf",
      kind: "pdf",
      locator: "page 3",
      page: 3,
      text: "Prior terms.",
    },
  ],
  summary: { ...draft, edited: false, stale: false, ai_draft: draft },
};

function summaryMarkup(summary = run.summary, accepted = false) {
  return renderToStaticMarkup(
    createElement(DealSummary, {
      run: { ...run, summary },
      busy: false,
      assessmentReady: true,
      accepted,
      acceptedTitle: "Your deal summary",
      editText: null,
      error: "",
      needsReview: false,
      canAccept: true,
      showEvidence: () => {},
    }),
  );
}

test("AI summary gathers source links below the draft text", () => {
  const markup = summaryMarkup();
  const [draftText, sources] = markup.split("<h3>Sources</h3>");
  assert.ok(sources);
  assert.match(draftText, /The first change needs negotiation\./);
  assert.match(draftText, /A separate source supports the second finding\./);
  assert.doesNotMatch(draftText, /inline-citation/);
  assert.match(sources, /markup\.docx · Clause 4\.1/);
  assert.match(sources, /agreement\.pdf · Page 3/);
});

test("cover-note paragraphs keep only their own inline sources", () => {
  const coverNote = renderToStaticMarkup(
    createElement(CoverNoteReview, {
      run: {
        ...run,
        cover_note_assessment: draft.text,
        cover_note_findings: findings,
        cover_note_citations: findings.flatMap((finding) => finding.citations),
      },
      documentCoveredEvidenceIds: [],
      showEvidence: () => {},
    }),
  );
  const paragraphs = coverNote.match(/<p class="clause-text">.*?<\/p>/g);
  assert.equal(paragraphs.length, 2);
  assert.match(paragraphs[0], /markup\.docx · Clause 4\.1/);
  assert.doesNotMatch(paragraphs[0], /agreement\.pdf/);
  assert.match(paragraphs[1], /agreement\.pdf · Page 3/);
  assert.doesNotMatch(paragraphs[1], /markup\.docx/);
});

test("edited counsel summary does not inherit AI citations", () => {
  const markup = summaryMarkup(
    { ...run.summary, text: "Counsel's revised position.", edited: true },
    true,
  );
  assert.match(markup, /<details[^>]*>[\s\S]*Draft AI deal summary/);
  const counselCopy = markup.slice(markup.indexOf("</details>") + 10);
  assert.match(counselCopy, /Counsel&#x27;s revised position/);
  assert.doesNotMatch(counselCopy, /inline-citation/);
});

test("saved older reviews retain their flat source links", () => {
  const { findings: unused, ...legacyDraft } = draft;
  const markup = summaryMarkup({
    ...legacyDraft,
    edited: false,
    stale: false,
    ai_draft: legacyDraft,
  });
  const [draftText, sources] = markup.split("<h3>Sources</h3>");
  assert.doesNotMatch(draftText, /inline-citation/);
  assert.match(sources, /markup\.docx · Clause 4\.1/);
  assert.match(sources, /agreement\.pdf · Page 3/);
});
