import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { MessageSquare, Send, X } from "lucide-react";
import { api } from "../api/client";
import type { Insight } from "../types/api";
import { StateBadge, stateMeta } from "./StateBadge";
import { asText, computeAlternatives, computeWhyNow, fmNamer, planFor, slaFor, todaysPriorities, useRwConfig } from "./reasoning";
import { fmtDate, fmtHours, stripCitations } from "./ui";
import { feedName } from "./plain";

type Msg = { id: number; from: "user" | "bot"; body: React.ReactNode };

const SUGGESTIONS = [
  "What needs action today?",
  "Why is this happening now?",
  "Why not something else?",
  "What should I do?",
  "Which controls need attention?",
  "Which feeds are unhealthy?",
  "Explain the thresholds",
];

/**
 * Investigator assistant. Deterministic and grounded: every answer is assembled from the insights, evidence,
 * config and data-health the UI already loaded. No LLM, no free-text generation, no decisions.
 */
export function Assistant() {
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const location = useLocation();
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const insightsQ = useQuery({ queryKey: ["insights"], queryFn: () => api.listInsights() });
  const hypsQ = useQuery({ queryKey: ["hypotheses"], queryFn: api.listHypotheses, enabled: open });
  const dhQ = useQuery({ queryKey: ["dataHealth"], queryFn: api.getDataHealth, enabled: open });
  const ctlQ = useQuery({ queryKey: ["controlsAssurance"], queryFn: api.getControlsAssurance, enabled: open });
  const entQ = useQuery({ queryKey: ["entities"], queryFn: () => api.listEntities(), enabled: open, staleTime: 5 * 60_000 });
  const simQ = useQuery({ queryKey: ["simState"], queryFn: api.simState });
  const cfgQ = useRwConfig();

  const ctxId = useMemo(() => location.pathname.match(/^\/insights\/([^/]+)/)?.[1], [location.pathname]);
  const tlQ = useQuery({ queryKey: ["insightTl", ctxId], queryFn: () => api.getInsightTimeline(ctxId!), enabled: open && Boolean(ctxId) });

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [msgs]);

  useEffect(() => {
    if (open && msgs.length === 0) {
      setMsgs([
        {
          id: 0,
          from: "bot",
          body: (
            <>
              Answers come from the records on screen. Decisions stay with you.
              {ctxId ? " Ask me about the insight you have open, or" : " Try"} one of the suggestions below.
            </>
          ),
        },
      ]);
    }
  }, [open, msgs.length, ctxId]);

  const ask = (q: string) => {
    const text = q.trim();
    if (!text) return;
    const answer = respond(text, {
      insights: insightsQ.data?.items || [],
      hypotheses: hypsQ.data?.items || [],
      feeds: dhQ.data?.feeds || [],
      controls: ctlQ.data?.controls || [],
      entities: entQ.data?.items || [],
      cfg: cfgQ.data,
      simNow: simQ.data?.now,
      ctxId,
      ctxTimeline: tlQ.data,
    });
    setMsgs((m) => [...m, { id: Date.now(), from: "user", body: text }, { id: Date.now() + 1, from: "bot", body: answer }]);
    setInput("");
  };

  return (
    <>
      {!open && (
        <button
          onClick={() => setOpen(true)}
          className="no-print fixed bottom-3 right-3 sm:bottom-4 sm:right-4 z-40 inline-flex items-center justify-center gap-2 rounded-full sm:rounded-md bg-rw-nav w-11 h-11 sm:w-auto sm:h-auto sm:px-3 sm:py-2 text-xs font-semibold text-white shadow-pop hover:bg-rw-navhover"
          aria-label="Ask a question"
          title="Ask a question about what is on screen"
        >
          <MessageSquare className="w-3.5 h-3.5" /> <span className="hidden sm:inline">Ask a question</span>
        </button>
      )}
      {open && (
        <div className="no-print fixed bottom-5 right-5 z-50 w-[min(420px,calc(100vw-2.5rem))] h-[min(620px,calc(100vh-6rem))] flex flex-col rounded-lg bg-white border border-rw-border shadow-pop animate-slide-up overflow-hidden" role="dialog" aria-label="Assistant">
          <header className="flex items-center gap-3 px-4 py-3 bg-rw-nav text-white">
            <div className="flex-1 min-w-0">
              <div className="text-sm font-semibold">Questions about current risks</div>
              <div className="text-[11px] text-slate-300 truncate">Answers are assembled from the records on screen. No language model.</div>
            </div>
            <button onClick={() => setOpen(false)} className="text-white/80 hover:text-white" aria-label="Close assistant">
              <X className="w-4 h-4" />
            </button>
          </header>
          <div ref={scrollRef} className="flex-1 overflow-y-auto scrollbar-thin px-4 py-3 space-y-3 bg-rw-bg">
            {msgs.map((m) => (
              <div key={m.id} className={`flex ${m.from === "user" ? "justify-end" : "justify-start"}`}>
                <div
                  className={`max-w-[88%] rounded-lg px-3.5 py-2.5 text-[13px] leading-relaxed ${
                    m.from === "user" ? "bg-rw-accent text-white" : "bg-white border border-rw-border text-slate-800 shadow-card"
                  }`}
                >
                  {m.body}
                </div>
              </div>
            ))}
          </div>
          <div className="px-3 pt-2 pb-1 flex gap-1.5 overflow-x-auto scrollbar-thin border-t border-slate-100 bg-white">
            {SUGGESTIONS.map((s) => (
              <button key={s} onClick={() => ask(s)} className="shrink-0 rounded border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-[11px] font-medium text-indigo-700 hover:bg-indigo-100">
                {s}
              </button>
            ))}
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              ask(input);
            }}
            className="flex items-center gap-2 p-3"
          >
            <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask about a risk, an entity or a failure mode…" className="input !py-2 !text-[13px]" aria-label="Message" />
            <button type="submit" className="btn-accent !px-3 !py-2" disabled={!input.trim()} aria-label="Send">
              <Send className="w-4 h-4" />
            </button>
          </form>
        </div>
      )}
    </>
  );
}

