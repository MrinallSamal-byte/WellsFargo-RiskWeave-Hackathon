import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import { api } from "../api/client";
import { STATE_META, StateBadge } from "../components/StateBadge";
import { Card, CardHeader, ErrorState, KeyValue, LoadingState, PageHeader } from "../components/ui";

const PIPELINE = [
  {
    title: "Take in records",
    text: "11 record streams, personal data masked and format checked. Only data available at that point in time is visible.",
    inputs: "Incidents, OREs, control tests, issues, defects, KRIs, alerts, complaints, changes, business events, hourly telemetry",
    safeguard: "No look-ahead (available_at <= sim_now); PII masked; invalid records isolated in quarantine.",
  },
  {
    title: "Analyse over time",
    text: "Rolling baselines, anomaly episodes, bursts in volume and missing-data detection.",
    inputs: "14-day hour/day-type median & MAD baselines; Poisson burst checks; 6h+ telemetry gap detection",
    safeguard: "One-hour isolated spikes are down-weighted (0.3×); silence is recorded as a gap, never as 'all clear'.",
  },
  {
    title: "Link in the graph",
    text: "Records are tied to applications, controls, vendors and risk types by explicit reference, text similarity and graph distance.",
    inputs: "8 deterministic linkers (explicit, inferred entities, word+char TF-IDF, dependency paths, temporal order, campaigns, contradictions)",
    safeguard: "Minimum link threshold (0.30) keeps coincidental text matches out of scoring.",
  },
  {
    title: "Score and check",
    text: "An explainable score with low and high bounds, six safety checks, and rules that stop a status flickering.",
    inputs: "9 calibrated log-odds factors minus counter-evidence; 80% Beta confidence interval; Louvain residual clustering",
    safeguard: "Gates G1–G6 require ≥3 records, ≥3 types, ≥3 days, ≤60% single weight, weak counter-evidence, non-derived grounding.",
  },
  {
    title: "Explain",
    text: "Timeline, evidence, counter-evidence, open questions, affected processes and control recommendations.",
    inputs: "Leave-one-out sensitivity, downstream blast radius, Theil-Sen trajectory, ad-hoc control tests, HTML/ZIP packs",
    safeguard: "Optional LLM narratives are off by default and checked so every cited ID and number exists in the insight.",
  },
  {
    title: "Human review",
    text: "Analysts and reviewers decide. Every action is written to a hash-chained audit log.",
    inputs: "Acknowledge, investigate, request info, challenge evidence, escalate, four-eyes approve, confirm, dismiss, reopen",
    safeguard: "Role separation enforced in API; optimistic version locks; append-only SHA-256 hash chain with DB triggers.",
  },
];

const GLOSSARY: { term: string; meaning: string }[] = [
  { term: "Bitemporal (no look-ahead)", meaning: "Separates when an event happened from when it became known. At day N, the system cannot see records reported later." },
  { term: "Pessimistic vs Optimistic", meaning: "Pessimistic drops records naming unknown systems; Optimistic treats missing feeds and late records as adverse. A wide gap means uncertainty." },
  { term: "Safety checks (G1–G6)", meaning: "Six hard requirements before a risk can become Emerging, blocking single-event spikes and single-source alarms." },
  { term: "Risk score vs Confidence", meaning: "Confidence is whether the risk is actually developing (drives status). Risk score (0–100) is likelihood × impact adjusted for controls (advisory triage)." },
  { term: "Leave-one-out impact", meaning: "How many percentage points confidence would drop (or rise) if a single evidence record were removed or challenged." },
  { term: "Novel pattern", meaning: "A stable cluster of unexplained records grouped by Louvain modularity when no known failure mode matches well." },
];

const INTELLIGENCE = [
  { title: "Detects (can raise an alert)", items: ["Text similarity links records to risk types", "Statistical anomaly and burst detection", "Graph reasoning across systems and controls", "Clustering finds patterns nobody listed", "Explainable score with six safety checks"] },
  { title: "Advises (cannot raise an alert)", items: ["Risk score: likelihood times impact, adjusted for controls", "7-day forecast from the risk's own score history", "Forecast accuracy is checked against past days"] },
  { title: "Wording only (optional)", items: ["A language model may rewrite the summary text", "It is off by default, and its text is checked against the evidence", "People confirm, escalate or dismiss"] },
];

