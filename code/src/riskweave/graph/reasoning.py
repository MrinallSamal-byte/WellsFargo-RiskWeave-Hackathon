"""Graph reasoning queries for detection and explainability (PLAN.md §11.10, §13.3, AGENTS.md §5)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from riskweave.db.repositories import SignalRepo
from riskweave.graph.store import GraphStore
from riskweave.models.common import SourceType, ensure_utc
from riskweave.models.graph import CounterInfo, LinkInfo
from riskweave.models.records import Signal


def link_info(store: GraphStore, signal_id: str, fm_id: str) -> LinkInfo | None:
    """Return combined INDICATES link breakdown between signal_id and fm_id."""
    g = store.g
    if signal_id not in g or fm_id not in g or not g.has_edge(signal_id, fm_id):
        return None
    combined_data: dict[str, Any] | None = None
    best_fallback: dict[str, Any] | None = None
    for _, data in g[signal_id][fm_id].items():
        if data.get("rel") != "INDICATES":
            continue
        if data.get("method") == "combined":
            combined_data = data
            break
        if best_fallback is None or float(data.get("confidence", 0.0)) > float(best_fallback.get("confidence", 0.0)):
            best_fallback = data

    chosen = combined_data or best_fallback
    if chosen is None:
        return None
    ev = chosen.get("evidence", {})
    return LinkInfo(
        confidence=float(chosen.get("confidence", 0.0)),
        explicit=float(ev.get("explicit", chosen.get("confidence", 0.0) if chosen.get("method") in {"explicit", "explicit_kri"} else 0.0)),
        semantic=float(ev.get("semantic", chosen.get("confidence", 0.0) if chosen.get("method") == "semantic" else 0.0)),
        graph=float(ev.get("graph", chosen.get("confidence", 0.0) if chosen.get("method") == "graph" else 0.0)),
        path=list(ev.get("path", [])),
        matched_terms=list(ev.get("matched_terms", [])),
        disputed=bool(chosen.get("disputed", False)),
    )


def supporting_signals(
    store: GraphStore,
    signal_repo: SignalRepo,
    fm_id: str,
    start: datetime,
    end: datetime,
    min_link: float = 0.30,
) -> list[tuple[Signal, LinkInfo]]:
    """Return non-retracted signals linked to fm_id within [start, end] with link >= min_link."""
    g = store.g
    if fm_id not in g:
        return []
    utc_start = ensure_utc(start)
    utc_end = ensure_utc(end)

    cand_ids: list[str] = []
    for src, _, data in g.in_edges(fm_id, data=True):
        if data.get("rel") == "INDICATES" and data.get("method") == "combined":
            if float(data.get("confidence", 0.0)) >= min_link:
                cand_ids.append(src)
    # Also include explicit/semantic-only edges if combined wasn't emitted
    seen = set(cand_ids)
    for src, _, data in g.in_edges(fm_id, data=True):
        if src not in seen and data.get("rel") == "INDICATES":
            if float(data.get("confidence", 0.0)) >= min_link:
                cand_ids.append(src)
                seen.add(src)

    sigs_map = signal_repo.get_many(cand_ids)
    results: list[tuple[Signal, LinkInfo]] = []
    for sid in sorted(cand_ids):
        sig = sigs_map.get(sid)
        if sig is None or sig.retracted:
            continue
        if not (utc_start <= sig.event_time <= utc_end) or sig.available_at > utc_end:
            continue
        info = link_info(store, sid, fm_id)
        if info is not None and info.confidence >= min_link:
            results.append((sig, info))

    results.sort(key=lambda item: (item[0].event_time, item[0].signal_id))
    return results


def signal_entities(store: GraphStore, signal: Signal) -> set[str]:
    """Return entity IDs connected to a signal via explicit or graph AFFECTS/TESTS/OBSERVES edges."""
    ents: set[str] = set()
    if signal.signal_id in store.g:
        for _, dst, data in store.g.out_edges(signal.signal_id, data=True):
            if data.get("rel") in {"AFFECTS", "TESTS", "OBSERVES"}:
                ents.add(dst)
    for rtype, vals in signal.entity_refs.items():
        if rtype not in {"change", "metric"}:
            ents.update(vals)
    return ents


def is_explained_by(store: GraphStore, signal_id: str, min_conf: float = 0.80) -> tuple[bool, float, str]:
    """Return (True, conf, label) if signal has an active EXPLAINED_BY edge >= min_conf."""
    if signal_id not in store.g:
        return False, 0.0, ""
    best_c = 0.0
    best_title = ""
    for _, dst, data in store.g.out_edges(signal_id, data=True):
        if data.get("rel") == "EXPLAINED_BY":
            c = float(data.get("confidence", 0.0))
            if c > best_c:
                best_c = c
                best_title = str(data.get("evidence", {}).get("event_title") or dst)
    return (best_c >= min_conf), best_c, best_title


def counter_signals(
    store: GraphStore,
    signal_repo: SignalRepo,
    fm_id: str,
    scope_entities: set[str],
    start: datetime,
    end: datetime,
    *,
    recent_sigs: list[Signal] | None = None,
) -> list[CounterInfo]:
    """Collect counter-evidence & contradiction items for (fm_id, scope_entities) in [start, end] (PLAN.md §13.3)."""
    g = store.g
    utc_start = ensure_utc(start)
    utc_end = ensure_utc(end)
    if recent_sigs is None:
        recent_sigs = signal_repo.list_window(start=utc_start, end=utc_end, available_until=utc_end)

    # Controls mitigating fm_id
    mitigating_controls: set[str] = set()
    if fm_id in g:
        for src, _, data in g.in_edges(fm_id, data=True):
            if data.get("rel") == "MITIGATES":
                mitigating_controls.add(src)
        for _, theme, tdata in g.out_edges(fm_id, data=True):
            if tdata.get("rel") == "BELONGS_TO":
                for csrc, _, cdata in g.in_edges(theme, data=True):
                    if cdata.get("rel") == "MITIGATES":
                        mitigating_controls.add(csrc)

    # KRIs monitoring fm_id or scope_entities
    monitored_kris: set[str] = set()
    for nid, data in g.nodes(data=True):
        if data.get("node_type") != "KRIDefinition":
            continue
        for _, dst, edata in g.out_edges(nid, data=True):
            if edata.get("rel") == "MONITORS" and (dst == fm_id or dst in scope_entities):
                monitored_kris.add(nid)

    counters: list[CounterInfo] = []
    seen_keys: set[tuple[str | None, str]] = set()
    retracted_count = 0
    latest_ctrl: dict[str, Signal] = {}
    latest_kri: dict[str, Signal] = {}

    def _add(item: CounterInfo) -> None:
        key = (item.signal_id, item.counter_type)
        if key not in seen_keys:
            seen_keys.add(key)
            counters.append(item)

    for sig in recent_sigs:
        sig_ents = signal_entities(store, sig)
        in_scope = bool(sig_ents & scope_entities)

        # Track latest CONTROL_TEST per mitigating control
        if sig.source_type == SourceType.CONTROL_TEST:
            for cid in set(sig.entity_refs.get("control", [])) & mitigating_controls:
                prev = latest_ctrl.get(cid)
                if prev is None or (sig.event_time, sig.signal_id) > (prev.event_time, prev.signal_id):
                    latest_ctrl[cid] = sig

        # Track latest observation per monitored KRI
        if sig.source_type == SourceType.KRI:
            for kid in set(sig.entity_refs.get("kri", [])) & monitored_kris:
                prev = latest_kri.get(kid)
                if prev is None or (sig.event_time, sig.signal_id) > (prev.event_time, prev.signal_id):
                    latest_kri[kid] = sig

        # 2. Retracted / false-positive records semantically linked to fm_id (PLAN.md §13.3, EC-26)
        if sig.retracted and in_scope and retracted_count < 3:
            li = link_info(store, sig.signal_id, fm_id)
            if li is not None and li.semantic >= 0.20:
                retracted_count += 1
                _add(
                    CounterInfo(
                        signal_id=sig.signal_id,
                        counter_type="RETRACTED_OR_FALSE_POSITIVE",
                        reason=f"Retracted/false-positive signal: {sig.title}",
                        weight=0.30,
                    )
                )

        # 3. Resolved incidents with zero customer impact linked to fm_id in scope
        if sig.source_type == SourceType.INCIDENT and in_scope:
            if (sig.status or "").lower() in {"resolved", "closed"} and sig.metrics.get("customers_affected", 1.0) == 0.0:
                li = link_info(store, sig.signal_id, fm_id)
                if li is not None and li.confidence >= 0.30:
                    _add(
                        CounterInfo(
                            signal_id=sig.signal_id,
                            counter_type="RESOLVED_NO_IMPACT",
                            reason=f"Resolved with zero customer impact: {sig.title}",
                            weight=0.20,
                        )
                    )

        # 4. Positive vendor notice contradicting in-scope entities/vendors
        if sig.source_type == SourceType.BUSINESS_EVENT and (sig.category or "").lower() == "vendor_notice":
            txt = f"{sig.title} {sig.description}".lower()
            if ("operational" in txt or "no incident" in txt) and (
                in_scope or any(e.lower() in txt for e in scope_entities)
            ):
                _add(
                    CounterInfo(
                        signal_id=sig.signal_id,
                        counter_type="VENDOR_OPERATIONAL_NOTICE",
                        reason=f"Contradicting vendor notice: {sig.title}",
                        weight=0.30,
                    )
                )

    # 1. Latest effective control test per control mitigating fm_id
    for cid, sig in sorted(latest_ctrl.items()):
        if (sig.status or "").lower() != "effective":
            continue
        covers = True
        caveat = ""
        if sig.signal_id in g:
            for _, _, edata in g.out_edges(sig.signal_id, data=True):
                if edata.get("rel") == "CONTRADICTS":
                    ev = edata.get("evidence", {})
                    if ev.get("covers_period") is False:
                        covers = False
                        caveat = str(ev.get("caveat", "test period does not cover the event"))
        weight = 0.50 if covers else 0.25
        reason = f"{sig.title} ({caveat})" if caveat else f"{sig.title} covering period"
        _add(
            CounterInfo(
                signal_id=sig.signal_id,
                counter_type="EFFECTIVE_CONTROL_TEST",
                reason=reason,
                weight=weight,
                covers_period=covers,
                target_id=cid,
            )
        )

    # 5. Latest KRI observation still Green while contradicting active anomalies
    for kid, sig in sorted(latest_kri.items()):
        if (sig.status or "").lower() != "green":
            continue
        has_contra = sig.signal_id in g and any(
            ed.get("rel") == "CONTRADICTS" for _, _, ed in g.out_edges(sig.signal_id, data=True)
        )
        if has_contra:
            _add(
                CounterInfo(
                    signal_id=sig.signal_id,
                    counter_type="KRI_GREEN",
                    reason=f"KRI returned below threshold: {sig.title}",
                    weight=0.20,
                )
            )

    return counters
