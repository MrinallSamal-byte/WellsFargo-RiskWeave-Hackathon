import React from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, CardHeader, EmptyState, fmtDay } from "./ui";

/** Single-series hue and recessive chart ink, shared by every chart. */
export const SERIES = "#1F4E7F";
export const AXIS = { fontSize: 11, fill: "#64748B" };
export const GRID = "#EEF2F7";
export const TOOLTIP = { fontSize: 11, borderRadius: 4, border: "1px solid #D9DDE3", boxShadow: "0 4px 12px rgba(19, 26, 36, 0.08)" };

/** A card with a title, one plain sentence saying what the chart shows today, then the chart. */
export function ChartCard({
  title,
  takeaway,
  icon,
  actions,
  className = "",
  children,
}: {
  title: React.ReactNode;
  takeaway?: React.ReactNode;
  icon?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <Card className={className}>
      <CardHeader title={title} icon={icon} subtitle={takeaway} actions={actions} />
      {children}
    </Card>
  );
}

export type BarItem = { key: string; label: string; value: number; color?: string; note?: string; title?: string; onClick?: () => void };

/** Ranked horizontal bars with the name on the left and the number on the right (values are always printed). */
export function HBars({
  items,
  max,
  format = (v) => v.toLocaleString(),
  marker,
  labelWidth = 170,
  onSelect,
}: {
  items: BarItem[];
  max?: number;
  format?: (v: number) => string;
  /** Optional reference line, e.g. a limit, drawn across every row. */
  marker?: { value: number; label: string };
  labelWidth?: number;
  onSelect?: (item: BarItem) => void;
}) {
  if (!items.length) return <EmptyState compact title="Nothing to chart yet" />;
  const top = Math.max(max ?? 0, ...items.map((i) => i.value), marker?.value ?? 0, 1e-9);
  return (
    <div>
      <ul className="space-y-1">
        {items.map((i) => {
          const handler = i.onClick || (onSelect ? () => onSelect(i) : undefined);
          const content = (
            <>
              <span className={`truncate text-left ${handler ? "text-slate-800 group-hover:text-indigo-700 font-medium" : "text-slate-700"}`}>{i.label}</span>
              <span className="relative h-3 rounded bg-slate-100">
                <span className="absolute inset-y-0 left-0 rounded transition-[width]" style={{ width: `${Math.max(i.value > 0 ? 1.5 : 0, (i.value / top) * 100)}%`, background: i.color || SERIES }} />
                {marker && <span className="absolute -inset-y-0.5 w-0.5 bg-slate-700" style={{ left: `${(marker.value / top) * 100}%` }} />}
              </span>
              <span className="tabular-nums font-medium text-slate-900 text-right min-w-[3.5rem]">
                {format(i.value)}
                {i.note && <span className="ml-1 font-normal text-slate-500">{i.note}</span>}
              </span>
            </>
          );
          return (
            <li key={i.key}>
              {handler ? (
                <button
                  type="button"
                  onClick={handler}
                  title={i.title || `${i.label}: ${format(i.value)}`}
                  className="group w-full grid items-center gap-2 text-xs py-0.5 px-1 -mx-1 rounded hover:bg-slate-50 cursor-pointer transition-colors"
                  style={{ gridTemplateColumns: `minmax(0, ${labelWidth}px) 1fr auto` }}
                >
                  {content}
                </button>
              ) : (
                <div
                  className="grid items-center gap-2 text-xs py-0.5"
                  style={{ gridTemplateColumns: `minmax(0, ${labelWidth}px) 1fr auto` }}
                  title={i.title || `${i.label}: ${format(i.value)}`}
                >
                  {content}
                </div>
              )}
            </li>
          );
        })}
      </ul>
      {marker && (
        <div className="mt-2 flex items-center gap-1.5 text-[11px] text-slate-500">
          <span className="inline-block h-3 w-0.5 bg-slate-700" /> {marker.label}
        </div>
      )}
    </div>
  );
}

/** One bar split into parts, with a legend that carries the counts. */
export function SplitBar({ parts }: { parts: { key: string; label: string; value: number; color: string }[] }) {
  const total = parts.reduce((s, p) => s + p.value, 0);
  if (!total) return <EmptyState compact title="Nothing to chart yet" />;
  return (
    <div>
      <div className="flex h-5 gap-0.5 overflow-hidden rounded" role="img" aria-label={parts.map((p) => `${p.label} ${p.value}`).join(", ")}>
        {parts
          .filter((p) => p.value > 0)
          .map((p) => (
            <div key={p.key} title={`${p.label}: ${p.value}`} style={{ width: `${(p.value / total) * 100}%`, background: p.color }} />
          ))}
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs">
        {parts.map((p) => (
          <li key={p.key} className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-sm" style={{ background: p.color }} />
            <span className="text-slate-700">{p.label}</span>
            <b className="tabular-nums text-slate-900">{p.value.toLocaleString()}</b>
            <span className="text-slate-500">{Math.round((p.value / total) * 100)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Counts per day; hover a bar for its date and number. */
export function DayBars({ data, name, height = 200, color = SERIES }: { data: { date: string; count: number }[]; name: string; height?: number; color?: string }) {
  if (!data.length) return <EmptyState compact title="Nothing to chart yet" />;
  return (
    <div style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 4, right: 4, left: -16, bottom: 0 }} barCategoryGap={1}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="date" tick={AXIS} tickFormatter={(d: string) => fmtDay(d)} minTickGap={32} tickLine={false} />
          <YAxis tick={AXIS} allowDecimals={false} tickLine={false} axisLine={false} />
          <Tooltip contentStyle={TOOLTIP} cursor={{ fill: "#F1F5F9" }} />
          <Bar dataKey="count" name={name} fill={color} radius={[3, 3, 0, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
