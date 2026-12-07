import React from "react";
import { Check, Minus } from "lucide-react";
import type { Insight } from "../types/api";
import { hypothesisFor, useRwConfig } from "./reasoning";
import { sourceName, useNames, withNames } from "./plain";

/**
 * "Based on hypothesis" block: states the hypothesis a prediction rests on and which of the evidence types
 * that hypothesis predicts have actually been observed (✓) or are still missing (✗).
 */
export function HypothesisBasis({ ins, compact = false }: { ins: Insight; compact?: boolean }) {
  const cfgQ = useRwConfig();
  const names = useNames();
  const h = hypothesisFor(ins, cfgQ.data);
  const seen = h.expected.filter((e) => e.seen).length;
  return (
    <div className={`border-l-2 border-slate-400 ${compact ? "pl-2.5" : "pl-3"}`}>
      <div className="text-xs font-semibold text-slate-900" title={h.hypothesisId}>
        Hypothesis
      </div>
      <p className={`text-slate-700 mt-0.5 leading-snug ${compact ? "text-[11.5px] line-clamp-2" : "text-xs"}`}>{withNames(h.statement, names)}</p>
      {h.expected.length > 0 && (
        <div className="mt-1.5">
          <div className="text-[11px] text-slate-500">
            Expected evidence found: {seen} of {h.expected.length}
          </div>
          <ul className="mt-0.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px]">
            {h.expected.map((e) => (
              <li
                key={e.type}
                title={e.seen ? "Observed" : "Expected but not observed yet"}
                className={`inline-flex items-center gap-1 ${e.seen ? "text-slate-800" : "text-slate-500"}`}
              >
                {e.seen ? <Check className="w-3 h-3 text-emerald-600" /> : <Minus className="w-3 h-3" />}
                {sourceName(e.type)}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
