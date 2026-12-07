import React, { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, AlertCircle, Download, FileJson, FileSpreadsheet, GitCompare, PlusCircle, Radio, Search, ShieldAlert, Upload } from "lucide-react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, getRole } from "../api/client";
import { ReviewBadge, SourceBadge, StateBadge } from "../components/StateBadge";
import { Card, CardHeader, Drawer, EmptyState, EntityLink, ErrorState, KeyValue, LoadingState, Meter, PageHeader, Tabs, activateRow, fmtDate, humanize, qualityFlags } from "../components/ui";
import { useToast } from "../components/toast";
import { ChartCard, DayBars, HBars } from "../components/charts";
import { flagText, headline, nameOf, recordTitle, sourceName, useNames } from "../components/plain";

const SOURCE_TYPES = ["ORE", "INCIDENT", "CONTROL_TEST", "ISSUE", "DEFECT", "KRI", "SECURITY_ALERT", "COMPLAINT", "CHANGE", "BUSINESS_EVENT", "ANOMALY_EPISODE", "BURST_EPISODE"];
const INJECT_TYPES = SOURCE_TYPES.slice(0, 10);

type TabKey = "signals" | "telemetry" | "quarantine" | "inject";
type Prefill = { type: string; json: string } | null;

export function SignalsPage() {
  const [params, setParams] = useSearchParams();
  const urlTab = params.get("tab") as TabKey | null;
  const tab: TabKey = urlTab && ["signals", "telemetry", "quarantine", "inject"].includes(urlTab) ? urlTab : "signals";
  const setTab = (next: TabKey) =>
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        if (next === "signals") n.delete("tab");
        else n.set("tab", next);
        return n;
      },
      { replace: true }
    );
  const [prefill, setPrefill] = useState<Prefill>(null);
  const sigCountQ = useQuery({ queryKey: ["signals", "", "", "", "", 0], queryFn: () => api.listSignals({ limit: 80 }) });
  const quarQ = useQuery({ queryKey: ["quarantine"], queryFn: api.getQuarantine });

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Monitor"
        title="Signals"
        description="What has come in, from where, and how serious it is."
      />
      <SignalsOverview />
      <Tabs<TabKey>
        value={tab}
        onChange={setTab}
        tabs={[
          { key: "signals", label: "Records", icon: <Radio className="w-3.5 h-3.5" />, count: sigCountQ.data?.total },
          { key: "telemetry", label: "Telemetry & baselines", icon: <Activity className="w-3.5 h-3.5" /> },
          { key: "quarantine", label: "Quarantine", icon: <ShieldAlert className="w-3.5 h-3.5" />, count: (quarQ.data?.items || []).length },
          { key: "inject", label: "Add or upload", icon: <PlusCircle className="w-3.5 h-3.5" /> },
        ]}
      />
      {tab === "signals" && <RecordsTab />}
      {tab === "telemetry" && <TelemetryTab />}
      {tab === "quarantine" && (
        <QuarantineTab
          q={quarQ}
          onFixResend={(sourceType, payload) => {
            setPrefill({ type: sourceType, json: JSON.stringify([payload], null, 2) });
            setTab("inject");
          }}
        />
      )}
      {tab === "inject" && <InjectTab prefill={prefill} onClearPrefill={() => setPrefill(null)} />}
    </div>
  );
}

/* ---------------------------- Overview ---------------------------- */

function SignalsOverview() {
  const q = useQuery({ queryKey: ["analytics"], queryFn: api.getAnalytics });
  const names = useNames();
  if (q.isLoading) return <Card><LoadingState label="Counting records…" /></Card>;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const s = q.data!.signals;
  if (!s.total) return <Card><EmptyState compact title="No records yet" description="Advance the timeline to bring records in." /></Card>;
  const busiest = s.by_day.reduce((a, b) => (b.total > a.total ? b : a), s.by_day[0]);
  const top = s.by_source[0];
  const serious = s.severity.slice(3).reduce((n, b) => n + b.count, 0);
  return (
    <div className="space-y-4">
      <ChartCard title="Records per day" takeaway={`${s.total.toLocaleString()} records so far. Busiest day: ${busiest.date} with ${busiest.total}.`}>
        <DayBars data={s.by_day.map((d) => ({ date: d.date, count: d.total }))} name="Records" />
      </ChartCard>
      <div className="grid lg:grid-cols-3 gap-4">
        <ChartCard title="Where they come from" takeaway={`${sourceName(top.key)} is the largest source (${Math.round((top.count / s.total) * 100)}%).`}>
          <HBars labelWidth={150} items={s.by_source.map((x) => ({ key: x.key, label: sourceName(x.key), value: x.count }))} />
        </ChartCard>
        <ChartCard title="What they mention most" takeaway="Systems and things named in the most records.">
          <HBars labelWidth={170} items={s.top_entities.filter((x) => names.has(x.key)).map((x) => ({ key: x.key, label: nameOf(x.key, names), value: x.count }))} />
        </ChartCard>
        <ChartCard title="How serious each record is" takeaway={`Only ${serious.toLocaleString()} of ${s.total.toLocaleString()} are above 60%: most signals are weak on their own.`}>
          <HBars labelWidth={70} items={s.severity.map((b) => ({ key: b.band, label: b.band, value: b.count }))} />
        </ChartCard>
      </div>
    </div>
  );
}

/* ---------------------------- Records ---------------------------- */