/* ------------------------------------------------------------------ */
/* Intent routing                                                       */
/* ------------------------------------------------------------------ */

type Ctx = {
  insights: Insight[];
  hypotheses: any[];
  feeds: any[];
  controls?: any[];
  entities?: any[];
  cfg?: Record<string, any>;
  simNow?: string;
  ctxId?: string;
  ctxTimeline?: any;
};

const pct = (v: number) => `${Math.round(v * 100)}%`;

function InsLink({ ins }: { ins: Insight }) {
  return (
    <Link to={`/insights/${ins.insight_id}`} className="font-semibold text-indigo-700 hover:underline">
      {ins.title}
    </Link>
  );
}

/** Resolve which insight a question is about: explicit ID, failure mode, entity, title words, page context, top priority. */
function resolveTarget(q: string, c: Ctx): Insight | undefined {
  const s = q.toLowerCase();
  const by = (f: (i: Insight) => boolean) => c.insights.find(f);
  return (
    by((i) => s.includes(i.insight_id.toLowerCase())) ||
    by((i) => !!i.failure_mode && (s.includes(i.failure_mode.id.toLowerCase()) || s.includes(i.failure_mode.name.toLowerCase()))) ||
    by((i) => i.affected_entities.some((e) => s.includes(e.id.toLowerCase()))) ||
    by((i) => (i.failure_mode?.risk_theme?.name || "").toLowerCase().split(/\W+/).some((w) => w.length > 4 && s.includes(w))) ||
    (c.ctxId ? by((i) => i.insight_id === c.ctxId) : undefined) ||
    todaysPriorities(c.insights, c.simNow)[0]?.ins
  );
}

