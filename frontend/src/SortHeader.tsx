import { useState } from "react";
import { nextSort, sortRows } from "./sorting";
import type { SortColumns, SortState } from "./sorting";
import "./sorting.css";

export function useSortedRows<T>(rows: T[], columns: SortColumns<T>) {
  const [sort, setSort] = useState<SortState>(null);
  return {
    rows: sortRows(rows, columns, sort),
    sort,
    toggle: (key: string) => setSort((current) => nextSort(current, key)),
  };
}

export function SortHeader({
  column,
  label,
  sort,
  toggle,
}: {
  column: string;
  label: string;
  sort: SortState;
  toggle: (key: string) => void;
}) {
  const direction = sort?.key === column ? sort.direction : "none";
  return (
    <th aria-sort={direction}>
      <button
        className="sort-header"
        onClick={() => toggle(column)}
        aria-label={`${label}: ${direction === "none" ? "sort ascending" : direction === "ascending" ? "sort descending" : "restore original order"}`}
      >
        {label}
        {direction !== "none" && (
          <span aria-hidden="true">
            {direction === "ascending" ? "↑" : "↓"}
          </span>
        )}
      </button>
    </th>
  );
}
