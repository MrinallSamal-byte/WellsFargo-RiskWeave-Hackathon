import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { CheckCircle2, GitCompare, RotateCcw, Sliders, XCircle } from "lucide-react";
import { api } from "../api/client";
import type { Insight } from "../types/api";
import { GATE_INFO, useNames, headline, recordTitle } from "./plain";
import { ReviewBadge, SourceBadge, StateBadge } from "./StateBadge";
import { Card, CardHeader, EmptyState, EntityLink, HelpTip } from "./ui";

const fmtPct = (v: number) => `${Math.round(v * 100)}%`;

export function SimilarCasesCard({ insight }: { insight: Insight }) {
  const names = useNames();
  const q = useQuery({
    queryKey: ["similarInsights", insight.insight_id, insight.version],
    queryFn: () => api.listSimilarInsights(insight.insight_id, undefined, 4),
  });

  const items = q.data?.items || [];

  return (
    <Card>
      <CardHeader
        icon={<GitCompare className="w-4 h-4" />}
        title={
          <span className="inline-flex items-center gap-1.5">
            Similar &amp; historical cases
            <HelpTip
              term="Similarity matching"
              text="Matches this insight against active and settled insights by shared systems, narrative similarity, failure mode, and evidence mix so reviewers spot duplicates or prior dismissal reasons."
            />
          </span>
        }
        subtitle="Check how related risks were handled or dismissed before repeating triage."
      />
      {q.isLoading ? (
        <div className="text-xs text-slate-500">Comparing active and prior insights…</div>
      ) : items.length === 0 ? (
        <EmptyState compact title="No closely matching insights" description="No other active or historical insight shares enough systems and narrative overlap." />
      ) : (
        <div className="divide-y divide-slate-100">
          {items.map((item) => (
            <div key={item.insight_id} className="py-2.5 first:pt-0 last:pb-0 flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Link to={`/insights/${item.insight_id}`} className="text-xs font-semibold text-rw-accent hover:underline">
                    {names.get(item.insight_id) || item.title}
                  </Link>
                  <StateBadge state={item.state} />
                  <ReviewBadge status={item.review_status} />
                  {item.dismiss_reason_code && (
                    <span className="chip bg-slate-100 text-slate-700 border-slate-200 font-mono text-[10px]">
                      Dismissed: {item.dismiss_reason_code}
                    </span>
                  )}
                </div>
                <p className="text-[11px] text-slate-600">{item.reason}</p>
                {item.shared_entities.length > 0 && (
                  <div className="flex flex-wrap gap-1 pt-0.5">
                    {item.shared_entities.slice(0, 4).map((eid) => (
                      <EntityLink key={eid} id={eid} label={names.get(eid) || eid} />
                    ))}
                  </div>
                )}
              </div>
              <div className="text-right shrink-0">
                <div className="text-xs font-bold tabular-nums text-slate-900">{fmtPct(item.similarity)} match</div>
                <div className="text-[10px] text-slate-500 tabular-nums">Conf {fmtPct(item.p_mid)}</div>
              </div>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

export function WhatIfSimulator({ ins }: { ins: Insight }) {
  const names = useNames();
  const topEvidence = useMemo(
    () => [...ins.evidence].sort((a, b) => b.weight - a.weight).slice(0, 8),
    [ins.insight_id, ins.version, ins.evidence]
  );

  const [excludedIds, setExcludedIds] = useState<string[]>([]);
  const [ignoreCounter, setIgnoreCounter] = useState(false);
  const [extraCounter, setExtraCounter] = useState(false);
  const [simCtrlRed, setSimCtrlRed] = useState(false);

  const m = useMutation({
    mutationFn: (opts: {
      exclude_signal_ids: string[];
      ignore_counter_evidence: boolean;
      extra_counter_weight: number;
      simulate_ctrl_red: boolean;
    }) => api.runWhatIf(ins.insight_id, opts),
  });

  const runSim = (next: {
    excludedIds: string[];
    ignoreCounter: boolean;
    extraCounter: boolean;
    simCtrlRed: boolean;
  }) => {
    setExcludedIds(next.excludedIds);
    setIgnoreCounter(next.ignoreCounter);
    setExtraCounter(next.extraCounter);
    setSimCtrlRed(next.simCtrlRed);
    m.mutate({
      exclude_signal_ids: next.excludedIds,
      ignore_counter_evidence: next.ignoreCounter,
      extra_counter_weight: next.extraCounter ? 1.0 : 0.0,
      simulate_ctrl_red: next.simCtrlRed,
    });
  };

  const toggleEvidence = (sid: string) => {
    const nextIds = excludedIds.includes(sid) ? excludedIds.filter((x) => x !== sid) : [...excludedIds, sid];
    runSim({ excludedIds: nextIds, ignoreCounter, extraCounter, simCtrlRed });
  };

  const resetAll = () => {
    setExcludedIds([]);
    setIgnoreCounter(false);
    setExtraCounter(false);
    setSimCtrlRed(false);
    m.reset();
  };

  const sim = m.data?.simulated;
  const baselineP = ins.confidence.p_mid;
  const displayP = sim ? sim.p_mid : baselineP;
  const deltaPp = sim ? Math.round(sim.delta_p * 100) : 0;
  const activeGates = sim ? sim.gates : ins.gates;
  const headlineInfo = headline(ins, names);

  return (
    <Card className="lg:col-span-2">
      <CardHeader
        icon={<Sliders className="w-4 h-4" />}
        title={
          <span className="inline-flex items-center gap-1.5">
            What-if sensitivity sandbox
            <HelpTip
              term="Counterfactual scoring"
              text="Tests how removing disputed records or adding a passing control verification would change confidence and gates G1–G6. Strictly read-only — nothing is saved or modified."
            />
          </span>
        }
        subtitle={`Read-only counterfactual test for ${headlineInfo.title}. Never alters the saved insight.`}
        actions={
          (excludedIds.length > 0 || ignoreCounter || extraCounter || simCtrlRed) && (
            <button type="button" onClick={resetAll} className="btn-ghost !py-1 text-xs">
              <RotateCcw className="w-3.5 h-3.5" /> Reset scenario
            </button>
          )
        }
      />

      <div className="grid lg:grid-cols-[1.2fr_1fr] gap-4 items-start">
        <div className="space-y-3">
          <div className="text-xs font-semibold text-slate-800">1. Toggle top weighted evidence records (uncheck to exclude)</div>
          <div className="max-h-64 overflow-y-auto scrollbar-thin divide-y divide-slate-100 rounded border border-rw-border">
            {topEvidence.map((ev) => {
              const checked = !excludedIds.includes(ev.signal_id);
              return (
                <label
                  key={ev.signal_id}
                  className={`flex items-center gap-2.5 px-3 py-2 text-xs cursor-pointer hover:bg-slate-50 ${!checked ? "bg-amber-50/50 opacity-75" : "bg-white"}`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleEvidence(ev.signal_id)}
                    className="rounded border-slate-300 text-rw-accent focus:ring-rw-accent"
                  />
                  <SourceBadge type={ev.source_type} />
                  <span className="flex-1 min-w-0 truncate font-medium text-slate-800" title={ev.title}>
                    {recordTitle(ev.title, names)}
                  </span>
                  {ev.disputed && <span className="chip-amber text-[10px]">Disputed</span>}
                  <span className="font-mono text-[11px] text-slate-500 tabular-nums shrink-0">w={ev.weight.toFixed(2)}</span>
                </label>
              );
            })}
          </div>

          <div className="text-xs font-semibold text-slate-800 pt-1">2. Hypothetical control scenarios</div>
          <div className="flex flex-wrap gap-2">
            <label className="inline-flex items-center gap-1.5 rounded border border-rw-border bg-rw-surface px-2.5 py-1.5 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={extraCounter}
                onChange={(e) => runSim({ excludedIds, ignoreCounter, extraCounter: e.target.checked, simCtrlRed })}
              />
              Simulate effective control test pass (counter +1.0)
            </label>
            <label className="inline-flex items-center gap-1.5 rounded border border-rw-border bg-rw-surface px-2.5 py-1.5 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={simCtrlRed}
                onChange={(e) => runSim({ excludedIds, ignoreCounter, extraCounter, simCtrlRed: e.target.checked })}
              />
              Simulate mitigating Red KRI (ctrl=0.70)
            </label>
            {ins.counter_evidence.length > 0 && (
              <label className="inline-flex items-center gap-1.5 rounded border border-rw-border bg-rw-surface px-2.5 py-1.5 text-xs text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={ignoreCounter}
                  onChange={(e) => runSim({ excludedIds, ignoreCounter: e.target.checked, extraCounter, simCtrlRed })}
                />
                Ignore existing counter-evidence ({ins.counter_evidence.length})
              </label>
            )}
          </div>
        </div>

        <div className="rounded border border-rw-border bg-rw-surface p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Simulated outcome</span>
            {m.isPending && <span className="text-[11px] text-slate-500">Recomputing…</span>}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="rounded border border-slate-200 bg-white p-2.5">
              <div className="text-[11px] text-slate-500">Saved baseline</div>
              <div className="text-xl font-bold tabular-nums text-slate-900 mt-0.5">{fmtPct(baselineP)}</div>
              <div className="mt-1"><StateBadge state={ins.state} /></div>
            </div>
            <div className="rounded border border-slate-300 bg-white p-2.5">
              <div className="text-[11px] text-slate-500">Counterfactual</div>
              <div className="flex items-baseline gap-1.5 mt-0.5">
                <span className="text-xl font-bold tabular-nums text-slate-900">{fmtPct(displayP)}</span>
                {sim && (
                  <span className={`text-xs font-semibold tabular-nums ${deltaPp > 0 ? "text-rose-700" : deltaPp < 0 ? "text-emerald-700" : "text-slate-500"}`}>
                    ({deltaPp > 0 ? `+${deltaPp}` : deltaPp}pp)
                  </span>
                )}
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-1">
                <StateBadge state={sim ? sim.raw_state : ins.state} />
                {sim && sim.raw_state !== sim.next_state && (
                  <span className="text-[10px] text-slate-500" title="With current hysteresis streak held">
                    held: {sim.next_state}
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="text-[11px] font-semibold text-slate-600">Simulated safety gates G1–G6</div>
            <div className="grid grid-cols-3 gap-1.5">
              {Object.entries(activeGates).map(([g, ok]) => (
                <div
                  key={g}
                  title={GATE_INFO[g]?.text || g}
                  className={`flex items-center gap-1 rounded border px-2 py-1 text-[11px] ${
                    ok ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-rose-200 bg-rose-50 text-rose-800"
                  }`}
                >
                  {ok ? <CheckCircle2 className="w-3 h-3 shrink-0" /> : <XCircle className="w-3 h-3 shrink-0" />}
                  <span className="font-mono font-semibold">{g}</span>
                </div>
              ))}
            </div>
          </div>

          {sim?.reasons && sim.reasons.length > 0 && (
            <p className="text-[11px] text-slate-600 border-t border-slate-200 pt-2">
              {sim.reasons[0]}
            </p>
          )}
        </div>
      </div>
    </Card>
  );
}
