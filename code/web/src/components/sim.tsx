import { fmtDay } from "./ui";
import React, { useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FastForward, Loader2, Pause, Play, RotateCcw, SkipForward } from "lucide-react";
import { api, getRole } from "../api/client";
import { useToast } from "./toast";
import type { SimState } from "../types/api";

const DAY_MS = 86_400_000;

/** Simulation state + actions shared by the top bar, the command palette and empty states. */
export function useSim() {
  const qc = useQueryClient();
  const toast = useToast();
  const simQ = useQuery({
    queryKey: ["simState"],
    queryFn: api.simState,
    refetchInterval: (q) => (q.state.data?.status === "PLAYING" || q.state.data?.warming_up ? 1000 : 8000),
  });

  const done = () => qc.invalidateQueries();
  const fail = (e: Error) => toast(`Simulation: ${e.message}`, "error");

  const step = useMutation({ mutationFn: (ticks: number) => api.simStep(ticks), onSuccess: done, onError: fail });
  const play = useMutation({ mutationFn: () => api.simPlay(1.0), onSuccess: done, onError: fail });
  const pause = useMutation({ mutationFn: () => api.simPause(), onSuccess: done, onError: fail });
  const runUntil = useMutation({ mutationFn: (until: string) => api.simRunUntil(until), onSuccess: done, onError: fail });
  const reset = useMutation({
    mutationFn: () => api.simReset(42),
    onSuccess: () => {
      done();
      toast("Simulation reset to day 0 (seed 42).", "success");
    },
    onError: fail,
  });

  const sim = simQ.data;
  const timeline = useMemo(() => computeTimeline(sim), [sim]);
  const busy = step.isPending || runUntil.isPending || reset.isPending;
  const isPlaying = sim?.status === "PLAYING";

  return {
    sim,
    simQ,
    timeline,
    busy,
    isPlaying,
    canRun: getRole() !== "viewer",
    step: (n: number) => step.mutate(n),
    play: () => play.mutate(),
    pause: () => pause.mutate(),
    runToEnd: () => runUntil.mutate(sim?.end || timeline.endIso),
    runUntil: (iso: string) => runUntil.mutate(iso),
    reset: () => reset.mutate(),
  };
}

export function computeTimeline(sim?: SimState) {
  const start = sim?.start ? Date.parse(sim.start) : NaN;
  const end = sim?.end ? Date.parse(sim.end) : NaN;
  const now = sim?.now ? Date.parse(sim.now) : NaN;
  const totalDays = Number.isFinite(start) && Number.isFinite(end) ? Math.floor((end - start) / DAY_MS) + 1 : 90;
  // Day N means N full days have been replayed: the clock then stands at 00:00 on the next date.
  let day = Number.isFinite(start) && Number.isFinite(now) ? Math.round((now - start) / DAY_MS) : sim?.tick_count ?? 0;
  day = Math.max(0, Math.min(totalDays, day));
  return {
    totalDays,
    day,
    progress: totalDays ? day / totalDays : 0,
    dateLabel: sim?.now ? sim.now.slice(0, 10) : "—",
    endIso: sim?.end || "",
    /** The clock time at the end of day d (00:00 on the next date), so replaying to it includes all of day d. */
    dayToIso: (d: number) => (Number.isFinite(start) ? new Date(start + d * DAY_MS).toISOString().replace(".000Z", "Z") : ""),
    /** The last date whose records are all in. */
    lastFullDate: Number.isFinite(start) && day > 0 ? new Date(start + (day - 1) * DAY_MS).toISOString().slice(0, 10) : "",
    dayToLabel: (d: number) => (Number.isFinite(start) ? new Date(start + (d - 1) * DAY_MS).toISOString().slice(0, 10) : `D${d}`),
  };
}

