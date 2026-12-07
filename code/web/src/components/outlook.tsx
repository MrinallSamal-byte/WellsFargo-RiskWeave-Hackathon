import React from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import type { Insight, RiskOutlook } from "../types/api";
import { Card, CardHeader, ErrorState, LoadingState, fmtDay } from "./ui";
import { AXIS, GRID, HBars, SERIES, TOOLTIP } from "./charts";
import { headline, useNames } from "./plain";

/** Advisory score and forecast (ADR-008). Information for a person: it never changes a state or an alert. */

export const RATING: Record<string, { label: string; color: string; soft: string }> = {
  CRITICAL: { label: "Critical", color: "#B91C1C", soft: "#FEE2E2" },
  HIGH: { label: "High", color: "#C2410C", soft: "#FFEDD5" },
  MEDIUM: { label: "Medium", color: "#A16207", soft: "#FEF9C3" },
  LOW: { label: "Low", color: "#047857", soft: "#ECFDF5" },
};

const pct = (v: number) => `${Math.round(v * 100)}%`;

export function useOutlook() {
  const q = useQuery({ queryKey: ["outlook"], queryFn: api.getRiskOutlook });
  const byInsight = React.useMemo(() => new Map((q.data?.items || []).map((o) => [o.insight_id, o])), [q.data]);
  return { query: q, data: q.data, enabled: q.data?.enabled !== false, byInsight };
}

export function ScoreBadge({ o }: { o: RiskOutlook }) {
  const r = RATING[o.rating] || RATING.LOW;
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-[11px] font-semibold whitespace-nowrap"
      style={{ background: r.soft, color: r.color }}
      title={`Risk score ${o.score} of 100: likelihood ${pct(o.likelihood)} x impact ${pct(o.impact)}, adjusted for controls`}
    >
      Risk {o.score}/100 · {r.label} · {o.priority}
    </span>
  );
}

/** Two short lines for a table cell. */
export function forecastShort(o: RiskOutlook): { main: string; detail: string } {
  const f = o.forecast;
  if (!f.available) return { main: "No forecast", detail: f.reason.replace(", so no forecast is made.", "") };
  const word = f.direction === "rising" ? "Rising" : f.direction === "falling" ? "Falling" : "Steady";
  return { main: `${word} to about ${pct(f.p_expected!)}`, detail: `range ${pct(f.p_low!)}–${pct(f.p_high!)}` };
}

/** One line: where this risk is heading over the next days. */
export function ForecastLine({ o }: { o: RiskOutlook }) {
  if (!o.forecast.available) return <span className="text-slate-500">No forecast: {o.forecast.reason}</span>;
  const { main, detail } = forecastShort(o);
  return (
    <span className="text-slate-700">
      <b>{main}</b> likelihood in {o.forecast.horizon_days} days ({detail})
    </span>
  );
}

