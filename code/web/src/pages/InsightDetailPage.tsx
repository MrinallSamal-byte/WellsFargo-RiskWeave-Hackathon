import React, { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  ArrowLeft,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  Flag,
  GitBranch,
  HelpCircle,
  ListChecks,
  Lock,
  Network,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  XCircle,
} from "lucide-react";
import { api, getActor, getRole } from "../api/client";
import { ReviewBadge, SourceBadge, StateBadge, stateMeta } from "../components/StateBadge";
import { GraphCanvas } from "../components/GraphCanvas";
import { groupEvidence } from "../components/graphGroup";
import { ForecastLine, OutlookPanel, RATING, useOutlook } from "../components/outlook";
import { SimilarCasesCard, WhatIfSimulator } from "../components/WhatIfPanel";
import { planFor, useRwConfig } from "../components/reasoning";
import {
  Card,
  CardHeader,
  ConfidenceRange,
  Drawer,
  EmptyState,
  EntityLink,
  ErrorState,
  HelpTip,
  KeyValue,
  LoadingState,
  Meter,
  NarrativeText,
  StarButton,
  Tabs,
  activateRow,
  fmtDate,
  fmtDay,
  humanize,
  qualityFlags,
} from "../components/ui";
import { useToast } from "../components/toast";
import { ReasoningTab, ActionPlanTab } from "../components/Reasoning";
import { HypothesisBasis } from "../components/HypothesisBasis";
import { GATE_INFO, STATE_PLAIN, flagText, groupSteps, headline, nameOf, plainReason, plainStep, recordTitle, sourceName, useNames, useSignalTitles, withNames } from "../components/plain";
import { EvidenceSwimlane } from "../components/visuals";
import type { Insight, InsightEvidenceItem, TimelinePayload } from "../types/api";

type TabKey = "reasoning" | "plan" | "timeline" | "evidence" | "why" | "graph" | "controls" | "uncertainty" | "audit";

const FEATURE_LABELS: Record<string, string> = {
  acc: "Accumulation",
  div: "Source diversity",
  indep: "Independence",
  pers: "Persistence",
  trend: "Trend",
  ctrl: "Control weakness",
  spread: "Spread",
  impact: "Impact",
  counter: "Counter-evidence",
  bias: "Starting point",
};
const featureLabel = (f: string) => FEATURE_LABELS[f.replace(/^f_/, "")] || humanize(f);

