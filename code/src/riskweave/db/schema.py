"""SQLite database schema and append-only audit triggers (PLAN.md §18, §20)."""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Column,
    Engine,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    text,
)

metadata = MetaData()

reference_entity = Table(
    "reference_entity",
    metadata,
    Column("entity_id", Text, primary_key=True),
    Column("entity_type", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("attributes_json", Text, nullable=False, server_default="{}"),
    Column("source_file", Text, nullable=False, server_default=""),
    Column("loaded_at", Text, nullable=False),
)

raw_record = Table(
    "raw_record",
    metadata,
    Column("raw_id", Text, primary_key=True),
    Column("source_type", Text, nullable=False),
    Column("source_system", Text, nullable=False),
    Column("source_record_id", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("payload_json", Text, nullable=False),
    Column("event_time", Text, nullable=False),
    Column("available_at", Text, nullable=False),
    Column("ingested_tick", Text, nullable=False),
    Column("checksum", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("quarantine_reasons_json", Text, nullable=False, server_default="[]"),
    Column("flags_json", Text, nullable=False, server_default="[]"),
)
Index("ix_raw_record_key", raw_record.c.source_type, raw_record.c.source_record_id)

signal = Table(
    "signal",
    metadata,
    Column("signal_id", Text, primary_key=True),
    Column("source_type", Text, nullable=False),
    Column("source_record_id", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("raw_id", Text, ForeignKey("raw_record.raw_id"), nullable=True),
    Column("title", Text, nullable=False),
    Column("description", Text, nullable=False, server_default=""),
    Column("category", Text, nullable=True),
    Column("severity_raw", Text, nullable=True),
    Column("severity", Float, nullable=False),
    Column("status", Text, nullable=True),
    Column("event_time", Text, nullable=False),
    Column("event_end", Text, nullable=True),
    Column("available_at", Text, nullable=False),
    Column("entity_refs_json", Text, nullable=False, server_default="{}"),
    Column("metrics_json", Text, nullable=False, server_default="{}"),
    Column("flags_json", Text, nullable=False, server_default="[]"),
    Column("retracted", Boolean, nullable=False, server_default="0"),
    Column("is_current", Boolean, nullable=False, server_default="1"),
    Column("superseded_by", Text, nullable=True),
)
Index("ix_signal_event_time", signal.c.event_time)
Index("ix_signal_available_at", signal.c.available_at)
Index("ix_signal_source_rec", signal.c.source_type, signal.c.source_record_id)

timeseries_point = Table(
    "timeseries_point",
    metadata,
    Column("metric_id", Text, primary_key=True),
    Column("entity_id", Text, primary_key=True),
    Column("ts", Text, primary_key=True),
    Column("value", Float, nullable=True),
    Column("unit", Text, nullable=False),
    Column("available_at", Text, nullable=False),
)
Index("ix_ts_entity_metric_ts", timeseries_point.c.entity_id, timeseries_point.c.metric_id, timeseries_point.c.ts)

episode = Table(
    "episode",
    metadata,
    Column("episode_id", Text, primary_key=True),
    Column("kind", Text, nullable=False),
    Column("metric_or_key", Text, nullable=False),
    Column("entity_id", Text, nullable=False),
    Column("start", Text, nullable=False),
    Column("end", Text, nullable=True),
    Column("peak_z", Float, nullable=False),
    Column("direction", Text, nullable=False),
    Column("recurrence", Integer, nullable=False, server_default="0"),
    Column("status", Text, nullable=False),
)

kg_node = Table(
    "kg_node",
    metadata,
    Column("node_id", Text, primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("node_type", Text, nullable=False),
    Column("label", Text, nullable=False),
    Column("props_json", Text, nullable=False, server_default="{}"),
    Column("valid_from", Text, nullable=False),
    Column("valid_to", Text, nullable=True),
)
Index("ix_kg_node_valid", kg_node.c.valid_from, kg_node.c.valid_to)

kg_edge = Table(
    "kg_edge",
    metadata,
    Column("edge_id", Text, primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("src", Text, nullable=False),
    Column("dst", Text, nullable=False),
    Column("rel", Text, nullable=False),
    Column("confidence", Float, nullable=False),
    Column("method", Text, nullable=False),
    Column("evidence_json", Text, nullable=False, server_default="{}"),
    Column("disputed", Boolean, nullable=False, server_default="0"),
    Column("valid_from", Text, nullable=False),
    Column("valid_to", Text, nullable=True),
)
Index("ix_kg_edge_src", kg_edge.c.src)
Index("ix_kg_edge_dst", kg_edge.c.dst)
Index("ix_kg_edge_rel", kg_edge.c.rel)

hypothesis = Table(
    "hypothesis",
    metadata,
    Column("hypothesis_id", Text, primary_key=True),
    Column("failure_mode_id", Text, nullable=False),
    Column("scope_key", Text, nullable=False),
    Column("scope_entities_json", Text, nullable=False, server_default="[]"),
    Column("created_tick", Text, nullable=False),
    Column("evolved_from", Text, nullable=True),
    Column("muted_until_json", Text, nullable=True),
)

score_snapshot = Table(
    "score_snapshot",
    metadata,
    Column("hypothesis_id", Text, primary_key=True),
    Column("tick", Text, primary_key=True),
    Column("features_json", Text, nullable=False),
    Column("contributions_json", Text, nullable=False),
    Column("gates_json", Text, nullable=False),
    Column("p_mid", Float, nullable=False),
    Column("p_opt", Float, nullable=False),
    Column("p_pess", Float, nullable=False),
    Column("ci_low", Float, nullable=False),
    Column("ci_high", Float, nullable=False),
    Column("state", Text, nullable=False),
    Column("evidence_ids_json", Text, nullable=False),
    Column("uncertainty_json", Text, nullable=False, server_default="{}"),
    Column("recomputed_due_to_late_json", Text, nullable=False, server_default="[]"),
    Column("config_hash", Text, nullable=False),
)

insight = Table(
    "insight",
    metadata,
    Column("insight_id", Text, primary_key=True),
    Column("hypothesis_id", Text, ForeignKey("hypothesis.hypothesis_id"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("current_version", Integer, nullable=False),
    Column("state", Text, nullable=False),
    Column("review_status", Text, nullable=False),
    Column("first_signal_at", Text, nullable=False),
    Column("watch_since", Text, nullable=True),
    Column("became_significant_at", Text, nullable=True),
    Column("assignee", Text, nullable=True),
    Column("updated_tick", Text, nullable=False),
)

insight_version = Table(
    "insight_version",
    metadata,
    Column("insight_id", Text, primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("payload_json", Text, nullable=False),
    Column("narrative_text", Text, nullable=False),
    Column("narrative_source", Text, nullable=False),
    Column("created_tick", Text, nullable=False),
)

review_action = Table(
    "review_action",
    metadata,
    Column("action_id", Text, primary_key=True),
    Column("insight_id", Text, nullable=False),
    Column("insight_version", Integer, nullable=False),
    Column("actor", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("action", Text, nullable=False),
    Column("reason_code", Text, nullable=True),
    Column("reason_text", Text, nullable=True),
    Column("payload_json", Text, nullable=False, server_default="{}"),
    Column("wall_time", Text, nullable=False),
    Column("sim_time", Text, nullable=False),
)

llm_call = Table(
    "llm_call",
    metadata,
    Column("call_id", Text, primary_key=True),
    Column("purpose", Text, nullable=False),
    Column("provider", Text, nullable=False),
    Column("model", Text, nullable=False),
    Column("prompt_version", Text, nullable=False),
    Column("prompt_hash", Text, nullable=False),
    Column("prompt_text", Text, nullable=False),
    Column("response_text", Text, nullable=False),
    Column("latency_ms", Integer, nullable=False),
    Column("ok", Boolean, nullable=False),
    Column("validated", Boolean, nullable=False),
    Column("rejection_json", Text, nullable=False, server_default="[]"),
    Column("wall_time", Text, nullable=False),
    Column("insight_id", Text, nullable=True),
)

audit_log = Table(
    "audit_log",
    metadata,
    Column("seq", Integer, primary_key=True, autoincrement=True),
    Column("wall_time", Text, nullable=False),
    Column("sim_time", Text, nullable=True),
    Column("event_type", Text, nullable=False),
    Column("actor", Text, nullable=False),
    Column("object_type", Text, nullable=False),
    Column("object_id", Text, nullable=False),
    Column("payload_json", Text, nullable=False),
    Column("payload_hash", Text, nullable=False),
    Column("prev_hash", Text, nullable=False),
    Column("hash", Text, nullable=False),
)

sim_state = Table(
    "sim_state",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("start", Text, nullable=False),
    Column("end", Text, nullable=False),
    Column("step", Text, nullable=False),
    Column("now", Text, nullable=False),
    Column("dataset", Text, nullable=False),
    Column("seed", Integer, nullable=False),
    Column("status", Text, nullable=False),
)

eval_run = Table(
    "eval_run",
    metadata,
    Column("run_id", Text, primary_key=True),
    Column("started", Text, nullable=False),
    Column("finished", Text, nullable=False),
    Column("dataset", Text, nullable=False),
    Column("results_json", Text, nullable=False),
    Column("metrics_json", Text, nullable=False),
)


RUN_TABLES_CLEAR_ORDER = [
    "review_action",
    "llm_call",
    "insight_version",
    "insight",
    "score_snapshot",
    "hypothesis",
    "kg_edge",
    "kg_node",
    "episode",
    "timeseries_point",
    "signal",
    "raw_record",
]


def create_all(engine: Engine) -> None:
    """Create all tables, indexes, and append-only audit triggers."""
    metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TRIGGER IF NOT EXISTS trg_audit_no_update
                BEFORE UPDATE ON audit_log
                BEGIN
                    SELECT RAISE(ABORT, 'audit_log is append-only');
                END;
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete
                BEFORE DELETE ON audit_log
                BEGIN
                    SELECT RAISE(ABORT, 'audit_log is append-only');
                END;
                """
            )
        )


def clear_run_tables(engine: Engine) -> None:
    """Wipe per-simulation run tables while preserving reference_entity and audit_log."""
    with engine.begin() as conn:
        for table_name in RUN_TABLES_CLEAR_ORDER:
            conn.execute(metadata.tables[table_name].delete())
