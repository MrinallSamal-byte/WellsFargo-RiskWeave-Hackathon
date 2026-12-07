"""Structured JSON logging with secret redaction (PLAN.md §24, §28)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Iterable


class SecretRedactingFilter(logging.Filter):
    """Redacts configured secret strings from log messages and extra attributes."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets = [s for s in secrets if s and len(s.strip()) >= 3]

    def _redact(self, text: str) -> str:
        out = text
        for secret in self._secrets:
            out = out.replace(secret, "[REDACTED]")
        return out

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._redact(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(self._redact(a) if isinstance(a, str) else a for a in record.args)
            elif isinstance(record.args, dict):
                record.args = {
                    k: (self._redact(v) if isinstance(v, str) else v) for k, v in record.args.items()
                }
        return True


class JsonFormatter(logging.Formatter):
    """Formats records as single-line JSON with ts, level, msg, component, tick, duration_ms."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "component": record.name,
            "msg": record.getMessage(),
        }
        tick = getattr(record, "tick", None)
        if tick is not None:
            payload["tick"] = str(tick)
        duration_ms = getattr(record, "duration_ms", None)
        if duration_ms is not None:
            payload["duration_ms"] = duration_ms
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, sort_keys=True)


def configure_logging(level: str = "INFO", secrets: Iterable[str] = ()) -> None:
    """Configure root logger with structured JSON formatting and secret filtering."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(SecretRedactingFilter(secrets))
    root.handlers = [handler]
