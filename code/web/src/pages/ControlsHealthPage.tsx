import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Clock, Database, Hourglass, Search, ShieldAlert, ShieldCheck, ShieldX, Signal } from "lucide-react";
import { api } from "../api/client";
import { SourceBadge } from "../components/StateBadge";
import { Card, CardHeader, EmptyState, EntityLink, ErrorState, HelpTip, LoadingState, PageHeader, Segmented, Stat, fmtDate, humanize, fmtHours, qualityFlags } from "../components/ui";
import { ChartCard, HBars, SplitBar } from "../components/charts";
import { feedName, nameOf, useNames } from "../components/plain";

/* ================================ Controls ================================ */

export function ControlsPage() {
  const assurQ = useQuery({ queryKey: ["controlsAssurance"], queryFn: api.getControlsAssurance });
  const [view, setView] = useState<"all" | "flagged" | "ok">("all");
  const [q, setQ] = useState("");
  const names = useNames();

  const data = assurQ.data;
  const controls: any[] = data?.controls || [];
  const gaps: any[] = data?.failure_mode_gaps || [];
  const flagged = controls.filter((c) => (c.flags || []).length > 0);
  const neverTested = controls.filter((c) => !c.last_test_date);

  const rows = useMemo(() => {
    const s = q.trim().toLowerCase();
    return controls
      .filter((c) => (view === "flagged" ? (c.flags || []).length > 0 : view === "ok" ? (c.flags || []).length === 0 : true))
      .filter((c) => !s || `${c.control_id} ${c.name} ${c.owner_ou} ${(c.mitigates || []).join(" ")}`.toLowerCase().includes(s))
      .sort((a, b) => (b.flags || []).length - (a.flags || []).length || Number(b.evidence_pressure_30d || 0) - Number(a.evidence_pressure_30d || 0));
  }, [controls, view, q]);

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Investigate"
        title="Controls"
        description="Is each control being tested, is it working, and is it under pressure from recent evidence?"
        actions={<span className="text-xs text-slate-500 font-mono">As of {fmtDate(data?.as_of)}</span>}
      />

      {assurQ.isLoading ? (
        <Card>
          <LoadingState label="Loading control posture…" />
        </Card>
      ) : assurQ.isError ? (
        <ErrorState error={assurQ.error} onRetry={() => assurQ.refetch()} />
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <Stat label="Controls tracked" value={controls.length} icon={<ShieldCheck className="w-4 h-4" />} tone="indigo" />
            <Stat label="Need attention" value={flagged.length} icon={<ShieldAlert className="w-4 h-4" />} tone={flagged.length ? "red" : "emerald"} onClick={() => setView("flagged")} active={view === "flagged"} />
            <Stat label="Never tested" value={neverTested.length} icon={<Hourglass className="w-4 h-4" />} tone={neverTested.length ? "amber" : "emerald"} />
            <Stat label="Coverage gaps" value={gaps.length} icon={<ShieldX className="w-4 h-4" />} tone={gaps.length ? "amber" : "emerald"} hint="Failure modes without solid controls" />
          </div>

          {gaps.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4">
              <div className="flex items-center gap-2 text-sm font-semibold text-amber-900 mb-2">
                <AlertTriangle className="w-4 h-4" /> Failure modes with control coverage gaps
              </div>
              <div className="flex flex-wrap gap-2">
                {gaps.map((g) => (
                  <span key={`${g.failure_mode_id}-${g.gap}`} className="chip bg-white border-amber-300 text-amber-900">
                    {g.name} · {humanize(String(g.gap))}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="grid lg:grid-cols-3 gap-4">
            <ChartCard title="Last test result" takeaway={`${controls.filter((c) => /ineffective|fail/i.test(String(c.last_result))).length} of ${controls.length} controls failed their last test.`}>
              <SplitBar
                parts={[
                  { key: "ok", label: "Effective", value: controls.filter((c) => /^effective$|pass/i.test(String(c.last_result))).length, color: "#059669" },
                  { key: "part", label: "Partly", value: controls.filter((c) => /partial/i.test(String(c.last_result))).length, color: "#D97706" },
                  { key: "bad", label: "Failed", value: controls.filter((c) => /ineffective|fail/i.test(String(c.last_result))).length, color: "#B91C1C" },
                  { key: "none", label: "Not tested", value: neverTested.length, color: "#94A3B8" },
                ]}
              />
              <p className="mt-3 text-[11px] text-slate-500">{flagged.length} controls carry at least one warning flag (see the table).</p>
            </ChartCard>
            <ChartCard title="Evidence pressure, last 30 days" takeaway="Records that point at a weakness each control should stop.">
              <HBars
                labelWidth={170}
                items={[...controls]
                  .sort((a, b) => Number(b.evidence_pressure_30d || 0) - Number(a.evidence_pressure_30d || 0))
                  .map((c) => ({ key: c.control_id, label: c.name, value: Number(c.evidence_pressure_30d || 0), color: (c.flags || []).length ? "#B91C1C" : undefined }))}
              />
              <p className="mt-2 text-[11px] text-slate-500">Red bars are controls with a warning flag.</p>
            </ChartCard>
            <ChartCard title="Days since last test" takeaway="Older tests say less about whether a control works today.">
              <HBars
                labelWidth={170}
                format={(v) => `${Math.round(v)}d`}
                items={[...controls]
                  .filter((c) => c.days_since_test != null)
                  .sort((a, b) => Number(b.days_since_test) - Number(a.days_since_test))
                  .map((c) => ({ key: c.control_id, label: c.name, value: Number(c.days_since_test) }))}
              />
            </ChartCard>
          </div>

          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
              <Segmented
                value={view}
                onChange={setView}
                options={[
                  { key: "all", label: "All", count: controls.length },
                  { key: "flagged", label: "Needs attention", count: flagged.length, dot: "#E11D48" },
                  { key: "ok", label: "Healthy", count: controls.length - flagged.length, dot: "#10B981" },
                ]}
              />
              <div className="relative w-64">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search controls, owners…" className="input pl-8" />
              </div>
            </div>
            {rows.length === 0 ? (
              <EmptyState compact title="No controls match" />
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Control</th>
                      <th>Type &amp; Owner</th>
                      <th>Protects</th>
                      <th>Mitigates</th>
                      <th>Last test</th>
                      <th>Result</th>
                      <th className="text-right">30-day pressure</th>
                      <th>
                        <span className="inline-flex items-center gap-1">
                          Status
                          <HelpTip term="Warning flags" text="Effectiveness mismatch means the control passed its last test while incidents or anomalies on the systems it protects surged >2× in the last 30 days." />
                        </span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((c) => (
                      <tr key={c.control_id}>
                        <td>
                          <EntityLink id={c.control_id} label={c.name} className="font-medium text-slate-900 hover:text-indigo-700 hover:underline block" />
                          <div className="font-mono text-[11px] text-slate-500">{c.control_id}</div>
                        </td>
                        <td className="text-[11px] text-slate-600">
                          {c.control_type && <span className="chip-slate mr-1.5">{humanize(String(c.control_type))}</span>}
                          <EntityLink id={c.owner_ou} label={nameOf(c.owner_ou, names)} className="hover:text-indigo-700 hover:underline" />
                        </td>
                        <td>
                          <div className="flex flex-wrap gap-1">
                            {(c.operates_on || []).map((a: string) => (
                              <EntityLink key={a} id={a} label={nameOf(a, names)} className="chip-slate !text-[11px] hover:border-indigo-300 hover:text-indigo-700" />
                            ))}
                          </div>
                        </td>
                        <td>
                          <div className="flex flex-wrap gap-1">
                            {(c.mitigates || []).map((m: string) => (
                              <EntityLink key={m} id={m} label={nameOf(m, names)} className="chip-slate !text-[11px] hover:border-indigo-300 hover:text-indigo-700" />
                            ))}
                          </div>
                        </td>
                        <td className="font-mono text-[11px] whitespace-nowrap">{c.last_test_date ? fmtDate(c.last_test_date) : <span className="text-amber-700">Never</span>}</td>
                        <td>
                          <ResultPill result={c.last_result} />
                        </td>
                        <td className="text-right font-mono tabular-nums">{c.evidence_pressure_30d ?? "—"}</td>
                        <td>
                          {(c.flags || []).length === 0 ? (
                            <span className="chip bg-emerald-50 text-emerald-700 border-emerald-200">
                              <CheckCircle2 className="w-3 h-3" /> OK
                            </span>
                          ) : (
                            <div className="flex flex-wrap gap-1">
                              {c.flags.map((f: string) => (
                                <span key={f} className="chip bg-rose-50 text-rose-700 border-rose-200 !text-[11px]">
                                  {humanize(f)}
                                </span>
                              ))}
                            </div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

function ResultPill({ result }: { result?: string }) {
  const r = String(result || "—");
  const up = r.toUpperCase();
  const cls = up.includes("FAIL")
    ? "bg-rose-50 text-rose-700 border-rose-200"
    : up.includes("PARTIAL")
    ? "bg-amber-50 text-amber-800 border-amber-200"
    : up.includes("PASS") || up.includes("EFFECTIVE")
    ? "bg-emerald-50 text-emerald-700 border-emerald-200"
    : "bg-slate-50 text-slate-600 border-slate-200";
  return <span className={`chip ${cls}`}>{r === "—" ? r : humanize(r)}</span>;
}

/* ================================ Data health ================================ */

const FEED_STYLE: Record<string, { dot: string }> = {
  HEALTHY: { dot: "bg-emerald-600" },
  DEGRADED: { dot: "bg-amber-500" },
  SILENT: { dot: "bg-red-700" },
};

export function DataHealthPage() {
  const dhQ = useQuery({ queryKey: ["dataHealth"], queryFn: api.getDataHealth });
  const quarQ = useQuery({ queryKey: ["quarantine"], queryFn: api.getQuarantine });
  const sigQ = useQuery({ queryKey: ["sigCounts", "late"], queryFn: () => api.listSignals({ flags: "LATE_ARRIVAL", limit: 500 }) });
  const totals = useQuery({ queryKey: ["analytics"], queryFn: api.getAnalytics }).data?.signals; // all records, not a page

  const dh = dhQ.data;
  const feeds: any[] = dh?.feeds || [];
  const sigs: any[] = sigQ.data?.items || [];
  const late = sigs.filter((s) => (s.flags || []).includes("LATE_ARRIVAL"));
  const unhealthy = feeds.filter((f) => f.status !== "HEALTHY");
  const overall = String(dh?.overall_status || "—");

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Monitor"
        title="Data Health"
        description="Is every feed arriving on time? Silent or late feeds widen uncertainty. The engine never reads missing data as “all clear”."
      />

      {dhQ.isLoading ? (
        <Card>
          <LoadingState label="Checking feeds…" />
        </Card>
      ) : dhQ.isError ? (
        <ErrorState error={dhQ.error} onRetry={() => dhQ.refetch()} />
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            <Stat label="Overall" value={humanize(overall)} icon={<Database className="w-4 h-4" />} tone={overall === "HEALTHY" ? "emerald" : overall === "SILENT" ? "red" : "amber"} />
            <Stat label="Feeds monitored" value={feeds.length} hint={`${unhealthy.length} need attention`} tone="indigo" icon={<Signal className="w-4 h-4" />} />
            <Stat label="Quarantined" value={dh?.total_quarantined ?? (quarQ.data?.items || []).length} tone="red" icon={<ShieldAlert className="w-4 h-4" />} />
            <Stat label="Late arrivals" value={totals?.late ?? "—"} tone="amber" icon={<Clock className="w-4 h-4" />} />
            <Stat label="Set aside, no weight" value={totals ? totals.retracted.toLocaleString() : "—"} hint="False alarms, no fault found, duplicates" />
          </div>

          {dh?.quality_summary && (
            <Card>
              <CardHeader
                icon={<ShieldCheck className="w-4 h-4" />}
                title={
                  <span className="inline-flex items-center gap-1.5">
                    Real-world data quality scorecard
                    <HelpTip
                      term="Record hygiene"
                      text="Tracks clean records vs quarantined items, masked PII, unresolved entity links, and late arrivals so analysts see how reliable the underlying data is."
                    />
                  </span>
                }
                subtitle="Automatically checks schemas, normalizes known entity names/IDs, masks PII/credentials, and separates duplicate complaints."
                actions={
                  <div className="flex flex-wrap gap-3 text-xs">
                    <Link to="/signals?flags=UNRESOLVED_ENTITY" className="font-semibold text-rw-accent hover:underline">
                      Unresolved links ({dh.quality_summary.unresolved_count})
                    </Link>
                    <Link to="/signals?tab=quarantine" className="font-semibold text-rw-accent hover:underline">
                      Quarantine ({dh.quality_summary.total_quarantined})
                    </Link>
                  </div>
                }
              />
              <dl className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
                <div className="rounded border border-rw-border bg-rw-surface px-3 py-2">
                  <dt className="text-[11px] text-slate-500">Clean ingestion rate</dt>
                  <dd className="text-lg font-bold tabular-nums text-emerald-700 mt-0.5">{dh.quality_summary.clean_rate_pct}%</dd>
                </div>
                <div className="rounded border border-rw-border bg-rw-surface px-3 py-2">
                  <dt className="text-[11px] text-slate-500">PII scrubbed</dt>
                  <dd className="text-lg font-bold tabular-nums text-slate-900 mt-0.5">{dh.quality_summary.pii_masked_count}</dd>
                </div>
                <div className="rounded border border-rw-border bg-rw-surface px-3 py-2">
                  <dt className="text-[11px] text-slate-500">Unresolved entities</dt>
                  <dd className={`text-lg font-bold tabular-nums mt-0.5 ${dh.quality_summary.unresolved_count > 0 ? "text-amber-700" : "text-slate-900"}`}>
                    {dh.quality_summary.unresolved_count}
                  </dd>
                </div>
                <div className="rounded border border-rw-border bg-rw-surface px-3 py-2">
                  <dt className="text-[11px] text-slate-500">Unknown ratings</dt>
                  <dd className={`text-lg font-bold tabular-nums mt-0.5 ${dh.quality_summary.unknown_severity_count > 0 ? "text-amber-700" : "text-slate-900"}`}>
                    {dh.quality_summary.unknown_severity_count}
                  </dd>
                </div>
                <div className="rounded border border-rw-border bg-rw-surface px-3 py-2">
                  <dt className="text-[11px] text-slate-500">Near-dup complaints</dt>
                  <dd className="text-lg font-bold tabular-nums text-slate-900 mt-0.5">{dh.quality_summary.near_duplicate_count}</dd>
                </div>
                <div className="rounded border border-rw-border bg-rw-surface px-3 py-2">
                  <dt className="text-[11px] text-slate-500">Late (&gt;48h) arrivals</dt>
                  <dd className={`text-lg font-bold tabular-nums mt-0.5 ${dh.quality_summary.late_count > 0 ? "text-amber-700" : "text-slate-900"}`}>
                    {dh.quality_summary.late_count}
                  </dd>
                </div>
              </dl>
            </Card>
          )}

          <div className="grid lg:grid-cols-3 gap-4">
            <ChartCard title="Feed status" takeaway={unhealthy.length ? `${unhealthy.length} of ${feeds.length} feeds are late or silent.` : "Every feed is arriving as usual."}>
              <SplitBar
                parts={[
                  { key: "h", label: "Healthy", value: feeds.filter((f) => f.status === "HEALTHY").length, color: "#059669" },
                  { key: "d", label: "Degraded", value: feeds.filter((f) => f.status === "DEGRADED").length, color: "#D97706" },
                  { key: "s", label: "Silent", value: feeds.filter((f) => f.status === "SILENT").length, color: "#B91C1C" },
                ]}
              />
            </ChartCard>
            <ChartCard title="How overdue each feed is" takeaway="Quiet time compared with the feed's usual gap. 1x is normal.">
              <HBars
                labelWidth={150}
                format={(v) => `${v.toFixed(1)}x`}
                marker={{ value: 1, label: "Usual gap" }}
                items={[...feeds]
                  .map((f) => ({
                    key: f.feed,
                    label: feedName(f.feed),
                    value: Number(f.freshness_hours) / (Number(f.expected_cadence_hours) || 1),
                    color: f.status === "SILENT" ? "#B91C1C" : f.status === "DEGRADED" ? "#D97706" : "#059669",
                    title: `${feedName(f.feed)}: last record ${fmtHours(f.freshness_hours)} ago, usually every ${fmtHours(f.expected_cadence_hours)}`,
                  }))
                  .sort((a, b) => b.value - a.value)}
              />
            </ChartCard>
            <ChartCard title="Delay before a record arrives" takeaway="Hours from the event to the record reaching us (slowest 5% of each feed).">
              <HBars
                labelWidth={150}
                format={(v) => fmtHours(v)}
                items={[...feeds]
                  .map((f) => ({ key: f.feed, label: feedName(f.feed), value: Number(f.latency_p95_hours) || 0, title: `${feedName(f.feed)}: typical ${fmtHours(f.latency_p50_hours)}, slowest 5% ${fmtHours(f.latency_p95_hours)}` }))
                  .sort((a, b) => b.value - a.value)}
              />
            </ChartCard>
          </div>

          <Card pad={false}>
            <div className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3 border-b border-slate-200">
              <h2 className="section-title">Feed register</h2>
              <span className="text-[11px] text-slate-500">Telemetry series: {dh?.telemetry_series_count ?? "—"}</span>
            </div>
            {feeds.length === 0 ? (
              <EmptyState compact title="No feeds yet" description="Advance the timeline to begin ingesting." />
            ) : (
              <div className="overflow-x-auto">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Feed</th>
                      <th>Status</th>
                      <th className="text-right">Records</th>
                      <th className="text-right">Last record</th>
                      <th className="text-right">Usual gap</th>
                      <th className="text-right">Delay, typical / slow</th>
                      <th className="text-right">Volume vs normal</th>
                      <th className="text-right">Late / unknown / rejected</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...feeds]
                      .sort((a, b) => (a.status === "HEALTHY" ? 1 : 0) - (b.status === "HEALTHY" ? 1 : 0))
                      .map((f) => {
                        const st = FEED_STYLE[f.status] || FEED_STYLE.DEGRADED;
                        return (
                          <tr key={f.feed}>
                            <td className="font-semibold text-slate-900" title={String(f.feed)}>
                              {feedName(String(f.feed))}
                            </td>
                            <td>
                              <span className="inline-flex items-center gap-1.5">
                                <span className={`w-2 h-2 ${st.dot}`} aria-hidden="true" />
                                {humanize(String(f.status))}
                              </span>
                            </td>
                            <td className="text-right tabular-nums">{Number(f.total_signals).toLocaleString()}</td>
                            <td className="text-right tabular-nums">{fmtHours(f.freshness_hours)} ago</td>
                            <td className="text-right tabular-nums">{fmtHours(f.expected_cadence_hours)}</td>
                            <td className="text-right tabular-nums">
                              {fmtHours(f.latency_p50_hours)} / {fmtHours(f.latency_p95_hours)}
                            </td>
                            <td className="text-right tabular-nums">
                              {Number(f.volume_z) > 0 ? "+" : ""}
                              {f.volume_z} sd
                            </td>
                            <td className="text-right tabular-nums">
                              {f.late_count} / {f.unresolved_count} / {f.quarantined_count}
                            </td>
                          </tr>
                        );
                      })}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card>
            <CardHeader title="Late records" subtitle="Records that arrived well after the event they describe." />
            {sigQ.isLoading ? (
              <LoadingState />
            ) : late.length === 0 ? (
              <EmptyState compact icon={<CheckCircle2 className="w-5 h-5" />} title="No late records" />
            ) : (
              <div className="table-wrap max-h-[420px] overflow-y-auto scrollbar-thin">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Record</th>
                      <th>Happened</th>
                      <th>Became known</th>
                      <th>Flags</th>
                    </tr>
                  </thead>
                  <tbody>
                    {late
                      .slice(0, 60)
                      .map((s) => (
                        <tr key={s.signal_id}>
                          <td>
                            <div className="flex items-center gap-2">
                              <SourceBadge type={s.source_type} />
                              <span className="font-mono text-[11px] text-slate-600">{s.source_record_id}</span>
                            </div>
                          </td>
                          <td className="font-mono text-[11px]">{fmtDate(s.event_time)}</td>
                          <td className="font-mono text-[11px]">{fmtDate(s.available_at)}</td>
                          <td>
                            <div className="flex flex-wrap gap-1">
                              {qualityFlags(s.flags).map((f: string) => (
                                <span key={f} className="chip bg-amber-50 text-amber-800 border-amber-200 !text-[11px]">
                                  {humanize(f)}
                                </span>
                              ))}
                            </div>
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

