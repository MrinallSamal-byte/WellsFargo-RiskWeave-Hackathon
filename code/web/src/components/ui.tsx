import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { AlertOctagon, HelpCircle, Inbox, Loader2, Star, X } from "lucide-react";

/* ------------------------------------------------------------------ */
/* Layout primitives                                                   */
/* ------------------------------------------------------------------ */

export function Card({
  children,
  className = "",
  pad = true,
}: {
  children: React.ReactNode;
  className?: string;
  pad?: boolean;
}) {
  return <section className={`card ${pad ? "card-pad" : ""} ${className}`}>{children}</section>;
}

export function CardHeader({
  title,
  subtitle,
  actions,
  className = "",
}: {
  title: React.ReactNode;
  /** Accepted for older call sites; section headings are text only. */
  icon?: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={`flex flex-wrap items-start justify-between gap-3 mb-3 pb-2.5 border-b border-slate-200 ${className}`}>
      <div className="min-w-0">
        <h2 className="section-title">
          <span className="truncate">{title}</span>
        </h2>
        {subtitle && <p className="text-xs text-slate-500 mt-0.5">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  /** Accepted for older call sites; the section name is shown in the top bar. */
  eyebrow?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 pb-3 border-b border-slate-300">
      <div className="min-w-0">
        <h1 className="text-lg font-semibold text-slate-900">{title}</h1>
        {description && <p className="text-[13px] text-slate-600 mt-0.5 max-w-3xl">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* States: loading / empty / error                                     */
/* ------------------------------------------------------------------ */

export function LoadingState({ label = "Loading…", rows = 4 }: { label?: string; rows?: number }) {
  return (
    <div className="space-y-3 py-2" role="status" aria-live="polite">
      <div className="flex items-center gap-2 text-xs text-slate-500">
        <Loader2 className="w-3.5 h-3.5 animate-spin" /> {label}
      </div>
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="skeleton h-3.5" style={{ width: `${92 - i * 11}%` }} />
      ))}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  icon,
  action,
  compact = false,
}: {
  title: string;
  description?: React.ReactNode;
  icon?: React.ReactNode;
  action?: React.ReactNode;
  compact?: boolean;
}) {
  return (
    <div className={`flex flex-col items-center justify-center text-center ${compact ? "py-6" : "py-12"} px-4`}>
      <div className="w-10 h-10 rounded-full bg-slate-100 text-slate-500 flex items-center justify-center mb-3">
        {icon || <Inbox className="w-5 h-5" />}
      </div>
      <p className="text-sm font-medium text-slate-800">{title}</p>
      {description && <p className="text-xs text-slate-500 mt-1 max-w-md">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : String(error ?? "Unknown error");
  return (
    <div className="flex items-start gap-3 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-900" role="alert">
      <AlertOctagon className="w-4 h-4 mt-0.5 shrink-0 text-rose-600" />
      <div className="flex-1">
        <div className="font-semibold">Could not load this data</div>
        <div className="text-rose-800 mt-0.5 break-words">{msg}</div>
      </div>
      {onRetry && (
        <button onClick={onRetry} className="btn-secondary !py-1">
          Retry
        </button>
      )}
    </div>
  );
}

/** Render loading / error / empty / content for a query in one line. */
export function QueryView<T>({
  query,
  isEmpty,
  empty,
  loadingLabel,
  children,
}: {
  query: { isLoading: boolean; isError: boolean; error: unknown; data: T | undefined; refetch: () => unknown };
  isEmpty?: (d: T) => boolean;
  empty?: React.ReactNode;
  loadingLabel?: string;
  children: (data: T) => React.ReactNode;
}) {
  if (query.isLoading) return <LoadingState label={loadingLabel} />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  if (query.data === undefined) return <LoadingState label={loadingLabel} />;
  if (isEmpty && isEmpty(query.data)) return <>{empty ?? <EmptyState title="Nothing to show yet" compact />}</>;
  return <>{children(query.data)}</>;
}

/* ------------------------------------------------------------------ */
/* Data display                                                        */
/* ------------------------------------------------------------------ */

const STAT_TONES = {
  slate: "text-slate-900",
  red: "text-red-700",
  amber: "text-amber-700",
  blue: "text-slate-900",
  violet: "text-violet-700",
  emerald: "text-slate-900",
  indigo: "text-slate-900",
} as const;
export type Tone = keyof typeof STAT_TONES;

/** One figure with its label. Colour is used only when a non-zero figure needs attention. */
export function Stat({
  label,
  value,
  hint,
  tone = "slate",
  onClick,
  active = false,
}: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  /** Accepted for older call sites; figures carry no decorative icon. */
  icon?: React.ReactNode;
  tone?: Tone;
  onClick?: () => void;
  active?: boolean;
}) {
  const Comp: any = onClick ? "button" : "div";
  const zero = value === 0 || value === "0";
  return (
    <Comp
      onClick={onClick}
      aria-pressed={onClick ? active : undefined}
      className={`card text-left px-4 py-3 ${onClick ? "hover:bg-slate-50 cursor-pointer" : ""} ${active ? "border-indigo-600 ring-1 ring-indigo-600" : ""}`}
    >
      <div className="text-[11px] text-slate-500 leading-snug">{label}</div>
      <div className={`text-2xl font-semibold mt-0.5 tabular-nums ${zero ? "text-slate-500" : STAT_TONES[tone]}`}>{value}</div>
      {hint && <div className="text-[11px] text-slate-500 leading-snug">{hint}</div>}
    </Comp>
  );
}

/**
 * Horizontal 0–100% track showing the pessimistic→optimistic band and the mid estimate.
 * Colour follows the state so the bar reads the same as the badge.
 */
export function ConfidenceRange({
  mid,
  low,
  high,
  color = "#1F4E7F",
  showLabels = true,
  size = "md",
}: {
  mid: number;
  low: number;
  high: number;
  color?: string;
  showLabels?: boolean;
  size?: "sm" | "md";
}) {
  const pct = (v: number) => Math.max(0, Math.min(100, v * 100));
  const lo = pct(Math.min(low, high));
  const hi = pct(Math.max(low, high));
  const m = pct(mid);
  const h = size === "sm" ? "h-1.5" : "h-2";
  return (
    <div className="w-full" title={`Mid ${Math.round(m)}% · range ${Math.round(lo)}–${Math.round(hi)}%`}>
      <div className={`relative ${h} rounded-full bg-slate-100`}>
        <div className="absolute inset-y-0 rounded-full opacity-25" style={{ left: `${lo}%`, width: `${Math.max(hi - lo, 1)}%`, background: color }} />
        <div
          className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 rounded-full ring-2 ring-white shadow"
          style={{ left: `${m}%`, background: color, width: size === "sm" ? 8 : 10, height: size === "sm" ? 8 : 10 }}
        />
      </div>
      {showLabels && (
        <div className="flex justify-between mt-1 text-[11px] text-slate-500 tabular-nums">
          <span className="font-semibold" style={{ color }}>
            {Math.round(m)}% likely
          </span>
          <span>
            range {Math.round(lo)}–{Math.round(hi)}%
          </span>
        </div>
      )}
    </div>
  );
}

export function Meter({ value, max = 1, color = "#1F4E7F" }: { value: number; max?: number; color?: string }) {
  const w = Math.max(0, Math.min(100, (value / (max || 1)) * 100));
  return (
    <div className="h-1.5 w-full min-w-[48px] rounded-full bg-slate-100 overflow-hidden">
      <div className="h-full rounded-full" style={{ width: `${w}%`, background: color }} />
    </div>
  );
}

export function KeyValue({ items }: { items: [React.ReactNode, React.ReactNode][] }) {
  return (
    <dl className="divide-y divide-slate-100 text-xs">
      {items.map(([k, v], i) => (
        <div key={i} className="flex items-start justify-between gap-4 py-2">
          <dt className="text-slate-500 shrink-0">{k}</dt>
          <dd className="text-slate-900 text-right break-all">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/* ------------------------------------------------------------------ */
/* Tabs                                                                */
/* ------------------------------------------------------------------ */

export function Tabs<K extends string>({
  tabs,
  value,
  onChange,
  className = "",
}: {
  tabs: { key: K; label: React.ReactNode; icon?: React.ReactNode; count?: number }[];
  value: K;
  onChange: (k: K) => void;
  className?: string;
}) {
  return (
    <div role="tablist" className={`flex flex-wrap gap-x-1 border-b border-slate-200 ${className}`}>
      {tabs.map((t) => {
        const active = t.key === value;
        return (
          <button
            key={t.key}
            role="tab"
            aria-selected={active}
            onClick={() => onChange(t.key)}
            className={`tab inline-flex items-center gap-1.5 ${active ? "tab-active" : ""}`}
          >
            {t.icon}
            {t.label}
            {t.count !== undefined && (
              <span
                className={`ml-0.5 rounded-full px-1.5 py-px text-[11px] font-semibold tabular-nums ${
                  active ? "bg-indigo-100 text-indigo-700" : "bg-slate-100 text-slate-500"
                }`}
              >
                {t.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

/** Pill-style segmented filter. */
export function Segmented<K extends string>({
  options,
  value,
  onChange,
}: {
  options: { key: K; label: React.ReactNode; count?: number; dot?: string }[];
  value: K;
  onChange: (k: K) => void;
}) {
  return (
    <div className="flex flex-wrap gap-1">
      {options.map((o) => {
        const active = o.key === value;
        return (
          <button
            key={o.key}
            onClick={() => onChange(o.key)}
            aria-pressed={active}
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium border transition ${
              active
                ? "bg-slate-900 text-white border-slate-900 shadow-sm"
                : "bg-white text-slate-600 border-slate-200 hover:border-slate-300 hover:text-slate-900"
            }`}
          >
            {o.dot && <span className="w-1.5 h-1.5 rounded-full" style={{ background: o.dot }} aria-hidden="true" />}
            {o.label}
            {o.count !== undefined && (
              <span className={`tabular-nums text-[11px] ${active ? "text-white/70" : "text-slate-500"}`}>{o.count}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Drawer (slide-over)                                                 */
/* ------------------------------------------------------------------ */

export function Drawer({
  open,
  onClose,
  title,
  subtitle,
  children,
  width = "max-w-lg",
}: {
  open: boolean;
  onClose: () => void;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  children: React.ReactNode;
  width?: string;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 print:static print:inset-auto" role="dialog" aria-modal="true">
      <div className="no-print absolute inset-0 bg-slate-900/30 backdrop-blur-[1px] animate-fade-in" onClick={onClose} />
      <div className={`absolute right-0 top-0 h-full w-full ${width} bg-white shadow-pop flex flex-col animate-slide-in-right print:static print:h-auto print:max-w-none print:shadow-none`}>
        <div className="flex items-start justify-between gap-3 px-5 py-4 border-b border-slate-200">
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-slate-900 truncate">{title}</h3>
            {subtitle && <div className="text-xs text-slate-500 mt-0.5">{subtitle}</div>}
          </div>
          <button onClick={onClose} className="no-print btn-ghost btn-icon" aria-label="Close panel">
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto scrollbar-thin px-5 py-4 print:overflow-visible">{children}</div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Narrative text with [SIG-…] citations rendered as chips             */
/* ------------------------------------------------------------------ */

const CITE_RE = /\[((?:SIG|INS|HYP)-[^\]\s]+)\]/g;

/** Strip validation citations from narrative text (for compact previews). */
export const stripCitations = (s: string) => s.replace(CITE_RE, "").replace(/\s+([.,;])/g, "$1").replace(/\s{2,}/g, " ").trim();

export function NarrativeText({
  text,
  className = "",
  onCiteClick,
}: {
  text: string;
  className?: string;
  onCiteClick?: (ids: string[]) => void;
}) {
  const parts: React.ReactNode[] = [];
  let last = 0;
  let m: RegExpExecArray | null;
  // a run of one or more adjacent citations becomes a single small pill
  const re = new RegExp(`(?:\\s*${CITE_RE.source})+`, "g");
  while ((m = re.exec(text))) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    const ids = Array.from(m[0].matchAll(new RegExp(CITE_RE.source, "g"))).map((x) => x[1]);
    parts.push(
      onCiteClick ? (
        <button
          key={m.index}
          type="button"
          onClick={() => onCiteClick(ids)}
          title={`Inspect cited evidence: ${ids.join(", ")}`}
          className="ml-1 inline-flex items-center rounded bg-slate-100 hover:bg-indigo-50 hover:text-indigo-700 border border-slate-200 px-1.5 py-px text-[10px] font-medium leading-none text-slate-600 align-middle cursor-pointer transition-colors"
        >
          {ids.length} ref{ids.length === 1 ? "" : "s"}
        </button>
      ) : (
        <span
          key={m.index}
          title={`Cited evidence: ${ids.join(", ")}`}
          className="ml-1 inline-flex items-center rounded bg-slate-100 px-1 py-px text-[9.5px] font-medium leading-none text-slate-500 align-middle cursor-help"
        >
          {ids.length} ref{ids.length === 1 ? "" : "s"}
        </span>
      )
    );
    last = m.index + m[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return <span className={className}>{parts}</span>;
}

/* ------------------------------------------------------------------ */
/* Inline Glossary Tooltip & Entity Links & Watchlist                 */
/* ------------------------------------------------------------------ */

export function HelpTip({ term, text }: { term?: string; text: string }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLSpanElement | null>(null);
  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <span ref={ref} className="relative inline-flex items-center align-middle">
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
        aria-label={term ? `Explain ${term}` : "Explain"}
        title={text}
        className="inline-flex items-center justify-center w-4 h-4 rounded-full text-slate-400 hover:text-indigo-700 hover:bg-indigo-50 transition-colors"
      >
        <HelpCircle className="w-3.5 h-3.5" />
      </button>
      {open && (
        <span
          role="tooltip"
          onClick={(e) => e.stopPropagation()}
          className="absolute left-1/2 -translate-x-1/2 bottom-full mb-1.5 z-50 w-64 rounded border border-slate-300 bg-white px-3 py-2 text-[11px] font-normal normal-case tracking-normal leading-relaxed text-slate-700 shadow-pop text-left"
        >
          {term && <span className="block font-semibold text-slate-900 mb-0.5">{term}</span>}
          {text}
        </span>
      )}
    </span>
  );
}

/** Clickable entity badge that jumps directly to its Entity 360 profile. */
export function EntityLink({
  id,
  label,
  className = "chip-slate hover:border-indigo-300 hover:text-indigo-700 transition-colors",
  title,
}: {
  id: string;
  label?: React.ReactNode;
  className?: string;
  title?: string;
}) {
  return (
    <Link
      to={`/entities/${encodeURIComponent(id)}`}
      title={title || `Open Entity 360 profile for ${id}`}
      onClick={(e) => e.stopPropagation()}
      className={className}
    >
      {label ?? id}
    </Link>
  );
}

const WATCH_KEY = "rw_watchlist";
function readWatchlist(): string[] {
  try {
    const raw = localStorage.getItem(WATCH_KEY);
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr.map(String) : [];
  } catch {
    return [];
  }
}

export function useWatchlist() {
  const [ids, setIds] = useState<string[]>(readWatchlist);
  useEffect(() => {
    const sync = () => setIds(readWatchlist());
    window.addEventListener("rw:watchlist", sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener("rw:watchlist", sync);
      window.removeEventListener("storage", sync);
    };
  }, []);
  const toggle = (id: string) => {
    const cur = readWatchlist();
    const next = cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id];
    localStorage.setItem(WATCH_KEY, JSON.stringify(next));
    setIds(next);
    window.dispatchEvent(new Event("rw:watchlist"));
  };
  return { starredIds: ids, isStarred: (id: string) => ids.includes(id), toggleStar: toggle };
}

export function StarButton({ id, label = "Watchlist" }: { id: string; label?: string }) {
  const { isStarred, toggleStar } = useWatchlist();
  const on = isStarred(id);
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        toggleStar(id);
      }}
      aria-pressed={on}
      aria-label={on ? `Remove ${label} from watchlist` : `Pin ${label} to watchlist`}
      title={on ? "Pinned to watchlist (click to remove)" : "Pin to watchlist"}
      className={`btn-ghost btn-icon !p-1 ${on ? "text-amber-600 hover:text-amber-700" : "text-slate-400 hover:text-slate-700"}`}
    >
      <Star className={`w-3.5 h-3.5 ${on ? "fill-amber-400 text-amber-500" : ""}`} />
    </button>
  );
}

/* ------------------------------------------------------------------ */
/* Formatting helpers                                                  */
/* ------------------------------------------------------------------ */

/** Provenance tags (source system, channel) are useful in detail views but noise in tables. */
/**
 * Props that make a clickable table row usable from the keyboard too: Tab reaches it, Enter or Space opens it.
 * Spread on the <tr>: <tr {...activateRow(open, "Open Account Takeover")}>.
 */
export function activateRow(onActivate: () => void, label?: string) {
  return {
    tabIndex: 0,
    "aria-label": label,
    className: "cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-indigo-500",
    onClick: onActivate,
    onKeyDown: (e: React.KeyboardEvent) => {
      if (e.target !== e.currentTarget) return;
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        onActivate();
      }
    },
  };
}

export const qualityFlags = (flags?: string[]) => (flags || []).filter((f) => !/^(src_sys|channel)[:=]/i.test(f));

/** "73.75" hours → "3.1 days". */
export const fmtHours = (h?: number | null) => {
  const n = Number(h);
  if (h == null || !Number.isFinite(n)) return "—";
  return n < 48 ? `${n < 10 ? Math.round(n * 10) / 10 : Math.round(n)} h` : `${(n / 24).toFixed(1)} days`;
};
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const ISO_DAY = /^(\d{4})-(\d{2})-(\d{2})/;
/** A date for people: "2026-10-18T…" reads "18 Oct 2026". Data keeps ISO; only display goes through this. */
export const fmtDate = (s?: string | null) => {
  if (!s) return "—";
  const m = ISO_DAY.exec(String(s));
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}` : String(s);
};
/** A short date for charts and tight spots: "18 Oct". */
export const fmtDay = (s?: string | null) => {
  if (!s) return "—";
  const m = ISO_DAY.exec(String(s));
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]}` : String(s);
};
export const fmtPct = (v?: number | null, digits = 0) => (v == null || Number.isNaN(v) ? "—" : `${(v * 100).toFixed(digits)}%`);
const ACRONYMS: Record<string, string> = { kri: "KRI", ore: "ORE", pii: "PII", sla: "SLA", api: "API", llm: "LLM", otp: "OTP", id: "ID", rca: "RCA", cmdb: "CMDB" };
export const humanize = (s: string) =>
  s
    .toLowerCase()
    .split("_")
    .map((w, i) => ACRONYMS[w] || (i === 0 ? w.charAt(0).toUpperCase() + w.slice(1) : w))
    .join(" ");
