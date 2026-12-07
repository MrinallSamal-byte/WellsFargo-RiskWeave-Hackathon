"""Shared pytest fixtures, offline network guard, and temp DB setup (PLAN.md §26.1)."""

from __future__ import annotations

import hashlib
import json
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


@pytest.fixture(autouse=True)
def block_non_localhost_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail immediately if any test attempts an outbound network connection."""
    orig_connect = socket.socket.connect

    def guarded_connect(self: socket.socket, address: Any) -> Any:
        host = address[0] if isinstance(address, tuple) and address else str(address)
        if host not in LOCAL_HOSTS and not str(host).startswith("/"):
            raise RuntimeError(f"Offline test policy blocked network connect to {address!r}")
        return orig_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)


@pytest.fixture()
def temp_db_path(tmp_path: Path) -> Path:
    """Provide an isolated temporary SQLite DB path per test."""
    return tmp_path / "riskweave_test.db"


@dataclass
class FakeLLMResponse:
    ok: bool
    data: dict[str, Any] | None
    raw_text: str
    model: str
    latency_ms: int
    error: str | None
    prompt_hash: str


class FakeLLMClient:
    """Deterministic offline fake LLM implementing the §16.2 protocol."""

    name = "fake"
    model = "fake-deterministic-v1"

    def __init__(self, canned_data: dict[str, Any] | None = None, *, fail: bool = False) -> None:
        self.canned_data = canned_data
        self.fail = fail
        self.calls: list[dict[str, Any]] = []

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        max_tokens: int = 800,
        timeout_s: float = 20.0,
    ) -> FakeLLMResponse:
        prompt_hash = hashlib.sha256(f"{system}\n{user}".encode("utf-8")).hexdigest()
        self.calls.append({"system": system, "user": user, "schema": schema, "prompt_hash": prompt_hash})
        if self.fail:
            return FakeLLMResponse(
                ok=False,
                data=None,
                raw_text="",
                model=self.model,
                latency_ms=1,
                error="Simulated timeout",
                prompt_hash=prompt_hash,
            )
        payload = self.canned_data or {
            "summary": "Evidence summary unavailable in stub.",
            "key_points": [],
            "uncertainties": [],
        }
        return FakeLLMResponse(
            ok=True,
            data=payload,
            raw_text=json.dumps(payload, sort_keys=True),
            model=self.model,
            latency_ms=1,
            error=None,
            prompt_hash=prompt_hash,
        )


@pytest.fixture()
def fake_llm() -> FakeLLMClient:
    """Provide a fresh deterministic FakeLLMClient per test."""
    return FakeLLMClient()


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """Return the RiskWeave repository root."""
    return Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def full_replay(repo_root: Path, tmp_path_factory: pytest.TempPathFactory) -> Any:
    """Run the full 90-day synthetic dataset (version A) replay once per session for acceptance tests."""
    synth_dir = repo_root / "code" / "data" / "synthetic"
    signals_dir = synth_dir / "signals"
    if not signals_dir.exists() or not any(signals_dir.glob("*.csv")):
        pytest.skip("Synthetic dataset not generated yet")
    try:
        from riskweave.runtime import run_full_replay_for_test
    except ImportError:
        pytest.skip("Full pipeline runtime not implemented yet")
    db_path = tmp_path_factory.mktemp("replay") / "replay.db"
    return run_full_replay_for_test(
        dataset_dir=synth_dir,
        config_dir=repo_root / "code" / "config",
        db_path=db_path,
    )
