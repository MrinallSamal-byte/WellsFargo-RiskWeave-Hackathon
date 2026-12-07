"""Application settings, rules loader, and config hash computation (PLAN.md §23)."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from riskweave.models.common import ensure_utc

logger = logging.getLogger(__name__)

VALID_LLM_PROVIDERS = {"none", "ollama", "anthropic", "openai"}
VALID_EMBEDDINGS = {"tfidf", "st"}

DEFAULT_RULES: dict[str, Any] = {
    "version": 1,
    "tick": {"step": "P1D"},
    "windows": {
        "lookback_days": 21,
        "recent_days": 7,
        "prior_days": 14,
        "persistence_days": 14,
        "baseline_days": 14,
    },
    "links": {
        "min_edge_confidence": 0.15,
        "min_support_link": 0.30,
        "semantic_floor": 0.18,
        "semantic_span": 0.32,
        "semantic_scale": 0.85,
        "related_min_conf": 0.35,
        "related_window_days": 14,
        "precedes_window_days": 7,
        "precedes_decay_days": 3.0,
        "introduced_by_hours": 72,
        "introduced_by_decay_hours": 48.0,
        "hop_decay": 0.75,
        "max_hops": 4,
        "depends_on_factor": 0.80,
        "word_weight": 0.60,
        "char_weight": 0.40,
    },
    "weights": {
        "bias": -4.0,
        "acc": 2.0,
        "div": 1.5,
        "indep": 0.5,
        "pers": 1.2,
        "trend": 1.5,
        "ctrl": 1.5,
        "spread": 0.6,
        "impact": 1.0,
        "counter": 2.0,
    },
    "k_acc": 2.0,
    "counter_k": 1.5,
    "half_life_days": {"default": 7.0, "ORE": 14.0, "CONTROL_TEST": 21.0},
    "source_reliability": {
        "ORE": 0.95,
        "CONTROL_TEST": 0.90,
        "INCIDENT": 0.90,
        "KRI": 0.85,
        "ISSUE": 0.85,
        "DEFECT": 0.70,
        "ANOMALY_EPISODE": 0.75,
        "BURST_EPISODE": 0.70,
        "SECURITY_ALERT": 0.60,
        "COMPLAINT": 0.55,
        "CHANGE": 0.40,
        "BUSINESS_EVENT": 0.30,
    },
    "thresholds": {
        "emerge": 0.70,
        "watch": 0.30,
        "investigate_mid": 0.50,
        "downgrade": 0.50,
        "downgrade_ticks": 3,
        "close_days": 7,
        "watch_expire_days": 5,
        "rerais_delta": 0.15,
        "rerais_min_new": 2,
        "min_watch_items": 2,
        "related_fm_min_share": 0.40,
        "related_fm_min_p": 0.30,
        "scope_merge_jaccard": 0.50,
        "scope_evolve_jaccard": 0.30,
    },
    "gates": {
        "min_items": 3,
        "min_types_emerging": 3,
        "min_types_investigate": 2,
        "min_span_days": 3,
        "max_single_share": 0.60,
        "max_counter": 0.60,
    },
    "temporal": {
        "min_points_hourly": 48,
        "min_days": 7,
        "cusum_k": 0.5,
        "cusum_h": 4.0,
        "z_point": 2.0,
        "z_spike": 6.0,
        "ewma_lambda": 0.3,
        "ewma_l": 3.0,
        "episode_window_days": 5,
        "episode_min_points": 3,
        "episode_close_normal_days": 2,
        "episode_reopen_days": 5,
        "burst_p": 0.01,
        "burst_min": 3,
        "burst_floor_rate": 0.5,
        "rr_p": 0.10,
        "rr_min_recent": 3,
        "mk_p": 0.20,
        "mk_min_points": 4,
        "gap_min_missing_hourly": 3,
        "lead_lag_min_overlap": 10,
        "lead_lag_max_lag": 5,
        "lead_lag_min_corr": 0.60,
    },
    "explained_by": {
        "weight_factor": 0.20,
        "magnitude_band": [0.5, 1.6],
        "confirm_return_hours": 48,
        "semantic_min_sim": 0.25,
        "base_conf": 0.80,
        "confirmed_conf": 0.95,
    },
    "novel": {
        "residual_max_link": 0.40,
        "lookback_days": 14,
        "min_item_weight": 0.10,
        "affinity_max_days": 5,
        "affinity_min_weight": 0.30,
        "min_size": 4,
        "min_types": 3,
        "min_span_days": 3,
        "min_mass": 1.2,
        "bias": -3.5,
        "show_threshold": 0.60,
        "louvain_seed": 42,
        "louvain_resolution": 1.0,
        "stable_ticks": 2,
        "community_jaccard": 0.40,
    },
    "prior_base_rates": {"default": 0.05},
    "sla": {
        "EMERGING": {"ack_days": 1, "investigate_days": 2, "disposition_days": 7},
        "NEEDS_INVESTIGATION": {"ack_days": 2, "request_info_days": 5},
        "NOVEL_CANDIDATE": {"ack_days": 3},
    },
    "forecast": {"k": 7, "min_snapshots": 4, "alpha": 0.80, "max_days": 14},
    "impact": {"depth": 4, "criticality_weights": {"1": 1.0, "2": 0.7, "3": 0.4, "4": 0.2}},
    "control_advisor": {"overdue_factor": 2.0, "mismatch_ratio": 2.0},
    "data_health": {"silence_factor": 3.0, "volume_z": 3.0},
    "notify": {"dedupe_hours": 24, "retries": 3},
    "suppression": {"max_days_without_approval": 7, "breakthrough_p": 0.85},
    "features": {f"rw_{i:02d}": False for i in range(1, 18)},
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


class Settings(BaseSettings):
    """Runtime settings parsed from environment with safe defaults (PLAN.md §23.1)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_PORT: int = 8080
    APP_ENV: str = "demo"
    DB_PATH: str = "/app/var/riskweave.db"
    DATASET_DIR: str = "code/data/synthetic"
    CONFIG_DIR: str = "code/config"
    SIM_START: str = "2026-09-01T00:00:00Z"
    SIM_END: str = "2026-11-29T23:59:59Z"
    SIM_STEP: str = "P1D"
    AUTO_RUN_TO: str = ""
    LOG_LEVEL: str = "INFO"
    CORS_ORIGINS: str = "http://localhost:5173"
    LLM_PROVIDER: str = "none"
    LLM_MODEL: str = ""
    LLM_BASE_URL: str = ""
    LLM_API_KEY: str = ""
    LLM_SEND_ALLOWED: bool = False
    LLM_TIMEOUT_S: float = 20.0
    EMBEDDINGS: str = "tfidf"
    API_KEYS: str = ""
    NOTIFY_WEBHOOK_URL: str = ""
    NOTIFY_ENABLED: bool = False
    startup_warnings: list[str] = Field(default_factory=list)

    @field_validator("LLM_PROVIDER", mode="before")
    @classmethod
    def validate_llm_provider(cls, value: Any) -> str:
        provider = str(value or "none").strip().lower()
        if provider not in VALID_LLM_PROVIDERS:
            logger.warning("Unknown LLM_PROVIDER=%r; falling back to 'none'", value)
            return "none"
        return provider

    @field_validator("EMBEDDINGS", mode="before")
    @classmethod
    def validate_embeddings(cls, value: Any) -> str:
        emb = str(value or "tfidf").strip().lower()
        if emb not in VALID_EMBEDDINGS:
            logger.warning("Unknown EMBEDDINGS=%r; falling back to 'tfidf'", value)
            return "tfidf"
        return emb

    @property
    def sim_start_dt(self) -> datetime:
        return ensure_utc(self.SIM_START)

    @property
    def sim_end_dt(self) -> datetime:
        return ensure_utc(self.SIM_END)

    @property
    def auto_run_to_dt(self) -> datetime | None:
        raw = self.AUTO_RUN_TO.strip()
        if not raw:
            return None
        return ensure_utc(raw)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def secret_values(self) -> list[str]:
        secrets: list[str] = []
        if self.LLM_API_KEY:
            secrets.append(self.LLM_API_KEY)
        if self.API_KEYS:
            for item in self.API_KEYS.split(","):
                key = item.split(":", 1)[0].strip()
                if key:
                    secrets.append(key)
        return secrets


