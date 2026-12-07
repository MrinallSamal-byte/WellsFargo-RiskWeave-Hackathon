import React, { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQueries, useQuery } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, HelpCircle, TrendingUp, X, XCircle } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, getRole } from "../api/client";
import { StateBadge, stateMeta } from "../components/StateBadge";
import { ConfidenceRange, Drawer, EmptyState, EntityLink, ErrorState, HelpTip, LoadingState, PageHeader, fmtDate, fmtDay, humanize } from "../components/ui";
import { AXIS, ChartCard, GRID, HBars, SplitBar, TOOLTIP } from "../components/charts";
import { useSim } from "../components/sim";
import { comingUp, fmNamer, todaysPriorities, useRwConfig } from "../components/reasoning";
import { feedName, headline, nameOf, sourceName, useNames } from "../components/plain";
import type { Insight, TimelinePayload } from "../types/api";

/** One colour per line, in the order risks are listed. State is shown by the badge, not by the line colour. */
const LINE_COLORS = ["#B91C1C", "#1F4E7F", "#B45309", "#6D28D9", "#047857", "#0E7490", "#9D174D", "#4D7C0F"];
/** Sources stacked in the arrivals chart; the rest are summed as "Other". */
const STACK_COLORS = ["#1F4E7F", "#5A82AD", "#B45309", "#6D28D9", "#047857"];
const ACTIVE = new Set(["EMERGING", "NEEDS_INVESTIGATION", "NOVEL_CANDIDATE", "WATCH", "RESOLVING"]);
const STATE_ORDER: Record<string, number> = { EMERGING: 0, NEEDS_INVESTIGATION: 1, NOVEL_CANDIDATE: 2, WATCH: 3, RESOLVING: 4, CLOSED: 5, NONE: 6 };
const REVIEW_PARTS = [
  { key: "UNREVIEWED", label: "Not yet looked at", color: "#B91C1C" },
  { key: "ACKNOWLEDGED", label: "Acknowledged", color: "#5A82AD" },
  { key: "IN_INVESTIGATION", label: "Being investigated", color: "#B45309" },
  { key: "ESCALATED", label: "Escalated", color: "#6D28D9" },
  { key: "CONFIRMED", label: "Confirmed", color: "#1F4E7F" },
  { key: "DISMISSED", label: "Dismissed", color: "#94A3B8" },
];
const pct = (v: number) => `${Math.round(v * 100)}%`;

