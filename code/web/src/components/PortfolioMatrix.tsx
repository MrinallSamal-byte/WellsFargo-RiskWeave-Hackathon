import React, { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Grid } from "lucide-react";
import { api } from "../api/client";
import type { PortfolioCell } from "../types/api";
import { Card, CardHeader, EmptyState, HelpTip } from "./ui";

function cellStyle(cell: PortfolioCell | undefined): string {
  if (!cell || cell.count === 0 || cell.max_p === null) {
    return "bg-slate-50/70 text-slate-400 border-slate-200";
  }
  if (cell.max_p >= 0.70 || cell.emerging_count > 0) {
    return "bg-rose-50/90 text-rose-950 border-rose-200 hover:border-rose-400";
  }
  if ((cell.novel_count ?? 0) > 0) {
    return "bg-violet-50/80 text-violet-950 border-violet-200 hover:border-violet-400";
  }
  if (cell.max_p >= 0.50 || cell.investigate_count > 0) {
    return "bg-amber-50/90 text-amber-950 border-amber-200 hover:border-amber-400";
  }
  return "bg-slate-100/80 text-slate-800 border-slate-300 hover:border-rw-accent";
}

function cellStateLabel(cell: PortfolioCell): string {
  if (cell.emerging_count > 0) return `${cell.emerging_count} emerging`;
  if ((cell.novel_count ?? 0) > 0) return `${cell.novel_count} novel`;
  if (cell.investigate_count > 0) return `${cell.investigate_count} investigate`;
  if (cell.watch_count > 0) return `${cell.watch_count} on watch`;
  if ((cell.resolving_count ?? 0) > 0) return `${cell.resolving_count} resolving`;
  return `${cell.count} active`;
}

export function PortfolioMatrixCard({
  onSelectHypothesis,
}: {
  onSelectHypothesis?: (hypothesisId: string) => void;
}) {
  const navigate = useNavigate();
  const [metric, setMetric] = useState<"confidence" | "count">("confidence");
  const q = useQuery({
    queryKey: ["portfolio"],
    queryFn: () => api.getPortfolio(),
  });

  const cellMap = useMemo(() => {
    const m = new Map<string, PortfolioCell>();
    for (const c of q.data?.cells || []) {
      m.set(`${c.theme_id}::${c.org_id}`, c);
    }
    return m;
  }, [q.data]);

  const data = q.data;
  if (!data || data.themes.length === 0 || data.orgs.length === 0) {
    return null;
  }

  return (
    <Card>
      <CardHeader
        icon={<Grid className="w-4 h-4" />}
        title={
          <span className="inline-flex items-center gap-1.5">
            Portfolio exposure matrix
            <HelpTip
              term="Theme × Accountable team"
              text="Shows where emerging, ambiguous, and watched risks concentrate by Risk Theme and owning team. Numbers always print alongside shading; click any cell to open its lead risk."
            />
          </span>
        }
        subtitle={`${data.total_active_entries} active or watched hypotheses mapped across ${data.themes.length} risk themes and ${data.orgs.length} owning teams.`}
        actions={
          <div className="inline-flex rounded border border-rw-border overflow-hidden text-[11px]">
            <button
              type="button"
              onClick={() => setMetric("confidence")}
              className={`px-2.5 py-1 font-medium ${metric === "confidence" ? "bg-rw-nav text-white" : "bg-white text-slate-600 hover:bg-slate-50"}`}
            >
              Peak confidence %
            </button>
            <button
              type="button"
              onClick={() => setMetric("count")}
              className={`px-2.5 py-1 font-medium ${metric === "count" ? "bg-rw-nav text-white" : "bg-white text-slate-600 hover:bg-slate-50"}`}
            >
              Active count
            </button>
          </div>
        }
      />

      {data.total_active_entries === 0 ? (
        <EmptyState compact title="No watched or emerging risks mapped yet" description="Run the replay forward or inject records to populate team exposure." />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-separate border-spacing-1">
            <thead>
              <tr>
                <th className="text-left text-[11px] font-semibold uppercase tracking-wide text-slate-500 px-2 py-1.5 w-44">
                  Risk theme \ Team
                </th>
                {data.orgs.map((o) => (
                  <th key={o.id} className="text-left text-[11px] font-semibold text-slate-700 px-1.5 py-1.5 min-w-[98px]">
                    <div className="leading-tight">{o.name}</div>
                    <div className="text-[10px] font-normal text-slate-500">{o.owned_entities} assets</div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.themes.map((t) => (
                <tr key={t.id}>
                  <td className="px-2 py-1.5 font-medium text-slate-800 align-middle bg-rw-surface border border-rw-border rounded">
                    <div className="truncate" title={t.name}>{t.name}</div>
                    <div className="font-mono text-[10px] text-slate-500">{t.id}</div>
                  </td>
                  {data.orgs.map((o) => {
                    const cell = cellMap.get(`${t.id}::${o.id}`);
                    const has = Boolean(cell && cell.count > 0 && cell.top_item);
                    const deltaPp = cell?.delta_7d != null ? Math.round(cell.delta_7d * 100) : null;
                    return (
                      <td key={o.id} className="p-0 align-top">
                        <button
                          type="button"
                          disabled={!has}
                          onClick={() => {
                            const top = cell?.top_item;
                            if (!top) return;
                            if (top.insight_id) {
                              navigate(`/insights/${top.insight_id}`);
                            } else if (onSelectHypothesis) {
                              onSelectHypothesis(top.hypothesis_id);
                            }
                          }}
                          title={
                            has && cell?.top_item
                              ? `${cell.top_item.title} (${Math.round(cell.top_item.p_mid * 100)}% · ${cell.top_item.state}) — Click to inspect`
                              : "No active or watched risks in this cell"
                          }
                          className={`w-full text-left rounded border px-2.5 py-2 transition-colors ${cellStyle(cell)} ${has ? "cursor-pointer" : "cursor-default"}`}
                        >
                          {has && cell ? (
                            <div className="space-y-0.5">
                              <div className="flex items-baseline justify-between gap-1">
                                <span className="font-bold tabular-nums text-sm">
                                  {metric === "confidence"
                                    ? `${Math.round((cell.max_p ?? 0) * 100)}%`
                                    : `${cell.count}`}
                                </span>
                                {deltaPp !== null && deltaPp !== 0 ? (
                                  <span
                                    className={`text-[10px] font-semibold tabular-nums ${
                                      deltaPp > 0 ? "text-rose-700" : "text-emerald-700"
                                    }`}
                                  >
                                    {deltaPp > 0 ? `▲+${deltaPp}pp` : `▼${deltaPp}pp`}
                                  </span>
                                ) : (
                                  <span className="text-[10px] text-slate-500 tabular-nums">
                                    {metric === "confidence"
                                      ? `${cell.count} risk${cell.count === 1 ? "" : "s"}`
                                      : `${Math.round((cell.max_p ?? 0) * 100)}% max`}
                                  </span>
                                )}
                              </div>
                              <div className="text-[10px] truncate opacity-85">
                                {cellStateLabel(cell)}
                              </div>
                            </div>
                          ) : (
                            <div className="text-[11px] tabular-nums py-1 text-center">—</div>
                          )}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
