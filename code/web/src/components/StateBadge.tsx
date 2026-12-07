import React from "react";
import { AlertTriangle, CheckCircle2, CircleDot, Eye, HelpCircle, Shapes, TrendingDown, XCircle } from "lucide-react";
import type { HypothesisState, ReviewStatus } from "../types/api";
import { sourceOne } from "./plain";

type StateMeta = { label: string; hint: string; cls: string; color: string; Icon: React.ComponentType<{ className?: string }> };

/** Single source of truth for state colour + human label (rule: show state as colour AND a label). */
export const STATE_META: Record<string, StateMeta> = {
  EMERGING: {
    label: "Emerging",
    hint: "Weak signals have accumulated past the emergence threshold and all sufficiency gates pass.",
    cls: "bg-red-50 text-red-700 border-red-200",
    color: "#DC2626",
    Icon: AlertTriangle,
  },
  NEEDS_INVESTIGATION: {
    label: "Needs investigation",
    hint: "Evidence is incomplete, late or contradictory: a human should look before anyone concludes.",
    cls: "bg-amber-50 text-amber-800 border-amber-200",
    color: "#D97706",
    Icon: HelpCircle,
  },
  NOVEL_CANDIDATE: {
    label: "Novel pattern",
    hint: "A cluster of unexplained signals that doesn't match any known failure mode.",
    cls: "bg-violet-50 text-violet-700 border-violet-200",
    color: "#7C3AED",
    Icon: Shapes,
  },
  WATCH: {
    label: "Watch",
    hint: "Early weak signals: being tracked but not yet sufficient.",
    cls: "bg-blue-50 text-blue-700 border-blue-200",
    color: "#2563EB",
    Icon: Eye,
  },
  RESOLVING: {
    label: "Resolving",
    hint: "Previously elevated; evidence is now decaying or remediated.",
    cls: "bg-emerald-50 text-emerald-700 border-emerald-200",
    color: "#059669",
    Icon: TrendingDown,
  },
  CLOSED: {
    label: "Closed",
    hint: "No longer tracked.",
    cls: "bg-slate-100 text-slate-600 border-slate-200",
    color: "#64748B",
    Icon: CheckCircle2,
  },
  NONE: {
    label: "Quiet",
    hint: "No meaningful evidence.",
    cls: "bg-slate-50 text-slate-500 border-slate-200",
    color: "#94A3B8",
    Icon: CircleDot,
  },
};

export const stateMeta = (s: string): StateMeta => STATE_META[s] || STATE_META.NONE;

export function StateBadge({ state, size = "md" }: { state: HypothesisState | string; size?: "sm" | "md" }) {
  const m = stateMeta(state);
  const Icon = m.Icon;
  return (
    <span
      title={`${state}: ${m.hint}`}
      className={`inline-flex items-center gap-1 rounded-md border font-semibold whitespace-nowrap ${m.cls} ${
        size === "sm" ? "px-2 py-px text-[11px]" : "px-2.5 py-0.5 text-xs"
      }`}
    >
      <Icon className={size === "sm" ? "w-3 h-3" : "w-3.5 h-3.5"} />
      {m.label}
    </span>
  );
}

const REVIEW_META: Record<string, { label: string; cls: string; Icon?: React.ComponentType<{ className?: string }> }> = {
  UNREVIEWED: { label: "Unreviewed", cls: "bg-white text-slate-600 border-slate-300 border-dashed" },
  ACKNOWLEDGED: { label: "Acknowledged", cls: "bg-sky-50 text-sky-700 border-sky-200" },
  IN_INVESTIGATION: { label: "Investigating", cls: "bg-indigo-50 text-indigo-700 border-indigo-200" },
  ESCALATED: { label: "Escalated", cls: "bg-rose-50 text-rose-700 border-rose-200", Icon: AlertTriangle },
  DISMISSED: { label: "Dismissed", cls: "bg-zinc-100 text-zinc-500 border-zinc-200", Icon: XCircle },
  CONFIRMED: { label: "Confirmed", cls: "bg-emerald-50 text-emerald-700 border-emerald-200", Icon: CheckCircle2 },
};

export function ReviewBadge({ status }: { status: ReviewStatus | string }) {
  const m = REVIEW_META[status] || REVIEW_META.UNREVIEWED;
  const Icon = m.Icon;
  return (
    <span title={`Review status: ${status}`} className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium border ${m.cls}`}>
      {Icon && <Icon className="w-3 h-3" />}
      {m.label}
    </span>
  );
}

const SOURCE_COLORS: Record<string, string> = {
  ORE: "bg-rose-50 text-rose-700 border-rose-200",
  INCIDENT: "bg-red-50 text-red-700 border-red-200",
  CONTROL_TEST: "bg-emerald-50 text-emerald-700 border-emerald-200",
  ISSUE: "bg-amber-50 text-amber-800 border-amber-200",
  DEFECT: "bg-purple-50 text-purple-700 border-purple-200",
  KRI: "bg-cyan-50 text-cyan-700 border-cyan-200",
  SECURITY_ALERT: "bg-indigo-50 text-indigo-700 border-indigo-200",
  COMPLAINT: "bg-orange-50 text-orange-700 border-orange-200",
  CHANGE: "bg-slate-100 text-slate-700 border-slate-200",
  BUSINESS_EVENT: "bg-fuchsia-50 text-fuchsia-700 border-fuchsia-200",
  ANOMALY_EPISODE: "bg-orange-50 text-orange-800 border-orange-200",
  BURST_EPISODE: "bg-yellow-50 text-yellow-800 border-yellow-200",
};

export function SourceBadge({ type }: { type: string }) {
  const cls = SOURCE_COLORS[type] || "bg-slate-50 text-slate-600 border-slate-200";
  return <span className={`inline-flex items-center px-1.5 py-px rounded border text-[11px] font-semibold whitespace-nowrap ${cls}`}>{sourceOne(type)}</span>;
}
