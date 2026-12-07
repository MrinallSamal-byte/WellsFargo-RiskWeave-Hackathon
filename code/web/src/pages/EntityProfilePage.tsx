import React, { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowRight, Building2, FileJson, GitBranch, Network, Radio, Search, ShieldCheck } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import { AXIS, ChartCard, GRID, HBars, TOOLTIP } from "../components/charts";
import { nodeTypeName, relName } from "../components/graphGroup";
import { headline, nameOf, recordTitle, sourceName, useNames } from "../components/plain";
import { useRwConfig } from "../components/reasoning";
import { ReviewBadge, SourceBadge, StateBadge, stateMeta } from "../components/StateBadge";
import {
  Card,
  CardHeader,
  ConfidenceRange,
  Drawer,
  EmptyState,
  EntityLink,
  ErrorState,
  KeyValue,
  LoadingState,
  Meter,
  PageHeader,
  Segmented,
  StarButton,
  activateRow,
  fmtDate,
  fmtDay,
  humanize,
} from "../components/ui";

const TYPE_GROUPS = ["ALL", "Application", "Vendor", "Control", "Process", "OrgUnit", "FailureMode"] as const;

export function EntityProfilePage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const names = useNames();
  const cfgQ = useRwConfig();
  const [dirFilter, setDirFilter] = useState<string>("ALL");
  const [dirSearch, setDirSearch] = useState("");
  const [selectedSig, setSelectedSig] = useState<any | null>(null);

  const entitiesQ = useQuery({ queryKey: ["entities"], queryFn: () => api.listEntities() });
  const profileQ = useQuery({
    queryKey: ["entityProfile", id],
    queryFn: () => api.getEntityProfile(id!),
    enabled: Boolean(id),
  });
  const sigDetailQ = useQuery({
    queryKey: ["signal", selectedSig?.signal_id],
    queryFn: () => api.getSignal(selectedSig.signal_id),
    enabled: Boolean(selectedSig?.signal_id),
  });

  const entities: any[] = entitiesQ.data?.items || [];
  const filteredDirectory = useMemo(() => {
    const q = dirSearch.trim().toLowerCase();
    return entities
      .filter((e) => dirFilter === "ALL" || e.entity_type === dirFilter)
      .filter((e) => !q || `${e.entity_id} ${e.name} ${e.entity_type}`.toLowerCase().includes(q))
      .sort((a, b) => String(a.entity_type).localeCompare(String(b.entity_type)) || String(a.name).localeCompare(String(b.name)));
  }, [entities, dirFilter, dirSearch]);

  if (!id) {
    return (
      <div className="space-y-4">
        <PageHeader
          eyebrow="Investigate"
          title="Entities & Assets (360°)"
          description="Pick any application, vendor, control, business process, team or risk type to see all signals, controls, blast radius and active risks in one place."
        />
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
            <Segmented
              value={dirFilter}
              onChange={setDirFilter}
              options={TYPE_GROUPS.map((t) => ({
                key: t,
                label: t === "ALL" ? "All" : nodeTypeName(t),
                count: t === "ALL" ? entities.length : entities.filter((e) => e.entity_type === t).length,
              }))}
            />
            <div className="relative w-64">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input value={dirSearch} onChange={(e) => setDirSearch(e.target.value)} placeholder="Filter entities…" aria-label="Filter entities" className="input pl-8" />
            </div>
          </div>
          {entitiesQ.isLoading ? (
            <LoadingState label="Loading entity directory…" />
          ) : entitiesQ.isError ? (
            <ErrorState error={entitiesQ.error} onRetry={() => entitiesQ.refetch()} />
          ) : filteredDirectory.length === 0 ? (
            <EmptyState compact title="No entities match" />
          ) : (
            <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {filteredDirectory.map((e) => (
                <Link
                  key={e.entity_id}
                  to={`/entities/${encodeURIComponent(e.entity_id)}`}
                  className="group rounded-lg border border-rw-border bg-white p-3.5 hover:border-indigo-400 hover:bg-slate-50/50 transition-colors flex flex-col gap-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="chip-slate">{nodeTypeName(e.entity_type)}</span>
                    <span className="font-mono text-[11px] text-slate-500">{e.entity_id}</span>
                  </div>
                  <div className="text-sm font-semibold text-slate-900 group-hover:text-indigo-700 truncate">{e.name}</div>
                  {e.attributes?.notes && <div className="text-[11px] text-slate-500 line-clamp-1">{String(e.attributes.notes)}</div>}
                  <div className="mt-auto pt-1 flex items-center justify-between text-[11px] text-slate-500">
                    <span>{e.attributes?.owner_ou ? `Owner: ${nameOf(String(e.attributes.owner_ou), names)}` : e.attributes?.tier ? String(e.attributes.tier) : "View 360 profile"}</span>
                    <ArrowRight className="w-3.5 h-3.5 text-slate-400 group-hover:text-indigo-700" />
                  </div>
                </Link>
              ))}
            </div>
          )}
        </Card>
      </div>
    );
  }

  const p = profileQ.data;
  const ent = p?.entity;
  const attrs = (ent?.attributes || {}) as Record<string, any>;
  const emerge = Number(cfgQ.data?.rules?.thresholds?.emerge ?? 0.74);
  const watch = Number(cfgQ.data?.rules?.thresholds?.watch ?? 0.3);
  const peakHyp = p?.hypotheses?.[0];
  const activeInsights = (p?.insights || []).filter((i) => ["EMERGING", "NEEDS_INVESTIGATION", "NOVEL_CANDIDATE", "WATCH"].includes(i.state));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
        <Link to="/entities" className="inline-flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-900">
          ← All entities
        </Link>
        <div className="flex items-center gap-2">
          <label htmlFor="entity-switch" className="text-slate-500">
            Jump to:
          </label>
          <select
            id="entity-switch"
            value={id}
            onChange={(e) => navigate(`/entities/${encodeURIComponent(e.target.value)}`)}
            className="select !w-64 !py-1"
          >
            {[...entities]
              .sort((a, b) => String(a.name).localeCompare(String(b.name)))
              .map((e) => (
                <option key={e.entity_id} value={e.entity_id}>
                  {e.name} ({nodeTypeName(e.entity_type)})
                </option>
              ))}
          </select>
        </div>
      </div>

      {profileQ.isLoading ? (
        <Card>
          <LoadingState label="Assembling Entity 360 profile…" rows={5} />
        </Card>
      ) : profileQ.isError || !p || !ent ? (
        <ErrorState error={profileQ.error || "Entity not found"} onRetry={() => profileQ.refetch()} />
      ) : (
        <>
          <section className="card">
            <div className="flex flex-wrap items-start justify-between gap-4 px-5 py-4 border-b border-slate-200">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 mb-1">
                  <span className="chip-slate">{nodeTypeName(ent.entity_type)}</span>
                  <span className="font-mono text-xs text-slate-500">{ent.entity_id}</span>
                  {attrs.tier && <span className="chip-slate">{String(attrs.tier)}</span>}
                  {attrs.criticality && <span className="chip-slate">Criticality {String(attrs.criticality)}</span>}
                  <StarButton id={ent.entity_id} label={ent.name} />
                </div>
                <h1 className="text-xl font-semibold text-slate-900 tracking-[-0.01em]">{ent.name}</h1>
                {attrs.notes && <p className="text-xs text-slate-600 mt-0.5">{String(attrs.notes)}</p>}
              </div>
              <div className="flex flex-wrap gap-2">
                <Link to={`/signals?entity=${encodeURIComponent(ent.entity_id)}`} className="btn-secondary">
                  <Radio className="w-3.5 h-3.5" /> Filter signals
                </Link>
                <Link to={`/graph?focus=${encodeURIComponent(ent.entity_id)}`} className="btn-secondary">
                  <GitBranch className="w-3.5 h-3.5" /> Open in graph
                </Link>
              </div>
            </div>

            <dl className="grid grid-cols-2 md:grid-cols-5 gap-px bg-slate-200 [&>*]:bg-white">
              <div className="px-5 py-3">
                <dt className="text-[11px] text-slate-500">Accountable owner</dt>
                <dd className="text-sm font-semibold text-slate-900 mt-1">
                  {p.owners.length ? (
                    <div className="flex flex-wrap gap-1">
                      {p.owners.map((o) => (
                        <EntityLink key={o.id} id={o.id} label={o.name} />
                      ))}
                    </div>
                  ) : attrs.owner_ou ? (
                    <EntityLink id={String(attrs.owner_ou)} label={nameOf(String(attrs.owner_ou), names)} />
                  ) : (
                    <span className="text-slate-500 font-normal">Unassigned</span>
                  )}
                </dd>
              </div>
              <div className="px-5 py-3">
                <dt className="text-[11px] text-slate-500">Peak risk pressure</dt>
                <dd className="text-xl font-semibold tabular-nums text-slate-900 mt-0.5 flex items-center gap-2">
                  {peakHyp ? (
                    <>
                      <span>{Math.round(Number(peakHyp.p_mid) * 100)}%</span>
                      <StateBadge state={peakHyp.state} size="sm" />
                    </>
                  ) : (
                    <span className="text-slate-500 text-sm font-normal">Quiet</span>
                  )}
                </dd>
              </div>
              <div className="px-5 py-3">
                <dt className="text-[11px] text-slate-500">Active insights</dt>
                <dd className={`text-xl font-semibold tabular-nums mt-0.5 ${activeInsights.length ? "text-red-700" : "text-slate-500"}`}>{activeInsights.length}</dd>
              </div>
              <div className="px-5 py-3">
                <dt className="text-[11px] text-slate-500">Blast radius exposure</dt>
                <dd className="text-xl font-semibold tabular-nums text-slate-900 mt-0.5">
                  {p.impact?.found ? `${Math.round(Number(p.impact.score || 0) * 100)}%` : "—"}
                </dd>
              </div>
              <div className="px-5 py-3 col-span-2 md:col-span-1">
                <dt className="text-[11px] text-slate-500">Signals as of {fmtDay(p.as_of)}</dt>
                <dd className="text-xl font-semibold tabular-nums text-slate-900 mt-0.5">{p.signal_total.toLocaleString()}</dd>
              </div>
            </dl>
          </section>

          <div className="grid xl:grid-cols-[1.4fr_1fr] gap-4">
            <ChartCard
              title="Risk pressure over time"
              takeaway={
                p.risk_trend.length
                  ? "Highest daily hypothesis confidence involving this entity, against watch and emergence levels."
                  : "No hypotheses have scored this entity yet."
              }
            >
              {p.risk_trend.length === 0 ? (
                <EmptyState compact title="No risk trend yet" description="Advance the timeline to see daily scores." />
              ) : (
                <div style={{ height: 220 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={p.risk_trend.map((d) => ({ date: d.date, pct: Math.round(d.max_p_mid * 1000) / 10 }))} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                      <CartesianGrid vertical={false} stroke={GRID} />
                      <XAxis dataKey="date" tick={AXIS} tickFormatter={(d: string) => fmtDay(d)} minTickGap={24} tickLine={false} />
                      <YAxis domain={[0, 100]} tick={AXIS} tickFormatter={(v) => `${v}%`} tickLine={false} axisLine={false} />
                      <Tooltip contentStyle={TOOLTIP} formatter={(v: number) => [`${v}%`, "Peak confidence"]} />
                      <ReferenceLine y={emerge * 100} stroke="#B91C1C" strokeDasharray="4 3" label={{ value: "Emergence", position: "insideTopLeft", fontSize: 10, fill: "#B91C1C" }} />
                      <ReferenceLine y={watch * 100} stroke="#64748B" strokeDasharray="4 3" label={{ value: "Watch", position: "insideTopLeft", fontSize: 10, fill: "#64748B" }} />
                      <Area type="monotone" dataKey="pct" stroke="#1F4E7F" fill="#1F4E7F" fillOpacity={0.12} strokeWidth={2} isAnimationActive={false} />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              )}
            </ChartCard>

            <ChartCard title="Signals by source" takeaway={p.signal_total ? `${p.signal_total} non-retracted records linked directly or via the graph.` : "No signals linked yet."}>
              <HBars
                labelWidth={150}
                items={p.signal_by_source.map((s) => ({
                  key: s.key,
                  label: sourceName(s.key),
                  value: s.count,
                  onClick: () => navigate(`/signals?entity=${encodeURIComponent(ent.entity_id)}&type=${encodeURIComponent(s.key)}`),
                }))}
              />
            </ChartCard>
          </div>

          <div className="grid lg:grid-cols-2 gap-4 items-start">
            <Card>
              <CardHeader
                title="Insights & hypotheses on this entity"
                subtitle="Open any raised insight to inspect evidence and record a decision."
              />
              {p.insights.length === 0 && p.hypotheses.length === 0 ? (
                <EmptyState compact title="No tracked risks yet" description="Signals haven't formed a candidate risk on this entity." />
              ) : (
                <div className="space-y-3">
                  {p.insights.map((ins) => (
                    <Link
                      key={ins.insight_id}
                      to={`/insights/${ins.insight_id}`}
                      className="block rounded-lg border border-slate-200 p-3 hover:border-indigo-400 hover:bg-slate-50/50 transition-colors"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <StateBadge state={ins.state} size="sm" />
                        <ReviewBadge status={ins.review_status} />
                        <span className="ml-auto text-xs font-semibold tabular-nums text-slate-900">{Math.round(ins.confidence.p_mid * 100)}%</span>
                      </div>
                      <div className="text-sm font-semibold text-slate-900 mt-1.5">{headline(ins, names).title}</div>
                      <div className="mt-1.5">
                        <ConfidenceRange mid={ins.confidence.p_mid} low={ins.confidence.p_pess} high={ins.confidence.p_opt} color={stateMeta(ins.state).color} showLabels={false} size="sm" />
                      </div>
                    </Link>
                  ))}
                  {p.hypotheses
                    .filter((h) => !p.insights.some((i) => i.hypothesis_id === h.hypothesis_id))
                    .slice(0, 5)
                    .map((h) => (
                      <div key={h.hypothesis_id} className="rounded-lg border border-slate-200 bg-slate-50/60 px-3 py-2 text-xs flex items-center justify-between gap-3">
                        <div>
                          <div className="font-medium text-slate-800">{nameOf(h.failure_mode_id, names)}</div>
                          <div className="text-[11px] text-slate-500">{(h.evidence_ids || []).length} records · below alert threshold</div>
                        </div>
                        <div className="flex items-center gap-2">
                          <StateBadge state={h.state} size="sm" />
                          <span className="font-mono font-semibold text-slate-700 tabular-nums">{Math.round(Number(h.p_mid) * 100)}%</span>
                        </div>
                      </div>
                    ))}
                </div>
              )}
            </Card>

            <Card>
              <CardHeader
                title="Dependencies & blast radius"
                icon={<Network className="w-4 h-4" />}
                subtitle="What this entity relies on, and what would be affected if it fails."
              />
              <div className="space-y-4 text-xs">
                {p.impact?.found && (
                  <div className="rounded-lg border border-rose-200 bg-rose-50/60 p-3 space-y-2.5">
                    <div className="flex items-center justify-between font-semibold text-rose-900">
                      <span>Downstream blast radius</span>
                      <span className="font-mono">{Math.round(Number(p.impact.score || 0) * 100)}% exposure</span>
                    </div>
                    <ChipRow title="Critical processes" items={p.impact.critical_processes || []} />
                    <ChipRow title="Impacted apps" items={p.impact.impacted_apps || []} />
                    <ChipRow title="Controls at risk" items={p.impact.controls_at_risk || []} />
                  </div>
                )}

                <div>
                  <div className="label">Upstream dependencies ({p.upstream.length})</div>
                  {p.upstream.length === 0 ? (
                    <span className="text-slate-500">None mapped</span>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {p.upstream.map((u, i) => (
                        <EntityLink key={`${u.id}-${u.rel}-${i}`} id={u.id} label={`${relName(u.rel)}: ${u.name}`} />
                      ))}
                    </div>
                  )}
                </div>

                <div>
                  <div className="label">Direct downstream / inbound ({p.downstream.length})</div>
                  {p.downstream.length === 0 ? (
                    <span className="text-slate-500">None mapped</span>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {p.downstream.map((d, i) => (
                        <EntityLink key={`${d.id}-${d.rel}-${i}`} id={d.id} label={`${d.name} (${relName(d.rel)})`} />
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </Card>
          </div>

          {(p.telemetry_series.length > 0 || p.controls.length > 0) && (
            <div className="grid lg:grid-cols-2 gap-4 items-start">
              {p.telemetry_series.length > 0 && (
                <Card>
                  <CardHeader
                    title="Telemetry metrics monitored"
                    icon={<Activity className="w-4 h-4" />}
                    subtitle="Click any metric to inspect hourly readings against its rolling baseline."
                  />
                  <div className="grid sm:grid-cols-2 gap-2">
                    {p.telemetry_series.map((ts) => (
                      <Link
                        key={ts.metric_id}
                        to={`/signals?tab=telemetry&entity=${encodeURIComponent(ts.entity_id)}&metric=${encodeURIComponent(ts.metric_id)}`}
                        className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 px-3 py-2 text-xs hover:border-indigo-400 hover:bg-slate-50 transition-colors"
                      >
                        <span className="font-medium text-slate-800 truncate">{humanize(ts.metric_id)}</span>
                        {ts.episodes > 0 ? (
                          <span className="chip bg-orange-50 text-orange-800 border-orange-200 shrink-0">{ts.episodes} episode{ts.episodes > 1 ? "s" : ""}</span>
                        ) : (
                          <span className="text-[11px] text-slate-500 shrink-0">Normal</span>
                        )}
                      </Link>
                    ))}
                  </div>
                </Card>
              )}

              {p.controls.length > 0 && (
                <Card>
                  <CardHeader
                    title="Controls & assurance"
                    icon={<ShieldCheck className="w-4 h-4" />}
                    actions={<Link to="/controls" className="text-xs font-semibold text-indigo-700 hover:underline">All controls →</Link>}
                  />
                  <div className="divide-y divide-slate-100 text-xs">
                    {p.controls.map((c: any) => (
                      <div key={c.control_id} className="py-2 flex items-center justify-between gap-3">
                        <div className="min-w-0">
                          <EntityLink id={c.control_id} label={c.name} className="font-medium text-slate-900 hover:text-indigo-700 hover:underline truncate block" />
                          <div className="text-[11px] text-slate-500">
                            Last test: {c.last_test_date ? fmtDate(c.last_test_date) : "Never"} · {c.last_result} · 30d pressure: {c.evidence_pressure_30d}
                          </div>
                        </div>
                        <div className="flex flex-wrap gap-1 justify-end">
                          {(c.flags || []).length === 0 ? (
                            <span className="chip bg-emerald-50 text-emerald-700 border-emerald-200">OK</span>
                          ) : (
                            c.flags.map((f: string) => (
                              <span key={f} className="chip bg-rose-50 text-rose-700 border-rose-200">
                                {humanize(f)}
                              </span>
                            ))
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </Card>
              )}
            </div>
          )}

          <Card>
            <CardHeader
              title="Recent records naming this entity"
              subtitle={`Showing up to 100 of ${p.signal_total.toLocaleString()} records.`}
              actions={
                <Link to={`/signals?entity=${encodeURIComponent(ent.entity_id)}`} className="text-xs font-semibold text-indigo-700 hover:underline">
                  View all in Signals →
                </Link>
              }
            />
            {p.signals.length === 0 ? (
              <EmptyState compact title="No signals yet" />
            ) : (
              <div className="table-wrap max-h-[420px] overflow-y-auto scrollbar-thin">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Kind</th>
                      <th>Record</th>
                      <th>Happened</th>
                      <th className="w-28">Severity</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {p.signals.map((s: any) => (
                      <tr key={s.signal_id} {...activateRow(() => setSelectedSig(s), `Open ${recordTitle(s.title, names)}`)}>
                        <td>
                          <SourceBadge type={s.source_type} />
                        </td>
                        <td className="max-w-md">
                          <div className="text-slate-800 truncate">{recordTitle(s.title, names)}</div>
                          <div className="font-mono text-[11px] text-slate-500">{s.source_record_id}</div>
                        </td>
                        <td className="font-mono text-[11px] text-slate-600 whitespace-nowrap">{fmtDate(s.event_time)}</td>
                        <td>
                          <div className="flex items-center gap-2">
                            <Meter value={Number(s.severity) || 0} max={1} color={Number(s.severity) >= 0.7 ? "#B91C1C" : Number(s.severity) >= 0.4 ? "#B45309" : "#94A3B8"} />
                            <span className="text-[11px] tabular-nums text-slate-600">{Math.round((Number(s.severity) || 0) * 100)}%</span>
                          </div>
                        </td>
                        <td className="text-slate-700">{s.status || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Drawer
            open={Boolean(selectedSig)}
            onClose={() => setSelectedSig(null)}
            title={selectedSig ? recordTitle(selectedSig.title, names) : ""}
            subtitle={selectedSig ? `${sourceName(selectedSig.source_type)} · ${selectedSig.source_record_id}` : ""}
          >
            {selectedSig && (
              <div className="space-y-4 text-xs">
                {selectedSig.description && <p className="text-sm text-slate-700 leading-relaxed">{selectedSig.description}</p>}
                {sigDetailQ.isLoading && <LoadingState label="Loading full record…" rows={2} />}
                <KeyValue
                  items={[
                    ["Signal ID", <span className="font-mono">{selectedSig.signal_id}</span>],
                    ["Happened", <span className="font-mono">{fmtDate(selectedSig.event_time)}</span>],
                    ["Became known", <span className="font-mono">{fmtDate(selectedSig.available_at)}</span>],
                    ["Severity", `${Math.round((Number(selectedSig.severity) || 0) * 100)}%`],
                    ["Status", selectedSig.status || "—"],
                  ]}
                />
                <details className="rounded-lg border border-slate-200">
                  <summary className="cursor-pointer px-3 py-2 font-medium text-slate-700 flex items-center gap-1.5">
                    <FileJson className="w-3.5 h-3.5" /> Raw JSON
                  </summary>
                  <pre className="px-3 pb-3 text-[11px] font-mono text-slate-600 overflow-x-auto whitespace-pre-wrap">
                    {JSON.stringify({ ...selectedSig, ...(sigDetailQ.data || {}) }, null, 2)}
                  </pre>
                </details>
              </div>
            )}
          </Drawer>
        </>
      )}
    </div>
  );
}

function ChipRow({ title, items }: { title: string; items: { id: string; name?: string }[] }) {
  if (!items.length) return null;
  return (
    <div>
      <div className="text-[11px] font-medium text-rose-800 mb-1">{title}</div>
      <div className="flex flex-wrap gap-1">
        {items.map((x) => (
          <EntityLink key={x.id} id={x.id} label={x.name || x.id} className="chip bg-white border-rose-200 text-rose-900 hover:border-rose-400" />
        ))}
      </div>
    </div>
  );
}

export function EntityDirectoryIcon() {
  return <Building2 className="w-4 h-4" />;
}