const PRINCIPLES = [
  { title: "People decide", text: "Statuses are recommendations. Analysts and reviewers can escalate or dismiss; only a reviewer can confirm." },
  { title: "No language model in decisions", text: "It may rewrite narrative text, validated against the evidence. A template fallback always exists." },
  { title: "Tamper-evident record", text: "Append-only SHA-256 hash chain with database-level protection against changes." },
  { title: "Uncertainty is shown", text: "Gaps, late arrivals and contradictions widen the confidence range." },
];

const ROADMAP = [
  { title: "Prototype", when: "Done", items: ["Synthetic replay, 11 signal streams", "5/5 benchmark, 0 false alerts", "Five dataset versions (A to E)", "Hash-chained audit, four-eyes review"] },
  { title: "Pilot on real feeds", when: "8–12 wks", items: ["ITSM, GRC, SIEM, CRM, APM connectors", "Shadow mode, one domain", "12-month backtest and calibration", "SSO, vault, model-risk review"] },
  { title: "Controlled production", when: "3–6 mo", items: ["PostgreSQL or graph DB, split workers", "Ticketing and SLA notifications", "Governed rule-change approvals", "Monitoring and on-call"] },
  { title: "Scale out", when: "6–12 mo", items: ["Streaming ingestion (Kafka)", "Cyber and resilience taxonomies", "Outcome feedback loop", "Novel patterns become failure modes"] },
];

