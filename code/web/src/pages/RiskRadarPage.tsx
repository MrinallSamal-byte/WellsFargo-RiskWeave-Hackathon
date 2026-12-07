import React, { useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, ChevronDown, ChevronRight, Copy, FastForward, FileText, Printer, Search, SkipForward, XCircle } from "lucide-react";
import { api } from "../api/client";
import { ReviewBadge, StateBadge, stateMeta } from "../components/StateBadge";
import { PortfolioMatrixCard } from "../components/PortfolioMatrix";
import {
  Card,
  ConfidenceRange,
  Drawer,
  EmptyState,
  EntityLink,
  ErrorState,
  HelpTip,
  LoadingState,
  PageHeader,
  Segmented,
  StarButton,
  activateRow,
  fmtDate,
  humanize,
  stripCitations,
  useWatchlist,
} from "../components/ui";
import { useToast } from "../components/toast";
import { useSim } from "../components/sim";
import { comingUp, fmNamer, planFor, slaFor, todaysPriorities, whyNowOneLiner, useRwConfig } from "../components/reasoning";
import { HypothesisBasis } from "../components/HypothesisBasis";
import { STATE_PLAIN, feedName, headline, nameOf, plainReason, useNames } from "../components/plain";
import { ActivityBars } from "../components/visuals";
import { RATING, RiskMatrix, forecastShort, useOutlook } from "../components/outlook";
import type { HypothesisState, Insight } from "../types/api";

const STATE_ORDER: Record<string, number> = { EMERGING: 0, NEEDS_INVESTIGATION: 1, NOVEL_CANDIDATE: 2, WATCH: 3, RESOLVING: 4, CLOSED: 5, NONE: 6 };
const FILTERS = ["ALL", "EMERGING", "NEEDS_INVESTIGATION", "NOVEL_CANDIDATE", "WATCH", "RESOLVING"] as const;
type Filter = (typeof FILTERS)[number];
type TriageMode = "all" | "waiting" | "overdue" | "starred";
type SortKey = "priority" | "score" | "confidence" | "recent";
const NEEDS_DECISION = new Set(["EMERGING", "NEEDS_INVESTIGATION", "NOVEL_CANDIDATE"]);
const OPEN_REVIEW = new Set(["UNREVIEWED", "ACKNOWLEDGED", "IN_INVESTIGATION"]);

