import React, { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Building2, CornerDownLeft, FileSearch, Search, Zap } from "lucide-react";
import { api, getRole } from "../api/client";
import { NAV_ITEMS } from "./nav";
import { StateBadge } from "./StateBadge";
import { headline, useNames } from "./plain";
import { nodeTypeName } from "./graphGroup";
import type { useSim } from "./sim";

type Item = {
  id: string;
  group: string;
  label: string;
  hint?: string;
  icon: React.ReactNode;
  right?: React.ReactNode;
  run: () => void;
};

export function CommandPalette({ open, onClose, sim }: { open: boolean; onClose: () => void; sim: ReturnType<typeof useSim> }) {
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [idx, setIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);
  const names = useNames();
  const insightsQ = useQuery({ queryKey: ["insights"], queryFn: () => api.listInsights(), enabled: open });
  const entitiesQ = useQuery({ queryKey: ["entities"], queryFn: () => api.listEntities(), enabled: open, staleTime: 5 * 60_000 });

  useEffect(() => {
    if (open) {
      setQ("");
      setIdx(0);
      window.setTimeout(() => inputRef.current?.focus(), 10);
    }
  }, [open]);

  const items = useMemo<Item[]>(() => {
    const go = (to: string) => () => {
      navigate(to);
      onClose();
    };
    const act = (fn: () => void) => () => {
      fn();
      onClose();
    };
    const pages: Item[] = NAV_ITEMS.map((n) => ({
      id: `nav-${n.to}`,
      group: "Go to",
      label: n.label,
      hint: n.description,
      icon: <n.icon className="w-4 h-4" />,
      run: go(n.to),
    }));
    const actions: Item[] = getRole() === "viewer" ? [] : [
      { id: "a-1", group: "Simulation", label: "Advance 1 day", hint: "Shortcut: .", icon: <Zap className="w-4 h-4" />, run: act(() => sim.step(1)) },
      { id: "a-7", group: "Simulation", label: "Advance 7 days", hint: "Shortcut: >", icon: <Zap className="w-4 h-4" />, run: act(() => sim.step(7)) },
      { id: "a-end", group: "Simulation", label: "Run to end of timeline", icon: <Zap className="w-4 h-4" />, run: act(sim.runToEnd) },
      sim.isPlaying
        ? { id: "a-pause", group: "Simulation", label: "Pause replay", icon: <Zap className="w-4 h-4" />, run: act(sim.pause) }
        : { id: "a-play", group: "Simulation", label: "Play replay", icon: <Zap className="w-4 h-4" />, run: act(sim.play) },
    ];
    const insights: Item[] = (insightsQ.data?.items || []).map((i) => ({
      id: `ins-${i.insight_id}`,
      group: "Insights",
      label: `${headline(i, names).title}`,
      hint: i.affected_entities
        .slice(0, 3)
        .map((e) => names.get(e.id) || e.name || e.id)
        .join(", "),
      icon: <FileSearch className="w-4 h-4" />,
      right: <StateBadge state={i.state} size="sm" />,
      run: go(`/insights/${i.insight_id}`),
    }));
    const entities: Item[] = (entitiesQ.data?.items || []).map((e: any) => ({
      id: `ent-${e.entity_id}`,
      group: "Entities (360°)",
      label: `${e.name || e.entity_id}`,
      hint: `${nodeTypeName(e.entity_type)} · ${e.entity_id}`,
      icon: <Building2 className="w-4 h-4" />,
      run: go(`/entities/${encodeURIComponent(e.entity_id)}`),
    }));
    const all = [...pages, ...insights, ...entities, ...actions];
    const terms = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (!terms.length) return all;
    return all.filter((it) => {
      const hay = `${it.group} ${it.label} ${it.hint || ""}`.toLowerCase();
      return terms.every((t) => hay.includes(t));
    });
  }, [q, insightsQ.data, entitiesQ.data, navigate, onClose, sim, names]);

  useEffect(() => setIdx(0), [q]);
  useEffect(() => {
    listRef.current?.querySelector(`[data-idx="${idx}"]`)?.scrollIntoView({ block: "nearest" });
  }, [idx]);

  if (!open) return null;

  let lastGroup = "";
  return (
    <div className="fixed inset-0 z-[70] flex items-start justify-center pt-[12vh] px-4" role="dialog" aria-modal="true" aria-label="Command palette">
      <div className="absolute inset-0 bg-slate-900/40 animate-fade-in" onClick={onClose} />
      <div className="relative w-full max-w-xl rounded-lg bg-white shadow-pop border border-slate-200 overflow-hidden animate-slide-up">
        <div className="flex items-center gap-3 px-4 border-b border-slate-200">
          <Search className="w-4 h-4 text-slate-500" />
          <input
            ref={inputRef}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") onClose();
              else if (e.key === "ArrowDown") {
                e.preventDefault();
                setIdx((i) => Math.min(items.length - 1, i + 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setIdx((i) => Math.max(0, i - 1));
              } else if (e.key === "Enter") {
                e.preventDefault();
                items[idx]?.run();
              }
            }}
            placeholder="Search pages, insights, entities or actions…"
            className="flex-1 py-3.5 text-sm bg-transparent outline-none placeholder:text-slate-400"
          />
          <span className="kbd">Esc</span>
        </div>
        <div ref={listRef} className="max-h-[55vh] overflow-y-auto scrollbar-thin py-2">
          {items.length === 0 && <div className="px-4 py-8 text-center text-xs text-slate-500">No results for “{q}”.</div>}
          {items.map((it, i) => {
            const header = it.group !== lastGroup ? it.group : null;
            lastGroup = it.group;
            return (
              <React.Fragment key={it.id}>
                {header && <div className="px-4 pt-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{header}</div>}
                <button
                  data-idx={i}
                  onMouseMove={() => setIdx(i)}
                  onClick={it.run}
                  className={`w-full flex items-center gap-3 px-4 py-2 text-left ${i === idx ? "bg-indigo-50" : ""}`}
                >
                  <span className={`shrink-0 ${i === idx ? "text-indigo-600" : "text-slate-500"}`}>{it.icon}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm text-slate-900 truncate">{it.label}</span>
                    {it.hint && <span className="block text-[11px] text-slate-500 truncate">{it.hint}</span>}
                  </span>
                  {it.right}
                  {i === idx && <CornerDownLeft className="w-3.5 h-3.5 text-slate-500 shrink-0" />}
                </button>
              </React.Fragment>
            );
          })}
        </div>
        <div className="flex items-center gap-4 px-4 py-2 border-t border-slate-100 bg-slate-50 text-[11px] text-slate-500">
          <span>
            <span className="kbd">↑</span> <span className="kbd">↓</span> navigate
          </span>
          <span>
            <span className="kbd">Enter</span> open
          </span>
          <span className="ml-auto">
            <span className="kbd">.</span> +1 day · <span className="kbd">&gt;</span> +7 days
          </span>
        </div>
      </div>
    </div>
  );
}
