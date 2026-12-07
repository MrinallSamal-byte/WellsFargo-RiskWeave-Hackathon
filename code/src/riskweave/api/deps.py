"""Shared FastAPI dependencies for auth headers, warm-up guard, and ID validation (PLAN.md §21, §24)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from fastapi import Header, Request

from riskweave.deps import AppContainer
from riskweave.errors import ForbiddenError, ValidationDomainError, WarmingUpError
from riskweave.models.common import ActorRole, ensure_utc

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{2,64}$")


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


def get_services(request: Request) -> dict[str, Any]:
    c = get_container(request)
    if not hasattr(c, "services") or c.services is None:
        raise WarmingUpError("Runtime services are still initializing")
    return c.services


def require_not_warming_up(request: Request) -> None:
    c = get_container(request)
    if c.warming_up:
        raise WarmingUpError("Background timeline preparation is still running")


def validate_safe_id(identifier: str, label: str = "id") -> str:
    if not _SAFE_ID_RE.match(identifier):
        raise ValidationDomainError(f"Invalid {label} format", details={label: identifier})
    return identifier


def parse_optional_dt(value: str | None) -> datetime | None:
    if value is None or not value.strip():
        return None
    try:
        return ensure_utc(value)
    except Exception as exc:  # noqa: BLE001
        raise ValidationDomainError(f"Invalid ISO datetime: {value}") from exc


def get_actor_context(
    request: Request,
    x_actor: str | None = Header(default="analyst.alex"),
    x_role: str | None = Header(default="analyst"),
    x_api_key: str | None = Header(default=None),
) -> tuple[str, ActorRole]:
    """Resolve demo-grade actor and role from X-Actor/X-Role headers or optional API_KEYS."""
    c = get_container(request)
    api_keys_raw = str(getattr(c.settings, "API_KEYS", "") or "").strip()
    if api_keys_raw:
        key_map: dict[str, tuple[str, ActorRole]] = {}
        for item in api_keys_raw.split(","):
            parts = [p.strip() for p in item.split(":")]
            if len(parts) >= 3:
                key_map[parts[0]] = (parts[1], ActorRole(parts[2].lower()))
        if x_api_key and x_api_key in key_map:
            return key_map[x_api_key]
        if key_map:
            raise ForbiddenError("Valid X-API-Key required")

    actor = (x_actor or "analyst.alex").strip()[:64] or "analyst.alex"
    role_str = (x_role or "analyst").strip().lower()
    try:
        role = ActorRole(role_str)
    except ValueError as exc:
        raise ValidationDomainError(f"Unknown X-Role: {role_str}") from exc
    return actor, role


def require_admin(request: Request, x_actor: str | None = Header(default="analyst.alex"), x_role: str | None = Header(default="analyst"), x_api_key: str | None = Header(default=None)) -> tuple[str, ActorRole]:
    actor, role = get_actor_context(request, x_actor=x_actor, x_role=x_role, x_api_key=x_api_key)
    if role != ActorRole.ADMIN:
        raise ForbiddenError("Admin role required", details={"role": str(role)})
    return actor, role
