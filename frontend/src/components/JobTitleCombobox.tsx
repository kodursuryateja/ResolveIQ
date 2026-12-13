import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Search, ShieldAlert, ShieldCheck } from "lucide-react";
import { api } from "../lib/api";
import { cn } from "../lib/format";
import type { JobTitle, JobTitleCatalog } from "../lib/types";
import { Badge, Input, Label } from "./ui/primitives";

let catalogCache: JobTitleCatalog | null = null;

/** Load the server-owned job-title catalogue once per page load. */
export function useJobTitleCatalog() {
  const [catalog, setCatalog] = useState<JobTitleCatalog | null>(catalogCache);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (catalogCache) return;
    let active = true;
    api<JobTitleCatalog>("/auth/job-titles")
      .then((next) => {
        catalogCache = next;
        if (active) setCatalog(next);
      })
      .catch(() => {
        if (active) setError("The job-title catalogue could not be loaded. Retry in a moment.");
      });
    return () => {
      active = false;
    };
  }, []);

  return { catalog, error };
}

const ROLE_TONE: Record<string, "sky" | "steel" | "warning" | "neutral" | "dark"> = {
  customer: "sky",
  responder: "steel",
  approver: "warning",
  admin: "dark",
  vendor: "neutral",
};

interface Props {
  id?: string;
  value: string | null;
  onChange: (id: string) => void;
  customTitle?: string;
  onCustomTitleChange?: (value: string) => void;
  disabled?: boolean;
  placeholder?: string;
  label?: string;
  hint?: string;
}

/**
 * Searchable, grouped job-title selector.
 *
 * The catalogue is served by the API so the title → requested-role mapping can
 * never be inferred from the browser. A selection only ever *requests* a role;
 * privileged access still requires administrator approval.
 */