def load_rules(config_dir: str | Path) -> tuple[dict[str, Any], list[str]]:
    """Load rules.yaml merged onto safe defaults, flagging invalid keys/files (EC-52)."""
    warnings: list[str] = []
    rules_path = Path(config_dir) / "rules.yaml"
    if not rules_path.exists():
        msg = f"rules.yaml not found at {rules_path}; using bundled defaults"
        logger.warning(msg)
        warnings.append(msg)
        return json.loads(json.dumps(DEFAULT_RULES)), warnings
    try:
        loaded = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError("rules.yaml root must be a mapping")
        for req_key in ("weights", "thresholds", "gates"):
            if req_key not in loaded or not isinstance(loaded[req_key], dict):
                warnings.append(f"rules.yaml missing or invalid section '{req_key}'; merged defaults")
        merged = _deep_merge(DEFAULT_RULES, loaded)
        return merged, warnings
    except Exception as exc:  # noqa: BLE001
        msg = f"Invalid rules.yaml ({exc}); falling back to bundled defaults"
        logger.warning(msg)
        warnings.append(msg)
        return json.loads(json.dumps(DEFAULT_RULES)), warnings


def compute_config_hash(config_dir: str | Path) -> str:
    """Compute sha256 over canonical JSON of all YAML/prompt/corpus config files (PLAN.md §23.2)."""
    cfg_path = Path(config_dir)
    if not cfg_path.exists():
        canonical = json.dumps(DEFAULT_RULES, sort_keys=True, separators=(",", ":"))
        return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    bundle: dict[str, Any] = {}
    for p in sorted(cfg_path.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(cfg_path).as_posix()
        text = p.read_text(encoding="utf-8")
        if p.suffix in {".yaml", ".yml"}:
            try:
                bundle[rel] = yaml.safe_load(text)
            except Exception:  # noqa: BLE001
                bundle[rel] = text
        else:
            bundle[rel] = text
    canonical = json.dumps(bundle, sort_keys=True, default=str, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached process-wide Settings singleton (CLAUDE.md)."""
    return Settings()
