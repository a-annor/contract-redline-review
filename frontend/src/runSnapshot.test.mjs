import test from "node:test";
import assert from "node:assert/strict";
import { isOlderSnapshot } from "./runSnapshot.ts";

test("late evidence-view response cannot replace a same-version completed sign-off", () => {
  const earlierView = {
    version: 2,
    updated_at: "2026-11-28T15:10:01.123400+00:00",
  };
  const signOff = {
    version: 2,
    updated_at: "2026-11-28T15:10:01.123900+00:00",
  };
  assert.equal(isOlderSnapshot(earlierView, signOff), true);
  assert.equal(isOlderSnapshot(signOff, earlierView), false);
});
test("legal version takes precedence over timestamp", () => {
  assert.equal(
    isOlderSnapshot(
      { version: 1, updated_at: "2026-11-29T00:00:00+00:00" },
      { version: 2, updated_at: "2026-11-28T00:00:00+00:00" },
    ),
    true,
  );
});
test("equal snapshots and legacy records without timestamps remain compatible", () => {
  assert.equal(isOlderSnapshot({ version: 2 }, { version: 2 }), false);
  assert.equal(
    isOlderSnapshot(
      { version: 2, updated_at: "2026-11-28T15:10:01.123400+00:00" },
      { version: 2, updated_at: "2026-11-28T15:10:01.123400+00:00" },
    ),
    false,
  );
});
