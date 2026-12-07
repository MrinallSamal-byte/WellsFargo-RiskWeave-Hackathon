import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Clock, FileText, Lock, PlayCircle, ShieldCheck, Target, XCircle } from "lucide-react";
import { api, getRole } from "../api/client";
import { Card, CardHeader, EmptyState, ErrorState, LoadingState, PageHeader, Stat, humanize } from "../components/ui";
import { nameOf, useNames } from "../components/plain";
import type { Names } from "../components/plain";
import { useToast } from "../components/toast";
import { ChartCard, HBars } from "../components/charts";
// Committed results, refreshed by code/scripts/run_evaluation.py, so the page is never empty.
import snapshot from "../data/evaluation_snapshot.json";

// The same verdicts the evaluation counts as passed (evaluation/baselines.py PASSING_VERDICTS). Early and late are not passes.
const PASSING = ["HIT", "CORRECT_NO_ALERT", "CORRECT_AMBIGUOUS"];
const isGood = (v: unknown) => PASSING.includes(String(v || "").toUpperCase());

/** "FM-ATO:EMERGING" → "Account Takeover: Emerging"; "NONE/WATCH" → "None or Watch". */
function plainExpectation(value: unknown, names: Names): string {
  const text = String(value ?? "—");
  const [first, second] = text.split(":");
  if (second) return `${nameOf(first, names)}: ${humanize(second)}`;
  return text.split("/").map(humanize).join(" or ");
}

function VerdictPill({ v }: { v: unknown }) {
  const s = String(v ?? "—");
  if (s === "—") return <span className="text-slate-500">—</span>;
  const good = isGood(s);
  return (
    <span className={`chip !text-[11px] ${good ? "bg-emerald-50 text-emerald-700 border-emerald-200" : "bg-rose-50 text-rose-700 border-rose-200"}`}>
      {good ? <CheckCircle2 className="w-3 h-3" /> : <XCircle className="w-3 h-3" />}
      {s.replace(/_/g, " ")}
    </span>
  );
}