/** The landing screen: the overall picture in charts, each with one sentence that says what it shows today. */
export function DashboardPage() {
  const navigate = useNavigate();
  const sim = useSim();
  const names = useNames();
  const cfgQ = useRwConfig();
  const fmName = fmNamer(cfgQ.data);
  const role = getRole();
  const [pickedHyp, setPickedHyp] = useState<any | null>(null);
  const [guide, setGuide] = useState(() => localStorage.getItem("rw_guide_done") !== "1");
  const closeGuide = () => {
    localStorage.setItem("rw_guide_done", "1");
    setGuide(false);
  };

  const insightsQ = useQuery({ queryKey: ["insights"], queryFn: () => api.listInsights() });
  const hypsQ = useQuery({ queryKey: ["hypotheses"], queryFn: api.listHypotheses });
  const dhQ = useQuery({ queryKey: ["dataHealth"], queryFn: api.getDataHealth });
  const ctlQ = useQuery({ queryKey: ["controlsAssurance"], queryFn: api.getControlsAssurance });
  const anQ = useQuery({ queryKey: ["analytics"], queryFn: api.getAnalytics });
  const transQ = useQuery({
    queryKey: ["auditTransitions"],
    queryFn: () => api.listAudit({ event_type: "STATE_TRANSITION", limit: 15, latest: true, run: "current" }),
  });

  const insights = useMemo(
    () => [...(insightsQ.data?.items || [])].sort((a, b) => (STATE_ORDER[a.state] ?? 9) - (STATE_ORDER[b.state] ?? 9) || b.confidence.p_mid - a.confidence.p_mid),
    [insightsQ.data]
  );
  // Chart the risks that were raised at some point first (earliest first), then the rest by status.
  const charted = useMemo(
    () =>
      [...insights]
        .sort((a, b) => {
          const ra = a.timing.became_significant_at || "", rb = b.timing.became_significant_at || "";
          if (!!ra !== !!rb) return ra ? -1 : 1;
          return ra.localeCompare(rb);
        })
        .slice(0, LINE_COLORS.length),
    [insights]
  );
  const tlQs = useQueries({
    queries: charted.map((i) => ({ queryKey: ["timeline", i.insight_id, i.version], queryFn: () => api.getInsightTimeline(i.insight_id) })),
  });
  const timelines = tlQs.map((q) => q.data).filter(Boolean) as TimelinePayload[];

  const insightsByHyp = useMemo(() => new Map(insights.map((i) => [i.hypothesis_id, i])), [insights]);
  const risingWatch = useMemo(() => comingUp(insights), [insights]);
  const recentTransitions = useMemo(() => {
    const ALLOWED = new Set(["EMERGING", "NEEDS_INVESTIGATION", "NOVEL_CANDIDATE", "WATCH", "RESOLVING"]);
    return (transQ.data?.items || [])
      .filter((ev: any) => ALLOWED.has(ev.payload?.to_state))
      .slice(0, 6);
  }, [transQ.data]);

  if (insightsQ.isLoading) return <LoadingState label="Loading the overview…" />;
  if (insightsQ.isError) return <ErrorState error={insightsQ.error} onRetry={() => insightsQ.refetch()} />;

  const day = sim.timeline.day;
  const asAt = sim.timeline.lastFullDate;
  const waiting = todaysPriorities(insights, sim.sim?.now);
  const feeds: any[] = dhQ.data?.feeds || [];
  const badFeeds = feeds.filter((f) => f.status !== "HEALTHY");
  const controls: any[] = ctlQ.data?.controls || [];
  const weakControls = controls.filter((c) => c.last_result && c.last_result !== "Effective");
  const hyps: any[] = hypsQ.data?.items || [];
  const tracked = hyps.filter((h) => ACTIVE.has(h.state));
  const thresholds = timelines[0]?.thresholds || {};
  const emerge = Number(thresholds.emerge ?? 0.74);
  const watch = Number(thresholds.watch ?? 0.3);

  return (
    <div className="space-y-4">
      <PageHeader
        title="Dashboard"
        description={
          day === 0
            ? "The overall picture. Nothing has been replayed yet."
            : `The overall picture after ${day} of ${sim.timeline.totalDays} days (records to ${fmtDate(asAt)}): what needs a person, how risks are moving, and whether the data behind them can be trusted.`
        }
        actions={
          <>
            {!guide && (
              <button className="btn-ghost" onClick={() => setGuide(true)} aria-label="Show the three-step guide">
                <HelpCircle className="w-3.5 h-3.5" /> Guide
              </button>
            )}
            <Link to="/radar" className="btn-secondary">
              Open Risk Radar <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </>
        }
      />

      {guide && <FirstVisitGuide role={role} onClose={closeGuide} />}

      {day === 0 ? (
        <section className="card px-5 py-6">
          <EmptyState
            title="Charts fill in as the timeline replays"
            description={
              sim.canRun
                ? "Records arrive only on the day they would have in real life. Replay a few weeks to see risks build up."
                : "You are acting as a Viewer (read-only). Switch to Analyst, Reviewer or Admin in the sidebar to run the replay."
            }
            action={
              sim.canRun ? (
                <div className="flex gap-2 justify-center">
                  <button className="btn-accent" disabled={sim.busy} onClick={() => sim.step(7)}>
                    Advance 7 days
                  </button>
                  <button className="btn-secondary" disabled={sim.busy} onClick={sim.runToEnd}>
                    Jump to end
                  </button>
                </div>
              ) : undefined
            }
          />
        </section>
      ) : (
        <>
          <Headline waiting={waiting.length} oldest={Math.max(0, ...waiting.map((p) => p.daysOpen ?? 0))} insights={insights} badFeeds={badFeeds.length} feeds={feeds.length} role={role} names={names} />

          <div className="grid xl:grid-cols-[1.6fr_1fr] gap-4">
            <ChartCard title="How confidence built up for each raised risk" takeaway={confidenceTakeaway(insights, names)}>
              <ConfidenceLines insights={charted} timelines={tlQs.map((q) => q.data)} emerge={emerge} watch={watch} names={names} />
            </ChartCard>

            <ChartCard
              title={
                <span className="inline-flex items-center gap-1.5">
                  Where every tracked risk stands today
                  <HelpTip
                    term="Confidence vs. Safety checks"
                    text="Confidence is how strongly the signals align. Even above the red line, a risk only becomes Emerging when all 6 safety checks (G1–G6) pass. Click any bar to inspect."
                  />
                </span>
              }
              takeaway={
                tracked.length
                  ? `${tracked.length} of ${hyps.length} candidate risks are above the quiet level. Click any bar to open or inspect why it is or isn't raised.`
                  : "Every candidate risk is quiet today."
              }
              actions={<Link to="/oversight" className="text-xs font-semibold text-indigo-700 hover:underline whitespace-nowrap">Thresholds →</Link>}
            >
              <HBars
                labelWidth={190}
                max={1}
                format={pct}
                marker={{ value: emerge, label: `Emergence line ${pct(emerge)}` }}
                items={[...hyps]
                  .sort((a, b) => Number(b.p_mid) - Number(a.p_mid))
                  .slice(0, 8)
                  .map((h) => {
                    const where = (h.scope_entities || []).find((e: string) => e.startsWith("APP-")) || (h.scope_entities || [])[0];
                    const ins = insightsByHyp.get(h.hypothesis_id);
                    const what = ins ? headline(ins, names).title : fmName(h.failure_mode_id);
                    return {
                      key: h.hypothesis_id,
                      label: `${what}${where && !String(h.failure_mode_id).startsWith("NOVEL") ? ` · ${names.get(where) || where}` : ""}`,
                      value: Number(h.p_mid),
                      color: stateMeta(h.state).color,
                      title: `${what}: ${stateMeta(h.state).label}, ${pct(Number(h.p_mid))} likely (${ins ? "open review" : "inspect details"})`,
                      onClick: () => (ins ? navigate(`/insights/${ins.insight_id}`) : setPickedHyp(h)),
                    };
                  })}
              />
              <p className="mt-2 text-[11px] text-slate-500">Bar colour is the current status. Grey means quiet.</p>
            </ChartCard>
          </div>

          <div className="grid xl:grid-cols-[1.6fr_1fr] gap-4">
            <ChartCard title="Records arriving each day, by source" takeaway={arrivalsTakeaway(anQ.data?.signals?.by_day || [])}>
              <Arrivals byDay={anQ.data?.signals?.by_day || []} marks={insights.filter((i) => i.timing.became_significant_at).map((i) => ({ date: String(i.timing.became_significant_at).slice(0, 10), label: headline(i, names).title }))} />
            </ChartCard>

            <ChartCard
              title="Who has looked at what"
              takeaway={
                waiting.length
                  ? `${waiting.length} raised risk${waiting.length > 1 ? "s are" : " is"} waiting for a person. The system only recommends; people confirm or dismiss.`
                  : "Nothing raised is waiting for a decision."
              }
            >
              <SplitBar parts={REVIEW_PARTS.map((p) => ({ ...p, value: insights.filter((i) => i.review_status === p.key).length }))} />
              <ul className="mt-3 divide-y divide-slate-100 border-t border-slate-100">
                {waiting.slice(0, 4).map((p) => (
                  <li key={p.ins.insight_id}>
                    <Link to={`/insights/${p.ins.insight_id}`} className="flex items-center gap-2 py-2 text-xs hover:bg-slate-50 -mx-1 px-1">
                      <StateBadge state={p.ins.state} size="sm" />
                      <span className="flex-1 truncate font-medium text-slate-900">{headline(p.ins, names).title}</span>
                      <span className="text-slate-500 tabular-nums">{p.daysOpen != null ? `open ${p.daysOpen}d` : ""}</span>
                      <ArrowRight className="w-3.5 h-3.5 text-slate-500" />
                    </Link>
                  </li>
                ))}
              </ul>
            </ChartCard>
          </div>

          {(recentTransitions.length > 0 || risingWatch.length > 0) && (
            <div className="grid lg:grid-cols-2 gap-4">
              <ChartCard
                title="What changed recently"
                takeaway="Latest status transitions in this replay, newest first."
                actions={<Link to="/audit" className="text-xs font-semibold text-indigo-700 hover:underline">Full audit →</Link>}
              >
                {recentTransitions.length === 0 ? (
                  <EmptyState compact title="No status transitions yet" />
                ) : (
                  <ul className="divide-y divide-slate-100 text-xs">
                    {recentTransitions.map((ev: any) => {
                      const ins = insightsByHyp.get(ev.object_id);
                      const label = ins ? headline(ins, names).title : fmName(ev.payload?.failure_mode_id || ev.object_id);
                      const content = (
                        <div className="flex flex-wrap items-center gap-2 py-2">
                          <span className="font-mono text-[11px] text-slate-500 w-14 shrink-0">{fmtDay(ev.sim_time)}</span>
                          <StateBadge state={ev.payload?.to_state} size="sm" />
                          <span className="flex-1 min-w-[140px] truncate font-medium text-slate-900">{label}</span>
                          {ev.payload?.p_mid != null && <span className="font-mono text-[11px] text-slate-500 tabular-nums">{pct(Number(ev.payload.p_mid))}</span>}
                        </div>
                      );
                      return (
                        <li key={ev.seq}>
                          {ins ? (
                            <Link to={`/insights/${ins.insight_id}`} className="block hover:bg-slate-50 -mx-1 px-1 rounded">
                              {content}
                            </Link>
                          ) : (
                            content
                          )}
                        </li>
                      );
                    })}
                  </ul>
                )}
              </ChartCard>

              <ChartCard
                title={
                  <span className="inline-flex items-center gap-1.5">
                    <TrendingUp className="w-3.5 h-3.5 text-slate-500" />
                    Watch items trending up
                  </span>
                }
                takeaway="Early risks projected to reach the emergence line if the current pace keeps up (advice only)."
              >
                {risingWatch.length === 0 ? (
                  <EmptyState compact title="No rising watch items" description="Watch items with a clear upward trend appear here before crossing." />
                ) : (
                  <ul className="divide-y divide-slate-100 text-xs">
                    {risingWatch.slice(0, 4).map((ins) => (
                      <li key={ins.insight_id}>
                        <Link to={`/insights/${ins.insight_id}`} className="flex items-center gap-2 py-2 hover:bg-slate-50 -mx-1 px-1 rounded">
                          <StateBadge state={ins.state} size="sm" />
                          <div className="flex-1 min-w-0">
                            <div className="font-medium text-slate-900 truncate">{headline(ins, names).title}</div>
                            <div className="text-[11px] text-slate-500 truncate">{headline(ins, names).where}</div>
                          </div>
                          <span className="chip bg-blue-50 text-blue-700 border-blue-200 shrink-0">{ins.trajectory?.eta_label}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </ChartCard>
            </div>
          )}

          <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
            <ChartCard
              title={
                <span className="inline-flex items-center gap-1.5">
                  Can the data be trusted?
                  <HelpTip
                    term="Data trust & uncertainty"
                    text="A silent or late feed never counts as 'all clear'. Instead, it widens the pessimistic-to-optimistic confidence range on affected risks."
                  />
                </span>
              }
              takeaway={badFeeds.length ? `${badFeeds.length} of ${feeds.length} feeds are late, silent or unusual. Gaps widen the uncertainty; they never count as “all clear”.` : `All ${feeds.length} feeds are arriving as usual.`}
              actions={<Link to="/data-health" className="text-xs font-semibold text-rw-accent hover:underline whitespace-nowrap">Data Health →</Link>}
            >
              <SplitBar
                parts={[
                  { key: "HEALTHY", label: "Healthy", value: feeds.filter((f) => f.status === "HEALTHY").length, color: "#047857" },
                  { key: "DEGRADED", label: "Unusual", value: feeds.filter((f) => f.status === "DEGRADED").length, color: "#B45309" },
                  { key: "SILENT", label: "Silent", value: feeds.filter((f) => f.status === "SILENT").length, color: "#B91C1C" },
                ]}
              />
              {badFeeds.length > 0 && (
                <p className="mt-2 text-[11px] text-slate-500">
                  Check: {badFeeds.slice(0, 4).map((f) => feedName(f.feed)).join(", ")}
                  {badFeeds.length > 4 ? ` and ${badFeeds.length - 4} more` : ""}.
                </p>
              )}
            </ChartCard>

            <ChartCard
              title="Are the controls working?"
              takeaway={controls.length ? `${weakControls.length} of ${controls.length} controls did not pass their last test or were never tested.` : "No controls loaded."}
              actions={<Link to="/controls" className="text-xs font-semibold text-indigo-700 hover:underline whitespace-nowrap">Controls →</Link>}
            >
              <SplitBar
                parts={[
                  { key: "eff", label: "Effective", value: controls.filter((c) => c.last_result === "Effective").length, color: "#047857" },
                  { key: "partly", label: "Partly", value: controls.filter((c) => /partial/i.test(c.last_result || "")).length, color: "#B45309" },
                  { key: "fail", label: "Failed", value: controls.filter((c) => /ineffective|fail/i.test(c.last_result || "")).length, color: "#B91C1C" },
                  { key: "none", label: "Not tested", value: controls.filter((c) => !c.last_result).length, color: "#94A3B8" },
                ]}
              />
            </ChartCard>

            <ChartCard title="Systems mentioned most" takeaway="Counts every record that names the system, since day 1. Click a bar for Entity 360." className="md:col-span-2 xl:col-span-1">
              <HBars
                labelWidth={150}
                items={(anQ.data?.signals?.top_entities || []).slice(0, 6).map((e: any) => ({
                  key: e.key,
                  label: names.get(e.key) || e.label || e.key,
                  value: e.count,
                  onClick: () => navigate(`/entities/${encodeURIComponent(e.key)}`),
                }))}
              />
            </ChartCard>
          </div>
        </>
      )}

      <Drawer
        open={Boolean(pickedHyp)}
        onClose={() => setPickedHyp(null)}
        title={pickedHyp ? fmName(pickedHyp.failure_mode_id) : ""}
        subtitle={pickedHyp ? `Hypothesis ${pickedHyp.hypothesis_id} · Below alert threshold` : ""}
      >
        {pickedHyp && (
          <div className="space-y-4 text-xs">
            <div className="flex items-center justify-between">
              <StateBadge state={pickedHyp.state} />
              <span className="font-mono text-slate-600">{(pickedHyp.evidence_ids || []).length} records linked</span>
            </div>
            <ConfidenceRange mid={Number(pickedHyp.p_mid)} low={Number(pickedHyp.p_pess)} high={Number(pickedHyp.p_opt)} color={stateMeta(pickedHyp.state).color} />
            <div>
              <div className="label">Scope entities</div>
              <div className="flex flex-wrap gap-1.5">
                {(pickedHyp.scope_entities || []).map((eid: string) => (
                  <EntityLink key={eid} id={eid} label={nameOf(eid, names)} />
                ))}
              </div>
            </div>
            <div>
              <div className="label">Safety checks (G1–G6)</div>
              <ul className="space-y-1">
                {Object.entries(pickedHyp.gates || {}).map(([g, ok]) => (
                  <li key={g} className="flex items-center gap-2 text-slate-700">
                    {ok ? <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" /> : <XCircle className="w-3.5 h-3.5 text-amber-600" />}
                    <span className="font-mono text-[11px]">{g}</span>
                    <span>{ok ? "Pass" : "Not yet met"}</span>
                  </li>
                ))}
              </ul>
              {(pickedHyp.gate_reasons || []).length > 0 && (
                <ul className="mt-2 list-disc pl-4 text-[11px] text-amber-800 space-y-0.5">
                  {pickedHyp.gate_reasons.map((r: string) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              )}
            </div>
            <div>
              <div className="label">Factor contributions</div>
              <ul className="divide-y divide-slate-100">
                {(pickedHyp.contributions || []).map((c: any) => (
                  <li key={c.feature} className="py-1 flex justify-between">
                    <span className="text-slate-600">{humanize(String(c.feature).replace(/^f_/, ""))}</span>
                    <span className={`font-mono ${Number(c.contribution) >= 0 ? "text-emerald-700" : "text-rose-700"}`}>
                      {Number(c.contribution) >= 0 ? "+" : ""}
                      {Number(c.contribution).toFixed(2)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </Drawer>
    </div>
  );
}

/** Three things a first-time visitor needs, shown once and reopened from the Guide button. */
function FirstVisitGuide({ role, onClose }: { role: string; onClose: () => void }) {
  const steps = [
    {
      title: "Move time forward",
      text:
        role === "viewer"
          ? "The timeline at the top shows how far the replay has got. Viewers can read everything but cannot move it."
          : "Use Play, 1d, 7d or End at the top. Records arrive on the day they would have been known, never earlier.",
    },
    {
      title: "Watch risks build up",
      text: "Each line is one risk's confidence, day by day. A risk is raised only when it passes the red line and all six safety checks hold.",
    },
    {
      title: "Review and decide",
      text: "Open a raised risk to see the evidence for and against it. The system recommends; a person acknowledges, escalates, confirms or dismisses.",
    },
  ];
  return (
    <section className="card px-5 py-4" aria-label="Getting started">
      <div className="flex items-start justify-between gap-3">
        <h2 className="text-sm font-semibold text-slate-900">New here? Three things to know</h2>
        <button className="btn-ghost btn-icon !p-1" onClick={onClose} aria-label="Close the guide">
          <X className="w-4 h-4" />
        </button>
      </div>
      <ol className="grid md:grid-cols-3 gap-4 mt-3">
        {steps.map((st, i) => (
          <li key={st.title} className="border-t-2 border-slate-800 pt-2">
            <div className="text-xs font-semibold text-slate-900">
              {i + 1}. {st.title}
            </div>
            <p className="text-xs text-slate-600 mt-1 leading-relaxed">{st.text}</p>
          </li>
        ))}
      </ol>
      <div className="mt-3 flex flex-wrap items-center gap-3 text-xs">
        <button className="btn-accent" onClick={onClose}>
          Got it
        </button>
        <Link to="/about" className="font-semibold text-indigo-700 hover:underline">
          How it works in more detail
        </Link>
      </div>
    </section>
  );
}

/** One plain sentence at the top: the thing to do first, then context. */
function Headline({
  waiting,
  oldest,
  insights,
  badFeeds,
  feeds,
  role,
  names,
}: {
  waiting: number;
  oldest: number;
  insights: Insight[];
  badFeeds: number;
  feeds: number;
  role: string;
  names: Map<string, string>;
}) {
  const top = insights.find((i) => i.state === "EMERGING") || insights.find((i) => i.state === "NEEDS_INVESTIGATION") || insights[0];
  const figures: { label: string; value: number; tone?: string; to: string }[] = [
    { label: "Waiting for a decision", value: waiting, tone: waiting ? "text-red-700" : undefined, to: "/radar" },
    { label: "Emerging", value: insights.filter((i) => i.state === "EMERGING").length, to: "/radar?status=EMERGING" },
    { label: "Needs investigation", value: insights.filter((i) => i.state === "NEEDS_INVESTIGATION").length, to: "/radar?status=NEEDS_INVESTIGATION" },
    { label: "Novel patterns", value: insights.filter((i) => i.state === "NOVEL_CANDIDATE").length, to: "/radar?status=NOVEL_CANDIDATE" },
    { label: "Feeds with gaps", value: badFeeds, tone: badFeeds ? "text-amber-700" : undefined, to: "/data-health" },
  ];
  return (
    <section className="card">
      <div className="px-5 py-4 border-b border-slate-200 flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="flex-1 min-w-[260px] text-sm text-slate-800 leading-relaxed">
          {top ? (
            <>
              <b className="text-slate-900">{headline(top, names).title}</b> is {stateMeta(top.state).label.toLowerCase()} at {pct(top.confidence.p_mid)} confidence
              {top.timing.became_significant_at ? <> (raised on {fmtDate(top.timing.became_significant_at)})</> : null}.{" "}
              {waiting ? <>{waiting} raised risk{waiting > 1 ? "s are" : " is"} waiting for a person{oldest ? <>; the oldest has been open {oldest} days</> : null}.</> : <>Nothing is waiting for a decision.</>}{" "}
              {badFeeds ? <>{badFeeds} of {feeds} data feeds have gaps.</> : null}
            </>
          ) : (
            <>No risk has been raised so far. {badFeeds ? <>{badFeeds} of {feeds} data feeds have gaps.</> : null}</>
          )}
        </p>
        {top && (
          <Link to={`/insights/${top.insight_id}`} className="btn-accent">
            {role === "viewer" ? "Read this risk" : "Review this risk"} <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        )}
      </div>
      <dl className="grid grid-cols-2 sm:grid-cols-5 gap-px bg-slate-200 [&>*]:bg-white [&>*:last-child]:col-span-2 sm:[&>*:last-child]:col-span-1">
        {figures.map((f) => (
          <Link key={f.label} to={f.to} className="px-5 py-3 hover:bg-slate-50">
            <dt className="text-[11px] text-slate-500">{f.label}</dt>
            <dd className={`text-2xl font-semibold tabular-nums mt-0.5 ${f.value === 0 ? "text-slate-500" : f.tone || "text-slate-900"}`}>{f.value}</dd>
          </Link>
        ))}
      </dl>
    </section>
  );
}

function confidenceTakeaway(insights: Insight[], names: Map<string, string>): string {
  if (!insights.length) return "No risk has gathered enough evidence to be raised yet.";
  const raised = insights
    .filter((i) => i.timing.became_significant_at)
    .sort((a, b) => String(a.timing.became_significant_at).localeCompare(String(b.timing.became_significant_at)));
  const list = raised
    .slice(0, 3)
    .map((i) => `${headline(i, names).title} (${fmtDay(i.timing.became_significant_at)})`)
    .join(", ");
  const lead = raised.length ? `Raised so far: ${list}${raised.length > 3 ? ` and ${raised.length - 3} more` : ""}.` : "Nothing has crossed a line yet.";
  return `${lead} Each line is one risk, day by day; the dashed lines are the watch and emergence levels.`;
}

function ConfidenceLines({
  insights,
  timelines,
  emerge,
  watch,
  names,
}: {
  insights: Insight[];
  timelines: (TimelinePayload | undefined)[];
  emerge: number;
  watch: number;
  names: Map<string, string>;
}) {
  const data = useMemo(() => {
    const byDate = new Map<string, Record<string, number | string>>();
    timelines.forEach((tl, idx) => {
      for (const pt of tl?.score_curve || []) {
        const d = pt.tick.slice(0, 10);
        const row = byDate.get(d) || { date: d };
        row[`r${idx}`] = Math.round(pt.p_mid * 1000) / 10;
        byDate.set(d, row);
      }
    });
    return [...byDate.values()].sort((a, b) => String(a.date).localeCompare(String(b.date)));
  }, [timelines]);

  if (!insights.length) return <EmptyState compact title="No raised risks yet" description="Lines appear once a risk reaches the watch level." />;
  if (!data.length) return <LoadingState label="Loading each risk's history…" rows={3} />;
  return (
    <div style={{ height: 260 }}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="date" tick={AXIS} tickFormatter={(d: string) => fmtDay(d)} minTickGap={28} tickLine={false} />
          <YAxis tick={AXIS} domain={[0, 100]} ticks={[0, 25, 50, 75, 100]} tickFormatter={(v) => `${v}%`} tickLine={false} axisLine={false} />
          <Tooltip contentStyle={TOOLTIP} formatter={(v: number, name: string) => [`${v}%`, name]} />
          <ReferenceLine y={emerge * 100} stroke="#B91C1C" strokeDasharray="4 3" label={{ value: "Emergence", position: "insideTopLeft", fontSize: 10, fill: "#B91C1C" }} />
          <ReferenceLine y={watch * 100} stroke="#64748B" strokeDasharray="4 3" label={{ value: "Watch", position: "insideTopLeft", fontSize: 10, fill: "#64748B" }} />
          {insights.map((ins, idx) => (
            <Line
              key={ins.insight_id}
              type="monotone"
              dataKey={`r${idx}`}
              name={`${headline(ins, names).title} (${stateMeta(ins.state).label})`}
              stroke={LINE_COLORS[idx]}
              strokeWidth={2}
              dot={false}
              connectNulls
              isAnimationActive={false}
            />
          ))}
          <Legend iconType="plainline" wrapperStyle={{ fontSize: 11, paddingTop: 4 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function arrivalsTakeaway(byDay: { date: string; total: number }[]): string {
  if (byDay.length < 8) return "Records arrive on the day they become known, not the day they happened.";
  const last7 = byDay.slice(-7).reduce((s, d) => s + d.total, 0) / 7;
  const before = byDay.slice(0, -7);
  const base = before.reduce((s, d) => s + d.total, 0) / Math.max(1, before.length);
  const change = base ? Math.round(((last7 - base) / base) * 100) : 0;
  const trend = Math.abs(change) < 10 ? "about the same as" : change > 0 ? `${change}% more than` : `${-change}% fewer than`;
  return `The last 7 days averaged ${Math.round(last7)} records a day, ${trend} the ${Math.round(base)} a day before. Red lines mark the day a risk was raised.`;
}

function Arrivals({ byDay, marks }: { byDay: { date: string; total: number; by_source: Record<string, number> }[]; marks: { date: string; label: string }[] }) {
  const { data, keys } = useMemo(() => {
    const totals = new Map<string, number>();
    for (const d of byDay) for (const [k, v] of Object.entries(d.by_source || {})) totals.set(k, (totals.get(k) || 0) + v);
    const top = [...totals.entries()].sort((a, b) => b[1] - a[1]).slice(0, STACK_COLORS.length).map(([k]) => k);
    const rows = byDay.map((d) => {
      const row: Record<string, number | string> = { date: d.date };
      let other = d.total;
      for (const k of top) {
        row[k] = d.by_source?.[k] || 0;
        other -= Number(row[k]);
      }
      row.OTHER = Math.max(0, other);
      return row;
    });
    return { data: rows, keys: top };
  }, [byDay]);

  if (!data.length) return <EmptyState compact title="No records yet" />;
  return (
    <div style={{ height: 240 }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 8, left: -16, bottom: 0 }} barCategoryGap={1}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="date" tick={AXIS} tickFormatter={(d: string) => fmtDay(d)} minTickGap={28} tickLine={false} />
          <YAxis tick={AXIS} allowDecimals={false} tickLine={false} axisLine={false} />
          <Tooltip contentStyle={TOOLTIP} cursor={{ fill: "#F1F5F9" }} />
          {keys.map((k, i) => (
            <Bar key={k} dataKey={k} stackId="s" name={sourceName(k)} fill={STACK_COLORS[i]} isAnimationActive={false} />
          ))}
          <Bar dataKey="OTHER" stackId="s" name="Other sources" fill="#CBD5E1" isAnimationActive={false} />
          {marks.map((m) => (
            <ReferenceLine key={m.label + m.date} x={m.date} stroke="#B91C1C" strokeDasharray="3 3" />
          ))}
          <Legend iconType="square" wrapperStyle={{ fontSize: 11, paddingTop: 4 }} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
