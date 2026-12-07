import React from "react";

const RELOADED_AT = "rw_reloaded_at";

/**
 * A screen's code file disappears when the app is rebuilt or redeployed while a tab is open. Load the new page once
 * instead of leaving a blank screen. The time guard stops a reload loop when the file is really missing.
 */
export function reloadOnMissingChunk(): void {
  window.addEventListener("vite:preloadError", (event) => {
    const last = Number(sessionStorage.getItem(RELOADED_AT) || 0);
    if (Date.now() - last < 30_000) return;
    sessionStorage.setItem(RELOADED_AT, String(Date.now()));
    event.preventDefault();
    window.location.reload();
  });
}

/** Keeps the navigation usable when one screen fails to render, and says what happened. */
export class ErrorBoundary extends React.Component<{ children: React.ReactNode; resetKey?: string }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidUpdate(previous: { resetKey?: string }) {
    if (previous.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="card card-pad" role="alert">
        <h1 className="text-sm font-semibold text-slate-900">This screen could not be shown</h1>
        <p className="mt-1 text-xs text-slate-600">
          Your data and review decisions are not affected. Reload the page, or pick another screen from the menu.
        </p>
        <p className="mt-2 text-[11px] font-mono text-slate-500 break-words">{this.state.error.message}</p>
        <button className="btn-primary mt-3" onClick={() => window.location.reload()}>
          Reload
        </button>
      </div>
    );
  }
}
