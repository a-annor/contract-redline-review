type Direction = "ascending" | "descending";
export type SortState = { key: string; direction: Direction } | null;
type SortValue = string | number | null | undefined;
export type SortColumns<T> = Record<string, (row: T) => SortValue>;
const collator = new Intl.Collator("en", {
  numeric: true,
  sensitivity: "base",
});

export function nextSort(current: SortState, key: string): SortState {
  if (current?.key !== key) return { key, direction: "ascending" };
  return current.direction === "ascending"
    ? { key, direction: "descending" }
    : null;
}

/** Missing values remain last in either direction; equal values retain input order. */
export function sortRows<T>(
  rows: T[],
  columns: SortColumns<T>,
  sort: SortState,
): T[] {
  if (!sort) return rows;
  const value = columns[sort.key];
  return rows
    .map((row, index) => ({ row, index }))
    .sort((a, b) => {
      const left = value(a.row);
      const right = value(b.row);
      const missingLeft =
        left == null ||
        left === "" ||
        (typeof left === "number" && !Number.isFinite(left));
      const missingRight =
        right == null ||
        right === "" ||
        (typeof right === "number" && !Number.isFinite(right));
      if (missingLeft || missingRight)
        return Number(missingLeft) - Number(missingRight) || a.index - b.index;
      const compared =
        typeof left === "number" && typeof right === "number"
          ? left - right
          : collator.compare(String(left), String(right));
      return (
        (sort.direction === "ascending" ? compared : -compared) ||
        a.index - b.index
      );
    })
    .map(({ row }) => row);
}
