import { createPortal } from "react-dom";
import { useEffect, useRef, useState, useId } from "react";
import type { ReactNode } from "react";

export function Icon({ name, size = 16 }: { name: string; size?: number }) {
  const paths: Record<string, ReactNode> = {
    home: (
      <>
        <path d="m3 10 9-7 9 7" />
        <path d="M5 9v11h14V9M9 20v-7h6v7" />
      </>
    ),
    file: (
      <>
        <path d="M14 3H5v18h14V8z" />
        <path d="M14 3v6h5M8 13h8M8 17h5" />
      </>
    ),
    layers: (
      <>
        <path d="m12 3 10 6-10 6L2 9zM2 13l10 6 10-6M2 17l10 6 10-6" />
      </>
    ),
    check: <path d="m5 12 4 4L19 6" />,
    circleCheck: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="m8 12 3 3 5-6" />
      </>
    ),
    clock: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3 2" />
      </>
    ),
    search: (
      <>
        <circle cx="10" cy="10" r="6" />
        <path d="m15 15 5 5" />
      </>
    ),
    plus: <path d="M12 5v14M5 12h14" />,
    arrow: <path d="m9 5 7 7-7 7" />,
    back: <path d="m14 5-7 7 7 7" />,
    external: (
      <>
        <path d="M14 3h7v7M21 3l-9 9" />
        <path d="M10 3H3v18h18v-7" />
      </>
    ),
    close: <path d="m6 6 12 12M18 6 6 18" />,
    shield: (
      <>
        <path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6z" />
        <path d="m8 12 3 3 5-6" />
      </>
    ),
    flag: (
      <>
        <path d="M5 21V3h14l-3 5 3 5H5" />
      </>
    ),
    download: (
      <>
        <path d="M12 3v12m-5-5 5 5 5-5M4 17v4h16v-4" />
      </>
    ),
    edit: (
      <>
        <path d="m16 3 5 5-12 12H4v-5zM13 6l5 5" />
      </>
    ),
    info: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 11v6M12 7v1" />
      </>
    ),
    warning: (
      <>
        <path d="m12 3 10 18H2zM12 9v5M12 17v1" />
      </>
    ),
    history: (
      <>
        <path d="M3 12a9 9 0 1 0 3-7L3 8M3 3v5h5M12 7v5l3 2" />
      </>
    ),
    refresh: (
      <>
        <path d="M20 8a9 9 0 0 0-15-3L2 8m0-5v5h5M4 16a9 9 0 0 0 15 3l3-3m0 5v-5h-5" />
      </>
    ),
  };
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[name] ?? paths.file}
    </svg>
  );
}

const labels: Record<string, string> = {
  processing: "Processing",
  in_progress: "In progress",
  ready_for_review: "Ready for review",
  negotiated: "Negotiated",
  signed: "Signed",
  ready_to_sign: "Ready to sign",
  negotiate: "Negotiate",
  escalate: "Escalate",
  escalated: "Escalated",
  within_standard: "Within standard",
  within_fallback: "Within fallback",
  outside_playbook: "Outside playbook",
  non_negotiable: "Non-negotiable",
  accept: "Accept",
  approve: "Accept",
  counter: "Counter",
  reject: "Reject",
  ready: "Ready for review",
  queued: "Waiting to start",
  extracting: "Reading documents",
  assessing: "Reviewing changes",
  validating: "Checking findings",
  summarizing: "Preparing deal summary",
  needs_configuration: "Review unavailable",
  rate_limited: "Waiting to continue",
  review_required: "AI review inconclusive",
  failed: "Failed",
};
export function humanize(value: string | null | undefined): string {
  if (!value) return "Not yet determined";
  return (
    labels[value] ??
    value.replaceAll("_", " ").replace(/^./, (s) => s.toUpperCase())
  );
}

const sentenceSegments = new Intl.Segmenter("en", { granularity: "sentence" });

export function firstSentence(value: string): string {
  const text = value.trim();
  return sentenceSegments.segment(text).containing(0)?.segment.trim() ?? text;
}

