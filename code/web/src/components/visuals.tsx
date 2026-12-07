import React, { useMemo, useState } from "react";
import type { Insight, InsightEvidenceItem } from "../types/api";
import { stateMeta } from "./StateBadge";
import { recordTitle, sourceName, useNames } from "./plain";
import { fmtDate, fmtDay } from "./ui";

const DAY_MS = 86_400_000;
const dayStart = (iso: string) => Date.parse(`${iso.slice(0, 10)}T00:00:00Z`);

/** Records per day from the first signal to today, so accumulation is visible at a glance. */
export function ActivityBars({ ins, color, height = 40, compact = false }: { ins: Insight; color: string; height?: number; compact?: boolean }) {
  const { bins, first, last } = useMemo(() => {
    const start = dayStart(ins.timing.first_signal_at);
    const end = Math.max(start, dayStart(ins.timing.as_of));
    const days = Math.round((end - start) / DAY_MS) + 1;
    const counts = Array.from({ length: days }, () => 0);
    for (const e of ins.evidence) {
      const i = Math.round((dayStart(e.event_time) - start) / DAY_MS);
      counts[Math.max(0, Math.min(days - 1, i))] += 1;
    }
    return { bins: counts, first: ins.timing.first_signal_at, last: ins.timing.as_of };
  }, [ins]);
  const max = Math.max(1, ...bins);
  return (
    <div>
      <div className="flex items-end gap-px" style={{ height }} role="img" aria-label={`${ins.evidence.length} records between ${fmtDate(first)} and ${fmtDate(last)}`}>
        {bins.map((n, i) => (
          <div
            key={i}
            title={`${n} record${n === 1 ? "" : "s"} on day ${i + 1} of ${bins.length}`}
            className="flex-1 rounded-t-sm"
            style={{ height: n ? `${Math.max(12, (n / max) * 100)}%` : 2, background: n ? color : "#E2E8F0", opacity: n ? 0.85 : 1 }}
          />
        ))}
      </div>
      {!compact && (
        <div className="flex justify-between text-[11px] text-slate-500 mt-1 font-mono">
          <span>{fmtDay(first)}</span>
          <span className="font-sans">records per day</span>
          <span>{fmtDay(last)}</span>
        </div>
      )}
    </div>
  );
}

/**
 * One row per source, one dot per record, placed on the day it happened; bigger dots carry more weight.
 * This is the temporal-emergence picture (PLAN.md §22 "swimlanes"): weak signals from many sources lining up.
 */