export function JobTitleCombobox({
  id,
  value,
  onChange,
  customTitle = "",
  onCustomTitleChange,
  disabled,
  placeholder = "Search job titles…",
  label = "Job title",
  hint = "Required",
}: Props) {
  const { catalog, error } = useJobTitleCatalog();
  const generatedId = useId();
  const fieldId = id ?? generatedId;
  const listId = `${fieldId}-listbox`;

  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);

  const rootRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const selected = useMemo(
    () => catalog?.titles?.find((item) => item.id === value) ?? null,
    [catalog, value],
  );

  const filtered = useMemo(() => {
    const titles = catalog?.titles ?? [];
    const needle = query.trim().toLowerCase();
    if (!needle) return titles;
    return titles.filter((item) =>
      [item.title, item.group, item.requested_role_label, item.responsibilities]
        .join(" ")
        .toLowerCase()
        .includes(needle),
    );
  }, [catalog, query]);

  const groups = useMemo(() => {
    const order = catalog?.groups?.map((group) => group.name) ?? [];
    const map = new Map<string, JobTitle[]>();
    for (const item of filtered) {
      map.set(item.group, [...(map.get(item.group) ?? []), item]);
    }
    return [...map.entries()].sort(
      ([a], [b]) => order.indexOf(a) - order.indexOf(b),
    );
  }, [catalog, filtered]);

  const flat = useMemo(() => groups.flatMap(([, rows]) => rows), [groups]);
  const active = flat[Math.min(activeIndex, Math.max(flat.length - 1, 0))] ?? null;
  const preview = open ? active ?? selected : selected;

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    const timer = window.setTimeout(() => searchRef.current?.focus(), 0);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      window.clearTimeout(timer);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    // Scroll only the option list. `scrollIntoView` also scrolls the page, which
    // produced the double-scroll effect while the chooser was open.
    const list = listRef.current;
    const node = optionRefs.current[activeIndex];
    if (!list || !node) return;
    const top = node.offsetTop;
    const bottom = top + node.offsetHeight;
    if (top < list.scrollTop) list.scrollTop = top;
    else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
  }, [activeIndex, open]);

  const openList = () => {
    if (disabled || !catalog) return;
    setOpen(true);
    setQuery("");
    const index = flat.findIndex((item) => item.id === value);
    setActiveIndex(index >= 0 ? index : 0);
  };

  const choose = (item: JobTitle) => {
    onChange(item.id);
    setOpen(false);
    setQuery("");
  };

  const onSearchKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((index) => Math.min(index + 1, flat.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((index) => Math.max(index - 1, 0));
    } else if (event.key === "Home") {
      event.preventDefault();
      setActiveIndex(0);
    } else if (event.key === "End") {
      event.preventDefault();
      setActiveIndex(Math.max(flat.length - 1, 0));
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (active) choose(active);
    } else if (event.key === "Escape") {
      event.preventDefault();
      setOpen(false);
    }
  };

  return (
    <div ref={rootRef} className="relative">
      <Label htmlFor={fieldId} hint={hint}>
        {label}
      </Label>

      <button
        id={fieldId}
        type="button"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-label={`${label}: ${selected?.title ?? "none selected"}`}
        disabled={disabled || !catalog}
        onClick={() => (open ? setOpen(false) : openList())}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" || event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            if (!open) openList();
            else if (active) choose(active);
          } else if (event.key === "Escape") {
            setOpen(false);
          }
        }}
        className={cn(
          "flex h-10 w-full items-center justify-between gap-2 rounded-lg border border-border bg-white px-3 text-left text-sm transition-colors",
          "focus:border-steel focus:outline-none focus:ring-2 focus:ring-steel/25 disabled:cursor-not-allowed disabled:bg-slate-50",
          open && "border-steel ring-2 ring-steel/25",
        )}
      >
        <span className={cn("truncate", selected ? "text-storm" : "text-slate-400")}>
          {selected ? selected.title : placeholder}
        </span>
        <ChevronDown
          className={cn("h-4 w-4 shrink-0 text-slate-400 transition-transform", open && "rotate-180")}
        />
      </button>

      {error ? <p className="mt-1 text-[11px] text-critical">{error}</p> : null}

      {open ? (
        <div className="absolute z-30 mt-1 w-full overflow-hidden overscroll-contain rounded-xl border border-border bg-white shadow-lift">
          <div className="relative border-b border-border p-2">
            <Search className="pointer-events-none absolute left-4 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              ref={searchRef}
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                setActiveIndex(0);
              }}
              onKeyDown={onSearchKeyDown}
              placeholder="Search by title, group or responsibility"
              aria-label="Search job titles"
              aria-autocomplete="list"
              aria-controls={listId}
              role="searchbox"
              className="h-9 w-full rounded-lg border border-border bg-white pl-8 pr-2 text-[12.5px] text-storm placeholder:text-slate-400 focus:border-steel focus:outline-none"
            />
          </div>

          <ul
            id={listId}
            ref={listRef}
            role="listbox"
            aria-label="Job titles"
            className="relative max-h-[min(280px,45vh)] overflow-y-auto overscroll-contain py-1"
          >
            {flat.length === 0 ? (
              <li className="px-3 py-6 text-center text-[12px] text-slate-500">
                No job title matches “{query.trim()}”.
              </li>
            ) : (
              groups.map(([group, rows]) => (
                <li key={group} role="presentation">
                  <p className="px-3 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                    {group}
                  </p>
                  {rows.map((item) => {
                    const index = flat.indexOf(item);
                    const isActive = index === activeIndex;
                    const isSelected = item.id === value;
                    return (
                      <button
                        key={item.id}
                        ref={(node) => {
                          optionRefs.current[index] = node;
                        }}
                        type="button"
                        role="option"
                        aria-selected={isSelected}
                        onMouseEnter={() => setActiveIndex(index)}
                        onClick={() => choose(item)}
                        className={cn(
                          "flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-[12.5px]",
                          isActive ? "bg-ice text-storm" : "text-slate-700",
                        )}
                      >
                        <span className="flex min-w-0 items-center gap-1.5">
                          {isSelected ? <Check className="h-3.5 w-3.5 shrink-0 text-steel-dark" /> : null}
                          <span className="truncate">{item.title}</span>
                        </span>
                        <span className="shrink-0 text-[9.5px] font-semibold uppercase tracking-wide text-slate-400">
                          {item.requested_role_label}
                        </span>
                      </button>
                    );
                  })}
                </li>
              ))
            )}
          </ul>
        </div>
      ) : null}

      {preview ? (
        <div className="mt-2 rounded-lg border border-border bg-ice/70 px-3 py-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge tone={ROLE_TONE[preview.requested_role] ?? "sky"}>
              Requests: {preview.requested_role_label}
            </Badge>
            {preview.requires_verification ? (
              <span className="inline-flex items-center gap-1 text-[10.5px] text-amber-700">
                <ShieldAlert className="h-3 w-3" /> administrator verification required
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 text-[10.5px] text-success">
                <ShieldCheck className="h-3 w-3" /> granted immediately
              </span>
            )}
          </div>
          <p className="mt-1 text-[11px] leading-relaxed text-slate-600">{preview.responsibilities}</p>
        </div>
      ) : null}

      {selected?.id === "other" && onCustomTitleChange ? (
        <div className="mt-2">
          <Label htmlFor={`${fieldId}-custom`} hint="Required">
            Describe your job title
          </Label>
          <Input
            id={`${fieldId}-custom`}
            value={customTitle}
            onChange={(event) => onCustomTitleChange(event.target.value)}
            placeholder="e.g. Billing operations specialist"
            maxLength={120}
            required
          />
        </div>
      ) : null}
    </div>
  );
}
