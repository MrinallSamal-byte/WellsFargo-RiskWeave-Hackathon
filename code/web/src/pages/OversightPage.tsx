import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Check, ChevronDown, Clock, Eye, Gauge, Lock, ShieldCheck, SlidersHorizontal, UserCheck, X } from "lucide-react";
import { api } from "../api/client";
import { STATE_META, StateBadge, stateMeta } from "../components/StateBadge";
import { asText, fmNamer, slaFor, useRwConfig, planFor, type ActionPlan } from "../components/reasoning";
import { Card, CardHeader, EmptyState, ErrorState, LoadingState, PageHeader, humanize } from "../components/ui";
import { ChartCard, HBars } from "../components/charts";
import { headline, nameOf, useNames } from "../components/plain";
import { RATING, useOutlook } from "../components/outlook";
import type { Insight } from "../types/api";

const GATE_TEXT: Record<string, string> = {
  min_items: "Minimum supporting evidence items (G1)",
  min_types_emerging: "Independent source types needed for Emerging (G2)",
  min_types_investigate: "Independent source types needed for Needs investigation",
  min_span_days: "Minimum days the evidence must span (G3)",
  max_single_share: "Largest share of weight any single item may carry (G4)",
  max_counter: "Maximum counter-evidence before alerting is blocked (G5)",
};

const ROLE_MATRIX: { action: string; viewer: boolean; analyst: boolean; reviewer: boolean; admin: boolean }[] = [
  { action: "View insights, evidence and audit", viewer: true, analyst: true, reviewer: true, admin: true },
  { action: "Acknowledge / start investigation", viewer: false, analyst: true, reviewer: true, admin: true },
  { action: "Challenge an evidence link", viewer: false, analyst: true, reviewer: true, admin: true },
  { action: "Escalate or dismiss (note required)", viewer: false, analyst: true, reviewer: true, admin: true },
  { action: "Confirm a risk", viewer: false, analyst: false, reviewer: true, admin: true },
  { action: "Reset replay, run evaluation", viewer: false, analyst: false, reviewer: false, admin: true },
];

