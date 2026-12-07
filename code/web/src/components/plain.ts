import { useMemo } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Insight } from "../types/api";

/**
 * Plain-language wording for the UI (PLAN.md §22). Display only: nothing here changes scores, states or what the
 * API records. IDs stay available in tooltips and detail views so every label can still be traced.
 */

export type Names = Map<string, string>;

/** Entity id → human name, from the knowledge graph's entity list. */
export function useNames(): Names {
  const q = useQuery({ queryKey: ["entities"], queryFn: () => api.listEntities(), staleTime: 5 * 60_000 });
  return useMemo(() => {
    const map: Names = new Map();
    for (const e of q.data?.items || []) {
      const id = e.entity_id || e.id;
      if (id && e.name) map.set(String(id), String(e.name));
    }
    return map;
  }, [q.data]);
}

export const nameOf = (id: string, names: Names) => names.get(id) || id;

/** Replace any known entity id inside a sentence with its name. */
export const withNames = (text: string, names: Names) => text.replace(/\b[A-Z]{2,}(?:-[A-Z0-9]+)+\b/g, (id) => names.get(id) || id);

/** A record title for people: "KRI KRI-01 Amber (5)" reads "KRI Failed login rate Amber (5)". */
export const recordTitle = (title: string, names: Names) => {
  const t = withNames(title || "", names).replace(/\b[a-z0-9]+(?:_[a-z0-9]+)+\b/g, (code) => code.replace(/_/g, " "));
  return t.charAt(0).toUpperCase() + t.slice(1);
};

