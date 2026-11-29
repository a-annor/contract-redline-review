import type { Run } from "./types";

type Snapshot = Pick<Run, "version" | "updated_at">;

/** Store timestamps are UTC ISO strings; string comparison preserves microseconds. */
export function isOlderSnapshot(
  incoming: Snapshot,
  current: Snapshot,
): boolean {
  if (incoming.version !== current.version)
    return incoming.version < current.version;
  return Boolean(
    incoming.updated_at &&
      current.updated_at &&
      incoming.updated_at < current.updated_at,
  );
}
