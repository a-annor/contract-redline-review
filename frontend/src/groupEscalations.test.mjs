import test from "node:test";
import assert from "node:assert/strict";
import { groupEscalations } from "./groupEscalations.ts";
const row = (id, status, submission_id = "packet-a", run_id = "run-a") => ({
  id,
  submission_id,
  run_id,
  merchant_name: "Control fixture",
  clause_ref: id,
  clause_title: "Control clause",
  status,
  requested_at: "2026-11-27T12:00:00+00:00",
  decided_at: status === "needs_review" ? null : "2026-11-28T12:00:00+00:00",
  version: 1,
  current: true,
  reason: "Control reason",
  target_signature: "2026-12-01",
});
test("three clauses in one request make one group; pending takes priority", () => {
  const rows = [
    row("1", "accepted"),
    row("2", "needs_review"),
    row("3", "declined"),
  ];
  const groups = groupEscalations(rows);
  assert.equal(groups.length, 1);
  assert.equal(groups[0].status, "needs_review");
  assert.equal(groups[0].clauses.length, 3);
  assert.equal(groups[0].decided_at, null);
});
test("mixed completed outcomes retain individual decisions and aggregate conservatively", () => {
  const group = groupEscalations([
    row("1", "accepted"),
    row("2", "declined"),
    row("3", "returned"),
  ])[0];
  assert.equal(group.status, "returned");
  assert.deepEqual(
    group.clauses.map((c) => c.status),
    ["accepted", "declined", "returned"],
  );
  assert.equal(
    groupEscalations([row("1", "accepted"), row("2", "declined")])[0].status,
    "declined",
  );
  assert.equal(
    groupEscalations([row("1", "accepted"), row("2", "accepted")])[0].status,
    "accepted",
  );
});
test("separate submissions and separate runs never merge; inputs are unchanged", () => {
  const rows = Object.freeze([
    row("1", "accepted"),
    row("2", "accepted", "packet-b"),
    row("3", "accepted", "packet-a", "run-b"),
  ]);
  assert.equal(groupEscalations(rows).length, 3);
  assert.equal(rows.length, 3);
});
test("packet dates use actual records; missing completed dates remain unknown", () => {
  const a = row("1", "accepted"),
    b = {
      ...row("2", "accepted"),
      decided_at: "2026-11-29T12:00:00+00:00",
      current: false,
    };
  const group = groupEscalations([a, b])[0];
  assert.equal(group.decided_at, b.decided_at);
  assert.equal(group.current, false);
  assert.equal(
    groupEscalations([a, { ...b, decided_at: null }])[0].decided_at,
    null,
  );
});