function RecordsTab() {
  const names = useNames();
  // Filters live in the address, so Back returns to the same list and a filtered view can be shared.
  const [params, setParams] = useSearchParams();
  const sourceType = params.get("type") || "";
  const entity = params.get("entity") || "";
  const flagFilter = params.get("flags") || "";
  const q = params.get("q") || "";
  const showSetAside = params.get("setaside") === "1";
  const [pageSize, setPageSize] = useState(200);
  const [cursor, setCursor] = useState(0);
  useEffect(() => {
    setCursor(0);
  }, [sourceType, entity, flagFilter, q, showSetAside, pageSize]);

  const setParam = (k: string, v: string) =>
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        if (v) n.set(k, v);
        else n.delete(k);
        return n;
      },
      { replace: true }
    );
  const [selected, setSelected] = useState<any | null>(null);

  const sigQ = useQuery({
    queryKey: ["signals", sourceType, entity, flagFilter, q, pageSize, cursor],
    queryFn: () =>
      api.listSignals({
        type: sourceType || undefined,
        entity: entity || undefined,
        flags: flagFilter || undefined,
        q: q || undefined,
        limit: pageSize,
        cursor,
      }),
  });
  const entQ = useQuery({ queryKey: ["entities"], queryFn: () => api.listEntities(), staleTime: 5 * 60_000 });
  const insQ = useQuery({ queryKey: ["insights"], queryFn: () => api.listInsights() });
  /** Which raised risks each record is evidence for. */
  const risksBySignal = useMemo(() => {
    const m = new Map<string, { id: string; title: string }[]>();
    for (const ins of insQ.data?.items || []) {
      for (const e of ins.evidence) {
        const list = m.get(e.signal_id) || [];
        list.push({ id: ins.insight_id, title: headline(ins, names).title });
        m.set(e.signal_id, list);
      }
    }
    return m;
  }, [insQ.data, names]);
  const detailQ = useQuery({ queryKey: ["signal", selected?.signal_id], queryFn: () => api.getSignal(selected.signal_id), enabled: Boolean(selected?.signal_id) });
  const all = sigQ.data?.items || [];
  const setAsideCount = all.filter((s: any) => s.retracted).length;
  const items = showSetAside ? all : all.filter((s: any) => !s.retracted);

  return (
    <Card>
      <div className="flex flex-wrap gap-2 mb-4">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input value={q} onChange={(e) => setParam("q", e.target.value)} placeholder="Search title or description…" aria-label="Search records" className="input pl-8" />
        </div>
        <select aria-label="Kind of record" value={sourceType} onChange={(e) => setParam("type", e.target.value)} className="select !w-48">
          <option value="">All kinds of record</option>
          {SOURCE_TYPES.map((t) => (
            <option key={t} value={t}>
              {sourceName(t)}
            </option>
          ))}
        </select>
        <select aria-label="System or control named" value={entity} onChange={(e) => setParam("entity", e.target.value)} className="select !w-56">
          <option value="">Any system or control</option>
          {[...(entQ.data?.items || [])]
            .filter((e: any) => e.name)
            .sort((a: any, b: any) => String(a.name).localeCompare(String(b.name)))
            .map((e: any) => (
              <option key={e.entity_id || e.id} value={e.entity_id || e.id}>
                {e.name}
              </option>
            ))}
        </select>
        <select aria-label="Data quality flag" value={flagFilter} onChange={(e) => setParam("flags", e.target.value)} className="select !w-44">
          <option value="">Any data flag</option>
          <option value="LATE_ARRIVAL">Arrived late</option>
          <option value="UNRESOLVED_ENTITY">Unknown system</option>
          <option value="PII_MASKED">Personal data masked</option>
          <option value="ISOLATED_SPIKE">Isolated spike</option>
        </select>
        <label className="flex items-center gap-1.5 text-xs text-slate-700 px-1" title="Withdrawn at source, or a near-duplicate of a recent complaint. Kept for the record; given no weight.">
          <input type="checkbox" checked={showSetAside} onChange={(e) => setParam("setaside", e.target.checked ? "1" : "")} />
          Show set-aside records{setAsideCount ? ` (${setAsideCount})` : ""}
        </label>
      </div>

      {sigQ.isLoading ? (
        <LoadingState label="Loading records…" />
      ) : sigQ.isError ? (
        <ErrorState error={sigQ.error} onRetry={() => sigQ.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState title="No records match" description="Clear the filters or advance the timeline. Records only appear once they would have been available." />
      ) : (
        <>
          <div className="table-wrap max-h-[620px] overflow-y-auto scrollbar-thin">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Kind</th>
                  <th>Record</th>
                  <th>Happened</th>
                  <th className="w-28" title="How serious this record is on its own, from the source's own rating">Severity</th>
                  <th>Status</th>
                  <th>Part of a raised risk</th>
                  <th>Data notes</th>
                </tr>
              </thead>
              <tbody>
                {items.map((s: any) => (
                  <tr key={s.signal_id} {...activateRow(() => setSelected(s), `Open ${recordTitle(s.title, names)}`)}>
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
                        <Meter value={Number(s.severity) || 0} max={1} color={Number(s.severity) >= 0.7 ? "#E11D48" : Number(s.severity) >= 0.4 ? "#F59E0B" : "#94A3B8"} />
                        <span className="text-[11px] tabular-nums text-slate-600">{Math.round((Number(s.severity) || 0) * 100)}%</span>
                      </div>
                    </td>
                    <td>
                      {s.retracted ? (
                        <span className="chip-slate" title="Withdrawn at source, or a near-duplicate of a recent complaint. Kept for the record; given no weight.">
                          Set aside
                        </span>
                      ) : (
                        <span className="text-slate-700">{s.status || "—"}</span>
                      )}
                    </td>
                    <td className="text-xs">
                      {(risksBySignal.get(s.signal_id) || []).slice(0, 2).map((r) => (
                        <Link key={r.id} to={`/insights/${r.id}`} onClick={(e) => e.stopPropagation()} className="block font-medium text-rw-accent hover:underline truncate max-w-[180px]">
                          {r.title}
                        </Link>
                      ))}
                      {!risksBySignal.get(s.signal_id) && <span className="text-slate-500">—</span>}
                    </td>
                    <td>
                      <div className="flex flex-wrap gap-1">
                        {qualityFlags(s.flags).map((f: string) => (
                          <span key={f} className="chip bg-amber-50 text-amber-800 border-amber-200">
                            {flagText(f)}
                          </span>
                        ))}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 mt-3">
            <p className="text-xs text-slate-500 tabular-nums">
              Showing {items.length === 0 ? 0 : cursor + 1}–{cursor + all.length} of {(sigQ.data?.total ?? items.length).toLocaleString()} records
              {!showSetAside && setAsideCount ? ` (${setAsideCount} set-aside hidden on page)` : ""}. Open a row for full details.
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Records per page"
                value={pageSize}
                onChange={(e) => setPageSize(Number(e.target.value))}
                className="select !w-auto !py-1 text-xs"
              >
                <option value={100}>100 / page</option>
                <option value={200}>200 / page</option>
                <option value={500}>500 / page</option>
              </select>
              <button
                type="button"
                disabled={cursor <= 0 || sigQ.isFetching}
                onClick={() => setCursor((c) => Math.max(0, c - pageSize))}
                className="btn-secondary !py-1"
              >
                ← Previous
              </button>
              <button
                type="button"
                disabled={sigQ.data?.next_cursor == null || sigQ.isFetching}
                onClick={() => sigQ.data?.next_cursor != null && setCursor(sigQ.data.next_cursor)}
                className="btn-secondary !py-1"
              >
                Next →
              </button>
            </div>
          </div>
        </>
      )}

      <Drawer
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={selected ? recordTitle(selected.title, names) : ""}
        subtitle={
          selected && (
            <span className="flex items-center gap-2">
              <SourceBadge type={selected.source_type} /> <span className="font-mono">{selected.source_record_id}</span>
            </span>
          )
        }
      >
        {selected && <SignalDetail base={selected} detail={detailQ.data} loading={detailQ.isLoading} />}
      </Drawer>
    </Card>
  );
}

function SignalDetail({ base, detail, loading }: { base: any; detail?: Record<string, any>; loading: boolean }) {
  const names = useNames();
  const d = { ...base, ...(detail || {}) };
  const skip = new Set(["title", "description", "payload", "raw", "flags", "entities"]);
  const simple = Object.entries(d).filter(([k, v]) => !skip.has(k) && (v == null || typeof v !== "object"));
  const refs = Object.values((d.entity_refs || {}) as Record<string, string[]>).flat();
  return (
    <div className="space-y-5 text-xs">
      {d.description && <p className="text-sm text-slate-700 leading-relaxed">{d.description}</p>}
      {refs.length > 0 && (
        <div>
          <div className="label">Referenced entities</div>
          <div className="flex flex-wrap gap-1.5">
            {Array.from(new Set(refs)).map((eid) => (
              <EntityLink key={eid} id={eid} label={nameOf(eid, names)} />
            ))}
          </div>
        </div>
      )}
      {(d.flags || []).length > 0 && (
        <div className="flex flex-wrap gap-1">
          {d.flags.map((f: string) => (
            <span key={f} className="chip bg-amber-50 text-amber-800 border-amber-200">
              {flagText(f)}
            </span>
          ))}
        </div>
      )}
      {loading && <LoadingState label="Loading full record…" rows={2} />}
      <div>
        <div className="label">Fields</div>
        <KeyValue items={simple.map(([k, v]) => [humanize(k), <span className="font-mono">{v == null ? "—" : String(v)}</span>])} />
      </div>
      <details className="rounded-lg border border-slate-200">
        <summary className="cursor-pointer px-3 py-2 font-medium text-slate-700 flex items-center gap-1.5">
          <FileJson className="w-3.5 h-3.5" /> Raw JSON
        </summary>
        <pre className="px-3 pb-3 text-[11px] font-mono text-slate-600 overflow-x-auto whitespace-pre-wrap">{JSON.stringify(d, null, 2)}</pre>
      </details>
    </div>
  );
}

/* ---------------------------- Telemetry ---------------------------- */

function TelemetryTab() {
  const names = useNames();
  const [params, setParams] = useSearchParams();
  const seriesQ = useQuery({ queryKey: ["timeseriesSeries"], queryFn: api.listTimeseriesSeries });
  const series = seriesQ.data?.items || [];

  const apps = useMemo(() => {
    const ids = Array.from(new Set(series.map((s) => s.entity_id)));
    return ids.length ? ids : ["APP-MOB", "APP-IAM", "APP-PGW", "APP-CRD", "APP-LDG", "APP-WEB", "APP-FRD", "APP-P2P", "APP-NTF", "APP-MKT", "APP-CRM"];
  }, [series]);

  const urlApp = params.get("entity") || "";
  const urlMetric = params.get("metric") || "";
  const app = apps.includes(urlApp) ? urlApp : apps[0];
  const metricsForApp = useMemo(() => {
    const m = series.filter((s) => s.entity_id === app);
    if (m.length) return m;
    const base = [
      { entity_id: app, metric_id: "error_rate_pct", episodes: 0 },
      { entity_id: app, metric_id: "latency_p95_ms", episodes: 0 },
      { entity_id: app, metric_id: "cpu_pct", episodes: 0 },
      { entity_id: app, metric_id: "request_count", episodes: 0 },
    ];
    if (urlMetric && !base.some((b) => b.metric_id === urlMetric)) {
      return [{ entity_id: app, metric_id: urlMetric, episodes: 0 }, ...base];
    }
    return base;
  }, [series, app, urlMetric]);
  const metric =
    urlMetric && (series.length === 0 || metricsForApp.some((m) => m.metric_id === urlMetric))
      ? urlMetric
      : metricsForApp[0].metric_id;

  const setSeries = (nextApp: string, nextMetric?: string) =>
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        n.set("tab", "telemetry");
        n.set("entity", nextApp);
        if (nextMetric) n.set("metric", nextMetric);
        else n.delete("metric");
        return n;
      },
      { replace: true }
    );

  const hotSeries = useMemo(() => series.filter((s) => s.episodes > 0), [series]);
  const tsQ = useQuery({ queryKey: ["telemetry", metric, app], queryFn: () => api.getTimeseries(metric, app), enabled: Boolean(metric && app) });
  const ts = tsQ.data;

  const data = useMemo(
    () =>
      (ts?.points || []).map((p) => ({
        ts: p.ts,
        label: p.ts.slice(5, 13).replace("T", " "),
        value: p.value,
        median: p.median,
        band: p.lower != null && p.upper != null ? [p.lower, p.upper] : null,
      })),
    [ts]
  );
  const labelFor = (iso: string, dir: "start" | "end") => {
    const pts = data.map((d) => d.ts);
    if (!pts.length) return undefined;
    const hit = dir === "start" ? data.find((d) => d.ts >= iso) : [...data].reverse().find((d) => d.ts <= iso);
    return hit?.label;
  };

  return (
    <Card>
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <EntityLink id={app} label={nameOf(app, names)} className="hover:text-rw-accent hover:underline" />
            <span>· {humanize(metric)}</span>
          </span>
        }
        icon={<Activity className="w-4 h-4" />}
        subtitle="Blue is the observed value. Grey band is the normal range (rolling median ± MAD). Orange areas are anomaly episodes; red areas are missing data."
        actions={
          <>
            <select aria-label="Application" value={app} onChange={(e) => setSeries(e.target.value)} className="select !w-64">
              {apps.map((a) => (
                <option key={a} value={a}>
                  {nameOf(a, names)}
                </option>
              ))}
            </select>
            <select aria-label="Metric" value={metric} onChange={(e) => setSeries(app, e.target.value)} className="select !w-56">
              {metricsForApp.map((m) => (
                <option key={m.metric_id} value={m.metric_id}>
                  {humanize(m.metric_id)}
                  {m.episodes > 0 ? ` (${m.episodes} episode${m.episodes > 1 ? "s" : ""})` : ""}
                </option>
              ))}
            </select>
          </>
        }
      />
      {hotSeries.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 mb-3 text-[11px]">
          <span className="text-slate-500 mr-1">Series with anomaly episodes:</span>
          {hotSeries.map((s) => {
            const active = s.entity_id === app && s.metric_id === metric;
            return (
              <button
                key={`${s.entity_id}:${s.metric_id}`}
                type="button"
                onClick={() => setSeries(s.entity_id, s.metric_id)}
                className={`chip transition-colors ${
                  active ? "bg-orange-600 text-white border-orange-600" : "bg-orange-50 text-orange-800 border-orange-200 hover:border-orange-400"
                }`}
              >
                {nameOf(s.entity_id, names)} · {humanize(s.metric_id)} ({s.episodes})
              </button>
            );
          })}
        </div>
      )}
      {tsQ.isLoading ? (
        <LoadingState label="Loading telemetry…" />
      ) : tsQ.isError ? (
        <ErrorState error={tsQ.error} onRetry={() => tsQ.refetch()} />
      ) : data.length === 0 ? (
        <EmptyState title="No telemetry for this series yet" description="Advance the timeline or pick another application/metric." />
      ) : (
        <>
          <div className="h-80">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={data} margin={{ top: 8, right: 12, left: -8, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#EEF2F7" vertical={false} />
                <XAxis dataKey="label" tick={{ fontSize: 10, fill: "#64748B" }} minTickGap={40} />
                <YAxis tick={{ fontSize: 10, fill: "#64748B" }} domain={[0, "auto"]} allowDataOverflow />
                <Tooltip contentStyle={{ fontSize: 11, borderRadius: 8, border: "1px solid #E2E8F0" }} />
                {(ts?.episodes || []).map((ep) => {
                  const x1 = labelFor(ep.start, "start");
                  const x2 = labelFor(ep.end || data[data.length - 1].ts, "end");
                  return x1 && x2 ? <ReferenceArea key={ep.episode_id} x1={x1} x2={x2} fill="#F97316" fillOpacity={0.12} ifOverflow="hidden" /> : null;
                })}
                {(ts?.gaps || []).map((g, i) => {
                  const x1 = labelFor(g.start, "start");
                  const x2 = labelFor(g.end, "end");
                  return x1 && x2 ? <ReferenceArea key={`g${i}`} x1={x1} x2={x2} fill="#E11D48" fillOpacity={0.1} ifOverflow="hidden" /> : null;
                })}
                <Area type="monotone" dataKey="band" stroke="none" fill="#94A3B8" fillOpacity={0.18} name="Normal range" isAnimationActive={false} />
                <Line type="monotone" dataKey="median" stroke="#94A3B8" strokeDasharray="3 3" dot={false} name="Baseline median" isAnimationActive={false} />
                <Line type="monotone" dataKey="value" stroke="#2563EB" strokeWidth={1.8} dot={false} name={`Observed (${ts?.unit || ""})`} isAnimationActive={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>

          <div className="grid md:grid-cols-2 gap-3 mt-4 text-xs">
            <div className="rounded-lg border border-slate-200 p-3">
              <div className="font-semibold text-slate-800 mb-2">Anomaly episodes ({(ts?.episodes || []).length})</div>
              {(ts?.episodes || []).length === 0 ? (
                <p className="text-slate-500">None in this window.</p>
              ) : (
                <ul className="space-y-1.5">
                  {ts!.episodes.map((ep) => (
                    <li key={ep.episode_id} className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] text-slate-700">
                        {fmtDate(ep.start)} → {ep.end ? fmtDate(ep.end) : "ongoing"}
                      </span>
                      <span className="chip bg-orange-50 text-orange-800 border-orange-200">
                        {humanize(ep.kind)} · peak z {ep.peak_z.toFixed(1)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="rounded-lg border border-slate-200 p-3">
              <div className="font-semibold text-slate-800 mb-2">Missing data ({(ts?.gaps || []).length})</div>
              {(ts?.gaps || []).length === 0 ? (
                <p className="text-slate-500">No telemetry gaps detected.</p>
              ) : (
                <ul className="space-y-1.5">
                  {ts!.gaps.map((g, i) => (
                    <li key={i} className="font-mono text-[11px] text-rose-700">
                      {g.missing_points} points missing · {g.start.slice(0, 13).replace("T", " ")} → {g.end.slice(0, 13).replace("T", " ")}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </>
      )}
    </Card>
  );
}

/* ---------------------------- Quarantine ---------------------------- */

function QuarantineTab({
  q,
  onFixResend,
}: {
  q: { data?: { items: any[] }; isLoading: boolean; isError: boolean; error: unknown; refetch: () => unknown };
  onFixResend: (sourceType: string, payload: Record<string, any>) => void;
}) {
  const items = q.data?.items || [];
  return (
    <Card>
      <CardHeader title="Quarantined records" icon={<AlertCircle className="w-4 h-4" />} subtitle="Records that failed schema or quality checks at ingest. Fix and resend a record to validate RiskWeave's recovery path." />
      {q.isLoading ? (
        <LoadingState />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState title="Nothing in quarantine" description="All records so far passed ingest validation." />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Record</th>
                <th>Source</th>
                <th>Why it was quarantined</th>
                <th>Payload</th>
                <th className="text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {items.map((r: any) => (
                <tr key={r.raw_id}>
                  <td>
                    <div className="font-mono text-[11px] text-slate-800">{r.source_record_id || "—"}</div>
                    <div className="font-mono text-[11px] text-slate-500">{r.raw_id}</div>
                  </td>
                  <td>
                    <SourceBadge type={r.source_type} />
                  </td>
                  <td>
                    <div className="flex flex-wrap gap-1">
                      {(r.quarantine_reasons || []).map((x: string) => (
                        <span key={x} className="chip bg-rose-50 text-rose-700 border-rose-200">
                          {x}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="max-w-sm">
                    <details>
                      <summary className="cursor-pointer text-indigo-600 text-[11px]">View</summary>
                      <pre className="mt-1 text-[11px] font-mono text-slate-600 whitespace-pre-wrap break-all">{JSON.stringify(r.payload, null, 2)}</pre>
                    </details>
                  </td>
                  <td className="text-right">
                    <button
                      type="button"
                      onClick={() => onFixResend(String(r.source_type), r.payload || {})}
                      className="btn-ghost !py-1 text-indigo-700 hover:bg-indigo-50"
                    >
                      Fix &amp; resend
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

/* ---------------------------- Inject ---------------------------- */

/** One working example per source, using the field names in code/config/source_mappings.yaml. */
function sampleFor(type: string, simNow?: string): Record<string, unknown>[] {
  const now = simNow ? Date.parse(simNow) : Date.parse("2026-10-08T12:00:00Z");
  const at = (hoursBefore: number) => new Date(now - hoursBefore * 3_600_000).toISOString().replace(".000Z", "Z");
  const happened = at(3);
  const reported = at(1);
  const title = "Manual test: repeated failed logins on mobile";
  const description = "Synthetic credential stuffing record entered by hand";
  const samples: Record<string, Record<string, unknown>> = {
    ORE: { ore_id: "ORE-DEMO-901", event_date: happened, reported_at: reported, title, description, event_type: "External Fraud", gross_loss_amount: 15000, app_ids: "APP-MOB", status: "Open" },
    INCIDENT: { incident_id: "INC-DEMO-901", version: 1, start_time: happened, reported_at: reported, title, description, severity: "Sev2", status: "Open", app_ids: "APP-MOB", customers_affected: 120 },
    CONTROL_TEST: { test_id: "CT-DEMO-901", control_id: "CTL-IAM-01", test_date: happened, reported_at: reported, result: "Ineffective", sample_size: 25, exceptions: 6, tester_notes: description },
    ISSUE: { issue_id: "ISS-DEMO-901", version: 1, opened_at: happened, reported_at: reported, title, description, severity: "High", status: "Open", app_ids: "APP-MOB", control_ids: "CTL-IAM-01" },
    DEFECT: { defect_id: "DEF-DEMO-901", created_at: happened, reported_at: reported, app_id: "APP-MOB", component: "login", title, description, priority: "P2", status: "Open" },
    KRI: { obs_id: "KRI-OBS-DEMO-901", kri_id: "KRI-01", period_end: happened, reported_at: reported, value: 31, rag: "Red", commentary: description },
    SECURITY_ALERT: { alert_id: "ALT-DEMO-901", detected_at: happened, reported_at: reported, alert_type: "credential_stuffing", severity: "High", app_id: "APP-MOB", count_events: 400, status: "Open", analyst_note: description },
    COMPLAINT: { complaint_id: "CMP-DEMO-901", received_at: happened, reported_at: reported, channel: "phone", product: "P2P", category: "Login", text: "Customer says someone else signed in and moved money", app_id: "APP-MOB", resolution_status: "Open" },
    CHANGE: { change_id: "CHG-DEMO-901", planned_start: happened, actual_start: happened, reported_at: reported, app_id: "APP-MOB", change_type: "Release", title: "Manual test: mobile login release", description, risk_rating: "High", outcome: "Successful" },
    BUSINESS_EVENT: { event_id: "EVT-DEMO-901", start_time: happened, end_time: reported, reported_at: reported, event_type: "campaign", title: "Manual test: marketing campaign", description: "Higher login volume expected", app_ids: "APP-MOB" },
  };
  return [samples[type] || samples.ORE];
}

const INJECT_LABELS: Record<string, string> = {
  ORE: "Loss event (ORE)",
  INCIDENT: "Incident",
  CONTROL_TEST: "Control test",
  ISSUE: "Issue",
  DEFECT: "Defect",
  KRI: "Risk indicator (KRI)",
  SECURITY_ALERT: "Security alert",
  COMPLAINT: "Complaint",
  CHANGE: "Change",
  BUSINESS_EVENT: "Business event",
};

function InjectTab({ prefill, onClearPrefill }: { prefill: Prefill; onClearPrefill: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [mode, setMode] = useState<"form" | "json" | "csv">("form");
  const [type, setType] = useState("ORE");
  const simQ = useQuery({ queryKey: ["simState"], queryFn: api.simState });
  const entQ = useQuery({ queryKey: ["entities"], queryFn: () => api.listEntities(), staleTime: 5 * 60_000 });
  // null means "show the sample for the chosen source", so it follows the source and the replay date until edited
  const [draft, setDraft] = useState<string | null>(null);
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [result, setResult] = useState<Record<string, any> | null>(null);
  const readOnly = getRole() === "viewer";

  // Guided form state
  const [formApp, setFormApp] = useState("APP-MOB");
  const [formCtrl, setFormCtrl] = useState("CTL-IAM-01");
  const [formTitle, setFormTitle] = useState("Manual test: repeated failed logins on mobile");
  const [formDesc, setFormDesc] = useState("Synthetic credential stuffing record entered by hand");
  const [formSev, setFormSev] = useState("High");

  useEffect(() => {
    if (prefill) {
      setType(prefill.type);
      setDraft(prefill.json);
      setMode("json");
      setResult(null);
      onClearPrefill();
    }
  }, [prefill, onClearPrefill]);

  const guidedRecord = useMemo(() => {
    const base = { ...sampleFor(type, simQ.data?.now)[0] } as Record<string, any>;
    const suffix = String(Date.now()).slice(-4);
    if (base.ore_id) base.ore_id = `ORE-MAN-${suffix}`;
    if (base.incident_id) base.incident_id = `INC-MAN-${suffix}`;
    if (base.test_id) base.test_id = `CT-MAN-${suffix}`;
    if (base.issue_id) base.issue_id = `ISS-MAN-${suffix}`;
    if (base.defect_id) base.defect_id = `DEF-MAN-${suffix}`;
    if (base.obs_id) base.obs_id = `KRI-OBS-MAN-${suffix}`;
    if (base.alert_id) base.alert_id = `ALT-MAN-${suffix}`;
    if (base.complaint_id) base.complaint_id = `CMP-MAN-${suffix}`;
    if (base.change_id) base.change_id = `CHG-MAN-${suffix}`;
    if (base.event_id) base.event_id = `EVT-MAN-${suffix}`;
    if ("title" in base) base.title = formTitle;
    if ("description" in base) base.description = formDesc;
    if ("tester_notes" in base) base.tester_notes = formDesc;
    if ("analyst_note" in base) base.analyst_note = formDesc;
    if ("commentary" in base) base.commentary = formDesc;
    if ("text" in base) base.text = formDesc;
    if ("app_ids" in base) base.app_ids = formApp;
    if ("app_id" in base) base.app_id = formApp;
    if ("control_id" in base) base.control_id = formCtrl;
    if ("control_ids" in base) base.control_ids = formCtrl;
    if ("severity" in base) base.severity = type === "INCIDENT" ? (formSev === "Critical" ? "Sev1" : formSev === "High" ? "Sev2" : "Sev3") : formSev;
    if ("priority" in base) base.priority = formSev === "Critical" ? "P1" : formSev === "High" ? "P2" : "P3";
    if ("result" in base) base.result = formSev === "Critical" || formSev === "High" ? "Ineffective" : "Partially Effective";
    if ("rag" in base) base.rag = formSev === "Critical" || formSev === "High" ? "Red" : "Amber";
    return [base];
  }, [type, simQ.data?.now, formApp, formCtrl, formTitle, formDesc, formSev]);

  const json = draft ?? JSON.stringify(mode === "form" ? guidedRecord : sampleFor(type, simQ.data?.now), null, 2);

  const parsed = useMemo(() => {
    try {
      const v = JSON.parse(json);
      return { ok: true as const, count: Array.isArray(v) ? v.length : 1, value: v };
    } catch (e) {
      return { ok: false as const, error: (e as Error).message };
    }
  }, [json]);

  const m = useMutation({
    mutationFn: () => {
      if (mode === "csv") {
        if (!csvFile) throw new Error("Choose a CSV file first");
        return api.ingestUploadCsv(type, csvFile);
      }
      if (!parsed.ok) throw new Error("Fix the JSON first");
      const records = Array.isArray(parsed.value) ? parsed.value : [parsed.value];
      return api.ingestRecords(type, records, true);
    },
    onSuccess: (res) => {
      setResult(res);
      toast(`Ingested: ${res.accepted ?? 0} accepted, ${(res.quarantined || []).length} quarantined.`, "success");
      qc.invalidateQueries();
    },
    onError: (e: Error) => toast(`Ingest failed: ${e.message}`, "error"),
  });

  const checkDupM = useMutation({
    mutationFn: () =>
      api.checkIntakeSimilar({
        title: formTitle,
        description: formDesc,
        entity_ids: [type === "CONTROL_TEST" ? formCtrl : formApp],
        limit: 4,
      }),
    onError: (e: Error) => toast(`Duplicate check failed: ${e.message}`, "error"),
  });

  const apps = (entQ.data?.items || []).filter((e: any) => e.entity_type === "Application");
  const controls = (entQ.data?.items || []).filter((e: any) => e.entity_type === "Control");

  return (
    <div className="grid lg:grid-cols-[1fr_320px] gap-4 items-start">
      <Card>
        <CardHeader
          title="Add or upload records"
          icon={<Upload className="w-4 h-4" />}
          subtitle="Same PII masking and checks as the replayed data. Records are linked at once and scored at the next simulated day."
          actions={
            <div className="inline-flex rounded-md border border-slate-300 overflow-hidden text-xs">
              {(
                [
                  ["form", "Guided form"],
                  ["json", "Raw JSON"],
                  ["csv", "CSV upload"],
                ] as const
              ).map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => {
                    setMode(k);
                    if (k === "form") setDraft(null);
                  }}
                  className={`px-2.5 py-1 font-medium ${mode === k ? "bg-rw-nav text-white" : "bg-white text-slate-600 hover:bg-slate-50"}`}
                >
                  {lbl}
                </button>
              ))}
            </div>
          }
        />
        <div className="flex flex-wrap items-end gap-3 mb-4">
          <label className="block">
            <span className="label">Source type</span>
            <select value={type} onChange={(e) => { setType(e.target.value); setDraft(null); setResult(null); }} className="select !w-48">
              {INJECT_TYPES.map((t) => (
                <option key={t} value={t}>
                  {INJECT_LABELS[t] || humanize(t)}
                </option>
              ))}
            </select>
          </label>
          {mode !== "csv" && (
            <span className={`text-[11px] ${parsed.ok ? "text-emerald-700" : "text-rose-700"}`}>
              {parsed.ok ? `✓ Valid payload · ${parsed.count} record${parsed.count === 1 ? "" : "s"}` : `JSON error: ${parsed.error}`}
            </span>
          )}
          <button
            onClick={() => m.mutate()}
            disabled={m.isPending || readOnly || (mode === "csv" ? !csvFile : !parsed.ok)}
            className="btn-accent ml-auto"
            title={readOnly ? "Viewers cannot ingest" : undefined}
          >
            <Upload className="w-3.5 h-3.5" /> {m.isPending ? "Ingesting…" : mode === "csv" ? "Upload CSV" : "Ingest and link"}
          </button>
        </div>

        {mode === "form" && (
          <div className="space-y-3">
            <div className="grid sm:grid-cols-2 gap-3">
              {type === "CONTROL_TEST" ? (
                <label className="block">
                  <span className="label">Control</span>
                  <select value={formCtrl} onChange={(e) => setFormCtrl(e.target.value)} className="select">
                    {(controls.length ? controls : [{ entity_id: "CTL-IAM-01", name: "CTL-IAM-01" }]).map((c: any) => (
                      <option key={c.entity_id} value={c.entity_id}>
                        {c.name} ({c.entity_id})
                      </option>
                    ))}
                  </select>
                </label>
              ) : (
                <label className="block">
                  <span className="label">Application</span>
                  <select value={formApp} onChange={(e) => setFormApp(e.target.value)} className="select">
                    {(apps.length ? apps : [{ entity_id: "APP-MOB", name: "Mobile Banking App" }]).map((a: any) => (
                      <option key={a.entity_id} value={a.entity_id}>
                        {a.name} ({a.entity_id})
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className="block">
                <span className="label">Severity / rating</span>
                <select value={formSev} onChange={(e) => setFormSev(e.target.value)} className="select">
                  <option value="Critical">Critical</option>
                  <option value="High">High</option>
                  <option value="Medium">Medium</option>
                  <option value="Low">Low</option>
                </select>
              </label>
            </div>
            <label className="block">
              <span className="label">Title</span>
              <input value={formTitle} onChange={(e) => setFormTitle(e.target.value)} className="input" />
            </label>
            <label className="block">
              <span className="label">Description / notes (PII such as emails, IBANs or cards will be masked automatically)</span>
              <textarea rows={3} value={formDesc} onChange={(e) => setFormDesc(e.target.value)} className="input resize-y" />
            </label>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => checkDupM.mutate()}
                disabled={checkDupM.isPending || (!formTitle.trim() && !formDesc.trim())}
                className="btn-secondary"
              >
                <GitCompare className="w-3.5 h-3.5" />
                {checkDupM.isPending ? "Checking overlap…" : "Check for matching risks & duplicates"}
              </button>
              <span className="text-[11px] text-slate-500">Checks active insights, recent records, and taxonomy modes as of {fmtDate(simQ.data?.now)}.</span>
            </div>
            {checkDupM.data && (
              <div className="rounded-lg border border-rw-border bg-rw-surface p-3 space-y-2.5 text-xs">
                {checkDupM.data.suggested_fms.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-semibold text-slate-700">Likely failure mode:</span>
                    {checkDupM.data.suggested_fms.slice(0, 2).map((fm) => (
                      <span key={fm.failure_mode_id} className="chip bg-white border-slate-200 text-slate-800">
                        {fm.name} ({Math.round(fm.confidence * 100)}%)
                      </span>
                    ))}
                  </div>
                )}
                <div>
                  <div className="font-semibold text-slate-800 mb-1">
                    Similar active/settled insights ({checkDupM.data.similar_insights.length})
                  </div>
                  {checkDupM.data.similar_insights.length === 0 ? (
                    <p className="text-[11px] text-slate-500">No closely matching insights found yet.</p>
                  ) : (
                    <div className="space-y-1.5">
                      {checkDupM.data.similar_insights.map((s) => (
                        <div key={s.insight_id} className="rounded border border-slate-200 bg-white px-2.5 py-1.5 flex flex-wrap items-center justify-between gap-2">
                          <div className="min-w-0 flex items-center gap-1.5 flex-wrap">
                            <Link to={`/insights/${s.insight_id}`} className="font-semibold text-rw-accent hover:underline truncate max-w-[260px]">
                              {s.title}
                            </Link>
                            <StateBadge state={s.state} />
                            <ReviewBadge status={s.review_status} />
                          </div>
                          <span className="text-[11px] font-semibold tabular-nums text-slate-700">{Math.round(s.similarity * 100)}% overlap</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
                {checkDupM.data.matching_signals.length > 0 && (
                  <div>
                    <div className="font-semibold text-slate-800 mb-1">
                      Related recent records ({checkDupM.data.matching_signals.length})
                    </div>
                    <ul className="space-y-1">
                      {checkDupM.data.matching_signals.slice(0, 3).map((ms) => (
                        <li key={ms.signal_id} className="flex items-center justify-between gap-2 text-[11px] text-slate-700">
                          <span className="truncate">
                            <span className="font-mono text-slate-500 mr-1.5">{ms.source_record_id}</span>
                            {ms.title}
                          </span>
                          <span className="tabular-nums text-slate-500 shrink-0">{Math.round(ms.similarity * 100)}%</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
            <details className="rounded border border-slate-200 bg-slate-50 text-xs">
              <summary className="cursor-pointer px-3 py-2 font-medium text-slate-700">Preview generated JSON payload</summary>
              <pre className="px-3 pb-3 text-[11px] font-mono text-slate-600 overflow-x-auto">{json}</pre>
            </details>
          </div>
        )}

        {mode === "json" && (
          <div className="space-y-2">
            <div className="flex justify-end">
              <button type="button" className="btn-ghost !py-1" onClick={() => { setDraft(null); setResult(null); }}>
                Reset sample
              </button>
            </div>
            <textarea
              rows={15}
              spellCheck={false}
              value={json}
              onChange={(e) => setDraft(e.target.value)}
              className={`w-full rounded-lg border bg-slate-950 text-slate-100 font-mono text-[11.5px] leading-relaxed p-3.5 focus:outline-none focus:ring-2 ${
                parsed.ok ? "border-slate-800 focus:ring-indigo-500/40" : "border-rose-400 focus:ring-rose-500/40"
              }`}
            />
          </div>
        )}

        {mode === "csv" && (
          <div className="rounded-lg border-2 border-dashed border-slate-300 bg-slate-50/70 p-6 text-center space-y-3">
            <FileSpreadsheet className="w-7 h-7 text-slate-500 mx-auto" />
            <div className="text-xs text-slate-700">
              Upload a CSV matching <span className="font-mono">code/config/source_mappings.yaml</span> for <b>{INJECT_LABELS[type] || type}</b> (UTF-8 / Excel BOM / Windows-1252 supported, currency &amp; display-name aliases normalized, max 20 MB).
            </div>
            <div className="flex flex-wrap items-center justify-center gap-3">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  const sample = sampleFor(type, simQ.data?.now);
                  const rows = Array.isArray(sample) ? sample : [sample];
                  const cols = Object.keys(rows[0] || {});
                  const esc = (v: any) => {
                    const s = String(v ?? "");
                    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
                  };
                  const csvContent = [cols.join(","), ...rows.map((r) => cols.map((c) => esc((r as Record<string, any>)[c])).join(","))].join("\n");
                  const blob = new Blob(["\uFEFF" + csvContent], { type: "text/csv;charset=utf-8;" });
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement("a");
                  a.href = url;
                  a.download = `${type.toLowerCase()}_template.csv`;
                  a.click();
                  URL.revokeObjectURL(url);
                }}
              >
                <Download className="w-3.5 h-3.5" /> Download CSV template
              </button>
              <input
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => setCsvFile(e.target.files?.[0] || null)}
                className="text-xs text-slate-600 file:mr-3 file:rounded file:border file:border-slate-300 file:bg-white file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-slate-700 hover:file:bg-slate-50"
              />
            </div>
            {csvFile && <div className="text-xs font-mono text-slate-600">Selected: {csvFile.name} ({Math.round(csvFile.size / 1024)} KB)</div>}
          </div>
        )}
      </Card>
      <Card>
        <CardHeader title="Result" />
        {!result ? (
          <EmptyState compact title="Nothing ingested yet" description="Submit a record or CSV batch to see accepted, quarantined and duplicate counts." />
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-3 gap-2 text-center">
              <ResultBox label="Accepted" value={result.accepted ?? 0} cls="text-emerald-600" />
              <ResultBox label="Quarantined" value={(result.quarantined || []).length} cls="text-rose-600" />
              <ResultBox label="Duplicates" value={result.duplicates ?? 0} cls="text-slate-600" />
            </div>
            <details className="text-xs">
              <summary className="cursor-pointer text-indigo-600">Full response</summary>
              <pre className="mt-2 text-[11px] font-mono text-slate-600 whitespace-pre-wrap break-all">{JSON.stringify(result, null, 2)}</pre>
            </details>
          </div>
        )}
      </Card>
    </div>
  );
}

function ResultBox({ label, value, cls }: { label: string; value: number; cls: string }) {
  return (
    <div className="rounded-lg border border-slate-200 py-2.5">
      <div className={`text-xl font-semibold tabular-nums ${cls}`}>{value}</div>
      <div className="text-[11px] text-slate-500">{label}</div>
    </div>
  );
}