export function AboutPage() {
  const cfgQ = useQuery({ queryKey: ["config"], queryFn: api.config });
  const metaQ = useQuery({ queryKey: ["meta"], queryFn: api.meta });
  const [stageIdx, setStageIdx] = useState(0);
  const cfg = cfgQ.data;
  const meta = metaQ.data;
  const stage = PIPELINE[stageIdx];

  return (
    <div className="space-y-4">
      <PageHeader
        title="How RiskWeave works"
        description="It finds operational risks that build up across many weak signals, shows the evidence, says how sure it is, and leaves the decision to a person."
      />

      <Card>
        <CardHeader title="1. Daily processing" subtitle="Run once for each simulated day, in one database transaction. Click any stage to inspect its inputs and safeguards." />
        <div className="flex flex-wrap items-center gap-1.5 mb-4">
          {PIPELINE.map((s, i) => (
            <React.Fragment key={s.title}>
              {i > 0 && <ChevronRight className="w-3.5 h-3.5 text-slate-400 shrink-0 hidden sm:inline" />}
              <button
                type="button"
                onClick={() => setStageIdx(i)}
                className={`rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                  stageIdx === i ? "bg-rw-nav text-white border-rw-nav" : "bg-slate-50 text-slate-700 border-slate-200 hover:border-slate-300"
                }`}
              >
                <span className={`mr-1 font-mono ${stageIdx === i ? "text-slate-300" : "text-slate-400"}`}>{i + 1}.</span>
                {s.title}
              </button>
            </React.Fragment>
          ))}
        </div>
        <div className="rounded-lg border border-slate-200 bg-rw-surface p-4 text-xs space-y-2">
          <div className="text-sm font-semibold text-slate-900">
            Stage {stageIdx + 1}: {stage.title}
          </div>
          <p className="text-slate-700 leading-relaxed">{stage.text}</p>
          <div className="grid sm:grid-cols-2 gap-3 pt-2 border-t border-slate-200">
            <div>
              <div className="font-semibold text-slate-800 mb-0.5">What goes in</div>
              <div className="text-slate-600">{stage.inputs}</div>
            </div>
            <div>
              <div className="font-semibold text-slate-800 mb-0.5">Built-in safeguard</div>
              <div className="text-slate-600">{stage.safeguard}</div>
            </div>
          </div>
        </div>
      </Card>

      <Card>
        <CardHeader title="2. What may decide, and what only advises" />
        <div className="grid md:grid-cols-3 gap-6 text-xs">
          {INTELLIGENCE.map((col) => (
            <div key={col.title} className="border-t-2 border-slate-800 pt-2">
              <div className="font-semibold text-slate-900">{col.title}</div>
              <ul className="mt-1.5 list-disc pl-4 space-y-1 text-slate-700">
                {col.items.map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Card>

      <div className="grid lg:grid-cols-2 gap-4 items-start">
        <Card>
          <CardHeader title="3. Status definitions" />
          <table className="w-full text-xs">
            <tbody>
              {["WATCH", "NEEDS_INVESTIGATION", "EMERGING", "NOVEL_CANDIDATE", "RESOLVING"].map((k) => (
                <tr key={k} className="border-b border-slate-100 last:border-0 align-top">
                  <td className="py-2 pr-3 w-44">
                    <StateBadge state={k} size="sm" />
                  </td>
                  <td className="py-2 text-slate-700">{STATE_META[k].hint}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        <Card>
          <CardHeader title="4. How confidence is calculated" />
          <ul className="space-y-1.5 text-xs text-slate-700 leading-relaxed list-disc pl-4">
            <li>Nine factors add up in log-odds: accumulation, source diversity, independence, persistence, trend, control weakness, spread and impact, less counter-evidence.</li>
            <li>A low and a high bound show what happens if gaps, late arrivals, unknown references and contradictions turn out badly or well.</li>
            <li>Six safety checks stop an alert that rests on one event or one source.</li>
            <li>Records that fit no known risk type are clustered, with a fixed seed, to surface new patterns.</li>
          </ul>
        </Card>
      </div>

      <Card>
        <CardHeader title="5. Controls on the system itself" />
        <table className="w-full text-xs">
          <tbody>
            {PRINCIPLES.map((p) => (
              <tr key={p.title} className="border-b border-slate-100 last:border-0 align-top">
                <td className="py-2 pr-4 w-56 font-semibold text-slate-900">{p.title}</td>
                <td className="py-2 text-slate-700">{p.text}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {cfg?.safeguards && <p className="mt-2 pt-2 border-t border-slate-100 text-[11px] text-slate-500">{cfg.safeguards}</p>}
      </Card>

      <div className="grid lg:grid-cols-[2fr_1fr] gap-4 items-start">
        <Card>
          <CardHeader title="6. Route to production" subtitle="Full plan in docs/ROADMAP.md. Each phase ends with a go or no-go review by the risk owners." />
          <table className="w-full text-xs">
            <tbody>
              {ROADMAP.map((r) => (
                <tr key={r.title} className="border-b border-slate-100 last:border-0 align-top">
                  <td className="py-2 pr-4 w-44 font-semibold text-slate-900">{r.title}</td>
                  <td className="py-2 pr-4 w-24 text-slate-500">{r.when}</td>
                  <td className="py-2 text-slate-700">{r.items.join("; ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        <Card>
          <CardHeader title="7. Running configuration" />
          {metaQ.isLoading ? (
            <LoadingState rows={3} />
          ) : metaQ.isError ? (
            <ErrorState error={metaQ.error} onRetry={() => metaQ.refetch()} />
          ) : (
            <KeyValue
              items={[
                ["Engine version", <span className="font-mono">{meta?.engine_version || "—"}</span>],
                ["Config hash", <span className="font-mono text-[11px]">{meta?.config_hash || "—"}</span>],
                ["Language model", <span className="font-mono">{meta?.llm_provider || "none"}</span>],
                ["Model calls, ok / failed", <span className="font-mono">{`${meta?.llm_calls?.ok ?? 0} / ${meta?.llm_calls?.failed ?? 0}`}</span>],
              ]}
            />
          )}
        </Card>
      </div>

      <Card>
        <CardHeader title="8. Plain-English glossary" subtitle="Key concepts you will see across RiskWeave screens." />
        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
          {GLOSSARY.map((g) => (
            <div key={g.term} className="rounded-lg border border-slate-200 bg-rw-surface p-3">
              <div className="font-semibold text-slate-900">{g.term}</div>
              <p className="text-slate-600 mt-1 leading-relaxed">{g.meaning}</p>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