export function OversightPage() {
  const cfgQ = useRwConfig();
  const hypsQ = useQuery({ queryKey: ["hypotheses"], queryFn: api.listHypotheses });
  const insightsQ = useQuery({ queryKey: ["insights"], queryFn: () => api.listInsights() });
  const simQ = useQuery({ queryKey: ["simState"], queryFn: api.simState });
  const metaQ = useQuery({ queryKey: ["meta"], queryFn: api.meta });
  const t = cfgQ.data?.rules?.thresholds || {};
  const gates = cfgQ.data?.rules?.gates || {};
  const sla = cfgQ.data?.rules?.sla || {};
  const emerge = Number(t.emerge ?? 0.74);
  const watch = Number(t.watch ?? 0.3);
  const investigate = Number(t.investigate_mid ?? 0.5);
  const [whatIf, setWhatIf] = useState<number | null>(null);
  const names = useNames();
  const fmName = fmNamer(cfgQ.data);
  const hyps: any[] = hypsQ.data?.items || [];
  const insights: Insight[] = insightsQ.data?.items || [];
  const insightByHyp = useMemo(() => new Map(insights.map((i) => [i.hypothesis_id, i])), [insights]);
  const wi = whatIf ?? emerge;

  const impact = useMemo(() => {
    const above = (thr: number) => hyps.filter((h) => Number(h.p_pess) >= thr).length;
    const changed = hyps
      .filter((h) => (Number(h.p_pess) >= emerge) !== (Number(h.p_pess) >= wi))
      .map((h) => {
        const wouldClear = Number(h.p_pess) >= wi;
        const blocked = Object.entries(h.gates || {}).filter(([, ok]) => !ok).map(([g]) => g);
        return {
          id: h.hypothesis_id,
          label: `${fmName(h.failure_mode_id)}${h.scope_entities?.[0] ? ` · ${nameOf(h.scope_entities[0], names)}` : ""}`,
          pess: Number(h.p_pess),
          wouldClear,
          blocked,
          insightId: insightByHyp.get(h.hypothesis_id)?.insight_id,
        };
      });
    return { now: above(emerge), preview: above(wi), changed };
  }, [hyps, emerge, wi, fmName, names, insightByHyp]);

  const openSlaRows = useMemo(() => {
    const ACTIONABLE = new Set(["EMERGING", "NEEDS_INVESTIGATION", "NOVEL_CANDIDATE"]);
    const OPEN = new Set(["UNREVIEWED", "ACKNOWLEDGED", "IN_INVESTIGATION"]);
    const nowStr = (simQ.data?.now || "").slice(0, 10);
    return insights
      .filter((i) => ACTIONABLE.has(i.state) && OPEN.has(i.review_status))
      .map((i) => {
        const rule = slaFor(cfgQ.data, i.state);
        const since = (i.timing.became_significant_at || i.timing.watch_since || i.timing.first_signal_at).slice(0, 10);
        const daysOpen = nowStr ? Math.max(0, Math.round((Date.parse(nowStr) - Date.parse(since)) / 86_400_000)) : 0;
        const left = rule ? rule.days - daysOpen : null;
        return { ins: i, rule, daysOpen, left };
      })
      .sort((a, b) => (a.left ?? 99) - (b.left ?? 99));
  }, [insights, cfgQ.data, simQ.data?.now]);

  if (cfgQ.isLoading) return <Card><LoadingState label="Loading governance settings…" /></Card>;
  if (cfgQ.isError) return <ErrorState error={cfgQ.error} onRetry={() => cfgQ.refetch()} />;

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Govern"
        title="Human oversight"
        description="Where the system stops and people decide: the thresholds that turn evidence into a recommendation, the checks that must pass, how fast people must respond, and who may do what."
        actions={<span className="chip-mono" title="Every insight records this hash">config {String(metaQ.data?.config_hash || cfgQ.data?.config_hash || "").slice(0, 19)}…</span>}
      />

      <Card>
        <CardHeader
          title="Decision thresholds"
          icon={<Gauge className="w-4 h-4" />}
          subtitle="Each dot is a tracked hypothesis at its most likely confidence. The bands show which recommendation it would get (gates and hysteresis also apply)."
        />
        <ThresholdScale watch={watch} investigate={investigate} emerge={emerge} previewEmerge={whatIf} hyps={hyps} fmName={fmName} insightByHyp={insightByHyp} />
        <table className="w-full text-xs mt-3 border-t border-slate-200">
          <tbody>
            <ThresholdRow state="WATCH" value={watch} text="Start tracking. No human action required yet." />
            <ThresholdRow state="NEEDS_INVESTIGATION" value={investigate} text="Strong but incomplete or contradictory evidence. Ask a person to look." />
            <ThresholdRow state="EMERGING" value={emerge} text="The low bound must clear this line and all safety checks must pass." />
          </tbody>
        </table>
      </Card>

      <ChartCard
        title="How close each tracked risk is to the emergence line"
        takeaway="Cautious (worst-case) confidence per hypothesis. A risk can only become Emerging when its bar passes the line and every safety check holds."
      >
        <HBars
          labelWidth={260}
          max={1}
          format={(v) => `${Math.round(v * 100)}%`}
          marker={{ value: wi, label: `Emergence line ${Math.round(wi * 100)}%${whatIf != null ? " (preview)" : ""}` }}
          items={[...hyps]
            .sort((a, b) => Number(b.p_pess) - Number(a.p_pess))
            .slice(0, 10)
            .map((h) => {
              const fm = (cfgQ.data?.taxonomy?.failure_modes || []).find((f: any) => f.id === h.failure_mode_id);
              const where = (h.scope_entities || [])[0];
              return {
                key: h.hypothesis_id,
                label: `${fm?.name || "Unmapped pattern"}${where ? ` · ${names.get(where) || where}` : ""}`,
                value: Number(h.p_pess),
                color: stateMeta(h.state).color,
                title: `${h.hypothesis_id}: ${stateMeta(h.state).label}`,
              };
            })}
        />
        <p className="mt-2 text-[11px] text-slate-500">Bar colour shows the current state. Move the slider below to see the line shift.</p>
      </ChartCard>

      <div className="grid lg:grid-cols-[1.1fr_1fr] gap-4">
        <Card>
          <CardHeader
            title="What if we changed the emergence threshold?"
            icon={<SlidersHorizontal className="w-4 h-4" />}
            subtitle="Preview only. Real changes go through a reviewed change to rules.yaml, which changes the config hash and is recorded with every insight."
          />
          <div className="flex items-center gap-4">
            <input
              type="range"
              min={0.5}
              max={0.95}
              step={0.01}
              value={wi}
              onChange={(e) => setWhatIf(Number(e.target.value))}
              className="flex-1 accent-rose-600"
              aria-label="Preview emergence threshold"
            />
            <span className="font-mono text-sm font-semibold w-12 text-right tabular-nums">{Math.round(wi * 100)}%</span>
            {whatIf != null && (
              <button className="btn-ghost !py-1" onClick={() => setWhatIf(null)}>
                Reset
              </button>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3 mt-4">
            <div className="rounded-lg border border-slate-200 p-3">
              <div className="text-[11px] text-slate-500">Clear the bar today ({Math.round(emerge * 100)}%)</div>
              <div className="text-2xl font-semibold tabular-nums">{impact.now}</div>
            </div>
            <div className={`rounded-lg border p-3 ${impact.preview > impact.now ? "border-rose-200 bg-rose-50/50" : impact.preview < impact.now ? "border-emerald-200 bg-emerald-50/50" : "border-slate-200"}`}>
              <div className="text-[11px] text-slate-500">Would clear it at {Math.round(wi * 100)}%</div>
              <div className="text-2xl font-semibold tabular-nums">{impact.preview}</div>
            </div>
          </div>
          <p className="text-[11px] text-slate-500 mt-3">
            Counts hypotheses whose <b>pessimistic</b> confidence is at or above the bar. Lower bars catch risks earlier but bring more false alarms; the evaluation page shows the trade-off on the benchmark.
          </p>
          {impact.changed.length > 0 && (
            <div className="mt-3 pt-3 border-t border-slate-200 space-y-1.5 text-xs">
              <div className="font-semibold text-slate-800">Hypotheses affected at {Math.round(wi * 100)}%:</div>
              <ul className="space-y-1">
                {impact.changed.map((c) => (
                  <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5">
                    <span className="font-medium text-slate-800">
                      {c.insightId ? (
                        <Link to={`/insights/${c.insightId}`} className="text-indigo-700 hover:underline">
                          {c.label}
                        </Link>
                      ) : (
                        c.label
                      )}
                      <span className="ml-1.5 font-mono text-[11px] text-slate-500">({Math.round(c.pess * 100)}% pess)</span>
                    </span>
                    <span className={`chip ${c.wouldClear ? (c.blocked.length ? "bg-amber-50 text-amber-800 border-amber-200" : "bg-rose-50 text-rose-700 border-rose-200") : "bg-slate-100 text-slate-600 border-slate-200"}`}>
                      {c.wouldClear ? (c.blocked.length ? `Clears bar · blocked by ${c.blocked.join(", ")}` : "Would emerge") : "Drops below bar"}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>

        <Card>
          <CardHeader title="Response time limits" icon={<Clock className="w-4 h-4" />} subtitle="How quickly a person must act on each recommendation." />
          {Object.keys(sla).length === 0 ? (
            <EmptyState compact title="No SLAs configured" />
          ) : (
            <div className="space-y-4">
              <ul className="space-y-2">
                {Object.entries(sla).map(([state, steps]: [string, any]) => (
                  <li key={state} className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 px-3 py-2">
                    <StateBadge state={state} size="sm" />
                    <span className="flex flex-wrap gap-1.5 ml-auto">
                      {Object.entries(steps || {}).map(([k, v]) => (
                        <span key={k} className="chip-slate">
                          {humanize(k.replace(/_days$/, ""))}: {String(v)}d
                        </span>
                      ))}
                    </span>
                  </li>
                ))}
              </ul>
              {openSlaRows.length > 0 && (
                <div className="pt-3 border-t border-slate-200">
                  <div className="text-xs font-semibold text-slate-800 mb-2">Current queue vs. SLA</div>
                  <ul className="space-y-1.5 text-xs">
                    {openSlaRows.map(({ ins, rule, daysOpen, left }) => (
                      <li key={ins.insight_id} className="flex items-center justify-between gap-2 rounded border border-slate-200 px-2.5 py-1.5">
                        <Link to={`/insights/${ins.insight_id}`} className="font-medium text-slate-900 hover:text-indigo-700 hover:underline truncate">
                          {headline(ins, names).title}
                        </Link>
                        <span className={`chip shrink-0 ${left != null && left < 0 ? "bg-rose-50 text-rose-700 border-rose-200" : left === 0 ? "bg-amber-50 text-amber-800 border-amber-200" : "bg-emerald-50 text-emerald-700 border-emerald-200"}`}>
                          {left == null ? `open ${daysOpen}d` : left < 0 ? `Overdue ${-left}d` : left === 0 ? `${rule?.label} today` : `${left}d left (${rule?.days}d SLA)`}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </Card>
      </div>

      <div className="grid lg:grid-cols-2 gap-4">
        <Card>
          <CardHeader title="Safety checks (gates)" icon={<ShieldCheck className="w-4 h-4" />} subtitle="Hard minimums that stop single-event and single-source alerts." />
          <ul className="divide-y divide-slate-100 text-xs">
            {Object.entries(gates).map(([k, v]) => (
              <li key={k} className="flex items-center justify-between gap-3 py-2">
                <span className="text-slate-700">{GATE_TEXT[k] || humanize(k)}</span>
                <span className="font-mono font-semibold text-slate-900">{String(v)}</span>
              </li>
            ))}
          </ul>
        </Card>
        <Card>
          <CardHeader title="Who can do what" icon={<UserCheck className="w-4 h-4" />} subtitle="Enforced by the API, not just hidden in the UI. Every action is hash-chained in the audit trail." />
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Action</th>
                  <th className="text-center">Viewer</th>
                  <th className="text-center">Analyst</th>
                  <th className="text-center">Reviewer</th>
                  <th className="text-center">Admin</th>
                </tr>
              </thead>
              <tbody>
                {ROLE_MATRIX.map((r) => (
                  <tr key={r.action}>
                    <td className="text-slate-700">{r.action}</td>
                    {[r.viewer, r.analyst, r.reviewer, r.admin].map((ok, i) => (
                      <td key={i} className="text-center">
                        {ok ? <Check className="w-4 h-4 text-emerald-600 inline" /> : <X className="w-4 h-4 text-slate-300 inline" />}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </div>
  );
}

function ThresholdRow({ state, value, text }: { state: string; value: number; text: string }) {
  return (
    <tr className="border-b border-slate-100 last:border-0">
      <td className="py-2 pr-4 w-48">
        <StateBadge state={state} size="sm" />
      </td>
      <td className="py-2 pr-4 w-16 font-semibold tabular-nums">{Math.round(value * 100)}%</td>
      <td className="py-2 text-slate-700">{text}</td>
    </tr>
  );
}

function ThresholdScale({
  watch,
  investigate,
  emerge,
  previewEmerge,
  hyps,
  fmName,
  insightByHyp,
}: {
  watch: number;
  investigate: number;
  emerge: number;
  previewEmerge: number | null;
  hyps: any[];
  fmName: (id: string) => string;
  insightByHyp: Map<string, Insight>;
}) {
  const pos = (v: number) => `${Math.max(0, Math.min(100, v * 100))}%`;
  const dots = hyps.filter((h) => Number(h.p_mid) > 0.01);
  return (
    <div className="pt-6 pb-8 px-1">
      <div className="relative h-4 rounded-full overflow-hidden flex">
        <div style={{ width: pos(watch) }} className="bg-slate-100" />
        <div style={{ width: `${Math.max(0, (investigate - watch) * 100)}%` }} className="bg-blue-100" />
        <div style={{ width: `${Math.max(0, (emerge - investigate) * 100)}%` }} className="bg-amber-100" />
        <div className="flex-1 bg-red-100" />
      </div>
      <div className="relative -mt-4 h-4">
        {dots.map((h, idx) => {
          const ins = insightByHyp.get(h.hypothesis_id);
          const to = ins ? `/insights/${ins.insight_id}` : "/radar";
          return (
            <Link
              key={h.hypothesis_id}
              to={to}
              title={`${fmName(h.failure_mode_id)} · ${Math.round(Number(h.p_mid) * 100)}% · ${stateMeta(h.state).label}`}
              className="absolute -translate-y-1/2 -translate-x-1/2 w-3 h-3 rounded-full ring-2 ring-white shadow hover:scale-150 transition"
              style={{
                top: `${50 + ((idx % 3) - 1) * 18}%`,
                left: pos(Number(h.p_mid)),
                background: stateMeta(h.state).color,
              }}
            />
          );
        })}
        {[
          { v: watch, label: "Watch" },
          { v: investigate, label: "Investigate" },
          { v: emerge, label: "Emerging" },
        ].map((m) => (
          <div key={m.label} className="absolute -top-6 -translate-x-1/2 text-[11px] font-semibold text-slate-600 whitespace-nowrap" style={{ left: pos(m.v) }}>
            {m.label} {Math.round(m.v * 100)}%
            <div className="mx-auto mt-0.5 w-px h-[26px] bg-slate-400" />
          </div>
        ))}
        {previewEmerge != null && Math.abs(previewEmerge - emerge) > 0.001 && (
          <div className="absolute top-5 -translate-x-1/2 text-[11px] font-semibold text-rose-600 whitespace-nowrap" style={{ left: pos(previewEmerge) }}>
            <div className="mx-auto mb-0.5 w-0.5 h-3 bg-rose-500" />
            preview {Math.round(previewEmerge * 100)}%
          </div>
        )}
      </div>
      <div className="flex justify-between text-[11px] text-slate-500 mt-2">
        <span>0%</span>
        <span>100%</span>
      </div>
    </div>
  );
}

/* ================================ Playbooks ================================ */

export function PlaybooksPage() {
  const cfgQ = useRwConfig();
  const insightsQ = useQuery({ queryKey: ["insights"], queryFn: () => api.listInsights() });
  const taxonomy = cfgQ.data?.taxonomy || {};
  const plans = cfgQ.data?.action_plans || {};
  const insights: Insight[] = insightsQ.data?.items || [];

  const { byInsight } = useOutlook();
  const byTheme = useMemo(() => {
    const m = new Map<string, Insight[]>();
    for (const i of insights) {
      const k = planFor(cfgQ.data, i).themeId;
      m.set(k, [...(m.get(k) || []), i]);
    }
    return m;
  }, [insights, cfgQ.data]);

  if (cfgQ.isLoading) return <Card><LoadingState label="Loading playbooks…" /></Card>;
  if (cfgQ.isError) return <ErrorState error={cfgQ.error} onRetry={() => cfgQ.refetch()} />;

  const themes: { id: string; name: string; description?: string; appetite?: string }[] = taxonomy.risk_themes || [];
  const cards = [
    ...themes.map((t) => ({ ...t, plan: plans.themes?.[t.id] as ActionPlan | undefined })),
    { id: "UNMAPPED", name: "Novel or unmapped patterns", description: "Clusters that match no known failure mode.", appetite: undefined, plan: plans.default as ActionPlan | undefined },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Investigate"
        title="Playbooks"
        description="Every risk is filed under a category, and each category has an owner and a standard action plan. Insights link straight to their category's plan."
      />
      <div className="grid lg:grid-cols-2 gap-4">
        <ChartCard title="Open risks by category" takeaway="Risks needing a decision, filed under each owner's category.">
          <HBars
            labelWidth={230}
            items={cards.map((c) => ({ key: c.id, label: c.name, value: (byTheme.get(c.id) || []).filter((i) => ["EMERGING", "NEEDS_INVESTIGATION", "NOVEL_CANDIDATE"].includes(i.state)).length }))}
          />
        </ChartCard>
        <ChartCard title="Highest risk score by category" takeaway="Advisory score out of 100: likelihood x impact, adjusted for controls.">
          <HBars
            labelWidth={230}
            max={100}
            format={(v) => String(Math.round(v))}
            items={cards.map((c) => {
              const best = (byTheme.get(c.id) || []).map((i) => byInsight.get(i.insight_id)).filter(Boolean).sort((a, b) => b!.score - a!.score)[0];
              return { key: c.id, label: c.name, value: best?.score ?? 0, color: best ? RATING[best.rating]?.color : undefined, note: best ? RATING[best.rating]?.label : undefined };
            })}
          />
        </ChartCard>
      </div>

      {plans.escalation_ladder && (
        <Card>
          <CardHeader title="Escalation ladder" icon={<Eye className="w-4 h-4" />} />
          <table className="w-full text-xs">
            <tbody>
              {Object.entries(plans.escalation_ladder).map(([state, text]) => (
                <tr key={state} className="border-b border-slate-100 last:border-0 align-top">
                  <td className="py-2 pr-4 w-48">
                    <StateBadge state={state} size="sm" />
                  </td>
                  <td className="py-2 text-slate-700">{String(text)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <div className="grid lg:grid-cols-2 gap-4">
        {cards.map((c) => (
          <PlaybookCard key={c.id} id={c.id} name={c.name} description={c.description} appetite={c.appetite} plan={c.plan} active={byTheme.get(c.id) || []} />
        ))}
      </div>
    </div>
  );
}

function PlaybookCard({ id, name, description, appetite, plan, active }: { id: string; name: string; description?: string; appetite?: string; plan?: ActionPlan; active: Insight[] }) {
  const [open, setOpen] = useState(false);
  const names = useNames();
  const hot = active.filter((i) => ["EMERGING", "NEEDS_INVESTIGATION", "NOVEL_CANDIDATE"].includes(i.state));
  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0" title={id}>
          <h3 className="text-sm font-semibold text-slate-900">{name}</h3>
          {description && <p className="text-xs text-slate-500 mt-0.5">{description}</p>}
        </div>
        <div className="flex flex-col items-end gap-1 shrink-0">
          {appetite && <span className="chip-slate">Appetite: {appetite}</span>}
          {hot.length > 0 ? <span className="chip bg-rose-50 text-rose-700 border-rose-200">{hot.length} active</span> : <span className="chip bg-emerald-50 text-emerald-700 border-emerald-200">Quiet</span>}
        </div>
      </div>
      {plan ? (
        <>
          <div className="mt-3 text-xs text-slate-600">
            <b className="text-slate-800">Owner:</b> {plan.owner}
            {plan.objective && <> · {plan.objective}</>}
          </div>
          {active.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {active.map((i) => (
                <Link key={i.insight_id} to={`/insights/${i.insight_id}`} className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-2 py-1 text-[11px] hover:border-indigo-300">
                  <span className="w-1.5 h-1.5 rounded-full" style={{ background: STATE_META[i.state]?.color }} />
                  {headline(i, names).title} · {headline(i, names).where}
                </Link>
              ))}
            </div>
          )}
          <button onClick={() => setOpen((o) => !o)} className="mt-3 text-xs font-medium text-indigo-600 inline-flex items-center gap-1">
            {open ? "Hide" : "Show"} action plan <ChevronDown className={`w-3.5 h-3.5 transition ${open ? "rotate-180" : ""}`} />
          </button>
          {open && (
            <div className="grid sm:grid-cols-2 gap-3 mt-3 text-xs">
              {(
                [
                  ["Do now", plan.immediate],
                  ["Investigate", plan.investigate],
                  ["Contain", plan.contain],
                  ["Escalate when", plan.escalate_when],
                ] as [string, string[] | undefined][]
              ).map(([t, items]) => (
                <div key={t} className="rounded-lg bg-slate-50 border border-slate-200 p-3">
                  <div className="font-semibold text-slate-800 mb-1">{t}</div>
                  <ul className="list-disc pl-4 space-y-1 text-slate-600">
                    {(items || []).map((x, i) => (
                      <li key={i}>{asText(x)}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </>
      ) : (
        <p className="mt-3 text-xs text-slate-500 inline-flex items-center gap-1">
          <Lock className="w-3 h-3" /> No playbook configured.
        </p>
      )}
    </Card>
  );
}
