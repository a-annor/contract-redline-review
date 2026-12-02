import { useEffect, useId, useRef, useState } from "react";
import type { MatterInput } from "./types";
import { field } from "./ui";
import "./merchant-search.css";

/** Search supplied deal records; selecting a name alone never identifies a deal. */
export function MerchantSearch({
  matters,
  value,
  onChange,
  disabled = false,
}: {
  matters: MatterInput[];
  value: string;
  onChange: (matterId: string) => void;
  disabled?: boolean;
}) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const optionRefs = useRef<(HTMLDivElement | null)[]>([]);
  const id = useId();
  const inputId = `merchant-${id}`;
  const listId = `${inputId}-options`;
  const search = query.trim().toLowerCase();
  const matches = matters.filter((matter) =>
    `${field(matter.merchant.legal_name)} ${field(matter.merchant.group)} ${matter.matter_id}`
      .toLowerCase()
      .includes(search),
  );
  const visible = open && !disabled;

  useEffect(() => {
    const selected = matters.find((matter) => matter.matter_id === value);
    if (selected) setQuery(field(selected.merchant.legal_name));
  }, [value, matters]);
  useEffect(() => {
    const outside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, []);
  useEffect(() => {
    if (visible)
      optionRefs.current[active]?.scrollIntoView({ block: "nearest" });
  }, [active, visible, query]);
  const choose = (index: number) => {
    const matter = matches[index];
    if (!matter || disabled) return;
    setQuery(field(matter.merchant.legal_name));
    onChange(matter.matter_id);
    setOpen(false);
  };

  return (
    <div className="merchant-search form-field" ref={root}>
      <label htmlFor={inputId}>Merchant</label>
      <input
        id={inputId}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={visible}
        aria-controls={listId}
        aria-activedescendant={
          visible && matches[active]
            ? `${listId}-${matches[active].matter_id}`
            : undefined
        }
        autoComplete="off"
        value={query}
        disabled={disabled}
        placeholder="Search merchant or deal reference"
        onFocus={() => {
          setOpen(true);
          setActive(
            Math.max(
              0,
              matches.findIndex((matter) => matter.matter_id === value),
            ),
          );
        }}
        onBlur={() => setOpen(false)}
        onChange={(event) => {
          setQuery(event.target.value);
          setActive(0);
          setOpen(true);
          onChange("");
        }}
        onKeyDown={(event) => {
          if (event.key === "Escape" && visible) {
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
            setOpen(true);
            setActive((index) =>
              visible
                ? Math.max(
                    0,
                    Math.min(
                      matches.length - 1,
                      index + (event.key === "ArrowDown" ? 1 : -1),
                    ),
                  )
                : event.key === "ArrowUp"
                  ? Math.max(0, matches.length - 1)
                  : 0,
            );
          } else if (event.key === "Enter" && visible) {
            event.preventDefault();
            choose(active);
          }
        }}
      />
      {visible && (
        <div
          className="merchant-options"
          role="listbox"
          id={listId}
          aria-label="Merchant deals"
        >
          {matches.map((matter, index) => (
            <div
              role="option"
              id={`${listId}-${matter.matter_id}`}
              aria-selected={matter.matter_id === value}
              className={`merchant-option ${index === active ? "active" : ""}`}
              key={matter.matter_id}
              ref={(element) => {
                optionRefs.current[index] = element;
              }}
              onMouseDown={(event) => event.preventDefault()}
              onMouseEnter={() => setActive(index)}
              onClick={() => choose(index)}
            >
              <strong>{field(matter.merchant.legal_name)}</strong>
              <span>
                {matter.matter_id}
                {matter.deal.deal_stage
                  ? ` · ${field(matter.deal.deal_stage)}`
                  : ""}
              </span>
            </div>
          ))}
          {!matches.length && (
            <p className="merchant-search-empty" role="status">
              {matters.length
                ? "No matching merchants. Try another name or deal reference."
                : "No merchant records available."}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
