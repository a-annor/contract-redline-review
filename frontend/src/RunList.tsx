import { useMemo, useState } from "react";
import type { Run } from "./types";
import { SortHeader, useSortedRows } from "./SortHeader";
import {
  Empty,
  Icon,
  Loading,
  Pill,
  ProgressBar,
  Select,
  field,
  formatDate,
  humanize,
} from "./ui";

const matterStatuses = [
  "processing",
  "ready_for_review",
  "in_progress",
  "escalated",
  "returned",
  "negotiated",
  "signed",
  "failed",
] as const;

export function RunList({
  runs,
  loading,
  open,
  create,
  archive,
}: {
  runs: Run[];
  loading: boolean;
  open: (id: string) => void;
  create: () => void;
  archive: (run: Run) => Promise<void>;
}) {
  const [archivedView, setArchivedView] = useState(false);
  const [archivingId, setArchivingId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const scopedRuns = useMemo(
    () => runs.filter((run) => Boolean(run.archived) === archivedView),
    [runs, archivedView],
  );
  const visible = useMemo(
    () =>
      scopedRuns.filter(
        (run) =>
          (filter === "all" || run.matter_status === filter) &&
          `${run.title} ${run.merchant_name}`
            .toLowerCase()
            .includes(query.trim().toLowerCase()),
      ),
    [scopedRuns, query, filter],
  );
  const sorted = useSortedRows(visible, {
    title: (run) => run.title,
    merchant: (run) => run.merchant_name,
    target: (run) =>
      run.target_signature ? Date.parse(run.target_signature) : null,
    status: (run) => humanize(run.matter_status),
    progress: (run) =>
      run.progress?.total ? run.progress.confirmed / run.progress.total : null,
  });
  const stats = [
    { label: "Ready for review", status: "ready_for_review" },
    { label: "In progress", status: "in_progress" },
    { label: "In escalation review", status: "escalated" },
  ];
  return (
    <>
      <div className="page-heading">
        <h1>{archivedView ? "Archived runs" : "Matters"}</h1>
        <div className="button-row">
          <button
            className="button text"
            onClick={() => {
              setArchivedView(!archivedView);
              setFilter("all");
              setQuery("");
            }}
          >
            {archivedView ? "View active runs" : "Archived runs"}
          </button>
          <button className="button primary" onClick={create}>
            <Icon name="plus" size={15} />
            New run
          </button>
        </div>
      </div>
      <div className="stats stats-counsel">
        {stats.map((stat) => (
          <div className="stat" key={stat.status}>
            <div className="stat-label">{stat.label}</div>
            <div className="stat-value">
              {
                scopedRuns.filter(
                  (run) =>
                    run.matter_status === stat.status &&
                    (stat.status !== "escalated" || run.escalated),
                ).length
              }
            </div>
          </div>
        ))}
      </div>
      <div className="panel">
        <div className="toolbar">
          <div className="search">
            <Icon name="search" size={15} />
            <input
              aria-label="Search matters"
              placeholder="Search matters"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>
          <Select
            label="Filter matters"
            value={filter}
            onChange={setFilter}
            options={[
              { value: "all", label: "All statuses" },
              ...matterStatuses
                .filter(
                  (value) =>
                    value !== "returned" ||
                    scopedRuns.some((run) => run.matter_status === "returned"),
                )
                .map((value) => ({
                  value,
                  label: humanize(value),
                })),
            ]}
          />
        </div>
        {loading ? (
          <Loading />
        ) : !visible.length ? (
          <Empty
            title={
              scopedRuns.length
                ? "No matching matters"
                : archivedView
                  ? "No archived runs"
                  : "No matters yet"
            }
            action={
              !archivedView && !scopedRuns.length ? (
                <button className="button primary" onClick={create}>
                  New run
                </button>
              ) : undefined
            }
          >
            {scopedRuns.length
              ? "Try another search or status."
              : archivedView
                ? "Archived runs will appear here."
                : "Create a run to start a review."}
          </Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <SortHeader
                    label="Run title"
                    column="title"
                    sort={sorted.sort}
                    toggle={sorted.toggle}
                  />
                  <SortHeader
                    label="Merchant"
                    column="merchant"
                    sort={sorted.sort}
                    toggle={sorted.toggle}
                  />
                  <SortHeader
                    label="Target signature"
                    column="target"
                    sort={sorted.sort}
                    toggle={sorted.toggle}
                  />
                  <SortHeader
                    label="Status"
                    column="status"
                    sort={sorted.sort}
                    toggle={sorted.toggle}
                  />
                  <SortHeader
                    label="Progress"
                    column="progress"
                    sort={sorted.sort}
                    toggle={sorted.toggle}
                  />
                  <th aria-label="Run actions" />
                </tr>
              </thead>
              <tbody>
                {sorted.rows.map((run) => (
                  <tr
                    className="run-row"
                    key={run.id}
                    onClick={() => open(run.id)}
                  >
                    <td>
                      <button className="text-button">
                        <span className="row-title">{run.title}</span>
                      </button>
                    </td>
                    <td>{field(run.merchant_name)}</td>
                    <td>{formatDate(run.target_signature)}</td>
                    <td>
                      <Pill value={run.matter_status} />
                    </td>
                    <td>
                      <ProgressBar
                        value={run.progress?.confirmed ?? 0}
                        total={run.progress?.total ?? 0}
                      />
                    </td>
                    <td className="run-actions">
                      <button
                        className="button text"
                        disabled={archivingId === run.id}
                        aria-label={`${run.archived ? "Restore" : "Archive"} ${run.title}`}
                        onClick={(event) => {
                          event.stopPropagation();
                          setArchivingId(run.id);
                          void archive(run)
                            .catch(() => undefined)
                            .finally(() => setArchivingId(null));
                        }}
                      >
                        {archivingId === run.id
                          ? "Saving…"
                          : run.archived
                            ? "Restore"
                            : "Archive"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
