import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, ChevronRight, Download, Link2, Loader2, RefreshCw, Search, ShieldAlert } from "lucide-react";
import { api } from "../api/client";
import { useNames } from "../components/plain";
import { Card, EmptyState, ErrorState, LoadingState, PageHeader, Segmented, activateRow, fmtDate, humanize } from "../components/ui";
import { ChartCard, DayBars, HBars } from "../components/charts";

function summarizeAuditEvent(ev: any): string {
  const p = ev.payload || {};
  if (ev.event_type === "STATE_TRANSITION") {
    return `${p.from_state || "?"} → ${p.to_state || "?"}${p.p_mid != null ? ` (${Math.round(Number(p.p_mid) * 100)}%)` : ""}`;
  }
  if (ev.event_type === "REVIEWER_ACTION") {
    return `${humanize(String(p.action || "action"))}${p.reason_code ? ` [${p.reason_code}]` : ""}${p.reason_text ? `: ${String(p.reason_text).slice(0, 70)}` : ""}`;
  }
  if (ev.event_type === "SCORE_COMPUTED") {
    return `${p.state || ""} · ${p.p_mid != null ? `${Math.round(Number(p.p_mid) * 100)}%` : ""}`;
  }
  if (ev.event_type === "INSIGHT_VERSION_CREATED") {
    return `v${p.version ?? "?"} (${p.state || ""})`;
  }
  if (ev.event_type === "EXPORT") {
    return `${String(p.format || "").toUpperCase()} v${p.version ?? ""}`;
  }
  if (p.tick) return `Tick ${String(p.tick).slice(0, 10)}`;
  return "";
}

