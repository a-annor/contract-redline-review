import { useEffect, useId, useRef, useState } from "react";
import { request } from "./api";
import { ErrorBanner, Icon, Loading, Select, humanize, formatDate } from "./ui";
import "./overview.css";

interface OverviewData {
  filters: { areas: { value: string; label: string }[] };
  totals: { matters: number; waiting_decisions: number; failed: number };
  status_counts: Record<string, number>;
  decision_counts: Record<
    "needs_review" | "accepted" | "declined" | "returned",
    number
  >;
  weekly_counts: {
    date: string;
    new_matters: number;
    reviewed_matters: number;
    signed_matters: number;
  }[];
  classifications: { id: string; label: string }[];
  classification_trend: { date: string; counts: Record<string, number> }[];
  turnaround: { review: { average_seconds: number | null } };
}
const classificationIds = [
  "within_standard",
  "within_fallback",
  "outside_playbook",
  "non_negotiable",
];
const categoryColors = Array.from(
  { length: 10 },
  (_, index) => `var(--chart-${index + 1})`,
);
const linePatterns = [undefined, "7 4", "2 4", "9 4 2 4", "12 4 3 4"];

export function Overview({
  actorId,
  back,
}: {
  actorId: string;
  back: () => void;
}) {
  const [area, setArea] = useState("all");
  const [period, setPeriod] = useState("30");
  const [areas, setAreas] = useState([{ value: "all", label: "All areas" }]);
  const [data, setData] = useState<OverviewData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let current = true;
    let inFlight = false;
    setLoading(true);
    setData(null);
    setError("");
    const load = async () => {
      if (inFlight) return;
      inFlight = true;
      try {
        const query = new URLSearchParams({ actor_id: actorId, area, period });
        const value = await request<OverviewData>(`/overview?${query}`);
        if (current) {
          setData(value);
          setAreas(value.filters.areas);
          setError("");
        }
      } catch (failure) {
        if (current) setError((failure as Error).message);
      } finally {
        inFlight = false;
        if (current) setLoading(false);
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), 5000);
    return () => {
      current = false;
      window.clearInterval(timer);
    };
  }, [actorId, area, period, attempt]);

  return (
    <div className="gc-overview">
      <button className="back-link" onClick={back}>
        <Icon name="back" size={12} />
        All matters
      </button>
      <div className="page-heading">
        <h1>Overview</h1>
        <div className="gc-overview-filters">
          <div className="gc-filter">
            <label htmlFor="overview-area">Area</label>
            <Select
              id="overview-area"
              label="Area"
              value={area}
              onChange={setArea}
              options={areas}
            />
          </div>
          <div className="gc-filter">
            <label htmlFor="overview-period">Period</label>
            <Select
              id="overview-period"
              label="Period"
              value={period}
              onChange={setPeriod}
              options={[
                { value: "7", label: "Last 7 days" },
                { value: "30", label: "Last 30 days" },
                { value: "90", label: "Last 90 days" },
                { value: "all", label: "All recorded history" },
              ]}
            />
          </div>
        </div>
      </div>
      {error && (
        <div className="gc-refresh-error">
          <ErrorBanner
            message={
              data
                ? "We couldn’t refresh the overview. Please try again."
                : "We couldn’t load the overview. Please try again."
            }
          />
          <button
            className="button secondary"
            onClick={() => setAttempt((value) => value + 1)}
          >
            Try again
          </button>
        </div>
      )}
      {loading ? (
        <Loading>Loading overview…</Loading>
      ) : (
        data && (
          <>
            <section className="gc-section">
              <div className="gc-totals">
                {[
                  ["Total matters", data.totals.matters],
                  ["Waiting decisions", data.totals.waiting_decisions],
                  ["Failed reviews", data.totals.failed],
                ].map(([label, value]) => (
                  <div className="gc-total" key={label}>
                    <span>{label}</span>
                    <strong>{value}</strong>
                  </div>
                ))}
                <div className="gc-total">
                  <span>Average turnaround</span>
                  <strong>
                    {data.turnaround.review.average_seconds === null
                      ? "-"
                      : duration(data.turnaround.review.average_seconds)}
                  </strong>
                </div>
              </div>
              <div className="gc-trend-grid">
                <div>
                  <h3>Current matter status</h3>
                  <StatusChart counts={data.status_counts} />
                </div>
                <div>
                  <h3>Weekly workload</h3>
                  <TrendChart
                    dates={data.weekly_counts.map((day) => day.date)}
                    series={[
                      {
                        label: "New matters",
                        color: "var(--chart-1)",
                        values: data.weekly_counts.map(
                          (day) => day.new_matters,
                        ),
                      },
                      {
                        label: "Reviewed matters",
                        color: "var(--chart-2)",
                        values: data.weekly_counts.map(
                          (day) => day.reviewed_matters,
                        ),
                      },
                      {
                        label: "Signed matters",
                        color: "var(--chart-3)",
                        values: data.weekly_counts.map(
                          (day) => day.signed_matters,
                        ),
                      },
                    ]}
                    empty="No workload activity recorded in this period."
                  />
                </div>
              </div>
            </section>
            <section className="gc-section gc-exceptions">
              <div className="gc-trend-grid">
                <div>
                  <div className="gc-paired-plot-header">
                    <h3>Escalation decisions</h3>
                  </div>
                  <CountChart
                    title="Escalation decisions"
                    rows={[
                      {
                        id: "needs_review" as const,
                        label: "Needs review",
                        lines: ["Needs", "review"],
                      },
                      {
                        id: "accepted" as const,
                        label: "Accepted",
                        lines: ["Accepted"],
                      },
                      {
                        id: "declined" as const,
                        label: "Declined",
                        lines: ["Declined"],
                      },
                      {
                        id: "returned" as const,
                        label: "Returned",
                        lines: ["Returned"],
                      },
                    ].map((status) => ({
                      ...status,
                      count: data.decision_counts[status.id],
                      color: "var(--color-accent)",
                    }))}
                  />
                </div>
                <div>
                  <div className="gc-paired-plot-header">
                    <h3>Amendment classifications</h3>
                    {!data.classification_trend.some((week) =>
                      Object.values(week.counts).some((count) => count > 0),
                    ) && (
                      <p className="gc-empty">
                        No assessments recorded in this period.
                      </p>
                    )}
                  </div>
                  {data.classification_trend.length > 0 && (
                    <TrendChart
                      dates={data.classification_trend.map((week) => week.date)}
                      series={data.classifications.map((category, index) => ({
                        label: category.label,
                        color:
                          categoryColors[
                            classificationIds.indexOf(category.id)
                          ] ?? categoryColors[index % 4],
                        values: data.classification_trend.map(
                          (week) => week.counts[category.id] ?? 0,
                        ),
                      }))}
                      empty="No assessments recorded in this period."
                    />
                  )}
                </div>
              </div>
            </section>
          </>
        )
      )}
    </div>
  );
}

