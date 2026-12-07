import React, { createContext, useCallback, useContext, useState } from "react";
import { AlertOctagon, AlertTriangle, CheckCircle2, Info, X } from "lucide-react";
import { useNavigate } from "react-router-dom";

type ToastKind = "success" | "error" | "info" | "risk";
/** Optional button on a notice, e.g. "Review" opening the risk it is about. */
export type ToastAction = { label: string; to: string };
type ToastOptions = { action?: ToastAction; ms?: number };
type Toast = { id: number; kind: ToastKind; text: string; action?: ToastAction };

const ToastCtx = createContext<(text: string, kind?: ToastKind, opts?: ToastOptions) => void>(() => undefined);

export function useToast() {
  return useContext(ToastCtx);
}

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const navigate = useNavigate();
  const push = useCallback((text: string, kind: ToastKind = "info", opts: ToastOptions = {}) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t.slice(-3), { id, kind, text, action: opts.action }]);
    const ms = opts.ms ?? (kind === "error" ? 7000 : kind === "risk" ? 12000 : 4000);
    window.setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), ms);
  }, []);

  const styles: Record<ToastKind, { cls: string; Icon: React.ComponentType<{ className?: string }> }> = {
    success: { cls: "border-emerald-200 bg-white text-slate-800", Icon: CheckCircle2 },
    error: { cls: "border-rose-200 bg-white text-slate-800", Icon: AlertOctagon },
    info: { cls: "border-slate-200 bg-white text-slate-800", Icon: Info },
    risk: { cls: "border-red-200 bg-white text-slate-800", Icon: AlertTriangle },
  };
  const iconCls: Record<ToastKind, string> = { success: "text-emerald-600", error: "text-rose-600", info: "text-indigo-600", risk: "text-red-700" };

  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-20 right-4 sm:right-5 z-[60] flex flex-col gap-2 w-[min(380px,calc(100vw-2rem))]" aria-live="polite" role="status">
        {toasts.map((t) => {
          const { cls, Icon } = styles[t.kind];
          return (
            <div key={t.id} className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-3 text-xs shadow-pop animate-slide-up ${cls}`}>
              <Icon className={`w-4 h-4 mt-px shrink-0 ${iconCls[t.kind]}`} />
              <span className="flex-1 leading-relaxed">
                {t.text}
                {t.action && (
                  <button
                    type="button"
                    className="ml-2 font-semibold text-indigo-700 hover:underline"
                    onClick={() => {
                      navigate(t.action!.to);
                      setToasts((x) => x.filter((y) => y.id !== t.id));
                    }}
                  >
                    {t.action.label}
                  </button>
                )}
              </span>
              <button onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))} className="text-slate-500 hover:text-slate-800" aria-label="Dismiss">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastCtx.Provider>
  );
}
