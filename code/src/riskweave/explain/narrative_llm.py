"""LLM narrative generation with citation validation, audit logging, and template fallback (PLAN.md §16)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from riskweave.db.repositories import LLMCallRepo
from riskweave.explain.citation_validator import validate
from riskweave.explain.narrative_template import render as render_template
from riskweave.llm.base import LLMClient
from riskweave.llm.sanitize import build_safe_insight_prompt_payload
from riskweave.models.common import serialize_utc
from riskweave.models.insight import Insight, NarrativePayload


def _load_prompt_template(config_dir: Path, name: str = "narrative.v1") -> tuple[str, str]:
    path = config_dir / "prompts" / f"{name}.md"
    if not path.exists():
        return (
            "You summarize risk insights strictly using INSIGHT_JSON and citing [SIG-...] in every sentence.",
            "INSIGHT_JSON: {insight_json}",
        )
    text = path.read_text(encoding="utf-8")
    if "USER:" in text:
        sys_part, user_part = text.split("USER:", 1)
        sys_part = sys_part.replace("SYSTEM:", "", 1).strip()
        return sys_part, user_part.strip()
    return text.strip(), "INSIGHT_JSON: {insight_json}"


def generate_llm_narrative(
    *,
    insight: Insight,
    client: LLMClient,
    audit: Any,
    llm_repo: LLMCallRepo | None = None,
    config_dir: str | Path = "code/config",
    timeout_s: float = 20.0,
) -> NarrativePayload:
    """Attempt one LLM call + 1 retry on error; validate strictly or fall back to template."""
    sys_tmpl, usr_tmpl = _load_prompt_template(Path(config_dir), "narrative.v1")
    insight_dict = insight.model_dump(mode="json", by_alias=True)
    safe_json = build_safe_insight_prompt_payload(insight_dict)
    user_prompt = usr_tmpl.format(insight_json=safe_json)
    schema = {"type": "object", "required": ["summary", "key_points", "uncertainties"]}

    result = client.complete_json(system=sys_tmpl, user=user_prompt, schema=schema, timeout_s=timeout_s)
    if not result.ok:
        # 1 retry per PLAN.md §16.2 / EC-40
        result = client.complete_json(system=sys_tmpl, user=user_prompt, schema=schema, timeout_s=timeout_s)

    validated = False
    rejection_reasons: list[str] = []
    if result.ok and result.data is not None:
        vres = validate(result.data, insight)
        validated = vres.valid
        rejection_reasons = vres.reasons
    else:
        rejection_reasons = [result.error or "LLM call failed"]

    call_id = "LLM-" + hashlib.sha1(f"{insight.insight_id}|{result.prompt_hash}|{datetime.now(timezone.utc).isoformat()}".encode()).hexdigest()[:12]
    if llm_repo is not None:
        llm_repo.insert(
            {
                "call_id": call_id,
                "purpose": "narrative",
                "provider": getattr(client, "name", "unknown"),
                "model": result.model,
                "prompt_version": "narrative.v1",
                "prompt_hash": result.prompt_hash,
                "prompt_text": user_prompt[:4000],
                "response_text": result.raw_text[:4000],
                "latency_ms": result.latency_ms,
                "ok": result.ok,
                "validated": validated,
                "rejection_json": json.dumps(rejection_reasons),
                "wall_time": serialize_utc(datetime.now(timezone.utc)),
                "insight_id": insight.insight_id,
            }
        )

    audit.append(
        "LLM_CALL" if validated else "LLM_OUTPUT_REJECTED",
        object_type="insight",
        object_id=insight.insight_id,
        payload={
            "call_id": call_id,
            "provider": getattr(client, "name", "unknown"),
            "model": result.model,
            "prompt_version": "narrative.v1",
            "validated": validated,
            "rejection_reasons": rejection_reasons,
        },
        sim_time=insight.timing.as_of,
    )

    if validated and result.data is not None:
        return NarrativePayload(
            text=str(result.data["summary"]),
            key_points=[str(x) for x in result.data.get("key_points", [])],
            uncertainties=[str(x) for x in result.data.get("uncertainties", [])],
            source="llm",
            model=result.model,
            prompt_version="narrative.v1",
            validated=True,
        )

    return render_template(insight)