/** 5 x 5 likelihood-by-impact grid. Numbers are the register's row numbers. */
export function RiskMatrix({ insights }: { insights: Insight[] }) {
  const { data, query, enabled, byInsight } = useOutlook();
  const names = useNames();
  if (!enabled) return null;
  if (query.isLoading) return <Card><LoadingState label="Scoring risks…" /></Card>;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  const rows = insights.map((ins, n) => ({ ins, n: n + 1, o: byInsight.get(ins.insight_id) })).filter((r) => r.o);
  if (!rows.length) return null;
  const floors = data!.rating_floors!;
  const zone = (l: number, i: number) => {
    const s = ((l - 0.5) / 5) * ((i - 0.5) / 5) * 100;
    return s >= floors.critical ? RATING.CRITICAL : s >= floors.high ? RATING.HIGH : s >= floors.medium ? RATING.MEDIUM : RATING.LOW;
  };
  const IMPACT = ["Minor", "Limited", "Moderate", "Major", "Severe"];
  const LIKELIHOOD = ["Rare", "Unlikely", "Possible", "Likely", "Very likely"];

  return (
    <Card>
      <CardHeader title="Risk map" subtitle="Likelihood against impact. Numbers match the register above." />
      <div className="grid grid-cols-[70px_repeat(5,minmax(0,1fr))] gap-px bg-white">
        {[5, 4, 3, 2, 1].map((impact) => (
          <React.Fragment key={impact}>
            <div className="flex items-center justify-end pr-2 text-[11px] text-slate-500">{IMPACT[impact - 1]}</div>
            {[1, 2, 3, 4, 5].map((likelihood) => (
              <div key={likelihood} className="min-h-11 p-1 flex flex-wrap content-center justify-center gap-1" style={{ background: zone(likelihood, impact).soft }}>
                {rows
                  .filter((r) => r.o!.likelihood_level === likelihood && r.o!.impact_level === impact)
                  .map((r) => (
                    <Link
                      key={r.ins.insight_id}
                      to={`/insights/${r.ins.insight_id}`}
                      title={`${r.n}. ${headline(r.ins, names).title}: score ${r.o!.score}`}
                      className="w-6 h-6 text-[11px] font-semibold text-white flex items-center justify-center rounded"
                      style={{ background: (RATING[r.o!.rating] || RATING.LOW).color }}
                    >
                      {r.n}
                    </Link>
                  ))}
              </div>
            ))}
          </React.Fragment>
        ))}
        <div />
        {LIKELIHOOD.map((l) => (
          <div key={l} className="pt-1 text-center text-[11px] text-slate-500">
            {l}
          </div>
        ))}
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-600">
        {[
          ["CRITICAL", `${floors.critical} and over`],
          ["HIGH", `${floors.high}–${floors.critical - 1}`],
          ["MEDIUM", `${floors.medium}–${floors.high - 1}`],
          ["LOW", `under ${floors.medium}`],
        ].map(([k, range]) => (
          <li key={k} className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5" style={{ background: RATING[k].color }} />
            {RATING[k].label}: score {range}
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Score breakdown, forecast chart and the forecast's track record for one insight. */
export function OutlookPanel({ insightId }: { insightId: string }) {
  const { byInsight, query, enabled, data } = useOutlook();
  const trackQ = useQuery({ queryKey: ["trackRecord"], queryFn: api.getTrackRecord });
  if (!enabled) return null;
  if (query.isLoading) return <Card><LoadingState label="Scoring this risk…" /></Card>;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  const o = byInsight.get(insightId);
  if (!o) return null;
  const r = RATING[o.rating] || RATING.LOW;
  const f = o.forecast;
  const chart = [
    ...f.history.map((h) => ({ date: h.date, actual: Math.round(h.p * 100), forecast: null as number | null, band: null as [number, number] | null })),
    ...f.path.map((p) => ({ date: p.date, actual: null as number | null, forecast: Math.round(p.p * 100), band: [Math.round(p.low * 100), Math.round(p.high * 100)] as [number, number] })),
  ];
  if (f.available && f.history.length) chart[f.history.length - 1].forecast = chart[f.history.length - 1].actual;
  const track = trackQ.data;

  return (
    <Card>
      <CardHeader
        title="Risk score and forecast"
        subtitle={`Scored on ${o.scored_on}. Advice only, from a statistical model of this risk's own history: it never changes the state or the alert.`}
      />
      <div className="grid lg:grid-cols-[280px_1fr] gap-6">
        <div className="space-y-3">
          <div className="border border-slate-200 p-4" style={{ borderLeft: `4px solid ${r.color}` }}>
            <div className="text-4xl font-semibold tabular-nums" style={{ color: r.color }}>
              {o.score}
              <span className="text-base font-medium">/100</span>
            </div>
            <div className="text-sm font-semibold" style={{ color: r.color }}>
              {r.label} risk · {o.priority}
            </div>
            <div className="text-[11px] text-slate-600 mt-1">{o.inherent_score}/100 before allowing for controls</div>
          </div>
          <HBars
            labelWidth={110}
            max={1}
            format={pct}
            items={[
              { key: "l", label: "Likelihood", value: o.likelihood },
              { key: "i", label: "Impact", value: o.impact },
              { key: "c", label: "Control weakness", value: o.control_weakness, note: o.control_known ? undefined : "assumed" },
            ]}
          />
          <ul className="list-disc pl-4 space-y-1 text-xs text-slate-600">
            {o.drivers.map((d) => (
              <li key={d}>{d}</li>
            ))}
          </ul>
        </div>

        <div className="min-w-0">
          <div className="text-xs font-semibold text-slate-800 mb-1">Next {f.horizon_days} days</div>
          <div className="text-xs mb-2">
            <ForecastLine o={o} />
          </div>
          {chart.length > 1 && (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={chart} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                  <CartesianGrid vertical={false} stroke={GRID} />
                  <XAxis dataKey="date" tick={AXIS} tickFormatter={(d: string) => fmtDay(d)} minTickGap={24} />
                  <YAxis domain={[0, 100]} tick={AXIS} tickFormatter={(v: number) => `${v}%`} />
                  <Tooltip contentStyle={TOOLTIP} />
                  <ReferenceLine y={Math.round(f.line * 100)} stroke="#94A3B8" strokeDasharray="4 4" label={{ value: "Emerging line", position: "insideBottomRight", fontSize: 10, fill: "#64748B" }} />
                  <Area dataKey="band" name="Likely range (80%)" stroke="none" fill={SERIES} fillOpacity={0.15} isAnimationActive={false} />
                  <Line dataKey="actual" name="Daily score" stroke={SERIES} strokeWidth={2} dot={false} isAnimationActive={false} />
                  <Line dataKey="forecast" name="Forecast" stroke={SERIES} strokeWidth={2} strokeDasharray="5 4" dot={false} isAnimationActive={false} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          )}
          <div className="grid sm:grid-cols-3 gap-2 mt-3">
            <Fact label="Chance it is above the line then" value={f.available ? pct(f.chance_above_line!) : "—"} />
            <Fact label="New related records, at this pace" value={o.records_last_week ? `${o.expected_records.low}–${o.expected_records.high}` : "none recently"} />
            <Fact label="Horizon" value={`${data?.horizon_days ?? f.horizon_days} days`} />
          </div>
          {track?.enabled && track.forecasts_checked ? (
            <p className="mt-3 rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-[11px] text-slate-600">
              <b>How good have these forecasts been?</b> Over {track.forecasts_checked} past forecasts the average miss was{" "}
              <b>{Math.round((track.model!.average_miss ?? 0) * 100)} points</b>, against {Math.round((track.no_change_baseline!.average_miss ?? 0) * 100)} points for
              assuming nothing changes. {track.note}
            </p>
          ) : null}
        </div>
      </div>
    </Card>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-slate-200 px-3 py-2">
      <div className="text-base font-semibold tabular-nums text-slate-900">{value}</div>
      <div className="text-[11px] text-slate-500 leading-snug">{label}</div>
    </div>
  );
}