const FILLER = new Set(["a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "is", "of", "on", "or", "the", "to", "with", "after", "all", "before", "but", "has", "have", "its", "more", "new", "no", "not", "one", "over", "per", "some", "than", "that", "this", "two", "via", "was", "were"]);

/** Drop statistical shorthand such as "(p=0.0001)" or "(f_ctrl=0.90)" from a one-line reason. */
export const plainReason = (text: string) =>
  text
    .replace(/\s*\((?:p|f_[a-z]+)=[\d.]+\)/g, "")
    // "Confidence is 0.96 (bounds 0.96-0.98)" reads as percentages, like everywhere else on screen
    .replace(/Confidence is (0?\.\d+|1(?:\.0+)?) \(bounds (0?\.\d+|1(?:\.0+)?)-(0?\.\d+|1(?:\.0+)?)\)/g, (_m, mid: string, lo: string, hi: string) => {
      const p = (v: string) => `${Math.round(Number(v) * 100)}%`;
      return p(lo) === p(hi) ? `Confidence is ${p(mid)}` : `Confidence is ${p(mid)} (range ${p(lo)} to ${p(hi)})`;
    });

/** Cluster keywords for a novel pattern, without filler words or words already inside a longer phrase. */
export function novelKeywords(ins: Pick<Insight, "novel_meta">): string[] {
  const words = (ins.novel_meta?.keywords || []).filter((k) => !FILLER.has(k.toLowerCase()));
  const inLonger = (k: string) => words.some((o) => o !== k && ` ${o} `.includes(` ${k} `));
  return words.filter((k) => !inLonger(k)).slice(0, 4);
}

/** Short headline for an insight: what is happening, and where, using names instead of ids. */
export function headline(ins: Insight, names: Names): { title: string; where: string } {
  const byWeight = [...ins.affected_entities].sort((a, b) => b.weight - a.weight);
  const apps = byWeight.filter((e) => e.type === "Application");
  const chosen = (apps.length ? apps : byWeight).slice(0, 2);
  const rest = byWeight.length - chosen.length;
  const where = chosen.map((e) => names.get(e.id) || e.name || e.id).join(" and ") + (rest > 0 ? ` +${rest} more` : "");
  if (ins.kind === "NOVEL_PATTERN" || !ins.failure_mode) {
    const kw = novelKeywords(ins);
    return { title: kw.length ? `New pattern: ${kw.slice(0, 3).join(", ")}` : "New unexplained pattern", where };
  }
  return { title: ins.failure_mode.name, where };
}

const SOURCE_NAMES: Record<string, string> = {
  ORE: "Loss events",
  INCIDENT: "Incidents",
  CONTROL_TEST: "Control tests",
  ISSUE: "Issues",
  DEFECT: "Defects",
  KRI: "Risk indicators (KRI)",
  KRI_OBSERVATION: "KRI readings",
  SECURITY_ALERT: "Security alerts",
  COMPLAINT: "Complaints",
  CHANGE: "Changes",
  BUSINESS_EVENT: "Business events",
  ANOMALY_EPISODE: "Telemetry anomalies",
  BURST_EPISODE: "Volume bursts",
};

export const sourceName = (type: string) => SOURCE_NAMES[type] || type.replace(/_/g, " ").toLowerCase();

const SOURCE_SINGULAR: Record<string, string> = {
  ORE: "Loss event",
  INCIDENT: "Incident",
  CONTROL_TEST: "Control test",
  ISSUE: "Issue",
  DEFECT: "Defect",
  KRI: "KRI reading",
  KRI_OBSERVATION: "KRI reading",
  SECURITY_ALERT: "Security alert",
  COMPLAINT: "Complaint",
  CHANGE: "Change",
  BUSINESS_EVENT: "Business event",
  ANOMALY_EPISODE: "Telemetry anomaly",
  BURST_EPISODE: "Volume burst",
};
/** One record's kind, in the singular: "SECURITY_ALERT" → "Security alert". */
export const sourceOne = (type: string) => SOURCE_SINGULAR[type] || type.charAt(0) + type.slice(1).replace(/_/g, " ").toLowerCase();

const FLAG_TEXT: Record<string, string> = {
  LATE_ARRIVAL: "Arrived late",
  PII_MASKED: "Personal data masked",
  NEAR_DUPLICATE_COMPLAINT: "Near-duplicate",
  UNKNOWN_SEVERITY: "Severity not given",
  UNRESOLVED_ENTITY: "Unknown system named",
  AVAILABLE_AT_DEFAULTED: "Arrival time assumed",
  BACKDATED: "Back-dated",
  CLOCK_SKEW_CLAMPED: "Clock corrected",
  EMPTY_DESCRIPTION: "No description",
  EMPTY_TEXT: "No text",
  ISOLATED_SPIKE: "Isolated spike",
  DISPUTED: "Disputed",
  STALE_TEST: "Test is old",
  OVERDUE: "Overdue",
  PARTIAL_RESULT: "Partly effective",
  EFFECTIVENESS_MISMATCH: "Passes while harm is recorded",
  OWNER_CONCENTRATION: "One owner for many controls",
};
/** A data-quality flag in words: "LATE_ARRIVAL" → "Arrived late". */
export const flagText = (flag: string) => FLAG_TEXT[flag] || flag.charAt(0) + flag.slice(1).replace(/_/g, " ").toLowerCase();

/** "grc:CONTROL_TEST" → "Control tests". */
export const feedName = (feed: string) => sourceName(feed.includes(":") ? feed.slice(feed.indexOf(":") + 1) : feed);

const CODE_TEXT: Record<string, string> = {
  green_kri_vs_incident_or_anomaly: "a risk indicator reads normal while an incident or anomaly says otherwise",
  effective_control_vs_harm: "a control test passed although harm was recorded",
};

const SIGNAL_ID = /\bSIG-[A-Za-z0-9-]*[A-Za-z0-9]/g;

/** Signal ids named in these steps that are not part of the insight's evidence (so their titles must be looked up). */
export function otherSignalIds(steps: string[], ins: Insight): string[] {
  const known = new Set(ins.evidence.map((e) => e.signal_id));
  return Array.from(new Set(steps.flatMap((s) => s.match(SIGNAL_ID) || []))).filter((id) => !known.has(id));
}

/** Turn a generated investigation step into a readable sentence: record titles instead of signal ids. */
export function plainStep(step: string, ins: Insight, names: Names, otherTitles: Names = new Map()): string {
  const titles = new Map([...otherTitles, ...ins.evidence.map((e) => [e.signal_id, e.title] as [string, string])]);
  const percent = (v: string) => `${Math.round(Number(v) * 100)}%`;
  const text = step
    .replace(/\s*\(p_opt=[\d.]+ vs p_pess=[\d.]+\)/g, "")
    .replace(/\s*\(n_eff=[\d.]+\)/g, "")
    .replace("Effective sample size is low", "Only a few strong records stand behind this")
    .replace(/(\d+(?:\.\d+)?)d after event_time/g, "$1 days after it happened")
    .replace(/\(if confirmed ~ ([\d.]+); if normal ~ ([\d.]+)\)/g, (_m, yes: string, no: string) => `(confidence about ${percent(yes)} if confirmed, ${percent(no)} if normal)`)
    .replace(/ -> /g, " to ")
    .replace(/\b[a-z0-9]+(?:_[a-z0-9]+)+\b/g, (code) => CODE_TEXT[code] || code.replace(/_/g, " "))
    .replace(SIGNAL_ID, (id) => (titles.has(id) ? `“${titles.get(id)}”` : "an earlier record"));
  return withNames(text, names);
}

/**
 * Fold repeated "Resolve contradiction (why) between “A” and “B”" steps into one step per reason, with the pairs listed
 * under it, so a reviewer reads one task instead of four near-identical sentences.
 */
export function groupSteps(steps: string[]): { text: string; pairs: string[] }[] {
  const out: { text: string; pairs: string[] }[] = [];
  const byReason = new Map<string, { text: string; pairs: string[] }>();
  for (const s of steps) {
    const m = s.match(/^Resolve contradiction \((.+?)\) between (.+?) and (.+?)\.?$/);
    if (!m) {
      out.push({ text: s, pairs: [] });
      continue;
    }
    const [, reason, a, b] = m;
    let g = byReason.get(reason);
    if (!g) {
      g = { text: reason, pairs: [] };
      byReason.set(reason, g);
      out.push(g);
    }
    g.pairs.push(`${a} vs ${b}`);
  }
  return out.map((g) =>
    byReason.has(g.text) ? { text: `Resolve ${g.pairs.length > 1 ? `${g.pairs.length} contradictions` : "a contradiction"}: ${g.text}.`, pairs: g.pairs } : g
  );
}

/** Titles of records that a sentence names but the insight does not carry, so people read titles and not ids. */
export function useSignalTitles(texts: string[], ins: Insight): Names {
  const queries = useQueries({
    queries: otherSignalIds(texts, ins).map((id) => ({ queryKey: ["signal", id], queryFn: () => api.getSignal(id), staleTime: 5 * 60_000 })),
  });
  return new Map(
    queries.flatMap((q) => (q.data?.signal?.title ? [[String(q.data.signal.signal_id || q.data.signal.id), String(q.data.signal.title)] as [string, string]] : []))
  );
}

/** One sentence per state that tells a person what the label means for them. */
export const STATE_PLAIN: Record<string, string> = {
  EMERGING: "Enough evidence has built up. Review it now.",
  NEEDS_INVESTIGATION: "Evidence is missing or conflicting. Someone should check.",
  NOVEL_CANDIDATE: "Related records that match no known risk. Take a look.",
  WATCH: "Early signs only. No action needed yet.",
  RESOLVING: "It was raised earlier and is now fading.",
};

/** Plain-language descriptions for safety gates G1–G6. */
export const GATE_INFO: Record<string, { label: string; text: string }> = {
  G1: { label: "Enough evidence", text: "Several supporting items, not just one or two." },
  G2: { label: "Independent sources", text: "Evidence comes from multiple, different record types." },
  G3: { label: "Persists over time", text: "Evidence spans several days, not a one-off spike." },
  G4: { label: "No single dominant event", text: "No single item carries most of the weight." },
  G5: { label: "Counter-evidence is weak", text: "Benign explanations do not outweigh the risk signals." },
  G6: { label: "Grounded in real records", text: "At least one human/system record beyond derived telemetry." },
};
