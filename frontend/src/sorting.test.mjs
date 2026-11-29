import test from "node:test";
import assert from "node:assert/strict";
import { nextSort, sortRows } from "./sorting.ts";

const asc = { key: "value", direction: "ascending" };
const desc = { key: "value", direction: "descending" };
const values = { value: (row) => row.value };

test("three clicks cycle ascending, descending, original; switching columns starts ascending", () => {
  const first = nextSort(null, "value");
  const second = nextSort(first, "value");
  assert.deepEqual(first, asc);
  assert.deepEqual(second, desc);
  assert.equal(nextSort(second, "value"), null);
  assert.deepEqual(nextSort(second, "other"), {
    key: "other",
    direction: "ascending",
  });
});

test("text sorts A to Z and Z to A with natural clause ordering", () => {
  const rows = ["Zulu", "alpha", "Bravo"].map((value) => ({ value }));
  assert.deepEqual(
    sortRows(rows, values, asc).map((row) => row.value),
    ["alpha", "Bravo", "Zulu"],
  );
  assert.deepEqual(
    sortRows(rows, values, desc).map((row) => row.value),
    ["Zulu", "Bravo", "alpha"],
  );
  assert.deepEqual(
    sortRows([{ value: "15.10" }, { value: "15.2" }], values, asc).map(
      (row) => row.value,
    ),
    ["15.2", "15.10"],
  );
});

test("dates sort chronologically; missing and invalid dates stay last in either direction", () => {
  const rows = ["2026-12-01", "", "2025-11-20", "invalid", "2026-01-05"].map(
    (value) => ({ value }),
  );
  const dates = { value: (row) => (row.value ? Date.parse(row.value) : null) };
  assert.deepEqual(
    sortRows(rows, dates, asc).map((row) => row.value),
    ["2025-11-20", "2026-01-05", "2026-12-01", "", "invalid"],
  );
  assert.deepEqual(
    sortRows(rows, dates, desc).map((row) => row.value),
    ["2026-12-01", "2026-01-05", "2025-11-20", "", "invalid"],
  );
});

test("numeric values and review ratios sort numerically with stable ties", () => {
  const rows = [
    { id: "ten", value: 10 },
    { id: "two-a", value: 2 },
    { id: "two-b", value: 2 },
    { id: "missing", value: null },
  ];
  assert.deepEqual(
    sortRows(rows, values, asc).map((row) => row.id),
    ["two-a", "two-b", "ten", "missing"],
  );
  assert.deepEqual(
    sortRows(rows, values, desc).map((row) => row.id),
    ["ten", "two-a", "two-b", "missing"],
  );
  const progress = [
    { confirmed: 2, total: 10 },
    { confirmed: 1, total: 2 },
  ];
  assert.equal(
    sortRows(progress, { value: (row) => row.confirmed / row.total }, desc)[0],
    progress[1],
  );
});

test("sorting does not mutate inputs and reset restores incoming order", () => {
  const rows = Object.freeze([{ value: "Zulu" }, { value: "Alpha" }]);
  assert.deepEqual(
    sortRows(rows, values, asc).map((row) => row.value),
    ["Alpha", "Zulu"],
  );
  assert.deepEqual(
    rows.map((row) => row.value),
    ["Zulu", "Alpha"],
  );
  assert.equal(sortRows(rows, values, null), rows);
});