function duration(seconds: number | null): string {
  if (seconds === null) return "Not recorded";
  if (seconds < 60) return "Less than 1 min";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ${minutes % 60}m`;
  return `${Math.floor(hours / 24)}d ${hours % 24}h`;
}
const chartLayout = { height: 360, left: 36, right: 18, top: 22, bottom: 58 };

/** Size SVG coordinates to the element so axis fonts stay in actual pixels. */
function useChartWidth(enabled = true) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const observer = new ResizeObserver(([entry]) =>
      setWidth(Math.max(1, entry.contentRect.width)),
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [enabled]);
  return { ref, width };
}

function integerAxis(maximum: number) {
  const step = Math.max(1, Math.ceil(maximum / 4));
  const maximumTick = Math.max(1, Math.ceil(maximum / step) * step);
  return {
    maximum: maximumTick,
    ticks: Array.from(
      { length: Math.floor(maximumTick / step) + 1 },
      (_, index) => index * step,
    ),
  };
}

/** Matter lifecycle order is deliberate; failed processing remains last. */
function StatusChart({ counts }: { counts: Record<string, number> }) {
  const statuses = [
    { value: "ready_for_review", lines: ["Ready for", "review"] },
    { value: "in_progress", lines: ["In", "progress"] },
    { value: "escalated", lines: ["Escalated"] },
    { value: "returned", lines: ["Returned"] },
    { value: "escalation_completed", lines: ["Escalation", "completed"] },
    { value: "negotiated", lines: ["Negotiated"] },
    { value: "signed", lines: ["Signed"] },
    { value: "failed", lines: ["Failed"] },
  ];
  return (
    <CountChart
      title="Current matter status"
      rows={statuses.map((status) => ({
        id: status.value,
        label: humanize(status.value),
        lines: status.lines,
        count: counts[status.value] ?? 0,
        color: "var(--chart-1)",
      }))}
    />
  );
}

function CountChart({
  title,
  rows,
}: {
  title: string;
  rows: {
    id: string;
    label: string;
    lines: string[];
    count: number;
    color: string;
  }[];
}) {
  const chart = useChartWidth();
  const width = Math.max(
    chart.width,
    rows.length * 66 + chartLayout.left + chartLayout.right,
  );
  const { height, left, right, top, bottom } = chartLayout;
  const axis = integerAxis(Math.max(0, ...rows.map((row) => row.count)));
  const columnWidth = (width - left - right) / rows.length;
  const barWidth = Math.min(42, columnWidth * 0.5);
  const y = (count: number) =>
    height - bottom - (count / axis.maximum) * (height - top - bottom);
  return (
    <div className="gc-chart-frame" ref={chart.ref}>
      <svg
        className={`gc-count-chart ${title === "Current matter status" ? "gc-status-chart" : "gc-decision-chart"}`}
        style={{ width }}
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`${title}: ${rows.map((row) => `${row.label} ${row.count}`).join(", ")}.`}
      >
        {axis.ticks.map((tick) => (
          <g key={tick}>
            <line
              x1={left}
              x2={width - right}
              y1={y(tick)}
              y2={y(tick)}
              stroke="var(--color-grid)"
            />
            <text
              className="gc-status-tick"
              x={left - 9}
              y={y(tick) + 4}
              textAnchor="end"
            >
              {tick}
            </text>
          </g>
        ))}
        {rows.map((row, index) => {
          const count = row.count;
          const center = left + columnWidth * (index + 0.5);
          return (
            <g key={row.id}>
              <rect
                x={center - barWidth / 2}
                y={y(count)}
                width={barWidth}
                height={height - bottom - y(count)}
                rx={2}
                fill={row.color}
              />
              <text
                className="gc-status-value"
                x={center}
                y={y(count) - 9}
                textAnchor="middle"
              >
                {count}
              </text>
              <text
                className="gc-status-label"
                x={center}
                y={height - bottom + 23}
                textAnchor="middle"
              >
                {row.lines.map((line, lineIndex) => (
                  <tspan key={line} x={center} dy={lineIndex ? 16 : 0}>
                    {line}
                  </tspan>
                ))}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function TrendChart({
  dates,
  series,
  empty,
}: {
  dates: string[];
  series: { label: string; color: string; values: number[] }[];
  empty: string;
}) {
  const chart = useChartWidth(dates.length > 0);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const readoutId = useId();
  const selectedIndex =
    selectedDate && dates.includes(selectedDate)
      ? dates.indexOf(selectedDate)
      : Math.max(0, dates.length - 1);
  const max = Math.max(0, ...series.flatMap((item) => item.values));
  const axis = integerAxis(max);
  if (!dates.length)
    return (
      <div className="gc-trend" ref={chart.ref}>
        <p className="gc-empty">{empty}</p>
        <ChartLegend series={series} />
      </div>
    );
  const width = chart.width;
  const { height, left, right, top, bottom } = chartLayout;
  const timestamps = dates.map((date) => Date.parse(date));
  const firstTimestamp = timestamps[0];
  const timeSpan = timestamps.at(-1)! - firstTimestamp;
  const x = (index: number) =>
    left +
    (timeSpan ? (timestamps[index] - firstTimestamp) / timeSpan : 0.5) *
      (width - left - right);
  const y = (value: number) =>
    height - bottom - (value / axis.maximum) * (height - top - bottom);
  return (
    <div className="gc-trend" ref={chart.ref}>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="group"
        tabIndex={0}
        aria-label={`${series.map((item) => item.label).join(", ")} by week. Use left and right arrow keys to select a week.`}
        aria-describedby={readoutId}
        onPointerMove={(event) => {
          const rect = event.currentTarget.getBoundingClientRect();
          const chartX = ((event.clientX - rect.left) / rect.width) * width;
          const targetTime =
            firstTimestamp +
            ((chartX - left) / (width - left - right)) * timeSpan;
          const nearest = timestamps.reduce(
            (closest, timestamp, index) =>
              Math.abs(timestamp - targetTime) <
              Math.abs(timestamps[closest] - targetTime)
                ? index
                : closest,
            0,
          );
          setSelectedDate(
            dates[Math.max(0, Math.min(dates.length - 1, nearest))],
          );
        }}
        onKeyDown={(event) => {
          if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key))
            return;
          event.preventDefault();
          const next =
            event.key === "Home"
              ? 0
              : event.key === "End"
                ? dates.length - 1
                : selectedIndex + (event.key === "ArrowLeft" ? -1 : 1);
          setSelectedDate(dates[Math.max(0, Math.min(dates.length - 1, next))]);
        }}
      >
        {axis.ticks.map((value) => (
          <g key={value}>
            <line
              x1={left}
              x2={width - right}
              y1={y(value)}
              y2={y(value)}
              stroke="var(--color-grid)"
            />
            <text x={left - 7} y={y(value) + 4} textAnchor="end">
              {value}
            </text>
          </g>
        ))}
        <line
          x1={x(selectedIndex)}
          x2={x(selectedIndex)}
          y1={top}
          y2={height - bottom}
          stroke="var(--color-text-secondary)"
          strokeDasharray="3 4"
        />
        {series.map((item) => (
          <g key={item.label}>
            <polyline
              fill="none"
              stroke={item.color}
              strokeWidth="2.5"
              strokeDasharray={
                linePatterns[
                  Math.floor(series.indexOf(item) / categoryColors.length) %
                    linePatterns.length
                ]
              }
              points={item.values
                .map((value, index) => `${x(index)},${y(value)}`)
                .join(" ")}
            />
            {item.values.map((value, index) =>
              value > 0 ? (
                <circle
                  key={dates[index]}
                  cx={x(index)}
                  cy={y(value)}
                  r="3.5"
                  fill={item.color}
                >
                  <title>
                    {dates[index]}: {item.label} {value}
                  </title>
                </circle>
              ) : null,
            )}
          </g>
        ))}
        {dates.map((date, index) => {
          const minimumGap = 66;
          const interval = Math.max(
            1,
            Math.ceil(
              (minimumGap * Math.max(0, dates.length - 1)) /
                Math.max(1, width - left - right),
            ),
          );
          const isLast = index === dates.length - 1;
          if (
            index !== 0 &&
            !isLast &&
            (index % interval !== 0 ||
              x(dates.length - 1) - x(index) < minimumGap)
          )
            return null;
          const label = new Intl.DateTimeFormat("en-GB", {
            day: "numeric",
            month: "short",
            timeZone: "UTC",
          }).format(new Date(date));
          return (
            <text
              key={date}
              x={x(index)}
              y={height - bottom + 23}
              textAnchor={index === 0 ? "start" : isLast ? "end" : "middle"}
            >
              {label}
            </text>
          );
        })}
      </svg>
      <div
        id={readoutId}
        className="gc-week-readout"
        aria-live="polite"
        aria-atomic="true"
      >
        <strong>Week of {formatDate(dates[selectedIndex])}</strong>
        <ul>
          {series.map((item) => (
            <li key={item.label}>
              {item.label}: <strong>{item.values[selectedIndex]}</strong>
            </li>
          ))}
        </ul>
      </div>
      <ChartLegend series={series} />
    </div>
  );
}

function ChartLegend({
  series,
}: {
  series: { label: string; color: string; values: number[] }[];
}) {
  return (
    <ul className="gc-legend">
      {series.map((item) => (
        <li key={item.label}>
          <span
            style={{
              color: item.color,
              borderTopStyle: linePatterns[
                Math.floor(series.indexOf(item) / categoryColors.length) %
                  linePatterns.length
              ]
                ? "dashed"
                : "solid",
            }}
            aria-hidden="true"
          />
          {item.label}: {item.values.reduce((sum, value) => sum + value, 0)}
        </li>
      ))}
    </ul>
  );
}