export function InsightDetailPage() {
  const { id = "" } = useParams();
  const [tab, setTab] = useState<TabKey>("reasoning");
  const [selectedVersion, setSelectedVersion] = useState<number | undefined>(undefined);
  const [inspectedEv, setInspectedEv] = useState<InsightEvidenceItem | null>(null);
  const [citedIds, setCitedIds] = useState<string[] | null>(null);

  useEffect(() => {
    setSelectedVersion(undefined);
    setTab("reasoning");
    setInspectedEv(null);
    setCitedIds(null);
  }, [id]);

  const insQ = useQuery({ queryKey: ["insight", id, selectedVersion ?? "latest"], queryFn: () => api.getInsight(id, selectedVersion), enabled: Boolean(id) });
  const versQ = useQuery({ queryKey: ["insightVers", id], queryFn: () => api.getInsightVersions(id), enabled: Boolean(id) });
  const tlQ = useQuery({ queryKey: ["insightTl", id], queryFn: () => api.getInsightTimeline(id), enabled: Boolean(id) });
  const grQ = useQuery({ queryKey: ["insightGraph", id], queryFn: () => api.getInsightGraph(id), enabled: Boolean(id) && tab === "graph" });
  const sensQ = useQuery({ queryKey: ["insightSens", id], queryFn: () => api.getInsightSensitivity(id), enabled: Boolean(id) });
  const actQ = useQuery({ queryKey: ["insightActs", id], queryFn: () => api.getInsightActions(id), enabled: Boolean(id) });
  const hypsQ = useQuery({ queryKey: ["hypotheses"], queryFn: api.listHypotheses });
  const allQ = useQuery({ queryKey: ["insights"], queryFn: () => api.listInsights() });
  const names = useNames();
  const outlooks = useOutlook();
  const cfgQ = useRwConfig();
  const [groupGraph, setGroupGraph] = useState(true);
  const graphView = useMemo(() => {
    const nodes = grQ.data?.nodes || [];
    const edges = grQ.data?.edges || [];
    return groupGraph ? groupEvidence(nodes, edges) : { nodes, edges, records: 0 };
  }, [grQ.data, groupGraph]);

  const ins = insQ.data;
  const sigDetailQ = useQuery({
    queryKey: ["signal", inspectedEv?.signal_id],
    queryFn: () => api.getSignal(inspectedEv!.signal_id),
    enabled: Boolean(inspectedEv?.signal_id),
  });

  if (insQ.isLoading) {
    return (
      <Card>
        <LoadingState label="Loading insight workbench…" rows={6} />
      </Card>
    );
  }
  if (insQ.isError || !ins) {
    return (
      <div className="space-y-4">
        <BackLink />
        {insQ.isError ? (
          <ErrorState error={insQ.error} onRetry={() => insQ.refetch()} />
        ) : (
          <Card>
            <EmptyState title="Insight not found" description={`No insight with id ${id} exists at the current simulation day.`} />
          </Card>
        )}
      </div>
    );
  }

  const meta = stateMeta(ins.state);
  const gatesPassed = Object.values(ins.gates).filter(Boolean).length;
  const gatesTotal = Object.keys(ins.gates).length;
  const sources = new Set(ins.evidence.map((e) => e.source_type)).size;
  const versions = versQ.data?.items || [];
  const head = headline(ins, names);
  // Previous / next in the same order as the Risk Radar register, so a reviewer can work through the queue.
  const queue = [...(allQ.data?.items || [])].sort(
    (a, b) => (QUEUE_ORDER[a.state] ?? 9) - (QUEUE_ORDER[b.state] ?? 9) || b.confidence.p_mid - a.confidence.p_mid
  );
  const pos = queue.findIndex((q) => q.insight_id === ins.insight_id);
  const prev = pos > 0 ? queue[pos - 1] : undefined;
  const next = pos >= 0 && pos < queue.length - 1 ? queue[pos + 1] : undefined;
  const outlook = outlooks.byInsight.get(ins.insight_id);
  const { plan } = planFor(cfgQ.data, ins);
  const milestones = [
    { label: "Oldest record counted", value: ins.timing.first_signal_at },
    { label: "Watched since", value: ins.timing.watch_since },
    { label: "Became significant", value: ins.timing.became_significant_at, color: meta.color },
    { label: "As of", value: ins.timing.as_of },
  ].filter((m) => m.value);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
        <BackLink />
        <div className="flex flex-wrap items-center gap-2">
          {pos >= 0 && queue.length > 1 && (
            <nav className="flex items-center gap-1" aria-label="Other raised risks">
              {prev ? (
                <Link to={`/insights/${prev.insight_id}`} className="btn-ghost btn-icon !p-1" title={`Previous: ${headline(prev, names).title}`} aria-label={`Previous risk: ${headline(prev, names).title}`}>
                  <ChevronLeft className="w-4 h-4" />
                </Link>
              ) : (
                <span className="btn-ghost btn-icon !p-1 opacity-40" aria-hidden="true">
                  <ChevronLeft className="w-4 h-4" />
                </span>
              )}
              <span className="text-slate-600 tabular-nums">
                Risk {pos + 1} of {queue.length}
              </span>
              {next ? (
                <Link to={`/insights/${next.insight_id}`} className="btn-ghost btn-icon !p-1" title={`Next: ${headline(next, names).title}`} aria-label={`Next risk: ${headline(next, names).title}`}>
                  <ChevronRight className="w-4 h-4" />
                </Link>
              ) : (
                <span className="btn-ghost btn-icon !p-1 opacity-40" aria-hidden="true">
                  <ChevronRight className="w-4 h-4" />
                </span>
              )}
            </nav>
          )}
          {versions.length > 0 && (
            <select
              aria-label="Insight version"
              value={selectedVersion ?? ""}
              onChange={(e) => setSelectedVersion(e.target.value ? Number(e.target.value) : undefined)}
              className="select !w-auto !py-1"
            >
              <option value="">Latest version (v{versions[versions.length - 1]?.version ?? ins.version})</option>
              {versions.map((v) => (
                <option key={v.version} value={v.version}>
                  v{v.version}: {stateMeta(v.state).label} on {fmtDate(v.timing.as_of)}
                </option>
              ))}
            </select>
          )}
        </div>
      </div>

      {selectedVersion !== undefined && (
        <div className="flex items-center gap-2 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-900">
          <FileText className="w-3.5 h-3.5" /> You are viewing historical version v{selectedVersion}. Review actions apply to the latest version.
          <button className="ml-auto underline font-medium" onClick={() => setSelectedVersion(undefined)}>
            Back to latest
          </button>
        </div>
      )}

      {/* ---------------- Header: what, how serious, whose ---------------- */}
      <section className="card">
        <div className="flex flex-wrap items-start justify-between gap-4 px-5 pt-4 pb-3" style={{ borderTop: `3px solid ${meta.color}` }}>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2 mb-1.5">
              <StateBadge state={ins.state} />
              <ReviewBadge status={ins.review_status} />
              <StarButton id={ins.insight_id} label={head.title} />
              <span className="text-[11px] text-slate-500">{STATE_PLAIN[ins.state]}</span>
            </div>
            <h1 className="text-xl font-semibold text-slate-900 tracking-[-0.01em]" title={ins.title}>
              {head.title}
            </h1>
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs">
              {ins.affected_entities.slice(0, 5).map((e) => (
                <EntityLink key={e.id} id={e.id} label={names.get(e.id) || e.name || e.id} />
              ))}
              {ins.failure_mode?.risk_theme && <span className="text-[11px] text-slate-500 ml-1">· {ins.failure_mode.risk_theme.name}</span>}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <a href={`/api/insights/${encodeURIComponent(ins.insight_id)}/export?format=html`} target="_blank" rel="noreferrer" className="btn-secondary">
              <Download className="w-3.5 h-3.5" /> Evidence pack
            </a>
            <a href={`/api/insights/${encodeURIComponent(ins.insight_id)}/export?format=zip`} className="btn-secondary">
              <Download className="w-3.5 h-3.5" /> Signed ZIP
            </a>
          </div>
        </div>

        <dl className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-5 border-t border-slate-200 gap-px bg-slate-200 [&>*]:bg-white [&>*:last-child:nth-child(odd)]:col-span-2 md:[&>*:last-child:nth-child(odd)]:col-span-1 md:[&>*:nth-child(5)]:col-span-2 xl:[&>*:nth-child(5)]:col-span-1">
          <Metric
            label={
              <span className="inline-flex items-center gap-1">
                Risk score (advisory)
                <HelpTip term="Risk score (0–100)" text="Likelihood × Impact, reduced when controls work. Helps prioritise triage; never changes status." />
              </span>
            }
          >
            {outlook ? (
              <>
                {outlook.score}
                <span className="ml-1.5 text-xs font-semibold" style={{ color: RATING[outlook.rating]?.color }}>
                  {RATING[outlook.rating]?.label} · {outlook.priority}
                </span>
              </>
            ) : (
              "—"
            )}
          </Metric>
          <Metric
            label={
              <span className="inline-flex items-center gap-1">
                Confidence
                <HelpTip
                  term="Pessimistic to optimistic range"
                  text="Likely score from all linked records. The low bound drops unresolved references; the high bound assumes missing or late feeds hid bad news."
                />
              </span>
            }
            hint={
              Math.round(ins.confidence.p_pess * 100) === Math.round(ins.confidence.p_opt * 100)
                ? `${ins.confidence.label}: open questions do not move it`
                : `${ins.confidence.label}: range ${Math.round(ins.confidence.p_pess * 100)}% to ${Math.round(ins.confidence.p_opt * 100)}%`
            }
          >
            {Math.round(ins.confidence.p_mid * 100)}%
          </Metric>
          <Metric label="Evidence" hint={`${sources} independent sources`}>
            {ins.evidence.length}
            <span className="ml-1 text-xs font-normal text-slate-500">records</span>
          </Metric>
          <Metric label="Safety checks" hint={gatesPassed === gatesTotal ? "All passed" : Object.entries(ins.gates).filter(([, ok]) => !ok).map(([g]) => GATE_INFO[g]?.label || g).join(", ") + " not met"}>
            <span className={gatesPassed === gatesTotal ? "" : "text-amber-700"}>
              {gatesPassed} of {gatesTotal}
            </span>
          </Metric>
          <Metric label="Owner" hint={ins.failure_mode?.risk_theme?.name || "Not yet classified"}>
            <span className="text-sm">{plan?.owner || "Unassigned"}</span>
          </Metric>
        </dl>

        <ol className="flex flex-wrap gap-x-8 gap-y-1 border-t border-slate-200 bg-slate-50 px-5 py-2 text-xs" aria-label="Key dates">
          {milestones.map((m) => (
            <li key={m.label} className="flex items-baseline gap-1.5">
              <span className="text-slate-500">{m.label}</span>
              <span className="font-semibold tabular-nums text-slate-900" style={m.color ? { color: m.color } : undefined}>
                {fmtDate(m.value)}
              </span>
            </li>
          ))}
          <li className="sm:ml-auto flex items-baseline gap-1.5" title="Quote these when raising it elsewhere; every audit entry carries them">
            <span className="text-slate-500">Reference</span>
            <span className="font-mono text-slate-700">
              {ins.insight_id} · {ins.hypothesis_id}
            </span>
          </li>
        </ol>
      </section>

      <div className="grid lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] gap-4 items-start">
        <Card>
          <CardHeader title="Summary" actions={<RegenerateButton id={ins.insight_id} source={ins.narrative.source} />} />
          <p className="text-[13px] text-slate-800 leading-relaxed">
            <NarrativeText text={withNames(plainReason(ins.narrative.text), names)} onCiteClick={(ids) => setCitedIds(ids)} />
          </p>
          {ins.novel_meta && (
            <div className="mt-3 rounded-lg border border-violet-200 bg-violet-50/50 px-3 py-2 text-xs text-violet-950 space-y-1">
              <div className="font-semibold">Novel pattern characterisation</div>
              <div className="text-violet-900">
                Keywords: {(ins.novel_meta.keywords || []).join(", ") || "—"}
                {ins.novel_meta.closest_failure_mode && (
                  <> · Closest known mode: <b>{nameOf(ins.novel_meta.closest_failure_mode, names)}</b> ({Math.round(ins.novel_meta.closest_similarity * 100)}% similarity)</>
                )}
                {ins.novel_meta.suggested_theme && <> · Suggested theme: <b>{ins.novel_meta.suggested_theme.name}</b></>}
              </div>
            </div>
          )}
          {ins.narrative.key_points?.length > 0 && (
            <details className="mt-3 text-xs">
              <summary className="cursor-pointer font-semibold text-rw-accent">Strongest records behind this</summary>
              <ul className="list-disc pl-4 space-y-1 text-slate-600 mt-2">
                {ins.narrative.key_points.slice(0, 4).map((k, i) => (
                  <li key={i}>
                    <NarrativeText text={withNames(plainReason(k), names)} onCiteClick={(ids) => setCitedIds(ids)} />
                  </li>
                ))}
              </ul>
            </details>
          )}
          {ins.trajectory && ins.trajectory.eta_days && (
            <p className="mt-3 text-xs text-slate-700 border-l-2 border-rw-accent pl-2.5">
              <b>{ins.trajectory.eta_label}</b>. {ins.trajectory.note}
            </p>
          )}
          <p className="mt-3 pt-2.5 border-t border-slate-100 text-[11px] text-slate-500">{ins.disclaimer}</p>
        </Card>
        <Card>
          <CardHeader title="What is being tested" />
          <HypothesisBasis ins={ins} />
          <ul className="mt-3 pt-2.5 border-t border-slate-100 space-y-1">
            {Object.entries(ins.gates).map(([g, ok]) => (
              <li key={g} className="flex items-center gap-1.5 text-[11px] text-slate-700" title={GATE_INFO[g]?.text || g}>
                {ok ? <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" /> : <XCircle className="w-3.5 h-3.5 text-amber-600" />}
                <span>{GATE_INFO[g]?.label || g}</span>
                {!ok && <span className="text-amber-700">(not met)</span>}
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <Card>
        <CardHeader title="Evidence over time" subtitle="One row per source, one dot per record. Read left to right to see weak signals line up; click any dot to inspect the record." />
        <EvidenceSwimlane
          ins={ins}
          color={meta.color}
          onInspect={(ev) => setInspectedEv(ev)}
        />
      </Card>

      {selectedVersion === undefined && outlook && (
        <div className="card px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs bg-rw-surface">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-slate-900">7-day outlook (advice only):</span>
            <ForecastLine o={outlook} />
          </div>
          <button type="button" onClick={() => setTab("timeline")} className="font-semibold text-rw-accent hover:underline shrink-0">
            Open score &amp; forecast chart →
          </button>
        </div>
      )}

      {/* ---------------- Body ---------------- */}
      <div className="grid xl:grid-cols-[1fr_340px] gap-5 items-start">
        <div className="min-w-0 space-y-4">
          <Tabs<TabKey>
            value={tab}
            onChange={setTab}
            tabs={[
              { key: "reasoning", label: "Why now?" },
              { key: "plan", label: "Action plan" },
              { key: "timeline", label: "Timeline & forecast" },
              { key: "evidence", label: "Evidence", count: ins.evidence.length },
              { key: "why", label: "Why it fired" },
              { key: "graph", label: "Graph" },
              { key: "controls", label: "Impact & controls", count: (ins.control_recommendations || []).length },
              { key: "uncertainty", label: "Uncertainty", count: ins.uncertainty_reasons.length },
              { key: "audit", label: "Activity", count: (actQ.data?.items || []).length },
            ]}
          />

          {tab === "reasoning" && (
            <div className="space-y-4">
              <ReasoningTab ins={ins} tl={tlQ.data} hypotheses={hypsQ.data?.items || []} onOpenTab={setTab} />
              <SimilarCasesCard insight={ins} />
            </div>
          )}
          {tab === "plan" && <ActionPlanTab ins={ins} />}
          {tab === "timeline" && (
            <div className="space-y-4">
              {selectedVersion === undefined && <OutlookPanel insightId={ins.insight_id} />}
              <TimelineTab ins={ins} tlQ={tlQ} />
            </div>
          )}
          {tab === "evidence" && <EvidenceTab ins={ins} />}
          {tab === "why" && <WhyTab ins={ins} sens={sensQ.data} />}
          {tab === "graph" && (
            <Card>
              <CardHeader
                title="Evidence subgraph"
                icon={<GitBranch className="w-4 h-4" />}
                subtitle="How the evidence connects to the affected entities and failure mode. Click a node to trace its links."
                actions={
                  <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                    <input type="checkbox" className="accent-indigo-600" checked={groupGraph} onChange={(e) => setGroupGraph(e.target.checked)} />
                    Group similar records
                  </label>
                }
              />
              {grQ.isLoading ? (
                <LoadingState label="Building subgraph…" />
              ) : grQ.isError ? (
                <ErrorState error={grQ.error} onRetry={() => grQ.refetch()} />
              ) : (
                <GraphCanvas nodes={graphView.nodes} edges={graphView.edges} height={460} focusId={ins.failure_mode?.id} layered={groupGraph} />
              )}
              {ins.graph_paths.length > 0 && (
                <div className="mt-4 space-y-2">
                  <div className="text-xs font-semibold text-slate-800">Strongest reasoning paths</div>
                  {ins.graph_paths.map((p, i) => (
                    <div key={i} className="flex flex-wrap items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
                      {p.nodes.map((n, j) => (
                        <React.Fragment key={j}>
                          {j > 0 && <ChevronRight className="w-3 h-3 text-slate-500" />}
                          <span className="text-[11px] text-slate-700" title={n}>
                            {recordTitle(ins.evidence.find((e) => e.signal_id === n)?.title || "", names) || nameOf(n, names)}
                          </span>
                        </React.Fragment>
                      ))}
                      <span className="ml-auto text-[11px] text-slate-500 tabular-nums">score {p.score.toFixed(2)}</span>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          )}
          {tab === "controls" && <ControlsTab ins={ins} />}
          {tab === "uncertainty" && <UncertaintyTab ins={ins} />}
          {tab === "audit" && (
            <Card>
              <CardHeader title="Review activity" icon={<FileText className="w-4 h-4" />} subtitle="Every human decision on this insight, as recorded in the hash-chained audit log." />
              {actQ.isLoading ? (
                <LoadingState />
              ) : actQ.isError ? (
                <ErrorState error={actQ.error} onRetry={() => actQ.refetch()} />
              ) : (actQ.data?.items || []).length === 0 ? (
                <EmptyState compact title="No review actions yet" description="Use the review panel to acknowledge, investigate, escalate, confirm or dismiss." />
              ) : (
                <ol className="relative border-l border-slate-200 ml-2 space-y-4">
                  {(actQ.data?.items || []).map((a: any) => (
                    <li key={a.action_id} className="ml-4">
                      <span className="absolute -left-[5px] mt-1.5 w-2.5 h-2.5 rounded-full bg-indigo-500 ring-4 ring-white" />
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <span className="font-semibold text-slate-900">{humanize(a.action)}</span>
                        <span className="text-slate-500">
                          by <span className="font-mono">{a.actor}</span> ({a.role})
                        </span>
                        <span className="ml-auto font-mono text-[11px] text-slate-500">{fmtDate(a.sim_time)}</span>
                      </div>
                      {(a.reason_text || a.reason_code) && (
                        <p className="mt-1 text-xs text-slate-600">
                          {a.reason_code && <span className="chip-mono mr-1.5">{a.reason_code}</span>}
                          {a.reason_text}
                        </p>
                      )}
                    </li>
                  ))}
                </ol>
              )}
            </Card>
          )}
        </div>

        <ReviewPanel ins={ins} disabled={selectedVersion !== undefined} actions={actQ.data?.items || []} />
      </div>

      <Drawer
        open={Boolean(inspectedEv)}
        onClose={() => setInspectedEv(null)}
        title={inspectedEv ? recordTitle(inspectedEv.title, names) : ""}
        subtitle={inspectedEv ? `${sourceName(inspectedEv.source_type)} · ${inspectedEv.source_record_id}` : ""}
      >
        {inspectedEv && (
          <div className="space-y-4 text-xs">
            {sigDetailQ.data?.signal?.description && <p className="text-sm text-slate-700 leading-relaxed">{sigDetailQ.data.signal.description}</p>}
            <KeyValue
              items={[
                ["Signal ID", <span className="font-mono">{inspectedEv.signal_id}</span>],
                ["Happened", <span className="font-mono">{fmtDate(inspectedEv.event_time)}</span>],
                ["Became known", <span className="font-mono">{fmtDate(inspectedEv.available_at)}</span>],
                ["Weight / Share", `${inspectedEv.weight.toFixed(3)} (${Math.round(inspectedEv.share * 100)}%)`],
                ["Link confidence", `${Math.round(inspectedEv.link.confidence * 100)}%`],
                ["Status", inspectedEv.disputed ? "Disputed" : "Active"],
              ]}
            />
            {inspectedEv.link.path.length > 0 && (
              <div>
                <div className="label">Reasoning path</div>
                <div className="rounded border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-[11px] break-all">
                  {inspectedEv.link.path.join(" → ")}
                </div>
              </div>
            )}
            {qualityFlags(inspectedEv.flags).length > 0 && (
              <div className="flex flex-wrap gap-1">
                {qualityFlags(inspectedEv.flags).map((f) => (
                  <span key={f} className="chip bg-amber-50 text-amber-800 border-amber-200">
                    {flagText(f)}
                  </span>
                ))}
              </div>
            )}
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                setInspectedEv(null);
                setTab("evidence");
              }}
            >
              View in Evidence table →
            </button>
          </div>
        )}
      </Drawer>

      <Drawer
        open={Boolean(citedIds)}
        onClose={() => setCitedIds(null)}
        title="Cited evidence records"
        subtitle="Verified references cited in the summary."
      >
        {citedIds && (
          <div className="space-y-2 text-xs">
            {citedIds.map((cid) => {
              const ev = ins.evidence.find((e) => e.signal_id === cid);
              const ce = ins.counter_evidence.find((c) => c.signal_id === cid);
              return (
                <div key={cid} className="rounded-lg border border-slate-200 p-3 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    {ev ? <SourceBadge type={ev.source_type} /> : <span className="chip-slate">Reference</span>}
                    <span className="font-mono text-[11px] text-slate-500">{ev?.source_record_id || cid}</span>
                  </div>
                  <div className="font-medium text-slate-900">{ev ? recordTitle(ev.title, names) : ce ? ce.reason : cid}</div>
                  {ev && (
                    <div className="flex items-center justify-between text-[11px] text-slate-500 pt-1">
                      <span>{fmtDate(ev.event_time)} · weight {ev.weight.toFixed(2)}</span>
                      <button
                        type="button"
                        onClick={() => {
                          setCitedIds(null);
                          setInspectedEv(ev);
                        }}
                        className="font-semibold text-indigo-700 hover:underline"
                      >
                        Inspect →
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Drawer>
    </div>
  );
}

/* ================================================================== */

const QUEUE_ORDER: Record<string, number> = { EMERGING: 0, NEEDS_INVESTIGATION: 1, NOVEL_CANDIDATE: 2, WATCH: 3, RESOLVING: 4, CLOSED: 5, NONE: 6 };

function BackLink() {
  return (
    <Link to="/radar" className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-900">
      <ArrowLeft className="w-3.5 h-3.5" /> Risk Radar
    </Link>
  );
}

function Metric({ label, hint, children }: { label: React.ReactNode; hint?: string; children: React.ReactNode }) {
  return (
    <div className="px-5 py-3 min-w-0">
      <dt className="text-[11px] text-slate-500">{label}</dt>
      <dd className="text-xl font-semibold tabular-nums text-slate-900 mt-0.5">{children}</dd>
      {hint && (
        <dd className="text-[11px] text-slate-500 truncate" title={hint}>
          {hint}
        </dd>
      )}
    </div>
  );
}

function RegenerateButton({ id, source }: { id: string; source: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const m = useMutation({
    mutationFn: () => api.regenerateNarrative(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["insight", id] });
      toast("Narrative regenerated and validated against the evidence.", "success");
    },
    onError: (e: Error) => toast(`Narrative: ${e.message}`, "error"),
  });
  return (
    <button
      onClick={() => m.mutate()}
      disabled={m.isPending || getRole() === "viewer"}
      className="btn-ghost"
      title={getRole() === "viewer" ? "Viewers cannot change the summary" : "Narrative text only. Scores and gates never use the LLM."}
    >
      <RefreshCw className={`w-3.5 h-3.5 ${m.isPending ? "animate-spin" : ""}`} /> Regenerate narrative
      <span className="chip-slate !py-0 !text-[11px]">{source}</span>
    </button>
  );
}

/* ---------------------------- Review panel ---------------------------- */

const DISMISS_OPTIONS: { code: string; label: string }[] = [
  { code: "NOT_A_RISK", label: "Not a risk" },
  { code: "EXPLAINED_BY_KNOWN_EVENT", label: "Explained by known event (campaign / maintenance)" },
  { code: "DUPLICATE", label: "Duplicate of another case" },
  { code: "INSUFFICIENT_EVIDENCE", label: "Insufficient evidence" },
  { code: "OTHER", label: "Other" },
];

function ReviewPanel({ ins, disabled, actions }: { ins: Insight; disabled: boolean; actions: any[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const role = getRole();
  const actor = getActor();
  const [note, setNote] = useState("");
  const [dismissCode, setDismissCode] = useState(DISMISS_OPTIONS[0].code);

  const m = useMutation({
    mutationFn: (payload: Record<string, unknown>) => api.applyAction(ins.insight_id, payload, ins.version),
    onSuccess: (_d, vars) => {
      qc.invalidateQueries({ queryKey: ["insight", ins.insight_id] });
      qc.invalidateQueries({ queryKey: ["insightActs", ins.insight_id] });
      qc.invalidateQueries({ queryKey: ["insightVers", ins.insight_id] });
      qc.invalidateQueries({ queryKey: ["insights"] });
      setNote("");
      toast(`${humanize(String(vars.action))} recorded in the audit trail.`, "success");
    },
    onError: (e: Error) => toast(`Action failed: ${e.message}`, "error"),
  });

  const readOnly = role === "viewer" || disabled;
  const canConfirm = role === "reviewer" || role === "admin";
  const hasNote = note.trim().length > 0;
  const off = readOnly || m.isPending;
  // acknowledging or investigating an escalated or closed risk would move its status backwards
  const closed = ["CONFIRMED", "DISMISSED"].includes(ins.review_status);
  const escalated = ins.review_status === "ESCALATED";
  const lastEsc = [...actions].reverse().find((a) => a.action === "ESCALATE");
  const sameEscActor = Boolean(lastEsc && lastEsc.actor === actor);
  const names = useNames();
  const otherTitles = useSignalTitles(ins.recommended_investigation_steps.slice(0, 4), ins);
  const nextSteps = Array.from(new Set(ins.recommended_investigation_steps.map((s) => plainStep(s, ins, names, otherTitles))));

  return (
    <aside className="card p-5 space-y-4 xl:sticky xl:top-20 xl:max-h-[calc(100vh-6rem)] xl:overflow-y-auto scrollbar-thin">
      <div>
        <h2 className="section-title">
          <Flag className="w-4 h-4 text-slate-500" /> Your review
        </h2>
        <p className="text-[11px] text-slate-500 mt-0.5">
          Acting as <span className="font-mono text-slate-700">{actor}</span> ({role}). The system recommends; you decide.
        </p>
      </div>

      <div className="flex items-center justify-between rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-xs">
        <span className="text-slate-500">Current status</span>
        <ReviewBadge status={ins.review_status} />
      </div>

      {readOnly ? (
        <div className="flex items-start gap-2 rounded-lg bg-slate-50 border border-slate-200 px-3 py-2.5 text-xs text-slate-600">
          <Lock className="w-3.5 h-3.5 mt-px shrink-0" />
          {disabled ? "Switch back to the latest version to take review actions." : "Viewers can't take review actions. Switch role in the sidebar."}
        </div>
      ) : closed ? (
        <div className="space-y-2">
          <p className="text-xs text-slate-600">
            This risk is {ins.review_status.toLowerCase()}. Reopen it to take further action.
          </p>
          <label htmlFor="review-note" className="label">
            Why reopen it?
          </label>
          <textarea id="review-note" rows={3} value={note} onChange={(e) => setNote(e.target.value)} className="input resize-y" />
          <button disabled={off || !hasNote || !canConfirm} onClick={() => m.mutate({ action: "REOPEN", reason_text: note })} className="btn-secondary w-full justify-center">
            <RefreshCw className="w-3.5 h-3.5" /> Reopen
          </button>
          <p className="text-[11px] text-slate-500">{canConfirm ? "A note is required." : "Reopening needs the Reviewer role."}</p>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2">
            <button disabled={off || escalated} onClick={() => m.mutate({ action: "ACKNOWLEDGE" })} className="btn-secondary">
              <CheckCircle2 className="w-3.5 h-3.5" /> Acknowledge
            </button>
            <button disabled={off || escalated} onClick={() => m.mutate({ action: "START_INVESTIGATION" })} className="btn-secondary">
              <Search className="w-3.5 h-3.5" /> Investigate
            </button>
          </div>

          {escalated && canConfirm && (
            <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-2.5 space-y-2 text-xs">
              <div className="text-amber-900">
                Escalated{lastEsc ? <> by <span className="font-mono">{lastEsc.actor}</span></> : ""}. Four-eyes sign-off available for a different reviewer.
              </div>
              <button
                disabled={off || sameEscActor}
                onClick={() => m.mutate({ action: "APPROVE_ESCALATION", reason_text: note.trim() || "Four-eyes escalation sign-off" })}
                className="btn-primary w-full"
                title={sameEscActor ? "Four-eyes rule: approver cannot be the same actor who escalated" : "Approve escalation"}
              >
                <ShieldCheck className="w-3.5 h-3.5" /> Approve escalation (4-eyes)
              </button>
              {sameEscActor && <p className="text-[11px] text-amber-800">Switch to a different reviewer identity to satisfy four-eyes.</p>}
            </div>
          )}

          <div>
            <label htmlFor="review-note" className="label">
              Note, question or decision rationale
            </label>
            <textarea
              id="review-note"
              rows={3}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Write your rationale, question, or audit note…"
              className="input resize-y"
            />
            <div className="flex flex-wrap gap-1.5 mt-1.5">
              <button disabled={off || !hasNote} onClick={() => m.mutate({ action: "ADD_NOTE", reason_text: note })} className="btn-ghost !py-1 !px-2 text-[11px]">
                Add audit note
              </button>
              <button
                disabled={off || !hasNote}
                onClick={() => m.mutate({ action: "REQUEST_INFO", reason_text: note })}
                className="btn-ghost !py-1 !px-2 text-[11px]"
                title="Appends an open question to this insight"
              >
                Request info
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <button disabled={off || !hasNote || escalated} onClick={() => m.mutate({ action: "ESCALATE", reason_text: note })} className="btn-danger">
              <ShieldAlert className="w-3.5 h-3.5" /> Escalate
            </button>
            <button
              disabled={off || !hasNote || !canConfirm}
              onClick={() => m.mutate({ action: "CONFIRM", reason_text: note })}
              className="btn-success"
              title={canConfirm ? "Confirm this risk" : "Only reviewers can confirm"}
            >
              <CheckCircle2 className="w-3.5 h-3.5" /> Confirm
            </button>
          </div>
          {!canConfirm && <p className="text-[11px] text-slate-500 -mt-2">Confirm needs the Reviewer role.</p>}

          {ins.kind === "NOVEL_PATTERN" && canConfirm && (
            <div className="pt-2 border-t border-slate-100">
              <button
                disabled={off || !hasNote}
                onClick={() => m.mutate({ action: "PROMOTE_TO_TAXONOMY", reason_text: note })}
                className="btn-secondary w-full"
                title="Log a governed request to add this novel pattern to the risk taxonomy"
              >
                <Sparkles className="w-3.5 h-3.5" /> Propose for taxonomy
              </button>
            </div>
          )}

          <div className="pt-3 border-t border-slate-100 space-y-2">
            <label htmlFor="dismiss-code" className="label">
              Dismiss as
            </label>
            <div className="flex gap-2">
              <select id="dismiss-code" value={dismissCode} onChange={(e) => setDismissCode(e.target.value)} className="select flex-1">
                {DISMISS_OPTIONS.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.label}
                  </option>
                ))}
              </select>
              <button
                disabled={off || !hasNote}
                onClick={() => m.mutate({ action: "DISMISS", reason_code: dismissCode, reason_text: note })}
                className="btn-secondary"
              >
                <XCircle className="w-3.5 h-3.5" /> Dismiss
              </button>
            </div>
          </div>
        </>
      )}

      {nextSteps.length > 0 && (
        <div className="pt-3 border-t border-slate-100">
          <div className="text-xs font-semibold text-slate-800 mb-2">Suggested next steps</div>
          <ol className="space-y-1.5 text-xs text-slate-600">
            {groupSteps(nextSteps).slice(0, 4).map((s, i) => (
              <li key={i} className="flex gap-2">
                <span className="w-4 h-4 shrink-0 rounded-full bg-indigo-50 text-indigo-700 text-[11px] font-bold flex items-center justify-center">{i + 1}</span>
                <span className="leading-snug">
                  {s.text}
                  {s.pairs.length > 0 && (
                    <ul className="mt-1 space-y-0.5 text-[11px] text-slate-500 list-disc pl-4">
                      {s.pairs.slice(0, 3).map((p) => (
                        <li key={p}>{p}</li>
                      ))}
                      {s.pairs.length > 3 && <li>and {s.pairs.length - 3} more</li>}
                    </ul>
                  )}
                </span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </aside>
  );
}

/* ---------------------------- Timeline ---------------------------- */

function TimelineTab({ ins, tlQ }: { ins: Insight; tlQ: { data?: TimelinePayload; isLoading: boolean; isError: boolean; error: unknown; refetch: () => unknown } }) {
  const tl = tlQ.data;
  const color = stateMeta(ins.state).color;

  const chartData = useMemo(() => {
    if (!tl?.score_curve) return [];
    const base = tl.score_curve.map((pt) => ({
      date: pt.tick.slice(0, 10),
      p_mid: +(pt.p_mid * 100).toFixed(1) as number | null,
      band: [+(pt.p_pess * 100).toFixed(1), +(pt.p_opt * 100).toFixed(1)] as [number, number] | null,
      projected: null as number | null,
      state: pt.state,
    }));
    const proj = ins.trajectory?.projected_points || [];
    if (base.length && proj.length) {
      base[base.length - 1].projected = base[base.length - 1].p_mid;
      for (const p of proj) base.push({ date: p.tick.slice(0, 10), p_mid: null, band: null, projected: +(p.p_mid * 100).toFixed(1), state: "WATCH" });
    }
    return base;
  }, [tl, ins]);

  const dates = chartData.map((d) => d.date);
  const snap = (iso: string, dir: "start" | "end") => {
    const d = iso.slice(0, 10);
    if (!dates.length) return undefined;
    if (dir === "start") return dates.find((x) => x >= d) ?? undefined;
    return [...dates].reverse().find((x) => x <= d) ?? undefined;
  };
  const thresholds = Object.entries(tl?.thresholds || {}).filter(([, v]) => typeof v === "number" && v > 0 && v <= 1);
  const BAND_FILL: Record<string, string> = { DATA_GAP: "#F59E0B", BUSINESS_EVENT: "#8B5CF6", RECOVERY: "#10B981", EXPECTED_WINDOW: "#64748B" };

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title="How confidence built up over time"
          icon={<Activity className="w-4 h-4" />}
          subtitle="Solid line is the most likely confidence. The shaded band runs from pessimistic to optimistic. Dashed lines are thresholds; vertical markers are state changes."
        />
        {tlQ.isLoading ? (
          <LoadingState label="Loading score history…" />
        ) : tlQ.isError ? (
          <ErrorState error={tlQ.error} onRetry={() => tlQ.refetch()} />
        ) : chartData.length === 0 ? (
          <EmptyState compact title="No score history yet" />
        ) : (
          <>
            <div className="h-80">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={chartData} margin={{ top: 10, right: 16, left: -12, bottom: 0 }}>
                  <defs>
                    <linearGradient id="bandFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0" stopColor={color} stopOpacity={0.25} />
                      <stop offset="1" stopColor={color} stopOpacity={0.08} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#EEF2F7" vertical={false} />
                  <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#64748B" }} tickFormatter={(d: string) => fmtDay(d)} minTickGap={24} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: "#64748B" }} tickFormatter={(v: number) => `${v}%`} />
                  <Tooltip content={<ChartTooltip />} />
                  {(tl?.bands || []).map((b, i) => {
                    const x1 = snap(b.start, "start");
                    const x2 = snap(b.end, "end");
                    if (!x1 || !x2 || x1 > x2) return null;
                    return <ReferenceArea key={i} x1={x1} x2={x2} fill={BAND_FILL[b.kind] || "#64748B"} fillOpacity={0.08} ifOverflow="hidden" />;
                  })}
                  {thresholds.map(([k, v]) => (
                    <ReferenceLine
                      key={k}
                      y={v * 100}
                      stroke="#94A3B8"
                      strokeDasharray="4 4"
                      label={{ value: humanize(k), position: "insideTopRight", fontSize: 9, fill: "#64748B" }}
                    />
                  ))}
                  {(tl?.transitions || []).map((t, i) => {
                    const x = snap(t.tick, "start");
                    return x ? <ReferenceLine key={`t${i}`} x={x} stroke={stateMeta(t.to_state).color} strokeOpacity={0.6} /> : null;
                  })}
                  <Area type="monotone" dataKey="band" stroke="none" fill="url(#bandFill)" name="Range" isAnimationActive={false} connectNulls={false} />
                  <Line type="monotone" dataKey="p_mid" stroke={color} strokeWidth={2.5} dot={false} name="Confidence" isAnimationActive={false} />
                  <Line type="monotone" dataKey="projected" stroke="#0284C7" strokeDasharray="3 4" strokeWidth={2} dot={{ r: 2.5 }} name="Projection" isAnimationActive={false} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            <div className="flex flex-wrap gap-x-4 gap-y-1 mt-2 text-[11px] text-slate-500">
              <LegendSwatch color={color} label="Most likely confidence" />
              <LegendSwatch color={color} label="Pessimistic to optimistic range" faded />
              {(ins.trajectory?.projected_points || []).length > 0 && <LegendSwatch color="#0284C7" label="Trend projection" dashed />}
              {(tl?.bands || []).map((b, i) => (
                <LegendSwatch key={i} color={BAND_FILL[b.kind] || "#64748B"} label={`${humanize(b.kind)}: ${b.label}`} faded />
              ))}
            </div>
          </>
        )}
      </Card>

      <div className="grid md:grid-cols-2 gap-4">
        <Card>
          <CardHeader title="Patterns detected over time" icon={<TrendingUp className="w-4 h-4" />} />
          {ins.temporal_patterns.length === 0 ? (
            <EmptyState compact title="No temporal patterns yet" description="Patterns such as acceleration or persistence appear as evidence builds." />
          ) : (
            <ul className="space-y-2">
              {ins.temporal_patterns.map((tp, i) => (
                <li key={i} className="rounded-lg border border-slate-200 bg-slate-50/60 px-3 py-2.5">
                  <div className="text-xs font-semibold text-slate-800">{humanize(tp.type)}</div>
                  <div className="text-xs text-slate-600 mt-0.5">{tp.text}</div>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card>
          <CardHeader title="State changes" icon={<GitBranch className="w-4 h-4" />} />
          {(tl?.transitions || []).length === 0 ? (
            <EmptyState compact title="No state changes yet" />
          ) : (
            <ol className="relative border-l border-slate-200 ml-2 space-y-3">
              {tl!.transitions.map((t, i) => (
                <li key={i} className="ml-4">
                  <span className="absolute -left-[5px] mt-1 w-2.5 h-2.5 rounded-full ring-4 ring-white" style={{ background: stateMeta(t.to_state).color }} />
                  <div className="font-mono text-[11px] text-slate-500">{fmtDate(t.tick)}</div>
                  <div className="flex flex-wrap items-center gap-1.5 mt-0.5">
                    <StateBadge state={t.from_state} size="sm" />
                    <ChevronRight className="w-3 h-3 text-slate-500" />
                    <StateBadge state={t.to_state} size="sm" />
                  </div>
                </li>
              ))}
            </ol>
          )}
        </Card>
      </div>
    </div>
  );
}

function LegendSwatch({ color, label, faded, dashed }: { color: string; label: string; faded?: boolean; dashed?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      {faded ? (
        <span className="w-3 h-2.5 rounded-sm" style={{ background: color, opacity: 0.25 }} />
      ) : (
        <span className="w-4 h-0.5" style={{ background: dashed ? `repeating-linear-gradient(90deg, ${color} 0 3px, transparent 3px 6px)` : color }} />
      )}
      {label}
    </span>
  );
}

function ChartTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lift">
      <div className="font-mono text-[11px] text-slate-500 mb-1">{label}</div>
      {d.p_mid != null && (
        <div className="font-semibold text-slate-900">
          {d.p_mid}% <span className="font-normal text-slate-500">most likely</span>
        </div>
      )}
      {d.band && (
        <div className="text-slate-600">
          Range {d.band[0]}% to {d.band[1]}%
        </div>
      )}
      {d.projected != null && d.p_mid == null && <div className="text-sky-700">Projected {d.projected}%</div>}
      {d.state && d.p_mid != null && (
        <div className="mt-1">
          <StateBadge state={d.state} size="sm" />
        </div>
      )}
    </div>
  );
}

/* ---------------------------- Evidence ---------------------------- */

function EvidenceTab({ ins }: { ins: Insight }) {
  const names = useNames();
  const qc = useQueryClient();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [challengingId, setChallengingId] = useState<string | null>(null);
  const [challengeReason, setChallengeReason] = useState("");
  const maxW = Math.max(0.0001, ...ins.evidence.map((e) => e.weight));
  const readOnly = getRole() === "viewer";

  const challenge = useMutation({
    mutationFn: ({ signalId, reason }: { signalId: string; reason: string }) =>
      api.applyAction(ins.insight_id, { action: "CHALLENGE_EVIDENCE", evidence_id: signalId, reason_text: reason.trim() || "Analyst challenged correlation" }, ins.version),
    onSuccess: () => {
      setChallengingId(null);
      setChallengeReason("");
      qc.invalidateQueries({ queryKey: ["insight", ins.insight_id] });
      qc.invalidateQueries({ queryKey: ["insightActs", ins.insight_id] });
      qc.invalidateQueries({ queryKey: ["insights"] });
      toast("Evidence challenged. The insight was re-scored immediately.", "success");
    },
    onError: (e: Error) => toast(`Challenge failed: ${e.message}`, "error"),
  });

  const rows = useMemo(() => {
    const s = q.trim().toLowerCase();
    return [...ins.evidence]
      .filter((e) => !s || e.title.toLowerCase().includes(s) || e.source_type.toLowerCase().includes(s) || e.source_record_id.toLowerCase().includes(s))
      .sort((a, b) => b.weight - a.weight);
  }, [ins.evidence, q]);

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title="Supporting evidence"
          icon={<ListChecks className="w-4 h-4" />}
          subtitle="Sorted by weight. ‘Impact if removed’ shows how much confidence would drop without that item. Challenge anything that looks wrongly linked."
          actions={
            <div className="relative w-56">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter evidence…" className="input pl-8" />
            </div>
          }
        />
        {rows.length === 0 ? (
          <EmptyState compact title="No evidence matches" />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Signal</th>
                  <th>Date</th>
                  <th className="w-32">Weight</th>
                  <th className="text-right">
                    <span className="inline-flex items-center gap-1 justify-end">
                      Impact if removed
                      <HelpTip term="Leave-one-out impact" text="How much confidence would change (in percentage points) if this single record were dropped." />
                    </span>
                  </th>
                  <th className="text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((ev) => (
                  <React.Fragment key={ev.signal_id}>
                    <tr
                      {...(() => {
                        const a = activateRow(() => setOpen(open === ev.signal_id ? null : ev.signal_id), `${recordTitle(ev.title, names)}: show details`);
                        return { ...a, className: `${a.className} ${ev.disputed ? "bg-rose-50/50" : ""}` };
                      })()}
                      aria-expanded={open === ev.signal_id}
                    >
                      <td className="max-w-md">
                        <div className="flex items-center gap-2">
                          <ChevronRight className={`w-3 h-3 shrink-0 text-slate-500 transition ${open === ev.signal_id ? "rotate-90" : ""}`} />
                          <SourceBadge type={ev.source_type} />
                          <span className="font-mono text-[11px] text-slate-500">{ev.source_record_id}</span>
                        </div>
                        <div className="mt-1 ml-5 text-slate-800 line-clamp-1">{recordTitle(ev.title, names)}</div>
                        {qualityFlags(ev.flags).length > 0 && (
                          <div className="ml-5 mt-1 flex flex-wrap gap-1">
                            {qualityFlags(ev.flags).map((f) => (
                              <span key={f} className="chip bg-amber-50 text-amber-800 border-amber-200 !text-[11px]">
                                {humanize(f)}
                              </span>
                            ))}
                          </div>
                        )}
                      </td>
                      <td className="font-mono text-[11px] text-slate-600 whitespace-nowrap">{fmtDate(ev.event_time)}</td>
                      <td>
                        <div className="flex items-center gap-2">
                          <Meter value={ev.weight} max={maxW} />
                          <span className="font-mono text-[11px] tabular-nums text-slate-600 w-9 text-right">{ev.weight.toFixed(2)}</span>
                        </div>
                      </td>
                      <td className="text-right font-mono tabular-nums">
                        {ev.loo_delta_p != null ? <span className={ev.loo_delta_p < -0.05 ? "text-rose-700 font-semibold" : "text-slate-600"} title={`Leave-one-out Δp = ${ev.loo_delta_p.toFixed(3)}`}>{ev.loo_delta_p < 0 ? "−" : "+"}{Math.abs(ev.loo_delta_p * 100).toFixed(1)} pts</span> : "—"}
                      </td>
                      <td className="text-right" onClick={(e) => e.stopPropagation()}>
                        {ev.disputed ? (
                          <span className="chip bg-rose-50 text-rose-700 border-rose-200">Disputed</span>
                        ) : (
                          <button
                            disabled={readOnly || challenge.isPending}
                            onClick={() => {
                              setChallengingId(challengingId === ev.signal_id ? null : ev.signal_id);
                              setChallengeReason("");
                            }}
                            className="btn-ghost !py-1 text-rose-600 hover:bg-rose-50 hover:text-rose-700"
                          >
                            Challenge
                          </button>
                        )}
                      </td>
                    </tr>
                    {challengingId === ev.signal_id && (
                      <tr className="bg-rose-50/50 hover:bg-rose-50/50" onClick={(e) => e.stopPropagation()}>
                        <td colSpan={5}>
                          <form
                            onSubmit={(e) => {
                              e.preventDefault();
                              if (!challengeReason.trim()) return;
                              challenge.mutate({ signalId: ev.signal_id, reason: challengeReason });
                            }}
                            className="flex flex-wrap items-center gap-2 py-1"
                          >
                            <span className="text-[11px] font-semibold text-rose-900">Why challenge this link?</span>
                            <input
                              value={challengeReason}
                              onChange={(e) => setChallengeReason(e.target.value)}
                              placeholder="e.g., Unrelated maintenance test or false keyword match"
                              className="input flex-1 min-w-[220px]"
                              autoFocus
                            />
                            <button type="submit" disabled={!challengeReason.trim() || challenge.isPending} className="btn-danger !py-1">
                              {challenge.isPending ? "Re-scoring…" : "Confirm challenge"}
                            </button>
                            <button type="button" onClick={() => setChallengingId(null)} className="btn-ghost !py-1">
                              Cancel
                            </button>
                          </form>
                        </td>
                      </tr>
                    )}
                    {open === ev.signal_id && (
                      <tr className="bg-slate-50/70 hover:bg-slate-50/70">
                        <td colSpan={5}>
                          <div className="ml-5 grid sm:grid-cols-3 gap-4 py-1 text-[11px]">
                            <div>
                              <div className="label">Why it is linked</div>
                              <LinkBar label="Explicit reference" v={ev.link.explicit} />
                              <LinkBar label="Text similarity" v={ev.link.semantic} />
                              <LinkBar label="Graph proximity" v={ev.link.graph} />
                            </div>
                            <div>
                              <div className="label">Matched terms</div>
                              <div className="flex flex-wrap gap-1">
                                {ev.link.matched_terms.length ? ev.link.matched_terms.map((t) => <span key={t} className="chip-slate">{t}</span>) : <span className="text-slate-500">None</span>}
                              </div>
                            </div>
                            <div>
                              <div className="label">Timing</div>
                              <div className="text-slate-600">
                                Happened <span className="font-mono">{fmtDate(ev.event_time)}</span>, known <span className="font-mono">{fmtDate(ev.available_at)}</span>
                              </div>
                              {ev.link.path.length > 0 && <div className="mt-1 font-mono text-slate-500 break-all">{ev.link.path.join(" → ")}</div>}
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {ins.counter_evidence.length > 0 && (
        <Card>
          <CardHeader title="Counter-evidence" icon={<XCircle className="w-4 h-4" />} subtitle="What argues against this risk, such as planned campaigns, maintenance or remediation." />
          <ul className="space-y-2">
            {ins.counter_evidence.map((c, i) => (
              <li key={i} className="flex items-start gap-3 rounded-lg border border-blue-200 bg-blue-50/50 px-3 py-2 text-xs">
                <span className="chip bg-white text-blue-700 border-blue-200">{humanize(c.counter_type)}</span>
                <span className="flex-1 text-slate-700">{c.reason}</span>
                <span className="font-mono text-[11px] text-slate-500">w {c.weight.toFixed(2)}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

function LinkBar({ label, v }: { label: string; v: number }) {
  return (
    <div className="flex items-center gap-2 mb-1">
      <span className="w-28 text-slate-600">{label}</span>
      <Meter value={v} max={1} color="#1F4E7F" />
      <span className="font-mono w-8 text-right text-slate-500">{v.toFixed(2)}</span>
    </div>
  );
}

/* ---------------------------- Why ---------------------------- */

function WhyTab({ ins, sens }: { ins: Insight; sens?: Record<string, any> }) {
  const data = [...ins.feature_contributions]
    .map((f) => ({ ...f, name: featureLabel(f.feature) }))
    .sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution));
  const failing = Object.entries(ins.gates).filter(([, ok]) => !ok);

  return (
    <div className="grid lg:grid-cols-2 gap-4">
      <Card>
        <CardHeader title="What drives the score" icon={<TrendingUp className="w-4 h-4" />} subtitle="Each factor pushes confidence up (green) or down (red). Longer bars matter more." />
        {data.length === 0 ? (
          <EmptyState compact title="No feature contributions" />
        ) : (
          <div style={{ height: Math.max(200, data.length * 30) }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data} layout="vertical" margin={{ left: 8, right: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#EEF2F7" horizontal={false} />
                <XAxis type="number" tick={{ fontSize: 10, fill: "#64748B" }} />
                <YAxis type="category" dataKey="name" width={120} tick={{ fontSize: 11, fill: "#334155" }} />
                <ReferenceLine x={0} stroke="#94A3B8" />
                <Tooltip
                  cursor={{ fill: "#F1F5F9" }}
                  formatter={(v: number) => [v.toFixed(3), "Log-odds contribution"]}
                  contentStyle={{ fontSize: 11, borderRadius: 8, border: "1px solid #E2E8F0" }}
                />
                <Bar dataKey="contribution" radius={[3, 3, 3, 3]} barSize={14}>
                  {data.map((d, i) => (
                    <Cell key={i} fill={d.contribution >= 0 ? "#047857" : "#B91C1C"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>

      <Card>
        <CardHeader
          title="Safety checks before alerting"
          icon={<ShieldCheck className="w-4 h-4" />}
          subtitle="All six must pass before a risk is called Emerging. They stop single-event and single-source false alarms."
        />
        {failing.length > 0 && (
          <div className="mb-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
            <b>Why not stronger yet:</b> {failing.map(([k]) => GATE_INFO[k]?.label || k).join(", ")} still failing.
          </div>
        )}
        <div className="space-y-2">
          {Object.entries(ins.gates).map(([k, ok]) => (
            <div key={k} className={`flex items-start gap-3 rounded-lg border px-3 py-2.5 ${ok ? "border-emerald-200 bg-emerald-50/50" : "border-rose-200 bg-rose-50/60"}`}>
              {ok ? <CheckCircle2 className="w-4 h-4 mt-px text-emerald-600 shrink-0" /> : <XCircle className="w-4 h-4 mt-px text-rose-600 shrink-0" />}
              <div className="flex-1 min-w-0">
                <div className="text-xs font-semibold text-slate-900">
                  <span className="font-mono text-slate-500 mr-1.5">{k}</span>
                  {GATE_INFO[k]?.label || k}
                </div>
                {GATE_INFO[k] && <div className="text-[11px] text-slate-600">{GATE_INFO[k].text}</div>}
              </div>
              <span className={`text-[11px] font-bold ${ok ? "text-emerald-700" : "text-rose-700"}`}>{ok ? "PASS" : "FAIL"}</span>
            </div>
          ))}
        </div>
        {sens?.robustness_summary && (
          <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs text-slate-700">
            <span className="font-semibold">Robustness: </span>
            {sens.robustness_summary}
          </div>
        )}
      </Card>
      <WhatIfSimulator ins={ins} />
    </div>
  );
}

/* ---------------------------- Controls ---------------------------- */

function ControlsTab({ ins }: { ins: Insight }) {
  const ex = ins.exposure;
  const names = useNames();
  return (
    <div className="grid lg:grid-cols-2 gap-4">
      <Card>
        <CardHeader
          title="Blast radius"
          icon={<Network className="w-4 h-4" />}
          subtitle="What else could be hit if this risk materialises."
          actions={ex ? <span className="chip bg-rose-50 text-rose-700 border-rose-200" title="How much critical business sits downstream, from 0 to 100%">Exposure {Math.round(ex.score * 100)}%</span> : undefined}
        />
        {!ex ? (
          <EmptyState compact title="No exposure computed yet" />
        ) : (
          <div className="space-y-4">
            <ChipGroup title="Critical business processes" empty="None mapped" items={ex.critical_processes.map((p) => ({ id: p.id, text: `${p.name}`, cls: "bg-rose-50 border-rose-200 text-rose-800" }))} />
            <ChipGroup
              title="Downstream applications"
              empty="None beyond the origin"
              items={ex.impacted_apps.map((a) => ({ id: a.id, text: a.tier ? `${nameOf(a.id, names)} · ${a.tier}` : nameOf(a.id, names), cls: "bg-amber-50 border-amber-200 text-amber-800" }))}
            />
            <ChipGroup title="Accountable owners" empty="Unassigned" items={ex.owners.map((o) => ({ id: o.id, text: o.name, cls: "bg-slate-50 border-slate-200 text-slate-700" }))} />
            <ChipGroup title="Controls in the blast radius" empty="None flagged" items={ex.controls_at_risk.map((c) => ({ id: c.id, text: `${c.id}: ${c.name}`, cls: "bg-blue-50 border-blue-200 text-blue-800" }))} />
          </div>
        )}
      </Card>
      <Card>
        <CardHeader title="Recommended control tests" icon={<ShieldCheck className="w-4 h-4" />} subtitle="Stale, overdue, partial or implicated controls worth testing now." />
        {(ins.control_recommendations || []).length === 0 ? (
          <EmptyState compact title="No control tests recommended" description="No stale, overdue, partial or implicated controls were found." />
        ) : (
          <div className="space-y-2">
            {(ins.control_recommendations || []).map((r) => (
              <div key={r.control_id} className="rounded-lg border border-slate-200 p-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <EntityLink id={r.control_id} label={r.control_name} className="text-xs font-semibold text-slate-900 hover:text-indigo-700 hover:underline truncate block" />
                    <div className="font-mono text-[11px] text-slate-500">{r.control_id}</div>
                  </div>
                  <span className={`chip ${r.priority === "HIGH" ? "bg-rose-50 text-rose-700 border-rose-200" : "bg-amber-50 text-amber-800 border-amber-200"}`}>{r.priority}</span>
                </div>
                <p className="text-xs text-slate-600 mt-1.5">{r.reason.replace(/\s*\[[A-Z_, ]+\]/g, "")}</p>
                {(r.reasons || []).length > 0 && (
                  <div className="flex flex-wrap gap-1 mt-2">
                    {r.reasons.map((c) => (
                      <span key={c} className="chip-slate !text-[11px]">
                        {humanize(c)}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

function ChipGroup({ title, items, empty }: { title: string; items: { id: string; text: string; cls: string }[]; empty: string }) {
  return (
    <div>
      <div className="text-[11px] font-semibold text-slate-700 mb-1.5">
        {title} <span className="text-slate-500 font-normal">({items.length})</span>
      </div>
      {items.length === 0 ? (
        <span className="text-xs text-slate-500">{empty}</span>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {items.map((it) => (
            <EntityLink key={it.id} id={it.id} label={it.text} className={`chip hover:border-indigo-400 transition-colors ${it.cls}`} />
          ))}
        </div>
      )}
    </div>
  );
}

/* ---------------------------- Uncertainty ---------------------------- */

const DOUBT_NAMES: Record<string, string> = {
  CONTRADICTION: "Records that disagree",
  DATA_GAP: "Missing readings",
  LATE_ARRIVAL: "Arrived late",
  UNRESOLVED_ENTITY: "Names an unknown system",
  THIN_EVIDENCE: "Thin evidence",
  SINGLE_SOURCE: "Only one kind of source",
};
const FIRST_SHOWN = 4;

function UncertaintyTab({ ins }: { ins: Insight }) {
  const names = useNames();
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const groups = useMemo(() => {
    const byCode = new Map<string, string[]>();
    for (const u of ins.uncertainty_reasons) byCode.set(u.code, [...(byCode.get(u.code) || []), u.summary]);
    return Array.from(byCode.entries());
  }, [ins.uncertainty_reasons]);
  const shownDoubts = groups.flatMap(([code, list]) => (open[code] ? list : list.slice(0, FIRST_SHOWN)));
  const shownQuestions = open.questions ? ins.open_questions : ins.open_questions.slice(0, FIRST_SHOWN * 2);
  const titles = useSignalTitles([...shownDoubts, ...shownQuestions], ins);
  const say = (text: string) => plainStep(text, ins, names, titles);
  const toggle = (key: string, total: number, limit: number) =>
    total > limit && (
      <button onClick={() => setOpen((o) => ({ ...o, [key]: !o[key] }))} className="text-xs font-medium text-indigo-600 hover:text-indigo-800">
        {open[key] ? "Show fewer" : `Show all ${total}`}
      </button>
    );

  return (
    <div className="grid md:grid-cols-2 gap-4 items-start">
      <Card>
        <CardHeader title="What we're unsure about" icon={<HelpCircle className="w-4 h-4" />} subtitle="Gaps, late data and contradictions that widen the confidence range." />
        {groups.length === 0 ? (
          <EmptyState compact icon={<CheckCircle2 className="w-5 h-5" />} title="No major uncertainty" description="No data gaps, contradictions or unresolved entities detected." />
        ) : (
          <div className="space-y-4">
            {groups.map(([code, list]) => (
              <div key={code} className="space-y-1.5">
                <div className="text-xs font-semibold text-amber-900">
                  {DOUBT_NAMES[code] || humanize(code)} <span className="font-normal text-slate-500">({list.length})</span>
                </div>
                <ul className="space-y-1.5">
                  {(open[code] ? list : list.slice(0, FIRST_SHOWN)).map((summary, i) => (
                    <li key={i} className="rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 text-xs text-amber-800">
                      {say(summary.replace(/^Conflicting evidence between /, "Between "))}
                    </li>
                  ))}
                </ul>
                {toggle(code, list.length, FIRST_SHOWN)}
              </div>
            ))}
          </div>
        )}
      </Card>
      <Card>
        <CardHeader title="Open questions" icon={<ListChecks className="w-4 h-4" />} subtitle="Answering these would narrow the range." />
        {ins.open_questions.length === 0 ? (
          <EmptyState compact title="No open questions" />
        ) : (
          <div className="space-y-2">
            <ul className="space-y-2">
              {shownQuestions.map((q, i) => (
                <li key={i} className="flex gap-2.5 text-xs text-slate-700">
                  <HelpCircle className="w-3.5 h-3.5 mt-px shrink-0 text-indigo-500" />
                  <span className="leading-relaxed">{say(q)}</span>
                </li>
              ))}
            </ul>
            {toggle("questions", ins.open_questions.length, FIRST_SHOWN * 2)}
          </div>
        )}
      </Card>
    </div>
  );
}
