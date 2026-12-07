"""Unit tests for hash-chained append-only audit trail (T-AUD-01..03)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError

from riskweave.audit.log import SQLiteAuditLog
from riskweave.audit.verify import verify_chain
from riskweave.db.schema import create_all
from riskweave.db.session import get_engine


def test_T_AUD_01_append_and_verify_chain(temp_db_path: Path) -> None:
    engine = get_engine(temp_db_path)
    create_all(engine)
    audit = SQLiteAuditLog(engine)
    sim_t = datetime(2026, 9, 5, 0, 0, tzinfo=timezone.utc)

    seq1 = audit.append("SIM_RESET", object_type="sim", object_id="sim", payload={"seed": 42}, sim_time=sim_t)
    seq2 = audit.append("RECORD_INGESTED", object_type="signal", object_id="SIG-1", payload={"v": 1}, sim_time=sim_t)
    assert (seq1, seq2) == (1, 2)

    res = verify_chain(engine)
    assert res.valid is True
    assert res.checked == 2
    assert res.first_broken_seq is None


def test_T_AUD_02_tamper_detection(temp_db_path: Path) -> None:
    engine = get_engine(temp_db_path)
    create_all(engine)
    audit = SQLiteAuditLog(engine)
    audit.append("A", object_type="x", object_id="1", payload={"k": 1})
    audit.append("B", object_type="x", object_id="2", payload={"k": 2})
    audit.append("C", object_type="x", object_id="3", payload={"k": 3})

    # Drop trigger in test only to simulate raw DB tampering
    with engine.begin() as conn:
        conn.execute(text("DROP TRIGGER trg_audit_no_update"))
        conn.execute(text("UPDATE audit_log SET payload_json = :p WHERE seq = 2"), {"p": '{"k":999}'})

    res = verify_chain(engine)
    assert res.valid is False
    assert res.first_broken_seq == 2


def test_T_AUD_03_update_and_delete_blocked_by_trigger(temp_db_path: Path) -> None:
    engine = get_engine(temp_db_path)
    create_all(engine)
    audit = SQLiteAuditLog(engine)
    audit.append("A", object_type="x", object_id="1", payload={"k": 1})

    with pytest.raises((IntegrityError, OperationalError)):
        with engine.begin() as conn:
            conn.execute(text("UPDATE audit_log SET actor = 'attacker' WHERE seq = 1"))

    with pytest.raises((IntegrityError, OperationalError)):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM audit_log WHERE seq = 1"))
