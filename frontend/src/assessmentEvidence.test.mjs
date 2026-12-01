import test from "node:test";
import assert from "node:assert/strict";
import { relatedClausePassage } from "./assessmentEvidence.ts";

const source = (id, locator, text, kind = "baseline") => ({
  id,
  locator,
  text,
  kind,
});

test("related references resolve subclauses, whole sections and schedules", () => {
  const evidence = [
    source(
      "rules",
      "3. Rules",
      "## 3. Rules\n\n**3.20** Different provision.\n**3.2** Relevant provision.",
    ),
    source(
      "security",
      "10. Security",
      "## 10. Security\n**10.1** Security duties.",
    ),
    source("schedule30", "Schedule 30", "Unrelated schedule."),
    source(
      "schedule3",
      "Schedule 3 — Processing",
      "## Schedule 3 — Processing\nProcessing duties.",
    ),
  ];
  assert.equal(
    relatedClausePassage(evidence, "3.2").quote,
    "**3.2** Relevant provision.",
  );
  assert.equal(relatedClausePassage(evidence, "10").source.id, "security");
  assert.equal(
    relatedClausePassage(evidence, "Schedule 3").source.id,
    "schedule3",
  );
  assert.equal(relatedClausePassage(evidence, "1"), undefined);
});

test("proposed tracked wording takes precedence and original-only wording is not presented as current", () => {
  const evidence = [
    source("baseline", "4. Settlement", "**4.1** Standard timing."),
    source("old", "clause 4.1, paragraph 20, original", "Old timing.", "docx"),
    source(
      "new",
      "clause 4.1, paragraph 20, proposed",
      "Proposed timing.",
      "docx",
    ),
  ];
  assert.equal(relatedClausePassage(evidence, "4.1").source.id, "new");
  assert.equal(relatedClausePassage(evidence.slice(1, 2), "4.1"), undefined);
  assert.equal(relatedClausePassage(evidence, "4.10"), undefined);
});

test("numeric and letter ranges link to a real containing section", () => {
  const section = source(
    "duties",
    "8. Duties",
    "## 8. Duties\n**8.1** Duties (a) through (d).\n**8.3** Additional duties.",
  );
  const evidence = [
    source("different", "80. Other", "Other section."),
    section,
  ];
  for (const reference of ["8.1–8.3", "8.1(a)–(d)", "clauses 8.1-8.3"]) {
    const result = relatedClausePassage(evidence, reference);
    assert.equal(result.source.id, "duties");
    assert.equal(result.quote, section.text);
    assert.equal(result.source.locator, "8. Duties");
  }
  assert.equal(relatedClausePassage(evidence, "8.1–9.1"), undefined);
});

test("range fallback can open an existing Word section heading", () => {
  const heading = source("heading", "paragraph 12", "8. DUTIES", "docx");
  const result = relatedClausePassage([heading], "8.1(a)–(d)");
  assert.equal(result.source, heading);
  assert.equal(result.quote, "8. DUTIES");
});
