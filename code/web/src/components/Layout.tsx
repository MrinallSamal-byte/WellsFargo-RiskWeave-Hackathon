import React, { useEffect, useMemo, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronsLeft, ChevronsRight, Loader2, Menu, PanelLeftClose, PanelLeftOpen, Search, UserCircle2, X } from "lucide-react";
import { api, getActor, getRole, setActorRole } from "../api/client";
import type { ActorRole } from "../types/api";
import { NAV_ITEMS } from "./nav";
import { useToast } from "./toast";
import { headline, useNames } from "./plain";
import { STATE_META } from "./StateBadge";
import { fmtDay } from "./ui";
import { SimButtons, TimelineScrubber, useSim } from "./sim";
import { CommandPalette } from "./CommandPalette";
import { Assistant } from "./Assistant";

const ROLE_INFO: Record<ActorRole, { actor: string; label: string; can: string }> = {
  viewer: { actor: "viewer.pat", label: "Viewer", can: "Read-only access" },
  analyst: { actor: "analyst.alex", label: "Analyst", can: "Acknowledge, investigate, escalate, dismiss" },
  reviewer: { actor: "reviewer.jordan", label: "Reviewer", can: "Everything an analyst can, plus confirm" },
  admin: { actor: "admin.sys", label: "Admin", can: "Full access, incl. reset and evaluation runs" },
};

/** True while the media query matches; follows window resizes. */
function useMedia(query: string): boolean {
  const [match, setMatch] = useState(() => typeof window !== "undefined" && window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const on = () => setMatch(window.matchMedia(query).matches);
    on();
    mq.addEventListener("change", on);
    window.addEventListener("resize", on); // some browsers and emulators skip the media-query change event
    return () => {
      mq.removeEventListener("change", on);
      window.removeEventListener("resize", on);
    };
  }, [query]);
  return match;
}