export function Pill({
  value,
  children,
}: {
  value?: string | null;
  children?: ReactNode;
}) {
  const color = [
    "ready_to_sign",
    "accept",
    "within_standard",
    "approved",
    "reviewed",
    "negotiated",
    "signed",
  ].includes(value ?? "")
    ? "green"
    : [
          "escalate",
          "escalated",
          "outside_playbook",
          "high",
          "failed",
          "reject",
          "non_negotiable",
          "decline",
        ].includes(value ?? "")
      ? "red"
      : [
            "negotiate",
            "counter",
            "within_fallback",
            "medium",
            "review_required",
            "needs_attention",
            "return",
            "returned",
            "rate_limited",
          ].includes(value ?? "")
        ? "amber"
        : [
              "processing",
              "ready_for_review",
              "in_progress",
              "extracting",
              "assessing",
              "validating",
              "summarizing",
              "queued",
            ].includes(value ?? "")
          ? "blue"
          : "neutral";
  return <span className={`pill ${color}`}>{children ?? humanize(value)}</span>;
}
export function ProgressBar({
  value,
  total,
}: {
  value: number;
  total: number;
}) {
  return (
    <div
      className="progress-inline"
      aria-label={`${value} of ${total} clauses reviewed`}
    >
      <div className="progress-bar">
        <span style={{ width: `${total ? (value / total) * 100 : 0}%` }} />
      </div>
      <span>
        {value}/{total}
      </span>
    </div>
  );
}
export function Empty({
  title,
  children,
  action,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      <div className="empty-symbol">
        <Icon name="file" size={23} />
      </div>
      <h3>{title}</h3>
      <p>{children}</p>
      {action}
    </div>
  );
}
export function Loading({
  children = "Loading workspace…",
}: {
  children?: ReactNode;
}) {
  return (
    <div className="loading" role="status">
      <span className="spinner" />
      {children}
    </div>
  );
}
export function ErrorBanner({
  message,
  close,
}: {
  message: string;
  close?: () => void;
}) {
  return (
    <div className="error-banner" role="alert">
      <Icon name="warning" size={15} />
      <span>{message}</span>
      {close && (
        <button onClick={close} aria-label="Dismiss error">
          <Icon name="close" size={14} />
        </button>
      )}
    </div>
  );
}

export function Dialog({
  title,
  subtitle,
  close,
  children,
  footer,
  wide = false,
}: {
  title: string;
  subtitle?: string;
  close: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const dialog = ref.current;
    dialog?.focus();
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
      if (event.key === "Tab" && dialog) {
        const elements = [
          ...dialog.querySelectorAll<HTMLElement>(
            'button:not(:disabled), a[href], input, textarea, select, [tabindex="0"]',
          ),
        ];
        const first = elements[0],
          last = elements[elements.length - 1];
        if (
          event.shiftKey &&
          (document.activeElement === first ||
            document.activeElement === dialog)
        ) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first?.focus();
        }
      }
    };
    document.addEventListener("keydown", key);
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", key);
      document.body.style.overflow = oldOverflow;
      previous?.focus();
    };
  }, [close]);
  return (
    <div
      className="overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <div
        className={`dialog ${wide ? "wide" : ""}`}
        ref={ref}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <div className="dialog-head">
          <div>
            <h2>{title}</h2>
            {subtitle && <p>{subtitle}</p>}
          </div>
          <button
            className="icon-button"
            onClick={close}
            aria-label="Close dialog"
          >
            <Icon name="close" size={20} />
          </button>
        </div>
        <div className="dialog-body">{children}</div>
        {footer && <div className="dialog-footer">{footer}</div>}
      </div>
    </div>
  );
}

export function formatDate(value?: string): string {
  if (!value) return "Not set";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}
export function field(value: unknown): string {
  return value === null || value === undefined || value === ""
    ? "Not provided"
    : String(value);
}
export function money(value: unknown): string {
  return typeof value === "number"
    ? new Intl.NumberFormat("en-GB", {
        style: "currency",
        currency: "EUR",
        maximumFractionDigits: 0,
      }).format(value)
    : field(value);
}

export const roleNames: Record<string, string> = {
  CC: "Commercial Counsel",
  HCL: "Head of Commercial Legal",
  GC: "General Counsel",
  CR: "Credit Risk",
  FIN: "Finance (Pricing)",
  HoP: "Head of Privacy",
  HIS: "Head of Information Security",
};

export interface SelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

