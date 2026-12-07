"""Self-contained HTML and tamper-evident ZIP evidence pack export (RW-04)."""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import zipfile
from datetime import datetime, timezone
from typing import Any, Sequence

from riskweave.models.insight import Insight, TimelinePayload

MAX_EXPORT_EVIDENCE = 500


def _svg_score_curve(timeline: TimelinePayload | None) -> str:
    if timeline is None or not timeline.score_curve:
        return "<p>No score trajectory points recorded.</p>"
    pts = timeline.score_curve
    w, h, pad = 640, 150, 20
    n = max(1, len(pts) - 1)
    coords_mid = []
    coords_opt = []
    coords_pess = []
    for i, p in enumerate(pts):
        x = pad + (i / n) * (w - 2 * pad)
        coords_mid.append(f"{x:.1f},{(h - pad - p.p_mid * (h - 2 * pad)):.1f}")
        coords_opt.append(f"{x:.1f},{(h - pad - p.p_opt * (h - 2 * pad)):.1f}")
        coords_pess.append(f"{x:.1f},{(h - pad - p.p_pess * (h - 2 * pad)):.1f}")
    return (
        f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" style="border:1px solid #e2e8f0;background:#f8fafc;">'
        f'<polyline fill="none" stroke="#f59e0b" stroke-width="1.5" stroke-dasharray="4 2" points="{" ".join(coords_opt)}"/>'
        f'<polyline fill="none" stroke="#dc2626" stroke-width="2" points="{" ".join(coords_mid)}"/>'
        f'<polyline fill="none" stroke="#2563eb" stroke-width="1.5" stroke-dasharray="4 2" points="{" ".join(coords_pess)}"/>'
        "</svg>"
    )


