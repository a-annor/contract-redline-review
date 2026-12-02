import test from "node:test";
import assert from "node:assert/strict";
import { citationLabel } from "./citations.ts";

const evidence = [
  {
    id: "pdf",
    source_id: "attachment",
    source_name: "terms.pdf",
    kind: "pdf",
    page: 2,
    locator: "page 2",
    text: "Terms.",
  },
  {
    id: "heading",
    source_id: "markup",
    source_name: "markup.docx",
    kind: "docx",
    source_hash: "h",
    locator: "paragraph 3",
    text: "7. RESERVE",
  },
  {
    id: "word",
    source_id: "markup",
    source_name: "markup.docx",
    kind: "docx",
    source_hash: "h",
    locator: "clause 7.1, paragraph 4, proposed",
    text: "Reserve wording.",
  },
  {
    id: "policy",
    source_id: "policy",
    source_name: "playbook.md",
    kind: "policy",
    locator: "PB-03 Reserve",
    text: "Policy.",
  },
  {
    id: "image",
    source_id: "message",
    source_name: "email.png",
    kind: "image",
    page: 1,
    locator: "Image 1",
    text: "Message.",
  },
];
const run = { evidence };

test("citation labels always include the document and its real page or section", () => {
  assert.equal(citationLabel(run, "pdf"), "[1] terms.pdf · Page 2");
  assert.equal(
    citationLabel(run, "word"),
    "[2] markup.docx · Clause 7.1 · RESERVE",
  );
  assert.equal(
    citationLabel(run, "policy"),
    "[3] Negotiation playbook · PB-03 Reserve",
  );
  assert.equal(citationLabel(run, "image"), "[4] email.png");
});

test("Word references without pagination never acquire a fabricated page", () => {
  const label = citationLabel(run, "word");
  assert.ok(label.includes("markup.docx"));
  assert.ok(!label.includes("Page"));
  assert.equal(citationLabel(run, "missing"), "Uncited");
});
