import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Clock, Crosshair, Download, ExternalLink, FileJson, GitBranch, MousePointerClick, Network, Route } from "lucide-react";
import { api } from "../api/client";
import { GraphCanvas, NODE_COLORS } from "../components/GraphCanvas";
import { groupEvidence, nodeTypeName } from "../components/graphGroup";
import { nameOf, useNames } from "../components/plain";
import { useSim } from "../components/sim";
import { Card, CardHeader, EmptyState, EntityLink, ErrorState, KeyValue, LoadingState, PageHeader, humanize } from "../components/ui";

/** Kept for backwards compatibility with older imports. */
export { GraphCanvas } from "../components/GraphCanvas";

export function GraphExplorerPage() {
  const sim = useSim();
  const [params, setParams] = useSearchParams();
  const urlFocus = params.get("focus") || "FM-ATO";
  const [focusInput, setFocusInput] = useState(urlFocus);
  const [focus, setFocus] = useState(urlFocus);
  const [depth, setDepth] = useState(1); // one step out is the clearest first picture
  const [asOfDay, setAsOfDay] = useState<number | null>(null);
  const [selected, setSelected] = useState<any | null>(null);
  const [grouped, setGrouped] = useState(true);
  const [traceOpen, setTraceOpen] = useState(false);
  const [pathFrom, setPathFrom] = useState("VND-SMS");
  const [pathTo, setPathTo] = useState("FM-ATO");
  const names = useNames();
  const onSelect = useCallback((n: any) => setSelected(n), []);

  useEffect(() => {
    if (urlFocus && urlFocus !== focus) {
      setFocus(urlFocus);
      setFocusInput(urlFocus);
      setSelected(null);
    }
  }, [urlFocus, focus]);

  const asOf = asOfDay != null ? sim.timeline.dayToIso(asOfDay) : "";
  const entitiesQ = useQuery({ queryKey: ["entities"], queryFn: () => api.listEntities() });
  const insightsQ = useQuery({ queryKey: ["insights"], queryFn: () => api.listInsights() });
  const pathQ = useQuery({
    queryKey: ["graphPath", pathFrom, pathTo],
    queryFn: () => api.getGraphPath(pathFrom.trim(), pathTo.trim()),
    enabled: traceOpen && Boolean(pathFrom.trim() && pathTo.trim()),
    retry: false,
  });
  const graphQ = useQuery({
    queryKey: ["graph", focus, depth, asOf, grouped],
    // the grouped view folds records into counts, so it can ask for more of them (API maximum 500)
    queryFn: () => api.getGraph({ focus: focus || undefined, depth, as_of: asOf || undefined, limit: grouped ? 500 : 150 }),
  });
  const view = useMemo(() => {
    const nodes = graphQ.data?.nodes || [];
    const edges = graphQ.data?.edges || [];
    return grouped ? groupEvidence(nodes, edges) : { nodes, edges, records: 0 };
  }, [graphQ.data, grouped]);
  const statsQ = useQuery({ queryKey: ["graphStats", asOf], queryFn: () => api.getGraphStats(asOf || undefined) });
  const impactId = selected?.id || focus;
  const impactType: string =
    selected?.node_type || (entitiesQ.data?.items || []).find((e: any) => (e.entity_id || e.id) === impactId)?.entity_type || "";
  const hasImpact = ["Application", "Vendor", "Control", "Process"].includes(impactType);
  const impactQ = useQuery({
    queryKey: ["entityImpact", impactId],
    queryFn: () => api.getEntityImpact(impactId),
    enabled: hasImpact,
    retry: false,
  });

  const entities: any[] = entitiesQ.data?.items || [];
  const quickFocusIds = useMemo(() => {
    const out = new Set<string>();
    for (const ins of insightsQ.data?.items || []) {
      if (ins.failure_mode?.id) out.add(ins.failure_mode.id);
      if (ins.affected_entities[0]?.id) out.add(ins.affected_entities[0].id);
    }
    for (const d of ["FM-ATO", "FM-TPV", "APP-MOB", "APP-PGW", "APP-IAM", "VND-SMS"]) out.add(d);
    return Array.from(out).slice(0, 7);
  }, [insightsQ.data]);

  const applyFocus = (id: string) => {
    const clean = id.trim();
    setFocusInput(clean);
    setFocus(clean);
    setSelected(null);
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        if (clean) n.set("focus", clean);
        else n.delete("focus");
        return n;
      },
      { replace: true }
    );
  };

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Investigate"
        title="Knowledge Graph"
        description="What the evidence is connected to. Pick something to focus on, then click any node to trace its links."
        actions={
          <div className="flex flex-wrap gap-1.5">
            <button type="button" onClick={() => setTraceOpen((v) => !v)} className={traceOpen ? "btn-accent" : "btn-secondary"}>
              <Route className="w-3.5 h-3.5" /> Trace path
            </button>
            <a href="/api/graph/export?format=cypher" className="btn-secondary">
              <Download className="w-3.5 h-3.5" /> Cypher
            </a>
            <a href="/api/graph/export?format=graphml" className="btn-secondary">
              GraphML
            </a>
            <a href="/api/graph/export?format=json" className="btn-secondary">
              JSON
            </a>
          </div>
        }
      />

      {traceOpen && (
        <Card>
          <CardHeader
            title="Trace connection between two nodes"
            icon={<Route className="w-4 h-4" />}
            subtitle="Finds the strongest dependency and evidence paths connecting any source entity/record to a target system or failure mode."
          />
          <div className="grid sm:grid-cols-[1fr_1fr_auto] gap-3 items-end">
            <label className="block">
              <span className="label">From (entity or signal ID)</span>
              <input list="entity-list" value={pathFrom} onChange={(e) => setPathFrom(e.target.value)} className="input font-mono" placeholder="e.g. VND-SMS, APP-MOB" />
            </label>
            <label className="block">
              <span className="label">To (failure mode or process ID)</span>
              <input list="entity-list" value={pathTo} onChange={(e) => setPathTo(e.target.value)} className="input font-mono" placeholder="e.g. FM-ATO, PRC-P2P" />
            </label>
            <button type="button" onClick={() => applyFocus(pathFrom)} className="btn-secondary">
              Focus start
            </button>
          </div>
          <div className="mt-3">
            {pathQ.isLoading ? (
              <LoadingState label="Searching graph paths…" rows={2} />
            ) : pathQ.isError ? (
              <ErrorState error={pathQ.error} onRetry={() => pathQ.refetch()} />
            ) : (pathQ.data?.paths || []).length === 0 ? (
              <p className="text-xs text-slate-500">No connecting path found between {nameOf(pathFrom, names)} and {nameOf(pathTo, names)} at the current day.</p>
            ) : (
              <div className="space-y-2">
                {(pathQ.data?.paths || []).map((p: any, i: number) => (
                  <div key={i} className="flex flex-wrap items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
                    {(p.nodes || []).map((n: string, j: number) => (
                      <React.Fragment key={`${n}-${j}`}>
                        {j > 0 && <ChevronRight className="w-3.5 h-3.5 text-slate-400" />}
                        <button type="button" onClick={() => applyFocus(n)} className="chip-slate hover:border-indigo-400 hover:text-indigo-700" title={n}>
                          {nameOf(n, names)}
                        </button>
                      </React.Fragment>
                    ))}
                    <span className="ml-auto font-mono text-[11px] text-slate-500">score {Number(p.score || 0).toFixed(2)}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Card>
      )}

      <Card>
        <div className="grid gap-4 md:grid-cols-[minmax(220px,1fr)_auto_minmax(240px,1.2fr)_auto] items-end">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              applyFocus(focusInput);
            }}
          >
            <label className="label" htmlFor="focus">
              <Crosshair className="w-3 h-3 inline mr-1" /> Show connections around
            </label>
            <div className="flex gap-2">
              <input id="focus" list="entity-list" value={focusInput} onChange={(e) => setFocusInput(e.target.value)} placeholder="FM-ATO, APP-MOB, VND-…" className="input font-mono" />
              <datalist id="entity-list">
                {entities.slice(0, 400).map((e: any) => (
                  <option key={e.id || e.entity_id} value={e.id || e.entity_id}>
                    {e.name || e.label || ""}
                  </option>
                ))}
              </datalist>
              <button type="submit" className="btn-primary">
                Go
              </button>
            </div>
          </form>
          <div>
            <span className="label">How far out</span>
            <div className="inline-flex rounded-lg border border-slate-300 overflow-hidden">
              {[1, 2, 3].map((d) => (
                <button key={d} onClick={() => setDepth(d)} className={`px-3 py-1.5 text-xs font-medium ${depth === d ? "bg-slate-900 text-white" : "bg-white text-slate-600 hover:bg-slate-50"}`}>
                  {d} step{d > 1 ? "s" : ""}
                </button>
              ))}
            </div>
          </div>
          <div>
            <span className="label flex items-center justify-between">
              <span>
                <Clock className="w-3 h-3 inline mr-1" /> Time travel
              </span>
              <span className="normal-case tracking-normal font-mono text-slate-600">
                {asOfDay != null ? `Day ${asOfDay} · ${sim.timeline.dayToLabel(asOfDay)}` : "Now"}
              </span>
            </span>
            <div className="flex items-center gap-2">
              <input
                type="range"
                min={1}
                max={Math.max(1, sim.timeline.day)}
                value={asOfDay ?? Math.max(1, sim.timeline.day)}
                onChange={(e) => {
                  const v = Number(e.target.value);
                  setAsOfDay(v >= sim.timeline.day ? null : v);
                }}
                className="flex-1 accent-indigo-600"
                aria-label="Graph as of day"
                disabled={sim.timeline.day < 2}
              />
              {asOfDay != null && (
                <button className="btn-ghost !py-1" onClick={() => setAsOfDay(null)}>
                  Now
                </button>
              )}
            </div>
          </div>
          <div className="text-right text-xs text-slate-500 whitespace-nowrap">
            <div className="font-semibold text-slate-900 tabular-nums">{(statsQ.data?.total_nodes ?? 0).toLocaleString()} nodes</div>
            <div className="tabular-nums">{(statsQ.data?.total_edges ?? 0).toLocaleString()} links</div>
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5 mt-3">
          <span className="text-[11px] text-slate-500 mr-1">Quick focus:</span>
          {quickFocusIds.map((id) => (
            <button key={id} onClick={() => applyFocus(id)} title={id} className={`chip ${focus === id ? "bg-indigo-50 border-indigo-300 text-indigo-700" : "bg-white border-slate-200 text-slate-600 hover:border-slate-300"}`}>
              {nameOf(id, names)}
            </button>
          ))}
          <label className="ml-auto inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              className="accent-indigo-600"
              checked={grouped}
              onChange={(e) => {
                setGrouped(e.target.checked);
                setSelected(null);
              }}
            />
            Group similar records (easier to read)
          </label>
        </div>
      </Card>

      <div className="grid xl:grid-cols-[1fr_340px] gap-4 items-start">
        <Card pad={false} className="p-3">
          {graphQ.isLoading ? (
            <div className="p-4">
              <LoadingState label="Laying out graph…" />
            </div>
          ) : graphQ.isError ? (
            <div className="p-4">
              <ErrorState error={graphQ.error} onRetry={() => graphQ.refetch()} />
            </div>
          ) : (
            <>
              <GraphCanvas nodes={view.nodes} edges={view.edges} height={580} onSelectNode={onSelect} focusId={focus} layered={grouped} />
              {grouped && view.records > 0 && (
                <p className="text-[11px] text-slate-500 mt-2 px-1">
                  Square nodes are groups ({view.records} records folded together). A thicker line means more records. Counts include weak links that are too weak to raise a score; an insight page lists the records that do count. Links between records are hidden; untick grouping to see them.
                </p>
              )}
              {graphQ.data?.truncated && (
                <p className="text-[11px] text-amber-700 mt-2 px-1">
                  Only the first {graphQ.data.nodes.length} nodes are included{grouped ? ", so group counts are partial" : ""}. Look fewer steps out or pick a narrower focus to see everything.
                </p>
              )}
            </>
          )}
        </Card>

        <div className="space-y-4 xl:sticky xl:top-24">
          <Card>
            <CardHeader title="Inspector" icon={<MousePointerClick className="w-4 h-4" />} />
            {selected?.props?.grouped ? (
              <div className="space-y-2 text-xs">
                <div className="font-semibold text-slate-900">
                  {selected.props.count} {nodeTypeName(selected.node_type).toLowerCase()}
                </div>
                <ul className="max-h-72 overflow-y-auto scrollbar-thin divide-y divide-slate-100">
                  {selected.props.members.map((m: any) => (
                    <li key={m.id} className="py-1.5 flex items-center justify-between gap-2" title={m.id}>
                      <span className="text-slate-700 truncate">{m.label}</span>
                      <button type="button" onClick={() => applyFocus(m.id)} className="text-[11px] font-medium text-indigo-700 hover:underline shrink-0">
                        Focus
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ) : selected ? (
              <div className="space-y-3">
                <div className="flex items-start gap-2.5">
                  <span className="w-3 h-3 rounded-full mt-1 shrink-0" style={{ background: NODE_COLORS[selected.node_type] || "#475569" }} />
                  <div className="min-w-0">
                    <div className="font-mono text-sm font-semibold text-slate-900 break-all">{selected.id}</div>
                    <div className="text-[11px] text-slate-500">{nodeTypeName(selected.node_type)}</div>
                    {selected.label && selected.label !== selected.id && <div className="text-xs text-slate-700 mt-1">{selected.label}</div>}
                  </div>
                </div>
                <KeyValue
                  items={Object.entries(selected.props || {})
                    .filter(([k, v]) => !["id", "label", "node_type", "type"].includes(k) && (v == null || typeof v !== "object"))
                    .slice(0, 12)
                    .map(([k, v]) => [humanize(k), <span className="font-mono text-[11px]">{v == null ? "—" : String(v)}</span>])}
                />
                <div className="flex flex-wrap gap-2">
                  <button className="btn-secondary flex-1" onClick={() => applyFocus(selected.id)}>
                    <Crosshair className="w-3.5 h-3.5" /> Focus here
                  </button>
                  {["Application", "Vendor", "Control", "Process", "BusinessProcess", "OrgUnit", "FailureMode"].includes(selected.node_type) && (
                    <Link to={`/entities/${encodeURIComponent(selected.id)}`} className="btn-accent">
                      360° <ExternalLink className="w-3 h-3" />
                    </Link>
                  )}
                </div>
                <details className="text-xs">
                  <summary className="cursor-pointer text-slate-500 flex items-center gap-1">
                    <FileJson className="w-3.5 h-3.5" /> Raw properties
                  </summary>
                  <pre className="mt-2 p-2 bg-slate-50 rounded border border-slate-200 text-[11px] overflow-x-auto">{JSON.stringify(selected.props || selected, null, 2)}</pre>
                </details>
              </div>
            ) : (
              <EmptyState compact icon={<MousePointerClick className="w-5 h-5" />} title="Click any node" description="See what it is, when it was seen and what it connects to." />
            )}
          </Card>

          <Card>
            <CardHeader title="Blast radius" icon={<Network className="w-4 h-4" />} subtitle={hasImpact ? `What could be hit if ${nameOf(impactId, names)} fails` : "For an application, vendor, control or process"} />
            {!hasImpact ? (
              <EmptyState compact icon={<GitBranch className="w-5 h-5" />} title="Pick a system to see its impact" description="Click an application, vendor, control or process in the graph. Nothing depends on a risk type or a record, so there is no figure for it." />
            ) : impactQ.isLoading ? (
              <LoadingState rows={2} />
            ) : impactQ.data?.found ? (
              <div className="space-y-3 text-xs">
                <div className="flex items-center justify-between rounded-lg bg-rose-50 border border-rose-200 px-3 py-2">
                  <span className="text-rose-900 font-medium">Exposure score</span>
                  <span className="font-mono font-semibold text-rose-700">{Number(impactQ.data.score || 0).toFixed(2)}</span>
                </div>
                <ImpactList title="Downstream apps" items={impactQ.data.impacted_apps} onPick={applyFocus} />
                <ImpactList title="Critical processes" items={impactQ.data.critical_processes} onPick={applyFocus} />
                <ImpactList title="Controls at risk" items={impactQ.data.controls_at_risk} onPick={applyFocus} />
                {impactQ.data.note && <p className="text-[11px] text-slate-500">{impactQ.data.note}</p>}
              </div>
            ) : (
              <EmptyState compact icon={<GitBranch className="w-5 h-5" />} title="No downstream impact mapped" description="Select an application, vendor or control to compute its blast radius." />
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

function ImpactList({ title, items, onPick }: { title: string; items?: any[]; onPick: (id: string) => void }) {
  const list = items || [];
  return (
    <div>
      <div className="font-semibold text-slate-700 mb-1">
        {title} <span className="text-slate-500 font-normal">({list.length})</span>
      </div>
      {list.length === 0 ? (
        <span className="text-slate-500">None</span>
      ) : (
        <div className="flex flex-wrap gap-1">
          {list.map((a: any) => (
            <span key={a.id} className="inline-flex items-center gap-1 chip-slate">
              <button onClick={() => onPick(a.id)} title={`Focus ${a.id} in graph`} className="hover:text-indigo-700">
                {a.name || a.id}
              </button>
              <Link to={`/entities/${encodeURIComponent(a.id)}`} title={`Open Entity 360 for ${a.id}`} className="text-slate-400 hover:text-indigo-700">
                <ExternalLink className="w-2.5 h-2.5" />
              </Link>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
