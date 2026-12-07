"""Request handlers read the graph while a replay thread writes it (PLAN.md §19, §21)."""

from __future__ import annotations

import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

import networkx as nx
import pytest

from riskweave.audit.log import SQLiteAuditLog
from riskweave.db.schema import create_all
from riskweave.db.session import get_engine, transaction
from riskweave.graph.store import GraphStore

T0 = datetime(2026, 9, 1, tzinfo=timezone.utc)


def _store(tmp_path: Path) -> GraphStore:
    engine = get_engine(tmp_path / "kg.db")
    create_all(engine)
    return GraphStore(engine, SQLiteAuditLog(engine))


def _link_to_hub(store: GraphStore, node_id: str) -> None:
    """Add one record node with an edge into HUB, as a replay tick does."""
    store.upsert_node(node_id, "Defect", node_id, {}, sim_now=T0, audit_change=False)
    store.upsert_edge(node_id, "HUB", "AFFECTS", 0.9, "explicit", sim_now=T0, audit_change=False)


def test_graph_reads_do_not_fail_while_a_replay_writes(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with transaction(store.engine):
        store.upsert_node("HUB", "Application", "Hub", {}, sim_now=T0, audit_change=False)
        for i in range(300):
            _link_to_hub(store, f"SEED-{i:04d}")

    done = threading.Event()
    errors: list[BaseException] = []

    def replay() -> None:
        try:
            with transaction(store.engine):
                for i in range(400):
                    _link_to_hub(store, f"LIVE-{i:04d}")
        except BaseException as exc:  # noqa: BLE001 - reported by the assertion below
            errors.append(exc)
        finally:
            done.set()

    previous = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)  # switch threads constantly so an unguarded loop gets interrupted
    writer = threading.Thread(target=replay)
    try:
        writer.start()
        while not done.is_set() and not errors:
            try:
                store.stats()
                store.neighbours("HUB")
                store.read_view().g.number_of_edges()
            except RuntimeError as exc:
                errors.append(exc)
        writer.join(timeout=60)
    finally:
        sys.setswitchinterval(previous)

    assert not writer.is_alive()
    assert errors == []
    assert store.stats()["total_edges"] == 700


def test_read_view_is_a_frozen_copy_of_the_graph(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.upsert_node("HUB", "Application", "Hub", {}, sim_now=T0, audit_change=False)
    _link_to_hub(store, "SEED-0001")

    view = store.read_view()
    _link_to_hub(store, "LIVE-0001")

    assert view.stats()["total_edges"] == 1
    assert "LIVE-0001" not in view.g
    assert store.stats()["total_edges"] == 2
    assert [n["other"] for n in view.neighbours("HUB")] == ["SEED-0001"]
    with pytest.raises(nx.NetworkXError):
        view.g.add_node("NOT-ALLOWED")