export function respond(q: string, c: Ctx): React.ReactNode {
  const s = q.toLowerCase();
  if (/^(hi|hello|hey)\b|help|what can you/.test(s)) {
    return (
      <>
        I can tell you <b>what needs action today</b>, explain <b>why a risk is surfacing now</b>, compare it with <b>other explanations</b>, show the{" "}
        <b>category action plan</b>, list <b>unhealthy feeds</b>, or explain the <b>thresholds</b>. Mention an insight, failure mode (e.g. FM-ATO) or entity (e.g. APP-MOB) to
        focus the answer.
      </>
    );
  }
  if (c.insights.length === 0 && !/feed|health|threshold|gate|sla/.test(s)) {
    return <>There are no insights yet at this point in the replay. Advance the timeline (Play, +1d or +7d at the top) and ask again.</>;
  }
  if (/top|today|priorit|urgent|act on|needs? (action|attention)|work on|queue/.test(s)) {
    const pri = todaysPriorities(c.insights, c.simNow);
    if (!pri.length) {
      const raised = c.insights.some((i) => i.state === "EMERGING" || i.state === "NEEDS_INVESTIGATION" || i.state === "NOVEL_CANDIDATE");
      return <>Nothing needs a decision right now: {raised ? "every raised risk has been reviewed" : "nothing has crossed the alert threshold yet"}. Watch items are on the Risk Radar.</>;
    }
    return (
      <>
        <div className="mb-1.5">
          {pri.length} hypothes{pri.length === 1 ? "is needs" : "es need"} a decision today, most urgent first:
        </div>
        <ol className="space-y-1.5 list-decimal pl-4">
          {pri.slice(0, 5).map((p) => (
            <li key={p.ins.insight_id}>
              <InsLink ins={p.ins} /> <span className="text-slate-500">({stateMeta(p.ins.state).label}, {pct(p.ins.confidence.p_mid)})</span>
              <div className="text-[12px] text-slate-600">{stripCitations(p.reason)}</div>
            </li>
          ))}
        </ol>
      </>
    );
  }
  if (/feed|data health|silent|late|missing data|blind/.test(s)) {
    const bad = c.feeds.filter((f) => f.status !== "HEALTHY");
    if (!c.feeds.length) return <>Feed health isn't loaded yet; try again in a moment.</>;
    if (!bad.length) return <>All {c.feeds.length} feeds are healthy.</>;
    return (
      <>
        {bad.length} of {c.feeds.length} feeds need attention:
        <ul className="list-disc pl-4 mt-1">
          {bad.map((f) => (
            <li key={f.feed}>
              <b className="font-semibold">{feedName(f.feed)}</b>: {String(f.status).toLowerCase()}, last record {fmtHours(f.freshness_hours)} ago (normally every {fmtHours(f.expected_cadence_hours)})
            </li>
          ))}
        </ul>
        <div className="mt-1 text-slate-600">Silence widens uncertainty; it's never treated as "all clear". <Link to="/data-health" className="text-rw-accent hover:underline">Open Data Health</Link></div>
      </>
    );
  }
  if (/threshold|gate|sla|four.?eyes|who can/.test(s)) {
    const t = c.cfg?.rules?.thresholds || {};
    const g = c.cfg?.rules?.gates || {};
    return (
      <>
        A hypothesis is <b>watched</b> from {pct(t.watch ?? 0.3)}, flagged <b>needs investigation</b> around {pct(t.investigate_mid ?? 0.5)} when evidence is unclear, and called{" "}
        <b>emerging</b> only when its <i>pessimistic</i> confidence clears {pct(t.emerge ?? 0.74)} and all six gates pass (at least {g.min_items ?? 3} items from{" "}
        {g.min_types_emerging ?? 3} source types spanning {g.min_span_days ?? 3}+ days, no single item over {pct(g.max_single_share ?? 0.6)} of the weight). Only a reviewer can confirm.{" "}
        <Link to="/oversight" className="text-indigo-700 hover:underline">See Human oversight</Link>
      </>
    );
  }
  if (/control|assurance|overdue|mismatch|effective/.test(s)) {
    const ctls = c.controls || [];
    if (!ctls.length) return <>Control data isn't loaded yet; try again in a moment.</>;
    const bad = ctls.filter((x) => (x.flags || []).length > 0 || /ineffective|fail|partial/i.test(String(x.last_result || "")));
    if (!bad.length) return <>All {ctls.length} tracked controls look healthy right now.</>;
    return (
      <>
        {bad.length} of {ctls.length} controls need attention:
        <ul className="list-disc pl-4 mt-1 space-y-1">
          {bad.slice(0, 5).map((x) => (
            <li key={x.control_id}>
              <Link to={`/entities/${encodeURIComponent(x.control_id)}`} className="font-semibold text-indigo-700 hover:underline">
                {x.name}
              </Link>{" "}
              ({x.last_result || "Never tested"}
              {(x.flags || []).length ? `; ${x.flags.join(", ").toLowerCase().replace(/_/g, " ")}` : ""})
            </li>
          ))}
        </ul>
        <div className="mt-1">
          <Link to="/controls" className="text-indigo-700 hover:underline">Open Controls →</Link>
        </div>
      </>
    );
  }
  const entMatch = (c.entities || []).find(
    (e) => s.includes(String(e.entity_id || "").toLowerCase()) || (e.name && String(e.name).length > 3 && s.includes(String(e.name).toLowerCase()))
  );
  if (entMatch && /about|profile|status|tell me|what is going on|check/.test(s)) {
    const eid = String(entMatch.entity_id);
    const touching = c.insights.filter((i) => i.affected_entities.some((a) => a.id === eid));
    return (
      <>
        <b>{entMatch.name}</b> (<span className="font-mono">{eid}</span>):{" "}
        {touching.length
          ? `${touching.length} active or watched insight${touching.length > 1 ? "s" : ""} involve this entity.`
          : "No raised insights currently name this entity."}{" "}
        {touching.length > 0 && (
          <ul className="list-disc pl-4 mt-1">
            {touching.slice(0, 3).map((i) => (
              <li key={i.insight_id}>
                <InsLink ins={i} /> ({stateMeta(i.state).label}, {pct(i.confidence.p_mid)})
              </li>
            ))}
          </ul>
        )}
        <div className="mt-1.5">
          <Link to={`/entities/${encodeURIComponent(eid)}`} className="font-semibold text-indigo-700 hover:underline">
            Open Entity 360 profile →
          </Link>
        </div>
      </>
    );
  }
  if (/how many|count|summary|overview|status/.test(s)) {
    const by: Record<string, number> = {};
    c.insights.forEach((i) => (by[i.state] = (by[i.state] || 0) + 1));
    return (
      <>
        As of {fmtDate(c.simNow)}: {Object.entries(by).map(([k, v], i) => (
          <span key={k}>
            {i > 0 && ", "}
            {v} {stateMeta(k).label.toLowerCase()}
          </span>
        ))}
        .
      </>
    );
  }

  const ins = resolveTarget(q, c);
  if (!ins) return <>I couldn't find an insight matching that. Try a failure mode such as FM-ATO or an entity such as APP-MOB.</>;

  if (/why not|alternative|instead|other hypothes|something else|benign|rule out|false alarm/.test(s)) {
    const alts = computeAlternatives(ins, c.hypotheses, fmNamer(c.cfg));
    return (
      <>
        For <InsLink ins={ins} />:
        <div className="mt-1.5 font-semibold">Benign explanations considered</div>
        {ins.counter_evidence.length ? (
          <ul className="list-disc pl-4">
            {ins.counter_evidence.slice(0, 3).map((ce, i) => (
              <li key={i}>{ce.reason}</li>
            ))}
          </ul>
        ) : (
          <div className="text-slate-600">None linked: no campaign, maintenance or remediation overlaps the evidence.</div>
        )}
        <div className="mt-1.5 font-semibold">Competing hypotheses</div>
        {alts.length ? (
          <ul className="list-disc pl-4">
            {alts.slice(0, 3).map((a) => (
              <li key={a.id}>
                <b>{a.name}</b> ({pct(a.p)}): {a.why}
              </li>
            ))}
          </ul>
        ) : (
          <div className="text-slate-600">No other failure mode shares this evidence or these entities.</div>
        )}
      </>
    );
  }
  if (/what (should|do) i|action|playbook|next step|plan|owner|who (owns|should)/.test(s)) {
    const { themeName, plan } = planFor(c.cfg, ins);
    const sla = slaFor(c.cfg, ins.state);
    if (!plan) return <>No playbook is configured for this category yet.</>;
    return (
      <>
        <InsLink ins={ins} /> falls under <b>{themeName}</b>, owned by <b>{plan.owner}</b>.{sla && <> {sla.label} within {sla.days} day{sla.days === 1 ? "" : "s"}.</>}
        <div className="mt-1.5 font-semibold">Do now</div>
        <ul className="list-disc pl-4">
          {(plan.immediate || []).slice(0, 3).map((x, i) => (
            <li key={i}>{asText(x)}</li>
          ))}
        </ul>
        {ins.recommended_investigation_steps[0] && (
          <>
            <div className="mt-1.5 font-semibold">Specific to this insight</div>
            <div>{ins.recommended_investigation_steps[0]}</div>
          </>
        )}
        <div className="mt-1 text-slate-500 text-[12px]">You decide: record it in the review panel on the insight page.</div>
      </>
    );
  }
  if (/uncertain|gap|confiden|sure|evidence/.test(s)) {
    return (
      <>
        <InsLink ins={ins} /> is at {pct(ins.confidence.p_mid)} (range {pct(ins.confidence.p_pess)}–{pct(ins.confidence.p_opt)}), from {ins.evidence.length} signals across{" "}
        {new Set(ins.evidence.map((e) => e.source_type)).size} sources.
        {ins.uncertainty_reasons.length > 0 ? (
          <ul className="list-disc pl-4 mt-1">
            {ins.uncertainty_reasons.slice(0, 3).map((u, i) => (
              <li key={i}>{u.summary}</li>
            ))}
          </ul>
        ) : (
          <> No major gaps or contradictions are recorded.</>
        )}
      </>
    );
  }
  // default: why now / explain
  const w = computeWhyNow(ins, c.ctxId === ins.insight_id ? c.ctxTimeline : undefined);
  return (
    <>
      <div className="flex items-center gap-1.5 mb-1">
        <StateBadge state={ins.state} size="sm" /> <InsLink ins={ins} />
      </div>
      It has been building for {w.daysBuilding ?? "?"} days (first signal {fmtDate(w.firstSignal)})
      {w.crossedOn ? <> and became significant on {fmtDate(w.crossedOn)}</> : null}. Confidence is {pct(ins.confidence.p_mid)} (range {pct(ins.confidence.p_pess)}–{pct(ins.confidence.p_opt)}).
      {ins.temporal_patterns.length > 0 && (
        <ul className="list-disc pl-4 mt-1">
          {ins.temporal_patterns.slice(0, 3).map((t, i) => (
            <li key={i}>{t.text}</li>
          ))}
        </ul>
      )}
      <div className="mt-1 text-slate-600 inline-flex items-center gap-1">
        Next: "why not something else?" or "what should I do?"
      </div>
    </>
  );
}