export function RiskRadarPage() {
  const sim = useSim();
  const names = useNames();
  const { byInsight } = useOutlook();
  const cfgQ = useRwConfig();
  const { isStarred } = useWatchlist();
  const [briefingOpen, setBriefingOpen] = useState(false);
  const [pickedHyp, setPickedHyp] = useState<any | null>(null);
  // Status, search and sort live in the address, so Back from a risk returns to the same view and links can be shared.
  const [params, setParams] = useSearchParams();
  const setParam = (k: string, v: string, dflt: string) =>
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        if (v && v !== dflt) n.set(k, v);
        else n.delete(k);
        return n;
      },
      { replace: true }
    );
  const stateFilter = ((FILTERS as readonly string[]).includes(params.get("status") || "") ? params.get("status") : "ALL") as Filter;
  const setStateFilter = (f: Filter) => setParam("status", f, "ALL");
  const triage = (["all", "waiting", "overdue", "starred"].includes(params.get("triage") || "") ? params.get("triage") : "all") as TriageMode;
  const setTriage = (v: TriageMode) => setParam("triage", v, "all");
  const search = params.get("q") || "";
  const setSearch = (v: string) => setParam("q", v, "");
  const sort = (["priority", "score", "confidence", "recent"].includes(params.get("sort") || "") ? params.get("sort") : "priority") as SortKey;
  const setSort = (v: SortKey) => setParam("sort", v, "priority");
  const [showHyps, setShowHyps] = useState(false);

  const insightsQ = useQuery({ queryKey: ["insights"], queryFn: () => api.listInsights() });
  const hypsQ = useQuery({ queryKey: ["hypotheses"], queryFn: api.listHypotheses });
  const metaQ = useQuery({ queryKey: ["meta"], queryFn: api.meta });
  const dhQ = useQuery({ queryKey: ["dataHealth"], queryFn: api.getDataHealth });

  const insights = insightsQ.data?.items || [];
  const hyps = hypsQ.data?.items || [];
  const unhealthyFeeds: any[] = (dhQ.data?.feeds || []).filter((f: any) => f.status !== "HEALTHY");
  const waiting = todaysPriorities(insights, sim.sim?.now).length;

  const counts = useMemo(() => {
    const map: Record<string, number> = { ALL: insights.length };
    for (const i of insights) map[i.state] = (map[i.state] || 0) + 1;
    return map;
  }, [insights]);

  /** Register order: this numbering is shared with the risk map. */
  const ordered = useMemo(() => {
    const score = (i: Insight) => byInsight.get(i.insight_id)?.score ?? -1;
    return [...insights].sort((a, b) => {
      if (sort === "score") return score(b) - score(a);
      if (sort === "confidence") return b.confidence.p_mid - a.confidence.p_mid;
      if (sort === "recent") return (b.timing.as_of || "").localeCompare(a.timing.as_of || "");
      return (STATE_ORDER[a.state] ?? 9) - (STATE_ORDER[b.state] ?? 9) || score(b) - score(a) || b.confidence.p_mid - a.confidence.p_mid;
    });
  }, [insights, byInsight, sort]);

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return ordered
      .map((ins, n) => ({ ins, ref: n + 1 }))
      .filter(({ ins }) => {
        if (stateFilter !== "ALL" && ins.state !== stateFilter) return false;
        if (triage === "waiting" && !(NEEDS_DECISION.has(ins.state) && OPEN_REVIEW.has(ins.review_status))) return false;
        if (triage === "overdue" && !actionDue(ins, slaFor(cfgQ.data, ins.state), sim.sim?.now).late) return false;
        if (triage === "starred" && !isStarred(ins.insight_id)) return false;
        if (!q) return true;
        const head = headline(ins, names);
        return (
          `${head.title} ${head.where} ${ins.title} ${ins.insight_id} ${ins.failure_mode?.id || ""}`.toLowerCase().includes(q) ||
          ins.affected_entities.some((e) => `${e.id} ${e.name}`.toLowerCase().includes(q))
        );
      });
  }, [ordered, stateFilter, triage, search, names, cfgQ.data, sim.sim?.now, isStarred]);

  const triageCounts = useMemo(
    () => ({
      waiting: insights.filter((i) => NEEDS_DECISION.has(i.state) && OPEN_REVIEW.has(i.review_status)).length,
      overdue: insights.filter((i) => actionDue(i, slaFor(cfgQ.data, i.state), sim.sim?.now).late).length,
      starred: insights.filter((i) => isStarred(i.insight_id)).length,
    }),
    [insights, cfgQ.data, sim.sim?.now, isStarred]
  );

  const insightByHyp = useMemo(() => new Map(insights.map((i) => [i.hypothesis_id, i.insight_id])), [insights]);
  const fmDesc = useMemo(() => new Map<string, any>((cfgQ.data?.taxonomy?.failure_modes || []).map((f: any) => [f.id, f])), [cfgQ.data]);
  const fmName = fmNamer(cfgQ.data);
  const notStarted = sim.timeline.day === 0 && !insightsQ.isLoading && insights.length === 0;

  return (
    <div className="space-y-4">
      <PageHeader
        title="Risk Radar"
        description={`Position as at ${fmtDate(sim.sim?.now)}. Risks that build up across many records, ranked for review.`}
        actions={
          <>
            {!notStarted && (
              <button type="button" onClick={() => setBriefingOpen(true)} className="btn-secondary">
                <FileText className="w-3.5 h-3.5" /> Committee briefing
              </button>
            )}
            <Link to="/about" className="btn-secondary">
              Method
            </Link>
            <Link to="/graph" className="btn-secondary">
              Knowledge graph
            </Link>
          </>
        }
      />

      {notStarted && <GettingStarted sim={sim} />}

      {!notStarted && (
        <dl className="card grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-px !bg-slate-200 overflow-hidden [&>*]:bg-white">
          <Figure label="Awaiting a decision" value={waiting} emphasis={waiting > 0} />
          <Figure label="Emerging" value={counts.EMERGING || 0} color={stateMeta("EMERGING").color} onClick={() => setStateFilter("EMERGING")} />
          <Figure label="Needs investigation" value={counts.NEEDS_INVESTIGATION || 0} color={stateMeta("NEEDS_INVESTIGATION").color} onClick={() => setStateFilter("NEEDS_INVESTIGATION")} />
          <Figure label="Novel patterns" value={counts.NOVEL_CANDIDATE || 0} color={stateMeta("NOVEL_CANDIDATE").color} onClick={() => setStateFilter("NOVEL_CANDIDATE")} />
          <Figure label="On watch" value={counts.WATCH || 0} color={stateMeta("WATCH").color} onClick={() => setStateFilter("WATCH")} />
          <Figure label="Records received" value={metaQ.data?.counts?.signals?.toLocaleString?.() ?? "—"} />
        </dl>
      )}

      {unhealthyFeeds.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-l-4 border-amber-500 bg-white border-y border-r border-y-slate-200 border-r-slate-200 px-3 py-2 text-xs text-slate-700">
          <b className="text-slate-900">Data gaps:</b>
          <span className="flex-1 min-w-[220px]">
            {unhealthyFeeds.length} feed{unhealthyFeeds.length > 1 ? "s" : ""} late or silent ({unhealthyFeeds.map((f) => feedName(f.feed)).join(", ")}). Treated as uncertainty, not as “all clear”.
          </span>
          <Link to="/data-health" className="font-semibold text-rw-accent hover:underline">
            View feeds
          </Link>
        </div>
      )}

      {!notStarted && (
        <PortfolioMatrixCard
          onSelectHypothesis={(hid) => {
            const h = hyps.find((x: any) => x.hypothesis_id === hid);
            if (h) setPickedHyp(h);
          }}
        />
      )}

      <section className="card" aria-label="Risk register">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b border-slate-200">
          <h2 className="section-title">Risk register</h2>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative w-56">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search risk or system" aria-label="Search the register" className="input pl-8" />
            </div>
            <select aria-label="Sort the register" value={sort} onChange={(e) => setSort(e.target.value as SortKey)} className="select !w-auto">
              <option value="priority">Sort by priority</option>
              <option value="score">Sort by risk score</option>
              <option value="confidence">Sort by confidence</option>
              <option value="recent">Sort by last change</option>
            </select>
          </div>
        </div>
        <div className="px-4 py-2 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
          <Segmented<Filter>
            value={stateFilter}
            onChange={setStateFilter}
            options={FILTERS.map((f) => ({ key: f, label: f === "ALL" ? "All" : stateMeta(f).label, count: counts[f] || 0 }))}
          />
          <div className="flex flex-wrap items-center gap-1 text-xs">
            {(
              [
                ["waiting", "Needs review", triageCounts.waiting],
                ["overdue", "Overdue SLA", triageCounts.overdue],
                ["starred", "Watchlist ★", triageCounts.starred],
              ] as [TriageMode, string, number][]
            ).map(([key, label, cnt]) => {
              const active = triage === key;
              return (
                <button
                  key={key}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setTriage(active ? "all" : key)}
                  className={`rounded-md border px-2.5 py-1 text-[11px] font-medium transition-colors ${
                    active ? "bg-rw-accent text-white border-rw-accent" : "bg-slate-50 text-slate-600 border-slate-200 hover:border-slate-300 hover:text-slate-900"
                  }`}
                >
                  {label} {cnt > 0 ? <span className={`ml-0.5 tabular-nums ${active ? "text-white/80" : "text-slate-500"}`}>({cnt})</span> : ""}
                </button>
              );
            })}
          </div>
        </div>

        {insightsQ.isLoading ? (
          <div className="p-4">
            <LoadingState label="Loading the register…" rows={5} />
          </div>
        ) : insightsQ.isError ? (
          <div className="p-4">
            <ErrorState error={insightsQ.error} onRetry={() => insightsQ.refetch()} />
          </div>
        ) : rows.length === 0 ? (
          <EmptyState
            title={insights.length === 0 ? "No risks raised at this point in the timeline" : "Nothing matches this filter"}
            description={insights.length === 0 ? "Advance the timeline and weak signals will accumulate." : "Clear the search or choose another status."}
            action={
              insights.length === 0 ? (
                <div className="flex gap-2">
                  <button className="btn-secondary" disabled={sim.busy || !sim.canRun} onClick={() => sim.step(7)}>
                    <SkipForward className="w-3.5 h-3.5" /> Advance 7 days
                  </button>
                  <button className="btn-accent" disabled={sim.busy || !sim.canRun} onClick={sim.runToEnd}>
                    <FastForward className="w-3.5 h-3.5" /> Run to end
                  </button>
                </div>
              ) : (
                  <button
                    className="btn-secondary"
                    onClick={() => {
                      setSearch("");
                      setStateFilter("ALL");
                      setTriage("all");
                    }}
                  >
                    Clear filters
                  </button>
              )
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="data-table min-w-[940px]">
              <thead>
                <tr>
                  <th className="w-14">#</th>
                  <th>Risk</th>
                  <th>Status</th>
                  <th>
                    <span className="inline-flex items-center gap-1">
                      Risk score
                      <HelpTip term="Risk score (0–100)" text="Advice only: likelihood × impact, adjusted when controls work. Helps prioritise triage; it never changes the status." />
                    </span>
                  </th>
                  <th className="w-28">
                    <span className="inline-flex items-center gap-1">
                      Confidence
                      <HelpTip term="Detection confidence" text="How sure the engine is that this risk is developing, with pessimistic–optimistic bounds. This is what drives the status." />
                    </span>
                  </th>
                  <th className="w-32">Records per day</th>
                  <th title="Where the likelihood is heading over the next 7 days, from this risk's own history">Likelihood in 7 days</th>
                  <th>Owner and action</th>
                  <th className="w-8" aria-label="Details" />
                </tr>
              </thead>
              <tbody>
                {rows.map(({ ins, ref }) => (
                  <RegisterRow key={ins.insight_id} ins={ins} refNo={ref} simNow={sim.sim?.now} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {!notStarted && insights.length > 0 && (
        <div className="grid xl:grid-cols-2 gap-4 items-start">
          <RiskMatrix insights={ordered} />
          <Card>
            <h2 className="section-title mb-3 pb-2.5 border-b border-slate-200">Status definitions</h2>
            <table className="w-full text-xs">
              <tbody>
                {Object.entries(STATE_PLAIN).map(([state, text]) => (
                  <tr key={state} className="border-b border-slate-100 last:border-0">
                    <td className="py-2 pr-3 w-44 align-top">
                      <StateBadge state={state} size="sm" />
                    </td>
                    <td className="py-2 text-slate-600">{text}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-3 text-[11px] text-slate-500">
              Status comes from the detection rules. The risk score and 7-day outlook are advice only and never change a status. A person confirms, escalates or dismisses.
            </p>
          </Card>
        </div>
      )}

      <section className="card">
        <button onClick={() => setShowHyps((s) => !s)} className="w-full flex items-center justify-between gap-3 px-4 py-3 text-left" aria-expanded={showHyps}>
          <div>
            <h2 className="section-title">Hypotheses tracked ({hyps.length})</h2>
            <p className="text-xs text-slate-500 mt-0.5">Everything scored each day, including those below the alert threshold.</p>
          </div>
          <ChevronDown className={`w-4 h-4 text-slate-500 ${showHyps ? "rotate-180" : ""}`} />
        </button>
        {showHyps && (
          <div className="border-t border-slate-200">
            {hypsQ.isLoading ? (
              <div className="p-4">
                <LoadingState />
              </div>
            ) : hypsQ.isError ? (
              <div className="p-4">
                <ErrorState error={hypsQ.error} onRetry={() => hypsQ.refetch()} />
              </div>
            ) : hyps.length === 0 ? (
              <EmptyState compact title="No hypotheses tracked yet" description="Advance the timeline to start scoring." />
            ) : (
              <div className="max-h-[480px] overflow-auto scrollbar-thin">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Hypothesis</th>
                      <th>Scope</th>
                      <th>Status</th>
                      <th className="w-56">Confidence (low, likely, high)</th>
                      <th className="text-right">Records</th>
                      <th>Risk</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...hyps]
                      .sort((a: any, b: any) => (STATE_ORDER[a.state] ?? 9) - (STATE_ORDER[b.state] ?? 9) || Number(b.p_mid) - Number(a.p_mid))
                      .map((h: any) => {
                        const insId = insightByHyp.get(h.hypothesis_id);
                        return (
                          <tr key={h.hypothesis_id}>
                            <td className="max-w-md" title={h.hypothesis_id}>
                              <div className="font-medium text-slate-900">
                                {fmDesc.get(h.failure_mode_id)?.name || (String(h.failure_mode_id).startsWith("NOVEL") ? "Novel pattern" : h.failure_mode_id)}
                              </div>
                              {fmDesc.get(h.failure_mode_id)?.description && <div className="text-[11px] text-slate-500 line-clamp-1">{fmDesc.get(h.failure_mode_id).description}</div>}
                            </td>
                            <td className="text-[11px] text-slate-600" title={(h.scope_entities || []).join(", ")}>
                              {(h.scope_entities || []).slice(0, 3).map((id: string) => nameOf(id, names)).join(", ") || "—"}
                            </td>
                            <td>
                              <StateBadge state={h.state as HypothesisState} size="sm" />
                            </td>
                            <td>
                              <ConfidenceRange mid={Number(h.p_mid)} low={Number(h.p_pess)} high={Number(h.p_opt)} color={stateMeta(h.state).color} size="sm" />
                            </td>
                            <td className="text-right tabular-nums">{(h.evidence_ids || []).length}</td>
                            <td>
                              {insId ? (
                                <Link to={`/insights/${insId}`} className="text-indigo-700 font-semibold hover:underline whitespace-nowrap">
                                  Open
                                </Link>
                              ) : (
                                <button type="button" onClick={() => setPickedHyp(h)} className="text-[11px] font-medium text-rw-accent hover:underline whitespace-nowrap">
                                  Inspect why
                                </button>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </section>
      <BriefingDrawer
        open={briefingOpen}
        onClose={() => setBriefingOpen(false)}
        simNow={sim.sim?.now}
        day={sim.timeline.day}
        totalDays={sim.timeline.totalDays}
        insights={ordered}
        unhealthyFeeds={unhealthyFeeds}
        cfg={cfgQ.data}
        names={names}
        byInsight={byInsight}
      />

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

function Figure({ label, value, color, emphasis, onClick }: { label: string; value: React.ReactNode; color?: string; emphasis?: boolean; onClick?: () => void }) {
  const zero = value === 0;
  const body = (
    <>
      <dt className="text-[11px] text-slate-500 flex items-center gap-1.5">
        {color && <span className="w-2 h-2 shrink-0" style={{ background: color }} aria-hidden="true" />}
        {label}
      </dt>
      <dd className={`text-2xl font-semibold tabular-nums mt-0.5 ${zero ? "text-slate-500" : emphasis ? "text-red-700" : "text-slate-900"}`}>{value}</dd>
    </>
  );
  return onClick ? (
    <button type="button" onClick={onClick} className="px-4 py-3 text-left hover:bg-slate-50">
      {body}
    </button>
  ) : (
    <div className="px-4 py-3">{body}</div>
  );
}

function RegisterRow({ ins, refNo, simNow }: { ins: Insight; refNo: number; simNow?: string }) {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const names = useNames();
  const cfgQ = useRwConfig();
  const o = useOutlook().byInsight.get(ins.insight_id);
  const head = headline(ins, names);
  const meta = stateMeta(ins.state);
  const rating = o ? RATING[o.rating] : undefined;
  const { plan } = planFor(cfgQ.data, ins);
  const sources = new Set(ins.evidence.map((e) => e.source_type)).size;
  const action = actionDue(ins, slaFor(cfgQ.data, ins.state), simNow);
  const outlook = o ? forecastShort(o) : null;
  const go = () => navigate(`/insights/${ins.insight_id}`);

  return (
    <>
      <tr {...activateRow(go, `Open ${head.title}`)}>
        <td className="tabular-nums text-slate-500 whitespace-nowrap" style={{ boxShadow: `inset 3px 0 0 ${meta.color}` }}>
          <span className="inline-flex items-center gap-1">
            <StarButton id={ins.insight_id} label={head.title} />
            {refNo}
          </span>
        </td>
        <td className="max-w-[250px]">
          <Link to={`/insights/${ins.insight_id}`} className="text-[13px] font-semibold text-slate-900 hover:text-indigo-700" title={ins.title} onClick={(e) => e.stopPropagation()}>
            {head.title}
          </Link>
          <div className="text-[11px] text-slate-500 line-clamp-2" title={head.where}>
            {head.where}
          </div>
        </td>
        <td>
          <StateBadge state={ins.state} size="sm" />
          <div className="mt-1">
            <ReviewBadge status={ins.review_status} />
          </div>
        </td>
        <td>
          {o && rating ? (
            <div title={`Likelihood ${Math.round(o.likelihood * 100)}% x impact ${Math.round(o.impact * 100)}%, adjusted for controls`}>
              <span className="text-base font-semibold tabular-nums text-slate-900">{o.score}</span>
              <span className="ml-1.5 text-[11px] font-semibold" style={{ color: rating.color }}>
                {rating.label}
              </span>
              <div className="mt-1 h-1 w-20 bg-slate-200">
                <div className="h-full" style={{ width: `${o.score}%`, background: rating.color }} />
              </div>
            </div>
          ) : (
            <span className="text-slate-500">—</span>
          )}
        </td>
        <td>
          <div className="text-[13px] font-semibold tabular-nums text-slate-900 mb-1">{Math.round(ins.confidence.p_mid * 100)}%</div>
          <ConfidenceRange mid={ins.confidence.p_mid} low={ins.confidence.p_pess} high={ins.confidence.p_opt} color={meta.color} showLabels={false} size="sm" />
        </td>
        <td>
          <ActivityBars ins={ins} color="#5A6B80" height={24} compact />
          <div className="text-[11px] text-slate-500 mt-0.5">
            {ins.evidence.length} from {sources} sources
          </div>
        </td>
        <td className="text-xs">
          {outlook ? (
            <>
              <div className="text-slate-900">{outlook.main}</div>
              <div className="text-[11px] text-slate-500">{outlook.detail}</div>
            </>
          ) : (
            <span className="text-slate-500">—</span>
          )}
        </td>
        <td className="text-xs">
          <div className="text-slate-900">{plan?.owner || "Unassigned"}</div>
          <div className={`text-[11px] ${action.late ? "text-red-700 font-semibold" : "text-slate-500"}`}>{action.text}</div>
        </td>
        <td>
          <button
            type="button"
            aria-expanded={open}
            aria-label={open ? "Hide summary" : "Show summary"}
            className="btn-ghost btn-icon !p-1"
            onClick={(e) => {
              e.stopPropagation();
              setOpen((v) => !v);
            }}
          >
            <ChevronRight className={`w-4 h-4 ${open ? "rotate-90" : ""}`} />
          </button>
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={9} className="!bg-slate-50">
            <div className="grid lg:grid-cols-3 gap-5 py-2 px-1 text-xs text-slate-600">
              <div>
                <div className="font-semibold text-slate-900 mb-1">Why now</div>
                <ul className="list-disc pl-4 space-y-1">
                  {(ins.temporal_patterns.length ? ins.temporal_patterns.slice(0, 3).map((t) => t.text) : [ins.narrative.text]).map((t, i) => (
                    <li key={i}>{plainReason(stripCitations(t))}</li>
                  ))}
                </ul>
                <div className="mt-2 text-[11px] text-slate-500">First record {fmtDate(ins.timing.first_signal_at)}</div>
              </div>
              <div>
                <div className="font-semibold text-slate-900 mb-1">Score drivers</div>
                {o ? (
                  <ul className="list-disc pl-4 space-y-1">
                    {o.drivers.map((d) => (
                      <li key={d}>{d}</li>
                    ))}
                  </ul>
                ) : (
                  <p>Not scored.</p>
                )}
              </div>
              <div>
                <HypothesisBasis ins={ins} />
                <button className="btn-accent mt-3" onClick={go}>
                  Open full review
                </button>
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

/** When the first human step is due, from the response limits in rules.yaml. */
function actionDue(ins: Insight, sla: { label: string; days: number } | null, simNow?: string): { text: string; late: boolean } {
  if (!NEEDS_DECISION.has(ins.state)) return { text: "No action required", late: false };
  if (ins.review_status !== "UNREVIEWED") return { text: ins.review_status.toLowerCase().replace(/_/g, " "), late: false };
  if (!sla) return { text: "Awaiting review", late: false };
  const since = ins.timing.became_significant_at || ins.timing.watch_since || ins.timing.first_signal_at;
  const open = Math.round((Date.parse((simNow || ins.timing.as_of).slice(0, 10)) - Date.parse(since.slice(0, 10))) / 86_400_000);
  const left = sla.days - open;
  if (left < 0) return { text: `${sla.label} overdue by ${-left}d`, late: true };
  return { text: left === 0 ? `${sla.label} today` : `${sla.label} within ${left}d`, late: false };
}

function GettingStarted({ sim }: { sim: ReturnType<typeof useSim> }) {
  const steps = [
    { title: "Replay the timeline", text: "Use Play, 1d, 7d or the timeline bar at the top. Records arrive only when they would have in real life." },
    { title: "Watch the register", text: "Risks appear as related records accumulate across incidents, indicators, telemetry, complaints and more." },
    { title: "Review and decide", text: "Open a risk to see the evidence and what argues against it, then record your decision." },
  ];
  return (
    <section className="card px-5 py-4">
      <h2 className="text-sm font-semibold text-slate-900">Nothing replayed yet: {sim.timeline.totalDays} days of records are ready</h2>
      <ol className="grid md:grid-cols-3 gap-5 mt-3">
        {steps.map((s, i) => (
          <li key={s.title} className="border-t-2 border-slate-800 pt-2">
            <div className="text-xs font-semibold text-slate-900">
              {i + 1}. {s.title}
            </div>
            <p className="text-xs text-slate-600 mt-1">{s.text}</p>
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap gap-2 mt-4">
        <button className="btn-accent" disabled={sim.busy || !sim.canRun} onClick={sim.play}>
          Start replay
        </button>
        <button className="btn-secondary" disabled={sim.busy || !sim.canRun} onClick={() => sim.step(7)}>
          Advance 7 days
        </button>
        <button className="btn-secondary" disabled={sim.busy || !sim.canRun} onClick={sim.runToEnd}>
          Jump to end
        </button>
      </div>
    </section>
  );
}

function BriefingDrawer({
  open,
  onClose,
  simNow,
  day,
  totalDays,
  insights,
  unhealthyFeeds,
  cfg,
  names,
  byInsight,
}: {
  open: boolean;
  onClose: () => void;
  simNow?: string;
  day: number;
  totalDays: number;
  insights: Insight[];
  unhealthyFeeds: any[];
  cfg?: Record<string, any>;
  names: Map<string, string>;
  byInsight: Map<string, any>;
}) {
  const toast = useToast();
  const priorities = todaysPriorities(insights, simNow);
  const rising = comingUp(insights);
  const markdown = useMemo(() => {
    const lines = [
      `# RiskWeave Committee Briefing — ${fmtDate(simNow)} (Day ${day}/${totalDays})`,
      "",
      `- **Actionable priorities:** ${priorities.length}`,
      `- **Emerging:** ${insights.filter((i) => i.state === "EMERGING").length} | **Needs investigation:** ${insights.filter((i) => i.state === "NEEDS_INVESTIGATION").length} | **Novel:** ${insights.filter((i) => i.state === "NOVEL_CANDIDATE").length} | **Watch:** ${insights.filter((i) => i.state === "WATCH").length}`,
      `- **Data health caveats:** ${unhealthyFeeds.length ? unhealthyFeeds.map((f) => `${feedName(f.feed)} (${f.status})`).join(", ") : "All feeds healthy"}`,
      "",
      "## Priority Decisions",
      ...(priorities.length
        ? priorities.map((p) => {
            const h = headline(p.ins, names);
            const o = byInsight.get(p.ins.insight_id);
            const { plan } = planFor(cfg, p.ins);
            return `- **${h.title}** (${h.where || "Multiple"}) — ${stateMeta(p.ins.state).label}, ${Math.round(p.ins.confidence.p_mid * 100)}% confidence${o ? `, Risk Score ${o.score}/100 (${o.rating})` : ""}, Owner: ${plan?.owner || "Unassigned"}. ${stripCitations(p.reason)}`;
          })
        : ["- No insights awaiting decision."]),
      "",
      "## Rising Watch Items (Early Warning)",
      ...(rising.length
        ? rising.map((i) => `- **${headline(i, names).title}** (${headline(i, names).where}) — ${i.trajectory?.eta_label || "Rising"}`)
        : ["- None projected to cross soon."]),
    ];
    return lines.join("\n");
  }, [simNow, day, totalDays, priorities, insights, unhealthyFeeds, names, byInsight, cfg, rising]);

  const copyMd = async () => {
    try {
      await navigator.clipboard.writeText(markdown);
      toast("Briefing copied as Markdown.", "success");
    } catch {
      toast("Could not access clipboard.", "error");
    }
  };

  return (
    <Drawer open={open} onClose={onClose} title="Committee & Stand-up Briefing" subtitle={`As of ${fmtDate(simNow)} · Day ${day} of ${totalDays} · Decision support only`} width="max-w-2xl">
      <div className="space-y-4 text-xs">
        <div className="flex flex-wrap gap-2 pb-3 border-b border-slate-200 no-print">
          <button type="button" onClick={copyMd} className="btn-secondary">
            <Copy className="w-3.5 h-3.5" /> Copy Markdown
          </button>
          <button type="button" onClick={() => window.print()} className="btn-secondary">
            <Printer className="w-3.5 h-3.5" /> Print / PDF
          </button>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          {[
            ["Waiting action", priorities.length],
            ["Emerging", insights.filter((i) => i.state === "EMERGING").length],
            ["Needs review", insights.filter((i) => i.state === "NEEDS_INVESTIGATION").length],
            ["Feed gaps", unhealthyFeeds.length],
          ].map(([lbl, val]) => (
            <div key={String(lbl)} className="rounded-lg border border-slate-200 px-3 py-2">
              <div className="text-[11px] text-slate-500">{lbl}</div>
              <div className="text-lg font-semibold tabular-nums text-slate-900">{val}</div>
            </div>
          ))}
        </div>

        <div>
          <h4 className="font-semibold text-slate-900 mb-2">Priority risks awaiting decision</h4>
          {priorities.length === 0 ? (
            <p className="text-slate-500">No risks currently waiting for human review.</p>
          ) : (
            <ul className="space-y-2">
              {priorities.map((p) => {
                const h = headline(p.ins, names);
                const o = byInsight.get(p.ins.insight_id);
                const { plan } = planFor(cfg, p.ins);
                return (
                  <li key={p.ins.insight_id} className="rounded-lg border border-slate-200 p-3 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <StateBadge state={p.ins.state} size="sm" />
                      <Link to={`/insights/${p.ins.insight_id}`} onClick={onClose} className="font-semibold text-slate-900 hover:text-indigo-700 hover:underline">
                        {h.title}
                      </Link>
                      {o && (
                        <span className="ml-auto font-mono text-[11px] font-semibold" style={{ color: RATING[o.rating]?.color }}>
                          Score {o.score}/100 ({o.priority})
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      {h.where} · Owner: {plan?.owner || "Unassigned"} · Confidence {Math.round(p.ins.confidence.p_mid * 100)}% ({Math.round(p.ins.confidence.p_pess * 100)}–{Math.round(p.ins.confidence.p_opt * 100)}%)
                    </div>
                    <p className="text-slate-700">{whyNowOneLiner(p.ins)}</p>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {rising.length > 0 && (
          <div>
            <h4 className="font-semibold text-slate-900 mb-2">Watch items heading upward</h4>
            <ul className="space-y-1.5">
              {rising.map((i) => (
                <li key={i.insight_id} className="flex items-center justify-between gap-2 rounded border border-slate-200 px-3 py-2">
                  <Link to={`/insights/${i.insight_id}`} onClick={onClose} className="font-medium text-slate-900 hover:text-indigo-700 hover:underline">
                    {headline(i, names).title} ({headline(i, names).where})
                  </Link>
                  <span className="chip bg-blue-50 text-blue-700 border-blue-200">{i.trajectory?.eta_label}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div>
          <h4 className="font-semibold text-slate-900 mb-1.5">Data health & uncertainty caveats</h4>
          {unhealthyFeeds.length === 0 ? (
            <p className="text-slate-600">All monitored feeds are healthy as of {fmtDate(simNow)}.</p>
          ) : (
            <p className="text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
              {unhealthyFeeds.length} feed{unhealthyFeeds.length > 1 ? "s are" : " is"} late or silent ({unhealthyFeeds.map((f) => feedName(f.feed)).join(", ")}). Missing data widens uncertainty bounds and is never treated as all clear.
            </p>
          )}
        </div>
      </div>
    </Drawer>
  );
}