export function Layout({ children }: { children: React.ReactNode }) {
  const qc = useQueryClient();
  const location = useLocation();
  const sim = useSim();
  const [role, setRole] = useState<ActorRole>(() => getRole());
  const [actor, setActor] = useState<string>(() => getActor());
  // Phones get a slide-in menu, tablets a fixed icon rail, laptops the rail by default and wide screens the full
  // sidebar by default. On laptops and wider the person's own choice (expand or collapse) is remembered.
  const isLaptop = useMedia("(min-width: 1024px)");
  const isWide = useMedia("(min-width: 1280px)");
  const [saved, setSaved] = useState<string | null>(() => localStorage.getItem("rw_sidebar"));
  const collapsed = saved ? saved === "collapsed" : !isWide;
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

  const insightsQ = useQuery({ queryKey: ["insights"], queryFn: () => api.listInsights() });
  const dhQ = useQuery({ queryKey: ["dataHealth"], queryFn: api.getDataHealth });

  const badges = useMemo(() => {
    const items = insightsQ.data?.items || [];
    const hot = items.filter((i) => i.state === "EMERGING" || i.state === "NEEDS_INVESTIGATION" || i.state === "NOVEL_CANDIDATE").length;
    const feeds = (dhQ.data?.feeds || []).filter((f: any) => f.status !== "HEALTHY").length;
    return { "/radar": hot, "/data-health": feeds } as Record<string, number>;
  }, [insightsQ.data, dhQ.data]);

  // Live updates from the backend replay. When a risk is raised (Emerging, Needs investigation or Novel pattern),
  // say so with a link to it, so nobody has to be watching the right screen at the right moment.
  const toast = useToast();
  const names = useNames();
  const namesRef = React.useRef(names);
  namesRef.current = names;
  useEffect(() => {
    const es = new EventSource("/api/stream");
    const refresh = () => {
      for (const k of ["simState", "insights", "hypotheses", "meta", "dataHealth", "controlsAssurance", "outlook", "trackRecord", "analytics", "auditLatest", "auditTransitions", "entityProfile"]) {
        qc.invalidateQueries({ queryKey: [k] });
      }
    };
    const RAISED = new Set(["EMERGING", "NEEDS_INVESTIGATION", "NOVEL_CANDIDATE"]);
    const RAISED_PHRASE: Record<string, string> = {
      EMERGING: "is now emerging",
      NEEDS_INVESTIGATION: "now needs investigation",
      NOVEL_CANDIDATE: "was flagged as a new pattern",
    };
    const onTick = async (ev: MessageEvent) => {
      refresh();
      let raised: { hypothesis_id: string; to_state: string; tick: string }[] = [];
      try {
        raised = (JSON.parse(ev.data)?.transitions || []).filter((t: any) => RAISED.has(t.to_state) && !RAISED.has(t.from_state));
      } catch {
        return;
      }
      if (!raised.length) return;
      const items = (await api.listInsights().catch(() => ({ items: [] as any[] }))).items;
      for (const t of raised) {
        const ins = items.find((i: any) => i.hypothesis_id === t.hypothesis_id);
        const what = ins ? headline(ins, namesRef.current).title : "A risk";
        const phrase = RAISED_PHRASE[t.to_state] || `is now ${(STATE_META[t.to_state]?.label || t.to_state).toLowerCase()}`;
        toast(`${what} ${phrase} (${fmtDay(String(t.tick))}).`, "risk", ins ? { action: { label: "Review", to: `/insights/${ins.insight_id}` } } : {});
      }
    };
    es.addEventListener("tick_completed", onTick as unknown as EventListener);
    for (const ev of ["tick", "insight_updated", "state_transition"]) es.addEventListener(ev, refresh);
    return () => es.close();
  }, [qc, toast]);

  // Keyboard shortcuts: Ctrl/Cmd+K or "/" palette, "." +1 day, ">" +7 days.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      const typing = !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
        return;
      }
      if (typing || paletteOpen) return;
      const canStep = role !== "viewer" && !sim.busy && sim.timeline.day < sim.timeline.totalDays;
      if (e.key === "/") {
        e.preventDefault();
        setPaletteOpen(true);
      } else if (e.key === "." && canStep) sim.step(1);
      else if (e.key === ">" && canStep) sim.step(7);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [paletteOpen, sim, role]);

  const toggleCollapsed = () => {
    const next = collapsed ? "expanded" : "collapsed";
    localStorage.setItem("rw_sidebar", next);
    setSaved(next);
  };
  // Close the phone menu after navigating.
  useEffect(() => setMobileOpen(false), [location.pathname]);

  const onRoleChange = (next: ActorRole) => {
    const a = ROLE_INFO[next].actor;
    setActorRole(a, next);
    setRole(next);
    setActor(a);
    qc.invalidateQueries();
  };

  const current =
    NAV_ITEMS.find((n) => (n.end ? location.pathname === n.to : location.pathname.startsWith(n.to))) ||
    (location.pathname.startsWith("/insights") ? { label: "Risk review", group: "Investigate" } : null);

  const sidebar = (isMobile: boolean, rail = false) => {
    const narrow = rail || (collapsed && !isMobile);
    let lastGroup = "";
    return (
      <div className="flex h-full flex-col bg-rw-nav text-slate-300">
        <div className={`flex items-center gap-2.5 h-14 border-b border-white/5 ${narrow ? "justify-center px-2" : "px-4"}`}>
          <Logo />
          {!narrow && (
            <div className="min-w-0">
              <div className="text-sm font-semibold text-white tracking-tight">RiskWeave</div>
              <div className="text-[11px] text-slate-400 truncate">Emerging risk monitoring</div>
            </div>
          )}
          {isMobile && (
            <button className="ml-auto text-slate-400 hover:text-white" onClick={() => setMobileOpen(false)} aria-label="Close menu">
              <X className="w-5 h-5" />
            </button>
          )}
        </div>

        <nav className="flex-1 min-h-0 overflow-y-auto scrollbar-thin px-2 py-3" aria-label="Main">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end, group, description }) => {
            const header = group !== lastGroup ? group : null;
            lastGroup = group;
            const badge = badges[to] || 0;
            return (
              <React.Fragment key={to}>
                {header &&
                  (narrow ? (
                    <div className="my-2 mx-3 h-px bg-white/5" />
                  ) : (
                    <div className="px-3 pt-4 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500 first:pt-1">{header}</div>
                  ))}
                <NavLink
                  to={to}
                  end={end}
                  title={narrow ? `${label} — ${description}` : description}
                  className={({ isActive }) =>
                    `group relative flex items-center gap-3 rounded-lg ${narrow ? "justify-center px-2" : "px-3"} py-2 text-[13px] font-medium transition ${
                      isActive ? "bg-white/10 text-white" : "text-slate-400 hover:bg-rw-navhover hover:text-slate-100"
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      {isActive && <span className="absolute left-0 top-1.5 bottom-1.5 w-0.5 rounded-full bg-indigo-400" />}
                      <Icon className={`w-4 h-4 shrink-0 ${isActive ? "text-indigo-300" : ""}`} />
                      {!narrow && <span className="flex-1 truncate">{label}</span>}
                      {badge > 0 &&
                        (narrow ? (
                          <span className="absolute top-1 right-1 w-2 h-2 rounded-full bg-rose-500 ring-2 ring-rw-nav" />
                        ) : (
                          <span className="rounded-full bg-rose-500/90 px-1.5 py-px text-[10px] font-bold text-white tabular-nums">{badge}</span>
                        ))}
                    </>
                  )}
                </NavLink>
              </React.Fragment>
            );
          })}
        </nav>

        <div className={`border-t border-white/5 p-3 space-y-3 ${narrow ? "px-2" : ""}`}>
          {!narrow ? (
            <>
              <label className="block">
                <span className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500 mb-1.5">
                  <UserCircle2 className="w-3.5 h-3.5" /> Acting as
                </span>
                <select
                  aria-label="Actor role"
                  value={role}
                  onChange={(e) => onRoleChange(e.target.value as ActorRole)}
                  className="w-full rounded-lg border border-white/10 bg-white/5 px-2.5 py-1.5 text-xs font-medium text-white focus:outline-none focus:ring-2 focus:ring-indigo-400/50"
                >
                  {(Object.keys(ROLE_INFO) as ActorRole[]).map((r) => (
                    <option key={r} value={r} className="text-slate-900">
                      {ROLE_INFO[r].label}
                    </option>
                  ))}
                </select>
                <span className="block mt-1 text-[10.5px] text-slate-500 leading-snug">
                  <span className="font-mono text-slate-400">{actor}</span> · {ROLE_INFO[role].can}
                </span>
              </label>
              <p className="border-t border-white/10 pt-2.5 text-[11px] text-slate-400 leading-snug">
                Decision support only. A qualified risk professional decides. Synthetic data.
              </p>
            </>
          ) : (
            <div className="flex justify-center" title={`Acting as ${actor} (${ROLE_INFO[role].label})`}>
              <span className="w-8 h-8 rounded-full bg-indigo-500/20 text-indigo-200 flex items-center justify-center text-xs font-bold uppercase">{role[0]}</span>
            </div>
          )}
          {rail && (
            <button
              onClick={() => setMobileOpen(true)}
              className="w-full flex items-center justify-center rounded-lg py-1.5 text-slate-500 hover:bg-white/5 hover:text-slate-300"
              aria-label="Expand menu"
              title="Expand menu"
            >
              <ChevronsRight className="w-4 h-4" />
            </button>
          )}
          {!isMobile && !rail && (
            <button
              onClick={toggleCollapsed}
              className="w-full flex items-center justify-center gap-2 rounded-lg py-1.5 text-[11px] text-slate-500 hover:bg-white/5 hover:text-slate-300"
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              {collapsed ? <ChevronsRight className="w-4 h-4" /> : <><ChevronsLeft className="w-4 h-4" /> Collapse</>}
            </button>
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="min-h-screen flex">
      {/* Laptop and wider: full sidebar or icon rail, the person's choice */}
      {isLaptop && (
        <aside className={`rw-shell-aside shrink-0 sticky top-0 h-screen transition-[width] duration-200 ${collapsed ? "w-[60px]" : "w-56"}`}>
          {sidebar(false)}
        </aside>
      )}
      {/* Tablet: icon rail; its expand button opens the full menu over the page */}
      <aside className="rw-shell-aside hidden md:block lg:hidden shrink-0 sticky top-0 h-screen w-[60px]">{sidebar(false, true)}</aside>

      {/* Mobile sidebar */}
      {mobileOpen && (
        <div className="no-print lg:hidden fixed inset-0 z-50">
          <div className="absolute inset-0 bg-slate-900/50 animate-fade-in" onClick={() => setMobileOpen(false)} />
          <aside className="absolute left-0 top-0 h-full w-64 max-w-[85vw] shadow-pop animate-slide-in-left">{sidebar(true)}</aside>
        </div>
      )}

      <div className="flex-1 min-w-0 flex flex-col">
        <header className="rw-shell-header sticky top-0 z-30 bg-white border-b border-rw-border">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 lg:px-6 py-2.5 min-h-14">
            <button className="md:hidden btn-ghost btn-icon" onClick={() => setMobileOpen(true)} aria-label="Open menu">
              <Menu className="w-5 h-5" />
            </button>
            {/* Always-visible sidebar toggle: on laptops and wider it collapses or expands; on tablets it opens the full menu. */}
            <button
              className="hidden md:inline-flex btn-ghost btn-icon"
              onClick={isLaptop ? toggleCollapsed : () => setMobileOpen(true)}
              aria-label={isLaptop ? (collapsed ? "Expand sidebar" : "Collapse sidebar") : "Open menu"}
              title={isLaptop ? (collapsed ? "Expand sidebar" : "Collapse sidebar") : "Open menu"}
            >
              {isLaptop && !collapsed ? <PanelLeftClose className="w-5 h-5" /> : <PanelLeftOpen className="w-5 h-5" />}
            </button>
            <div className="min-w-0 hidden sm:block">
              <div className="text-[11px] text-slate-500">{current?.group ?? "RiskWeave"}</div>
              <div className="text-sm font-semibold text-slate-900 truncate">{current?.label ?? "RiskWeave"}</div>
            </div>

            <button
              onClick={() => setPaletteOpen(true)}
              className="hidden md:flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-500 hover:border-slate-300 hover:bg-white w-56"
            >
              <Search className="w-3.5 h-3.5" />
              <span className="flex-1 text-left">Search or jump to…</span>
              <span className="kbd">Ctrl K</span>
            </button>
            <button onClick={() => setPaletteOpen(true)} className="md:hidden btn-ghost btn-icon" aria-label="Search">
              <Search className="w-4 h-4" />
            </button>

            <div className="contents sm:flex sm:flex-1 sm:flex-wrap sm:items-center sm:justify-end sm:gap-x-4 sm:gap-y-2 sm:min-w-[280px]">
              {sim.sim?.warming_up && (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 border border-amber-200 px-2.5 py-1 text-[11px] font-medium text-amber-800">
                  <Loader2 className="w-3 h-3 animate-spin" /> Warming up replay…
                </span>
              )}
              <div className="order-last basis-full flex sm:order-none sm:basis-auto sm:flex-1 sm:justify-end">
                <TimelineScrubber s={sim} />
              </div>
              <div className="ml-auto sm:ml-0">
                <SimButtons s={sim} isAdmin={role === "admin"} />
              </div>
            </div>
          </div>
        </header>

        <main key={role} className="flex-1 w-full min-w-0 max-w-[1480px] mx-auto px-3 sm:px-4 lg:px-6 pt-4 sm:pt-5 pb-8">
          {children}
        </main>

        <footer className="rw-shell-footer px-4 lg:px-6 pt-4 pb-20 sm:pb-16 text-[11px] text-slate-400 flex flex-wrap gap-x-4 gap-y-1 justify-between border-t border-rw-border">
          <span>RiskWeave · Team T18 · Synthetic, non-production data</span>
          <span className="hidden sm:inline">
            Press <span className="kbd">Ctrl K</span> to search{role !== "viewer" && (
              <>
                {" "}· <span className="kbd">.</span> next day
              </>
            )}
          </span>
        </footer>
      </div>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} sim={sim} />
      <div className="no-print">
        <Assistant />
      </div>
    </div>
  );
}

function Logo() {
  return (
    <svg viewBox="0 0 32 32" className="w-7 h-7 shrink-0" aria-hidden="true">
      <rect width="32" height="32" rx="3" fill="#FFFFFF" />
      <path d="M6 21 L12 15 L17 18 L26 9" stroke="#14202E" strokeWidth="2.6" fill="none" strokeLinejoin="round" strokeLinecap="round" />
      <path d="M6 26 H26" stroke="#14202E" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}
