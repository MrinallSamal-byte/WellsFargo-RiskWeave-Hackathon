import React from "react";
import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2, Clock, GitCompare, Scale, UserCog } from "lucide-react";
import type { Insight, TimelinePayload } from "../types/api";
import { plainReason, plainStep, recordTitle, useNames, useSignalTitles, withNames } from "./plain";
import { SourceBadge, StateBadge, stateMeta } from "./StateBadge";
import { Card, CardHeader, EmptyState, LoadingState, Meter, fmtDate, humanize } from "./ui";
import { asText, computeAlternatives, computeWhyNow, fmNamer, planFor, slaFor, useRwConfig } from "./reasoning";

type TabSetter = (k: any) => void;

/* ------------------------------------------------------------------ */
/* Why now? Why not something else? Why not the other hypotheses?       */
/* ------------------------------------------------------------------ */

export function ReasoningTab({ ins, tl, hypotheses, onOpenTab }: { ins: Insight; tl?: TimelinePayload; hypotheses: any[]; onOpenTab: TabSetter }) {
  const w = computeWhyNow(ins, tl);
  const cfgQ = useRwConfig();
  const names = useNames();
  const alts = computeAlternatives(ins, hypotheses, fmNamer(cfgQ.data));
  const color = stateMeta(ins.state).color;
  const failing = Object.entries(ins.gates).filter(([, ok]) => !ok).map(([k]) => k);
  const pct = (v: number) => `${Math.round(v * 100)}%`;

  return (
    <div className="space-y-4">
      {/* WHY NOW */}
      <Card>
        <CardHeader
          title="Why now?"
          icon={<Clock className="w-4 h-4" />}
          subtitle="What changed recently to make this worth your attention today, not last week."
        />
        <div className="grid sm:grid-cols-3 gap-3 mb-4">
          <Fact label="Building for" value={w.daysBuilding != null ? `${w.daysBuilding} days` : "—"} hint={`first signal ${fmtDate(w.firstSignal)}`} />
          <Fact
            label="Change in the last 7 days"
            value={w.deltaWeek != null ? `${w.deltaWeek >= 0 ? "+" : "−"}${Math.abs(Math.round(w.deltaWeek * 100))} pts` : "—"}
            hint="most likely confidence"
            tone={w.deltaWeek != null && w.deltaWeek > 0.1 ? "text-rose-600" : undefined}
          />
          <Fact
            label={w.crossedOn ? "Became significant" : "Current state"}
            value={w.crossedOn ? fmtDate(w.crossedOn) : stateMeta(ins.state).label}
            hint={w.lastTransition ? `${stateMeta(w.lastTransition.from_state).label} → ${stateMeta(w.lastTransition.to_state).label} on ${fmtDate(w.lastTransition.tick)}` : undefined}
          />
        </div>

        <ul className="space-y-2 text-sm text-slate-700">
          {ins.temporal_patterns.slice(0, 4).map((t, i) => (
            <li key={i} className="flex gap-2.5">
              <span className="mt-1.5 w-1.5 h-1.5 rounded-full shrink-0" style={{ background: color }} />
              <span>
                <b className="font-semibold text-slate-900">{humanize(t.type)}:</b> {plainReason(t.text)}
              </span>
            </li>
          ))}
          <li className="flex gap-2.5">
            <span className="mt-1.5 w-1.5 h-1.5 rounded-full shrink-0" style={{ background: color }} />
            <span>
              {ins.state === "NOVEL_CANDIDATE" ? (
                <>
                  This is a new pattern outside the known risk types, raised by its own grouping rules.
                  {failing.length === 0 ? " It also meets all six safety checks." : <> For a known risk type, <b>{failing.join(", ")}</b> would not yet be met.</>}
                </>
              ) : failing.length === 0 ? (
                <>All six safety checks pass: enough independent, persistent evidence that no single event dominates.</>
              ) : (
                <>
                  Not yet fully confirmed: <b>{failing.join(", ")}</b> still failing, which is why it is <i>{stateMeta(ins.state).label.toLowerCase()}</i>, not emerging.
                </>
              )}
            </span>
          </li>
        </ul>

        {w.recent.length > 0 && (
          <div className="mt-4">
            <div className="label">Strongest evidence that arrived this week</div>
            <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
              {w.recent.map((e) => (
                <li key={e.signal_id} className="flex items-center gap-3 px-3 py-2 text-xs">
                  <SourceBadge type={e.source_type} />
                  <span className="flex-1 truncate text-slate-800">{recordTitle(e.title, names)}</span>
                  <span className="font-mono text-[11px] text-slate-500">{fmtDate(e.available_at)}</span>
                  <span className="w-20">
                    <Meter value={e.weight} max={1} color={color} />
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Card>

      <div className="grid lg:grid-cols-2 gap-4">
        {/* WHY NOT SOMETHING ELSE */}
        <Card>
          <CardHeader
            title="Why not something benign?"
            icon={<Scale className="w-4 h-4" />}
            subtitle="Innocent explanations the engine weighed against this risk."
          />
          {ins.counter_evidence.length === 0 ? (
            <EmptyState
              compact
              icon={<CheckCircle2 className="w-5 h-5" />}
              title="No benign explanation is linked"
              description="No planned campaign, maintenance window or remediation overlaps this evidence. Check the uncertainty tab for gaps."
            />
          ) : (
            <ul className="space-y-2">
              {ins.counter_evidence.map((c, i) => (
                <li key={i} className="rounded-lg border border-blue-200 bg-blue-50/50 px-3 py-2 text-xs">
                  <div className="font-semibold text-blue-900">{humanize(c.counter_type)}</div>
                  <div className="text-slate-700 mt-0.5">{withNames(c.reason, names)}</div>
                  <div className="text-[11px] text-slate-500 mt-1">
                    Discounts the score by weight {c.weight.toFixed(2)}
                    {ins.state === "EMERGING" ? ", not enough to explain it away." : "."}
                  </div>
                </li>
              ))}
            </ul>
          )}
          {ins.uncertainty_reasons.length > 0 && (
            <button onClick={() => onOpenTab("uncertainty")} className="mt-3 text-xs font-medium text-indigo-600 hover:text-indigo-800 inline-flex items-center gap-1">
              {ins.uncertainty_reasons.length} open uncertainties could change this picture <ArrowRight className="w-3 h-3" />
            </button>
          )}
        </Card>

        {/* WHY NOT OTHER HYPOTHESES */}
        <Card>
          <CardHeader
            title="Why not another hypothesis?"
            icon={<GitCompare className="w-4 h-4" />}
            subtitle="Competing failure modes on the same evidence or the same entities."
          />
          <div className="rounded-lg border-2 px-3 py-2 mb-2 text-xs" style={{ borderColor: `${color}55`, background: `${color}0d` }}>
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-slate-900">
                {ins.failure_mode?.name || ins.title} <span className="font-mono text-[11px] text-slate-500">{ins.failure_mode?.id}</span>
              </span>
              <span className="font-semibold tabular-nums" style={{ color }}>
                {pct(ins.confidence.p_mid)}
              </span>
            </div>
            <div className="text-[11px] text-slate-500">This hypothesis (best fit)</div>
          </div>
          {alts.length === 0 ? (
            <EmptyState compact title="No competing hypotheses" description="No other failure mode shares this evidence or these entities." />
          ) : (
            <ul className="space-y-2">
              {alts.map((a) => (
                <li key={a.id} className="rounded-lg border border-slate-200 px-3 py-2 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-slate-800">
                      {a.name} {a.name !== a.id && a.id !== "NOVEL" && <span className="font-mono text-[11px] text-slate-500">{a.id}</span>}
                    </span>
                    <span className="flex items-center gap-2">
                      {a.state && <StateBadge state={a.state} size="sm" />}
                      <span className="font-semibold tabular-nums text-slate-600">{pct(a.p)}</span>
                    </span>
                  </div>
                  <div className="mt-1.5 flex items-center gap-2">
                    <Meter value={a.p} max={1} color="#94A3B8" />
                  </div>
                  <p className="text-slate-600 mt-1.5 leading-relaxed">{withNames(a.why, names)}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}

function Fact({ label, value, hint, tone }: { icon?: React.ReactNode; label: string; value: string; hint?: string; tone?: string }) {
  return (
    <div className="border border-slate-200 p-3">
      <div className="text-[11px] text-slate-500">{label}</div>
      <div className={`text-lg font-semibold tabular-nums mt-0.5 ${tone || "text-slate-900"}`}>{value}</div>
      {hint && <div className="text-[11px] text-slate-500 truncate">{hint}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Category-based action plan                                          */
/* ------------------------------------------------------------------ */

export function ActionPlanTab({ ins }: { ins: Insight }) {
  const cfgQ = useRwConfig();
  const names = useNames();
  const titles = useSignalTitles(ins.recommended_investigation_steps, ins);
  if (cfgQ.isLoading) {
    return (
      <Card>
        <LoadingState label="Loading playbook…" />
      </Card>
    );
  }
  const { themeName, themeId, plan } = planFor(cfgQ.data, ins);
  const sla = slaFor(cfgQ.data, ins.state);
  const ladder = cfgQ.data?.action_plans?.escalation_ladder?.[ins.state];
  if (!plan) {
    return (
      <Card>
        <EmptyState title="No playbook configured" description="Add one to code/config/action_plans.yaml for this risk category." />
      </Card>
    );
  }
  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">Risk category · {themeId}</div>
            <h2 className="text-lg font-semibold text-slate-900 mt-0.5">{themeName}</h2>
            {plan.objective && <p className="text-sm text-slate-600 mt-1">{plan.objective}</p>}
          </div>
          <div className="flex flex-wrap gap-2 text-xs">
            <span className="chip bg-slate-50 border-slate-200 text-slate-700">
              <UserCog className="w-3.5 h-3.5" /> Owner: {plan.owner}
            </span>
            {sla && (
              <span className="chip bg-amber-50 border-amber-200 text-amber-800">
                <Clock className="w-3.5 h-3.5" /> {sla.label} within {sla.days} day{sla.days === 1 ? "" : "s"}
              </span>
            )}
          </div>
        </div>
        {ladder && (
          <div className="mt-3 flex items-start gap-2 rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-xs text-slate-700">
            <StateBadge state={ins.state} size="sm" /> <span className="pt-px">{ladder}</span>
          </div>
        )}
      </Card>
      <div className="grid md:grid-cols-2 gap-4">
        <PlanList title="Do now" items={plan.immediate} />
        <PlanList title="Investigate" items={plan.investigate} />
        <PlanList title="Contain" items={plan.contain} />
        <PlanList title="Escalate when" items={plan.escalate_when} />
      </div>
      {ins.recommended_investigation_steps.length > 0 && (
        <Card>
          <CardHeader title="Specific to this risk" subtitle="Drawn from this risk's own gaps and contradictions." />
          <ol className="space-y-1.5 text-xs text-slate-700 list-decimal pl-4">
            {Array.from(new Set(ins.recommended_investigation_steps.map((step) => plainStep(step, ins, names, titles)))).map((step, i) => (
              <li key={i}>{step}</li>
            ))}
          </ol>
        </Card>
      )}
      <p className="text-[11px] text-slate-500">
        Playbooks are guidance for people and never change scores or states. Edit them in <span className="font-mono">code/config/action_plans.yaml</span>.{" "}
        <Link to="/playbooks" className="text-indigo-600 hover:underline">
          See all playbooks
        </Link>
      </p>
    </div>
  );
}

function PlanList({ title, items }: { title: string; items?: string[] }) {
  return (
    <Card>
      <CardHeader title={title} />
      {!items?.length ? (
        <p className="text-xs text-slate-500">Nothing specified.</p>
      ) : (
        <ul className="space-y-2">
          {items.map((t, i) => (
            <li key={i} className="flex gap-2.5 text-xs text-slate-700 leading-relaxed">
              <span className="mt-0.5 w-4 h-4 shrink-0 rounded border border-slate-300 bg-white" aria-hidden="true" />
              {asText(t)}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