/** App-styled single selection. Focus stays on the trigger for predictable keyboard navigation. */
export function Select({
  id,
  label,
  describedBy,
  value,
  options,
  onChange,
  placeholder = "Choose an option",
  disabled = false,
}: {
  id?: string;
  label: string;
  describedBy?: string;
  value: string;
  options: SelectOption[];
  onChange: (value: string) => void;
  placeholder?: string;
  disabled?: boolean;
}) {
  const generatedId = useId();
  const controlId = id ?? `select-${generatedId}`;
  const listId = `${controlId}-options`;
  const selectedIndex = options.findIndex((option) => option.value === value);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(Math.max(0, selectedIndex));
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const optionRefs = useRef<(HTMLDivElement | null)[]>([]);
  const menu = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState({
    left: 0,
    top: 0,
    width: 0,
    maxHeight: 260,
    above: false,
  });
  useEffect(() => {
    if (!open) return;
    const updatePosition = () => {
      const rect = trigger.current?.getBoundingClientRect();
      if (!rect) return;
      const below = window.innerHeight - rect.bottom - 12;
      const above = rect.top - 12;
      const useAbove = below < 220 && above > below;
      const height = Math.min(260, Math.max(80, useAbove ? above : below));
      setPosition({
        left: rect.left,
        width: rect.width,
        top: useAbove ? rect.top - 5 : rect.bottom + 5,
        maxHeight: height,
        above: useAbove,
      });
    };
    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const closeOutside = (event: MouseEvent) => {
      if (
        !root.current?.contains(event.target as Node) &&
        !menu.current?.contains(event.target as Node)
      )
        setOpen(false);
    };
    document.addEventListener("mousedown", closeOutside);
    return () => document.removeEventListener("mousedown", closeOutside);
  }, [open]);
  useEffect(() => {
    if (open) optionRefs.current[active]?.scrollIntoView({ block: "nearest" });
  }, [active, open]);
  const move = (direction: number) => {
    for (let offset = 1; offset <= options.length; offset++) {
      const next =
        (active + direction * offset + options.length) % options.length;
      if (!options[next].disabled) {
        setActive(next);
        break;
      }
    }
  };
  const choose = (index: number) => {
    if (!options[index] || options[index].disabled) return;
    onChange(options[index].value);
    setOpen(false);
    trigger.current?.focus();
  };
  return (
    <div className="app-select" ref={root}>
      <button
        id={controlId}
        ref={trigger}
        type="button"
        className="select-trigger"
        role="combobox"
        aria-label={label}
        aria-describedby={describedBy}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-activedescendant={open ? `${listId}-${active}` : undefined}
        disabled={disabled || !options.length}
        onClick={() => {
          setActive(Math.max(0, selectedIndex));
          setOpen(!open);
        }}
        onKeyDown={(event) => {
          if (event.key === "Escape" && open) {
            event.preventDefault();
            event.stopPropagation();
            setOpen(false);
            return;
          }
          if (event.key === "Tab") {
            setOpen(false);
            return;
          }
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            if (!open) {
              setOpen(true);
              setActive(Math.max(0, selectedIndex));
            } else move(event.key === "ArrowDown" ? 1 : -1);
            return;
          }
          if (event.key === "Home" || event.key === "End") {
            event.preventDefault();
            setOpen(true);
            const eligible = options
              .map((option, index) => ({ option, index }))
              .filter(({ option }) => !option.disabled);
            setActive(
              (event.key === "Home" ? eligible[0] : eligible.at(-1))?.index ??
                0,
            );
            return;
          }
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            if (open) choose(active);
            else {
              setOpen(true);
              setActive(Math.max(0, selectedIndex));
            }
            return;
          }
          if (
            event.key.length === 1 &&
            !event.ctrlKey &&
            !event.metaKey &&
            !event.altKey
          ) {
            const index = options.findIndex(
              (option) =>
                !option.disabled &&
                option.label.toLowerCase().startsWith(event.key.toLowerCase()),
            );
            if (index >= 0) {
              setOpen(true);
              setActive(index);
            }
          }
        }}
      >
        <span className={selectedIndex < 0 ? "select-placeholder" : ""}>
          {options[selectedIndex]?.label ?? placeholder}
        </span>
        <svg
          width="12"
          height="12"
          viewBox="0 0 16 16"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="m4 6 4 4 4-4"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>
      {open &&
        createPortal(
          <div
            ref={menu}
            style={{
              position: "fixed",
              left: position.left,
              top: position.top,
              width: position.width,
              maxHeight: position.maxHeight,
              transform: position.above ? "translateY(-100%)" : undefined,
              right: "auto",
            }}
            id={listId}
            role="listbox"
            aria-label={label}
            className="select-options"
          >
            {options.map((option, index) => (
              <div key={option.value} role="presentation">
                <div
                  id={`${listId}-${index}`}
                  role="option"
                  aria-selected={option.value === value}
                  aria-disabled={option.disabled || undefined}
                  className={`select-option ${index === active ? "active" : ""} ${option.value === value ? "selected" : ""} ${option.disabled ? "disabled" : ""}`}
                  ref={(element) => {
                    optionRefs.current[index] = element;
                  }}
                  onMouseDown={(event) => event.preventDefault()}
                  onMouseEnter={() => {
                    if (!option.disabled) setActive(index);
                  }}
                  onClick={() => choose(index)}
                >
                  <span>{option.label}</span>
                  {option.value === value && <Icon name="check" size={13} />}
                </div>
              </div>
            ))}
          </div>,
          document.body,
        )}
    </div>
  );
}