export function EvidenceSwimlane({
  ins,
  color,
  onInspect,
}: {
  ins: Insight;
  color: string;
  onInspect?: (ev: InsightEvidenceItem) => void;
}) {
  const names = useNames();
  const [active, setActive] = useState<InsightEvidenceItem | null>(null);
  const { lanes, pos, ticks, markers } = useMemo(() => {
    const times = ins.evidence.map((e) => Date.parse(e.event_time));
    // the axis reaches back to the day watching began, so that marker is not pushed onto the first record
    const earliest = [ins.timing.first_signal_at, ins.timing.watch_since].filter(Boolean).map((t) => Date.parse(t as string));
    const start = dayStart(new Date(Math.min(...earliest, ...times)).toISOString());
    const end = dayStart(ins.timing.as_of) + DAY_MS;
    const span = Math.max(DAY_MS, end - start);
    const at = (iso: string) => Math.max(0, Math.min(100, ((Date.parse(iso) - start) / span) * 100));
    const grouped = new Map<string, InsightEvidenceItem[]>();
    for (const e of [...ins.evidence].sort((a, b) => a.event_time.localeCompare(b.event_time))) {
      grouped.set(e.source_type, [...(grouped.get(e.source_type) || []), e]);
    }
    const rows = [...grouped.entries()].sort((a, b) => a[1][0].event_time.localeCompare(b[1][0].event_time));
    const tickDates = [0, 0.25, 0.5, 0.75, 1].map((f) => ({ left: f * 100, label: fmtDay(new Date(start + f * (span - DAY_MS)).toISOString()) }));
    const marks = [
      ins.timing.watch_since ? { label: "Watch started", left: at(ins.timing.watch_since), stroke: stateMeta("WATCH").color } : null,
      ins.timing.became_significant_at ? { label: "Became significant", left: at(ins.timing.became_significant_at), stroke: color } : null,
    ].filter(Boolean) as { label: string; left: number; stroke: string }[];
    return { lanes: rows, pos: at, ticks: tickDates, markers: marks };
  }, [ins, color]);

  return (
    <div>
      <div className="grid grid-cols-[130px_1fr_28px] sm:grid-cols-[160px_1fr_32px] gap-x-2">
        {lanes.map(([type, items]) => (
          <React.Fragment key={type}>
            <div className="h-7 flex items-center justify-end text-[11px] font-medium text-slate-600 truncate" title={sourceName(type)}>
              {sourceName(type)}
            </div>
            <div className="relative h-7">
              <div className="absolute inset-x-0 top-1/2 h-px bg-slate-200" />
              {markers.map((m) => (
                <div key={m.label} className="absolute inset-y-0 border-l-2 border-dashed" style={{ left: `${m.left}%`, borderColor: m.stroke, opacity: 0.55 }} />
              ))}
              {items.map((e) => {
                const d = 8 + Math.round(Math.max(0, Math.min(1, e.weight)) * 10);
                const on = active?.signal_id === e.signal_id;
                return (
                  <button
                    key={e.signal_id}
                    type="button"
                    onMouseEnter={() => setActive(e)}
                    onFocus={() => setActive(e)}
                    onClick={() => setActive(e)}
                    aria-label={`${sourceName(type)} on ${fmtDate(e.event_time)}: ${recordTitle(e.title, names)}`}
                    className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full border border-white"
                    style={{ left: `${pos(e.event_time)}%`, width: d, height: d, background: color, opacity: on ? 1 : 0.7, boxShadow: on ? "0 0 0 3px rgba(15,23,42,0.25)" : undefined }}
                  />
                );
              })}
            </div>
            <div className="h-7 flex items-center text-[11px] tabular-nums text-slate-500">{items.length}</div>
          </React.Fragment>
        ))}
        <div />
        <div className="relative h-4 text-[11px] font-mono text-slate-500">
          {ticks.map((t, i) => (
            <span key={i} className="absolute whitespace-nowrap" style={{ left: `${t.left}%`, transform: `translateX(${i === 0 ? 0 : i === ticks.length - 1 ? -100 : -50}%)` }}>
              {t.label}
            </span>
          ))}
        </div>
        <div />
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 mt-2 text-[11px] text-slate-500">
        <span>One dot is one record. A bigger dot weighs more.</span>
        {markers.map((m) => (
          <span key={m.label} className="inline-flex items-center gap-1.5">
            <span className="h-3 border-l-2 border-dashed" style={{ borderColor: m.stroke }} />
            {m.label}
          </span>
        ))}
      </div>
      <div className="mt-2 min-h-9 rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-xs text-slate-700 flex flex-wrap items-center justify-between gap-2" aria-live="polite">
        {active ? (
          <>
            <span>
              <b>{fmtDate(active.event_time)}</b> · {sourceName(active.source_type)} · {recordTitle(active.title, names)}{" "}
              <span className="text-slate-500 tabular-nums">(weight {active.weight.toFixed(2)})</span>
            </span>
            {onInspect && (
              <button type="button" onClick={() => onInspect(active)} className="font-semibold text-indigo-700 hover:underline shrink-0">
                Inspect record →
              </button>
            )}
          </>
        ) : (
          <span className="text-slate-500">Point at or click a dot to inspect the record behind it.</span>
        )}
      </div>
    </div>
  );
}