/** Clickable timeline scrubber (length from the sim window). Clicking ahead runs the replay up to that day (no look-back: rewind = reset). */
export function TimelineScrubber({ s }: { s: ReturnType<typeof useSim> }) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [hover, setHover] = useState<number | null>(null);
  const { timeline } = s;

  const dayAt = (clientX: number) => {
    const el = ref.current;
    if (!el) return null;
    const r = el.getBoundingClientRect();
    const f = Math.max(0, Math.min(1, (clientX - r.left) / r.width));
    return Math.max(1, Math.round(f * timeline.totalDays));
  };
  const viewer = getRole() === "viewer";
  const canJump = (d: number | null) => !viewer && d != null && d > timeline.day && !s.busy;

  return (
    <div className="flex-1 min-w-[160px] sm:max-w-md">
      <div className="flex items-center justify-between text-[11px] mb-1">
        <span className="font-semibold text-slate-800 tabular-nums">
          Day {timeline.day} <span className="font-normal text-slate-500">/ {timeline.totalDays}</span>
        </span>
        <span className="font-mono text-slate-500 tabular-nums">
          {hover != null ? (
            <span className={canJump(hover) ? "text-indigo-600" : "text-slate-500"}>
              {canJump(hover) ? "Run to " : ""}Day {hover} · {fmtDay(timeline.dayToLabel(hover))}
            </span>
          ) : (
            <span title={`Clock at ${timeline.dateLabel} 00:00 UTC`}>{timeline.lastFullDate ? <>records to {fmtDay(timeline.lastFullDate)}</> : <>starts {fmtDay(timeline.dateLabel)}</>}</span>
          )}
        </span>
      </div>
      <div
        ref={ref}
        role="slider"
        aria-label="Simulation timeline"
        aria-valuemin={0}
        aria-valuemax={timeline.totalDays}
        aria-valuenow={timeline.day}
        tabIndex={0}
        onMouseMove={(e) => setHover(dayAt(e.clientX))}
        onMouseLeave={() => setHover(null)}
        onClick={(e) => {
          const d = dayAt(e.clientX);
          if (d != null && canJump(d)) s.runUntil(timeline.dayToIso(d));
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowRight" && !viewer && !s.busy && timeline.day < timeline.totalDays) s.step(e.shiftKey ? 7 : 1);
        }}
        className={`group relative h-2 rounded-full bg-slate-200 ${s.busy ? "cursor-wait" : "cursor-pointer"}`}
      >
        <div
          className={`absolute inset-y-0 left-0 rounded-full bg-indigo-600 transition-[width] duration-500 ${
            s.isPlaying ? "animate-pulse2" : ""
          }`}
          style={{ width: `${timeline.progress * 100}%` }}
        />
        {hover != null && hover > timeline.day && (
          <div
            className="absolute inset-y-0 rounded-r-full bg-indigo-300/50"
            style={{ left: `${timeline.progress * 100}%`, width: `${((hover - timeline.day) / timeline.totalDays) * 100}%` }}
          />
        )}
        <div
          className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-white border-2 border-indigo-600 shadow transition-[left] duration-500"
          style={{ left: `${timeline.progress * 100}%` }}
        />
      </div>
    </div>
  );
}

export function SimButtons({ s, isAdmin }: { s: ReturnType<typeof useSim>; isAdmin: boolean }) {
  const atEnd = s.timeline.day >= s.timeline.totalDays;
  if (getRole() === "viewer") {
    return <span className="text-[11px] text-slate-500">Read only: viewers cannot run the replay</span>;
  }
  return (
    <div className="flex items-center gap-1">
      {s.isPlaying ? (
        <button onClick={s.pause} className="btn bg-amber-500 text-white hover:bg-amber-600" title="Pause replay">
          <Pause className="w-3.5 h-3.5" /> <span className="hidden sm:inline">Pause</span>
        </button>
      ) : (
        <button disabled={s.busy || atEnd} onClick={s.play} className="btn-primary" title="Play: advance one day per second">
          <Play className="w-3.5 h-3.5" /> <span className="hidden sm:inline">Play</span>
        </button>
      )}
      <div className="inline-flex rounded-lg border border-slate-300 bg-white overflow-hidden divide-x divide-slate-200">
        <button disabled={s.busy || atEnd} onClick={() => s.step(1)} className="px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40 inline-flex items-center gap-1" title="Advance one day  ( . )">
          <SkipForward className="w-3.5 h-3.5" /> 1d
        </button>
        <button disabled={s.busy || atEnd} onClick={() => s.step(7)} className="px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40" title="Advance seven days  ( > )">
          7d
        </button>
        <button disabled={s.busy || atEnd} onClick={s.runToEnd} className="px-2.5 py-1.5 text-xs font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-40 inline-flex items-center gap-1" title="Replay to the last day">
          <FastForward className="w-3.5 h-3.5" /> End
        </button>
      </div>
      {isAdmin && (
        <button
          disabled={s.busy}
          onClick={() => {
            if (window.confirm("Reset the simulation to day 0 (seed 42)?")) s.reset();
          }}
          title="Reset simulation (admin)"
          className="btn-ghost btn-icon text-rose-600 hover:bg-rose-50 hover:text-rose-700"
        >
          <RotateCcw className="w-3.5 h-3.5" />
        </button>
      )}
      {s.busy && <Loader2 className="w-4 h-4 animate-spin text-indigo-600 ml-1" aria-label="Working" />}
    </div>
  );
}