export function EvaluationPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const role = getRole();
  const names = useNames();
  const repQ = useQuery({ queryKey: ["evalReport"], queryFn: api.getEvalReport });
  const trackQ = useQuery({ queryKey: ["trackRecord"], queryFn: api.getTrackRecord });
  const track = trackQ.data;
  const runMut = useMutation({
    mutationFn: api.runEval,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["evalReport"] });
      toast("Evaluation finished.", "success");
    },
    onError: (e: Error) => toast(`Evaluation failed: ${e.message}`, "error"),
  });

  const live: any = runMut.data || repQ.data?.results;
  const fromSnapshot = !live && !runMut.isPending;
  const data: any = live || (snapshot as any).results;
  const markdown = runMut.data?.markdown || repQ.data?.markdown || (fromSnapshot ? (snapshot as any).markdown : "") || "";
  const m = data?.metrics || {};
  const scenarios = (data?.verdicts || []).map((v: any) => v.scenario_id as string);

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Govern"
        title="Evaluation"
        description="A full replay in an isolated database, scored against the expected outcome of every scenario and compared with simple threshold baselines."
        actions={
          <button
            disabled={role !== "admin" || runMut.isPending}
            onClick={() => runMut.mutate()}
            className="btn-accent"
            title={role !== "admin" ? "Switch to the Admin role in the sidebar to run" : "Run an isolated evaluation"}
          >
            {role !== "admin" ? <Lock className="w-3.5 h-3.5" /> : <PlayCircle className="w-4 h-4" />}
            {runMut.isPending ? "Running isolated replay…" : role === "admin" ? "Run evaluation" : "Admin role required"}
          </button>
        }
      />

      {runMut.isPending && (
        <Card>
          <LoadingState label="Replaying the full timeline in a temporary database. This takes about 30 seconds…" rows={2} />
        </Card>
      )}

      {repQ.isLoading ? (
        <Card>
          <LoadingState />
        </Card>
      ) : repQ.isError && !data ? (
        <ErrorState error={repQ.error} onRetry={() => repQ.refetch()} />
      ) : !data ? (
        runMut.isPending ? null : (
        <Card>
          <EmptyState
            icon={<Target className="w-5 h-5" />}
            title="No evaluation has been run in this session"
            description={
              role === "admin"
                ? "The evaluation replays all 90 days in a separate database and scores every scenario. It takes about a minute and does not touch the live timeline."
                : "Only the Admin role can start one. Switch role at the bottom of the sidebar, or read the committed results in artifacts/test-results/evaluation_report.md."
            }
            action={
              role === "admin" ? (
                <button className="btn-accent" disabled={runMut.isPending} onClick={() => runMut.mutate()}>
                  <PlayCircle className="w-4 h-4" /> Run evaluation now
                </button>
              ) : undefined
            }
          />
        </Card>
        )
      ) : (
        <>
          {fromSnapshot && (
            <div className="flex flex-wrap items-center gap-3 border border-slate-200 bg-white px-4 py-3 text-xs text-slate-700">
              <FileText className="w-4 h-4 text-slate-500 shrink-0" />
              <span className="flex-1 min-w-[240px]">
                <b className="text-slate-900">Committed results</b> from <span className="font-mono">artifacts/test-results</span> (version A, determinism hash{" "}
                <span className="font-mono">{String(data?.determinism_hash || "").slice(0, 12)}</span>). Nothing has been run in this session yet.
                {role === "admin" ? " Run the evaluation to replay all 90 days again now." : " Only the Admin role can run a fresh one."}
              </span>
              {role === "admin" && (
                <button className="btn-accent" disabled={runMut.isPending} onClick={() => runMut.mutate()}>
                  <PlayCircle className="w-4 h-4" /> Run again now
                </button>
              )}
            </div>
          )}
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
            <Stat
              label="Scenarios passed"
              value={`${m.scenarios_passed ?? 0}/${m.scenarios_total ?? scenarios.length ?? 0}`}
              tone={m.scenarios_passed === m.scenarios_total ? "emerald" : "amber"}
              icon={<Target className="w-4 h-4" />}
            />
            <Stat label="False alerts" value={m.false_alerts ?? 0} tone={(m.false_alerts ?? 0) === 0 ? "emerald" : "red"} icon={<AlertTriangle className="w-4 h-4" />} hint="Emerging or needs investigation" />
            <Stat label="Novel patterns" value={m.novel_patterns_raised ?? 0} tone="slate" hint={`${m.novel_patterns_off_story ?? 0} not mostly the planted story`} />
            <Stat label="Mean lead time" value={m.mean_lead_time_days != null ? `${m.mean_lead_time_days}d` : "—"} tone="indigo" icon={<Clock className="w-4 h-4" />} hint="Warning before impact" />
            <Stat label="Still emerging at end" value={m.emerging_insights_total ?? 0} tone="slate" hint="On the last day replayed" />
            <Stat label="Audit chain" value={data.audit_valid ? "Valid" : "Broken"} tone={data.audit_valid ? "emerald" : "red"} icon={<ShieldCheck className="w-4 h-4" />} />
          </div>

          <div className="grid lg:grid-cols-3 gap-4">
            <ChartCard title="Right answers per approach" takeaway="Scenarios judged correct, against simple threshold alerts on the same data.">
              <HBars
                labelWidth={130}
                max={scenarios.length}
                format={(v) => `${v}/${scenarios.length}`}
                items={[
                  { key: "rw", label: "RiskWeave", value: (data.verdicts || []).filter((v: any) => isGood(v.verdict)).length },
                  ...(data.baselines || []).map((b: any) => ({ key: b.baseline, label: b.baseline, value: scenarios.filter((s: string) => isGood(b.verdicts?.[s])).length, color: "#94A3B8" })),
                ]}
              />
            </ChartCard>
            <ChartCard title="Warning before impact" takeaway="Days between the alert and the loss or outage it warned about.">
              <HBars
                labelWidth={80}
                format={(v) => `${v}d`}
                items={(data.verdicts || []).filter((v: any) => v.lead_time_days != null).map((v: any) => ({ key: v.scenario_id, label: v.scenario_id, value: Number(v.lead_time_days) }))}
              />
            </ChartCard>
            <ChartCard
              title="Forecast accuracy (this replay)"
              takeaway={track?.forecasts_checked ? `Average miss over ${track.forecasts_checked} past forecasts. Lower is better.` : "No past forecasts to check yet."}
            >
              {track?.enabled && track.forecasts_checked ? (
                <>
                  <HBars
                    labelWidth={150}
                    format={(v) => `${Math.round(v)} pts`}
                    items={[
                      { key: "m", label: "Forecast", value: (track.model!.average_miss ?? 0) * 100 },
                      { key: "n", label: "Assume no change", value: (track.no_change_baseline!.average_miss ?? 0) * 100, color: "#94A3B8" },
                    ]}
                  />
                  <p className="mt-2 text-[11px] text-slate-500">{track.note}</p>
                </>
              ) : (
                <EmptyState compact title="Advance the timeline further" />
              )}
            </ChartCard>
          </div>

          <Card>
            <CardHeader title="Scenario verdicts" icon={<Target className="w-4 h-4" />} subtitle="Did the engine raise the right state, inside the detection window, for each scenario?" />
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Scenario</th>
                    <th>Type</th>
                    <th>Expected</th>
                    <th>Actual</th>
                    <th>Window</th>
                    <th className="text-right">Lead (days)</th>
                    <th>Verdict</th>
                  </tr>
                </thead>
                <tbody>
                  {(data.verdicts || []).map((v: any) => (
                    <tr key={v.scenario_id}>
                      <td>
                        <span className="font-semibold text-slate-900">{v.scenario_id}</span>
                        {v.priority && <span className="ml-1.5 chip-slate !text-[11px]">{v.priority}</span>}
                      </td>
                      <td className="text-slate-600">{humanize(String(v.outcome_type || ""))}</td>
                      <td className="text-[11px]">{plainExpectation(v.expected, names)}</td>
                      <td className="text-[11px]">{plainExpectation(v.actual_state, names)}</td>
                      <td className="font-mono text-[11px] text-slate-500 whitespace-nowrap">
                        {v.window_start || "—"} → {v.window_end || "—"}
                      </td>
                      <td className="text-right font-mono tabular-nums">{v.lead_time_days ?? "—"}</td>
                      <td>
                        <VerdictPill v={v.verdict} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <div className="grid grid-cols-1 gap-4">
            <Card className="min-w-0">
              <CardHeader title="Noise and false-lead checks" icon={<ShieldCheck className="w-4 h-4" />} subtitle="Situations where the right answer is to stay quiet." />
              {(data.non_alert_checks || []).length === 0 ? (
                <EmptyState compact title="No checks recorded" />
              ) : (
                <ul className="grid sm:grid-cols-2 lg:grid-cols-4 gap-2">
                  {(data.non_alert_checks || []).map((c: any) => (
                    <li key={c.id} className="flex items-start gap-3 rounded-lg border border-slate-200 px-3 py-2">
                      {c.ok ? <CheckCircle2 className="w-4 h-4 mt-px text-emerald-600 shrink-0" /> : <XCircle className="w-4 h-4 mt-px text-rose-600 shrink-0" />}
                      <div className="text-xs">
                        <span className="font-mono font-semibold text-slate-800 mr-1.5">{c.id}</span>
                        <span className="text-slate-600">{c.detail}</span>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card className="min-w-0">
              <CardHeader title="Versus simple baselines" icon={<Target className="w-4 h-4" />} subtitle="What single-signal threshold alerts would have done on the same data." />
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Approach</th>
                      {scenarios.map((s: string) => (
                        <th key={s}>{s}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    <tr className="bg-indigo-50/50">
                      <td className="font-semibold text-indigo-700">RiskWeave</td>
                      {(data.verdicts || []).map((v: any) => (
                        <td key={v.scenario_id}>
                          <VerdictPill v={v.verdict} />
                        </td>
                      ))}
                    </tr>
                    {(data.baselines || []).map((b: any) => (
                      <tr key={b.baseline}>
                        <td className="font-medium text-slate-700">{b.baseline}</td>
                        {scenarios.map((s: string) => (
                          <td key={s}>
                            <VerdictPill v={b.verdicts?.[s]} />
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          </div>
        </>
      )}

      {markdown && data && (
        <Card pad={false}>
          <details>
            <summary className="cursor-pointer px-5 py-4 section-title">
              <FileText className="w-4 h-4 text-slate-500" /> Full report (markdown)
            </summary>
            <pre className="mx-5 mb-5 text-[11px] font-mono bg-slate-50 border border-slate-200 rounded-lg p-4 overflow-x-auto whitespace-pre-wrap text-slate-700">{markdown}</pre>
          </details>
        </Card>
      )}
    </div>
  );
}
