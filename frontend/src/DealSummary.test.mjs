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

test("cover note retains the merchant note and source without saved or draft AI assessment", () => {
  const note = "Please consider our proposed amendments.";
  const coverNote = renderToStaticMarkup(
    createElement(CoverNoteReview, {
      run: {
        ...run,
        matter: { cover_note: note },
        evidence: [
          ...run.evidence,
          {
            id: "note",
            source_id: "cover_note",
            source_name: "Merchant counsel cover note",
            kind: "context",
            locator: "cover_note",
            text: note,
          },
        ],
        cover_note_assessment: draft.text,
        cover_note_findings: findings,
        cover_note_citations: findings.flatMap((finding) => finding.citations),
        assessment_draft: {
          version: run.version,
          output: { cover_note_assessment: "Unverified AI draft text." },
        },
      },
      showEvidence: () => {},
    }),
  );
  assert.match(coverNote, /Please consider our proposed amendments\./);
  assert.match(coverNote, /Deal registry · Merchant counsel’s cover note/);
  assert.doesNotMatch(coverNote, /AI assessment|Unverified AI draft text/);
  assert.doesNotMatch(coverNote, /The first change needs negotiation/);
  assert.doesNotMatch(coverNote, /markup\.docx|agreement\.pdf|<details/);
});

test("cover-note section stays absent when only a saved AI assessment remains", () => {
  const html = renderToStaticMarkup(
    createElement(CoverNoteReview, {
      run: { ...run, cover_note_assessment: draft.text },
      showEvidence: () => {},
    }),
  );
  assert.equal(html, "");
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

test("extracted cover note remains visible when the matter field is empty", () => {
  const html = renderToStaticMarkup(
    createElement(CoverNoteReview, {
      run: {
        ...run,
        matter: { cover_note: "" },
        evidence: [
          {
            id: "note",
            source_id: "cover_note",
            source_name: "Merchant counsel cover note",
            kind: "context",
            locator: "cover_note",
            text: "The original extracted merchant note.",
          },
        ],
      },
      showEvidence: () => {},
    }),
  );
  assert.match(html, /The original extracted merchant note\./);
  assert.match(html, /inline-citation/);
  assert.doesNotMatch(html, /AI assessment/);
});