def export_insight_html(
    insight: Insight,
    *,
    actions: Sequence[dict[str, Any]] = (),
    audit_events: Sequence[dict[str, Any]] = (),
    timeline: TimelinePayload | None = None,
) -> str:
    """Render self-contained, XSS-safe HTML committee pack with zero external scripts/assets."""
    e = html.escape
    gen_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ev_rows = insight.evidence[:MAX_EXPORT_EVIDENCE]
    truncated = len(insight.evidence) > MAX_EXPORT_EVIDENCE

    ev_html = "".join(
        f"<tr><td>{e(ev.source_record_id)}</td><td>{e(str(ev.source_type))}</td>"
        f"<td>{e(ev.title)}</td><td>{e(ev.event_time.strftime('%Y-%m-%d'))}</td>"
        f"<td>{ev.weight:.3f}</td><td>{'DISPUTED' if ev.disputed else 'ACTIVE'}</td></tr>"
        for ev in ev_rows
    )
    trunc_note = f"<p><em>Truncated to {MAX_EXPORT_EVIDENCE} rows (total {len(insight.evidence)}).</em></p>" if truncated else ""

    path_html = "".join(
        f"<li><code>{e(' -> '.join(p.nodes))}</code> (score={p.score:.2f})</li>"
        for p in insight.graph_paths
    ) or "<li>No graph paths attached.</li>"

    tp_html = "".join(f"<li><b>{e(tp.type)}</b>: {e(tp.text)}</li>" for tp in insight.temporal_patterns) or "<li>None</li>"
    unc_html = "".join(f"<li><b>{e(u.code)}</b>: {e(u.summary)}</li>" for u in insight.uncertainty_reasons) or "<li>None</li>"
    q_html = "".join(f"<li>{e(q)}</li>" for q in insight.open_questions) or "<li>None</li>"

    exp_html = "<p>No exposure analysis attached.</p>"
    if insight.exposure:
        procs = ", ".join(e(str(p.get("name", p.get("id", "")))) for p in insight.exposure.get("critical_processes", [])) or "None"
        apps = ", ".join(e(str(a.get("id", ""))) for a in insight.exposure.get("impacted_apps", [])) or "None"
        exp_html = f"<p>Score: {insight.exposure.get('score', 0):.2f} | Processes: {procs} | Apps: {apps}</p>"

    ctrl_html = "".join(
        f"<li><b>{e(str(c.get('priority', '')))}</b>: {e(str(c.get('reason', '')))}</li>"
        for c in (insight.control_recommendations or [])
    ) or "<li>No ad-hoc test gaps flagged.</li>"

    act_html = "".join(
        f"<li>{e(str(a.get('sim_time', '')))} — {e(str(a.get('action', '')))} by {e(str(a.get('actor', '')))}: {e(str(a.get('reason_text', '')))}</li>"
        for a in actions
    ) or "<li>No reviewer actions yet.</li>"

    aud_html = "".join(
        f"<tr><td>{e(str(a.get('seq', '')))}</td><td>{e(str(a.get('event_type', '')))}</td><td><code>{e(str(a.get('hash', ''))[:16])}</code></td></tr>"
        for a in list(audit_events)[:30]
    ) or "<tr><td colspan='3'>No audit rows</td></tr>"

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>RiskWeave Evidence Pack — {e(insight.insight_id)} v{insight.version}</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;color:#0f172a;background:#fff;}}
h1,h2{{border-bottom:1px solid #e2e8f0;padding-bottom:4px;}}
table{{border-collapse:collapse;width:100%;font-size:12px;margin:8px 0;}}
th,td{{border:1px solid #cbd5e1;padding:6px;text-align:left;}}
.banner{{background:#ecfdf5;border:1px solid #10b981;padding:8px 12px;border-radius:6px;font-weight:600;}}
.meta{{color:#475569;font-size:12px;}}
</style>
</head>
<body>
<div class="banner">{e(insight.disclaimer)}</div>
<h1>{e(insight.title)}</h1>
<p class="meta">Insight: {e(insight.insight_id)} | Version: {insight.version} | State: <b>{e(str(insight.state))}</b> | Review: <b>{e(str(insight.review_status))}</b> | Config: <code>{e(insight.config_hash)}</code> | Engine: {e(insight.engine_version)} | Generated: {e(gen_ts)}</p>
<p><b>Confidence:</b> {insight.confidence.p_mid:.2f} (Pess {insight.confidence.p_pess:.2f} – Opt {insight.confidence.p_opt:.2f}, 80% CI [{insight.confidence.interval_80[0]:.2f}, {insight.confidence.interval_80[1]:.2f}])</p>
<p><b>Timing:</b> First signal {e(insight.timing.first_signal_at.strftime('%Y-%m-%d'))} | Significant {e(insight.timing.became_significant_at.strftime('%Y-%m-%d') if insight.timing.became_significant_at else 'N/A')} | As of {e(insight.timing.as_of.strftime('%Y-%m-%d'))}</p>
<h2>Narrative</h2>
<p>{e(insight.narrative.text)}</p>
<h2>Score Evolution</h2>
{_svg_score_curve(timeline)}
<h2>Temporal Patterns</h2><ul>{tp_html}</ul>
<h2>Evidence ({len(insight.evidence)} items)</h2>
{trunc_note}
<table><thead><tr><th>Record</th><th>Source</th><th>Title</th><th>Date</th><th>Weight</th><th>Status</th></tr></thead><tbody>{ev_html}</tbody></table>
<h2>Knowledge Graph Paths</h2><ul>{path_html}</ul>
<h2>Counter-Evidence</h2><p>{len(insight.counter_evidence)} items recorded.</p>
<h2>Uncertainty & Open Questions</h2><ul>{unc_html}</ul><ul>{q_html}</ul>
<h2>Exposure (Blast Radius)</h2>{exp_html}
<h2>Control Recommendations</h2><ul>{ctrl_html}</ul>
<h2>Reviewer Actions</h2><ul>{act_html}</ul>
<h2>Audit Excerpt</h2>
<table><thead><tr><th>Seq</th><th>Event</th><th>SHA-256 Prefix</th></tr></thead><tbody>{aud_html}</tbody></table>
</body>
</html>"""


def export_insight_zip(
    insight: Insight,
    *,
    raw_records: Sequence[dict[str, Any]] = (),
    actions: Sequence[dict[str, Any]] = (),
    audit_events: Sequence[dict[str, Any]] = (),
    graph_payload: dict[str, Any] | None = None,
    timeline: TimelinePayload | None = None,
) -> bytes:
    """Build tamper-evident ZIP archive with MANIFEST.sha256 covering every exported file."""
    report_html = export_insight_html(insight, actions=actions, audit_events=audit_events, timeline=timeline)

    csv_buf = io.StringIO()
    writer = csv.writer(csv_buf)
    writer.writerow(["signal_id", "source_type", "source_record_id", "title", "event_time", "weight", "share", "disputed"])
    for ev in insight.evidence[:MAX_EXPORT_EVIDENCE]:
        writer.writerow([
            ev.signal_id,
            str(ev.source_type),
            ev.source_record_id,
            ev.title,
            ev.event_time.isoformat(),
            ev.weight,
            ev.share,
            ev.disputed,
        ])

    files: dict[str, bytes] = {
        "insight.json": insight.model_dump_json(indent=2, by_alias=True).encode("utf-8"),
        "evidence.csv": csv_buf.getvalue().encode("utf-8"),
        "raw_records.jsonl": "\n".join(json.dumps(r, default=str, sort_keys=True) for r in raw_records).encode("utf-8"),
        "audit.jsonl": "\n".join(json.dumps(a, default=str, sort_keys=True) for a in audit_events).encode("utf-8"),
        "graph.json": json.dumps(graph_payload or {"nodes": [], "edges": []}, indent=2, default=str).encode("utf-8"),
        "report.html": report_html.encode("utf-8"),
    }
    manifest_lines = [
        f"{hashlib.sha256(content).hexdigest()}  {fname}"
        for fname, content in sorted(files.items())
    ]
    files["MANIFEST.sha256"] = ("\n".join(manifest_lines) + "\n").encode("utf-8")

    out_bio = io.BytesIO()
    with zipfile.ZipFile(out_bio, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, content in sorted(files.items()):
            zf.writestr(fname, content)
    return out_bio.getvalue()