export function AuditPage() {
  const [eventType, setEventType] = useState("");
  const [objectId, setObjectId] = useState("");
  const [actorFilter, setActorFilter] = useState<"all" | "human">("all");
  const [open, setOpen] = useState<number | null>(null);
  const names = useNames();
  // The log keeps every replay since the database was created; by default show the current one only.
  const [run, setRun] = useState<"current" | "all">("current");

  const verifyQ = useQuery({ queryKey: ["auditVerify"], queryFn: api.verifyAudit });
  const auditQ = useQuery({
    queryKey: ["audit", eventType, objectId, run],
    queryFn: () => api.listAudit({ event_type: eventType || undefined, object_id: objectId || undefined, limit: 250, latest: true, run }),
  });
  const statsQ = useQuery({ queryKey: ["analytics"], queryFn: api.getAnalytics });
  const stats = run === "current" ? statsQ.data?.audit_run ?? statsQ.data?.audit : statsQ.data?.audit;

  const ver = verifyQ.data;
  const rawEvents: any[] = auditQ.data?.items || [];
  const events = useMemo(
    () => (actorFilter === "human" ? rawEvents.filter((e) => e.actor && e.actor !== "system") : rawEvents),
    [rawEvents, actorFilter]
  );
  const eventTypes = useMemo(() => (stats?.by_type || []).map((t) => t.key).sort(), [stats]);
  const people = (stats?.by_actor || []).filter((a) => a.key !== "system").reduce((n, a) => n + a.count, 0);

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Govern"
        title="Audit Trail"
        description="Every state change and human decision, in an append-only log where each entry is chained to the previous one by SHA-256. Any tampering breaks the chain."
        actions={
          <>
          <Segmented
            value={run}
            onChange={(v) => setRun(v)}
            options={[
              { key: "current" as const, label: "This replay" },
              { key: "all" as const, label: "Everything kept" },
            ]}
          />
          <a href="/api/audit/export?format=jsonl" className="btn-secondary">
            <Download className="w-3.5 h-3.5" /> Export JSONL
          </a>
          </>
        }
      />

      <div
        className={`flex flex-wrap items-center gap-4 rounded-xl border p-4 ${
          verifyQ.isLoading ? "border-slate-200 bg-white" : ver?.valid ? "border-emerald-300 bg-white" : "border-rose-300 bg-rose-50"
        }`}
      >
        <div
          className={`w-11 h-11 rounded-xl flex items-center justify-center ${
            verifyQ.isLoading ? "bg-slate-100 text-slate-500" : ver?.valid ? "bg-emerald-100 text-emerald-700" : "bg-rose-100 text-rose-700"
          }`}
        >
          {verifyQ.isLoading ? <Loader2 className="w-5 h-5 animate-spin" /> : ver?.valid ? <CheckCircle2 className="w-5 h-5" /> : <ShieldAlert className="w-5 h-5" />}
        </div>
        <div className="flex-1 min-w-[200px]">
          <div className="text-sm font-semibold text-slate-900">
            {verifyQ.isLoading ? "Verifying hash chain…" : verifyQ.isError ? "Could not verify" : ver?.valid ? "Integrity verified" : "Integrity alert"}
          </div>
          <div className="text-xs text-slate-600">
            {verifyQ.isError
              ? String((verifyQ.error as Error)?.message || "")
              : ver?.valid
              ? `All ${ver.checked.toLocaleString()} entries ever recorded, across every replay, hash-link correctly. Nothing has been altered or removed.`
              : ver
              ? `Chain breaks${ver.first_broken_seq != null ? ` at entry #${ver.first_broken_seq}` : ""}. Investigate before relying on this history.`
              : ""}
          </div>
        </div>
        <button onClick={() => verifyQ.refetch()} disabled={verifyQ.isFetching} className="btn-secondary">
          <RefreshCw className={`w-3.5 h-3.5 ${verifyQ.isFetching ? "animate-spin" : ""}`} /> Re-verify
        </button>
      </div>

      {stats && stats.total > 0 && (
        <div className="grid lg:grid-cols-3 gap-4">
          <ChartCard className="lg:col-span-2" title="Entries per day" takeaway={`${stats.total.toLocaleString()} entries in total; ${people ? `${people.toLocaleString()} made by people, the rest by the system` : "all by the system, no human decisions yet"}.`}>
            <DayBars data={stats.by_day} name="Entries" />
          </ChartCard>
          <ChartCard title="What gets recorded" takeaway="The eight most frequent kinds of entry.">
            <HBars labelWidth={170} items={stats.by_type.slice(0, 8).map((t) => ({ key: t.key, label: humanize(t.key), value: t.count }))} />
          </ChartCard>
        </div>
      )}

      <Card>
        <div className="flex flex-wrap gap-2 mb-4">
          <select aria-label="Event type" value={eventType} onChange={(e) => setEventType(e.target.value)} className="select !w-60">
            <option value="">All event types</option>
            {eventTypes.map((t) => (
              <option key={t} value={t}>
                {humanize(t)}
              </option>
            ))}
          </select>
          <div className="relative w-64">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input value={objectId} onChange={(e) => setObjectId(e.target.value)} placeholder="Object ID, e.g. INS-…" className="input pl-8 font-mono" />
          </div>
          <Segmented
            value={actorFilter}
            onChange={setActorFilter}
            options={[
              { key: "all" as const, label: "All actors" },
              { key: "human" as const, label: "Human actions only" },
            ]}
          />
          <span className="ml-auto self-center text-[11px] text-slate-500">Showing the latest {events.length}, newest first</span>
        </div>

        {auditQ.isLoading ? (
          <LoadingState label="Loading audit log…" />
        ) : auditQ.isError ? (
          <ErrorState error={auditQ.error} onRetry={() => auditQ.refetch()} />
        ) : events.length === 0 ? (
          <EmptyState title="No audit entries match" description="Clear the filters, or advance the simulation to generate activity." />
        ) : (
          <div className="table-wrap max-h-[640px] overflow-y-auto scrollbar-thin">
            <table className="data-table">
              <thead>
                <tr>
                  <th className="w-16">#</th>
                  <th>Sim date</th>
                  <th>Event</th>
                  <th>Summary</th>
                  <th>Actor</th>
                  <th>Object</th>
                  <th>Hash</th>
                </tr>
              </thead>
              <tbody>
                {events.map((ev) => {
                  const summary = summarizeAuditEvent(ev);
                  const isIns = ev.object_type === "insight" && String(ev.object_id || "").startsWith("INS-");
                  const isEnt = names.has(ev.object_id);
                  return (
                  <React.Fragment key={ev.seq}>
                    <tr {...activateRow(() => setOpen(open === ev.seq ? null : ev.seq), `Entry ${ev.seq}: show details`)} aria-expanded={open === ev.seq}>
                      <td className="font-mono text-slate-500">
                        <span className="inline-flex items-center gap-1">
                          <ChevronRight className={`w-3 h-3 transition ${open === ev.seq ? "rotate-90" : ""}`} />
                          {ev.seq}
                        </span>
                      </td>
                      <td className="font-mono text-[11px]">{fmtDate(ev.sim_time)}</td>
                      <td className="font-medium text-slate-900">{humanize(String(ev.event_type))}</td>
                      <td className="text-slate-600 max-w-xs truncate" title={summary}>{summary || "—"}</td>
                      <td className="font-mono text-[11px] text-slate-600">{ev.actor}</td>
                      <td className="font-mono text-[11px] text-slate-600" onClick={(e) => (isIns || isEnt) && e.stopPropagation()}>
                        <span className="text-slate-500">{ev.object_type}:</span>
                        {isIns ? (
                          <Link to={`/insights/${ev.object_id}`} className="font-semibold text-indigo-700 hover:underline">
                            {ev.object_id}
                          </Link>
                        ) : isEnt ? (
                          <Link to={`/entities/${encodeURIComponent(ev.object_id)}`} className="font-semibold text-indigo-700 hover:underline">
                            {ev.object_id}
                          </Link>
                        ) : (
                          ev.object_id
                        )}
                      </td>
                      <td className="font-mono text-[11px] text-slate-500">
                        <span className="inline-flex items-center gap-1" title={String(ev.hash)}>
                          <Link2 className="w-3 h-3" />
                          {String(ev.hash).slice(0, 10)}
                        </span>
                      </td>
                    </tr>
                    {open === ev.seq && (
                      <tr className="bg-slate-50/70 hover:bg-slate-50/70">
                        <td colSpan={7}>
                          <div className="grid md:grid-cols-[1fr_280px] gap-4 py-1">
                            <pre className="text-[11px] font-mono text-slate-700 whitespace-pre-wrap break-all">{JSON.stringify(ev.payload, null, 2)}</pre>
                            <div className="text-[11px] font-mono text-slate-500 space-y-1 break-all">
                              <div>
                                <span className="text-slate-500">hash </span>
                                {ev.hash}
                              </div>
                              {ev.prev_hash && (
                                <div>
                                  <span className="text-slate-500">prev </span>
                                  {ev.prev_hash}
                                </div>
                              )}
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
