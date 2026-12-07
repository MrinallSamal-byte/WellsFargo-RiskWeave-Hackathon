"""Human review workflow service (PLAN.md §17, EC-33..35)."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from riskweave.db.repositories import InsightRepo, ReviewRepo
from riskweave.detection.engine import DetectionEngine
from riskweave.errors import ConflictError, ForbiddenError, NotFoundError, ValidationDomainError
from riskweave.explain.insight_builder import InsightBuilder
from riskweave.graph.store import GraphStore
from riskweave.models.common import (
    ActorRole,
    DismissReasonCode,
    ReviewActionType,
    ReviewStatus,
)
from riskweave.models.insight import Insight
from riskweave.models.review import ReviewAction, ReviewActionRequest

_ROLE_PERMISSIONS: dict[ReviewActionType, set[ActorRole]] = {
    ReviewActionType.ACKNOWLEDGE: {ActorRole.ANALYST, ActorRole.REVIEWER, ActorRole.ADMIN},
    ReviewActionType.START_INVESTIGATION: {ActorRole.ANALYST, ActorRole.REVIEWER, ActorRole.ADMIN},
    ReviewActionType.REQUEST_INFO: {ActorRole.ANALYST, ActorRole.REVIEWER, ActorRole.ADMIN},
    ReviewActionType.CHALLENGE_EVIDENCE: {ActorRole.ANALYST, ActorRole.REVIEWER, ActorRole.ADMIN},
    ReviewActionType.ADD_NOTE: {ActorRole.ANALYST, ActorRole.REVIEWER, ActorRole.ADMIN},
    ReviewActionType.ESCALATE: {ActorRole.ANALYST, ActorRole.REVIEWER, ActorRole.ADMIN},
    ReviewActionType.DISMISS: {ActorRole.ANALYST, ActorRole.REVIEWER, ActorRole.ADMIN},
    ReviewActionType.APPROVE_ESCALATION: {ActorRole.REVIEWER, ActorRole.ADMIN},
    ReviewActionType.CONFIRM: {ActorRole.REVIEWER, ActorRole.ADMIN},
    ReviewActionType.REOPEN: {ActorRole.REVIEWER, ActorRole.ADMIN},
    ReviewActionType.PROMOTE_TO_TAXONOMY: {ActorRole.REVIEWER, ActorRole.ADMIN},
}

_REASON_REQUIRED = {
    ReviewActionType.REQUEST_INFO,
    ReviewActionType.CHALLENGE_EVIDENCE,
    ReviewActionType.ADD_NOTE,
    ReviewActionType.ESCALATE,
    ReviewActionType.DISMISS,
    ReviewActionType.CONFIRM,
    ReviewActionType.REOPEN,
    ReviewActionType.PROMOTE_TO_TAXONOMY,
}


# Steps that would move an escalated risk backwards, and steps that a closed risk no longer takes.
_EARLY_STEPS = {ReviewActionType.ACKNOWLEDGE, ReviewActionType.START_INVESTIGATION}
_DECIDING = _EARLY_STEPS | {
    ReviewActionType.ESCALATE,
    ReviewActionType.APPROVE_ESCALATION,
    ReviewActionType.CONFIRM,
    ReviewActionType.DISMISS,
}


class ReviewService:
    """Applies permission-checked, version-locked human review actions with immediate rescoring."""

    def __init__(
        self,
        *,
        insight_repo: InsightRepo,
        review_repo: ReviewRepo,
        graph: GraphStore,
        engine: DetectionEngine,
        builder: InsightBuilder,
        audit: Any,
    ) -> None:
        self.insight_repo = insight_repo
        self.review_repo = review_repo
        self.graph = graph
        self.engine = engine
        self.builder = builder
        self.audit = audit

    def apply(
        self,
        insight_id: str,
        req: ReviewActionRequest,
        *,
        actor: str,
        role: ActorRole,
        sim_now: datetime,
    ) -> Insight:
        """Validate permissions, optimistic version lock, update insight/KG, and audit."""
        ins = self.insight_repo.get(insight_id)
        if ins is None:
            raise NotFoundError(f"Insight {insight_id} not found")

        allowed_roles = _ROLE_PERMISSIONS.get(req.action, set())
        if role not in allowed_roles:
            raise ForbiddenError(
                f"Role '{role}' is not permitted to perform {req.action}",
                details={"role": str(role), "action": str(req.action)},
            )

        if req.expected_version is not None and req.expected_version != ins.version:
            raise ConflictError(
                f"Insight version conflict: expected {req.expected_version}, current is {ins.version}",
                details={"expected": req.expected_version, "current": ins.version},
            )

        blocked_by_status = (
            ins.review_status in {ReviewStatus.CONFIRMED, ReviewStatus.DISMISSED} and req.action in _DECIDING
        ) or (ins.review_status == ReviewStatus.ESCALATED and req.action in _EARLY_STEPS)
        if blocked_by_status:
            raise ConflictError(
                f"{req.action} is not possible while the risk is {ins.review_status}; a reviewer can reopen it",
                details={"status": str(ins.review_status), "action": str(req.action)},
            )

        if req.action in _REASON_REQUIRED and not (req.reason_text and req.reason_text.strip()):
            raise ValidationDomainError(f"Action {req.action} requires non-empty reason_text")

        new_status = ins.review_status
        extra_payload: dict[str, Any] = {}
        rescore_needed = False

        if req.action == ReviewActionType.ACKNOWLEDGE:
            new_status = ReviewStatus.ACKNOWLEDGED
        elif req.action == ReviewActionType.START_INVESTIGATION:
            new_status = ReviewStatus.IN_INVESTIGATION
            extra_payload["assignee"] = req.assignee or actor
        elif req.action == ReviewActionType.REQUEST_INFO:
            if req.reason_text:
                ins.open_questions.append(f"[Requested by {actor}] {req.reason_text.strip()}")
        elif req.action == ReviewActionType.CHALLENGE_EVIDENCE:
            if not req.evidence_id:
                raise ValidationDomainError("CHALLENGE_EVIDENCE requires evidence_id")
            if not any(ev.signal_id == req.evidence_id for ev in ins.evidence):
                raise NotFoundError(f"Evidence {req.evidence_id} not found on insight {insight_id}")
            self.graph.set_signal_disputed(req.evidence_id, disputed=True, sim_now=sim_now)
            extra_payload["disputed_signal_id"] = req.evidence_id
            rescore_needed = True
        elif req.action == ReviewActionType.ESCALATE:
            new_status = ReviewStatus.ESCALATED
        elif req.action == ReviewActionType.APPROVE_ESCALATION:
            prior_escalations = [
                a for a in self.review_repo.list_for_insight(insight_id) if a.action == ReviewActionType.ESCALATE
            ]
            if prior_escalations and prior_escalations[-1].actor == actor:
                raise ForbiddenError("Four-eyes rule: approver cannot be the same actor who escalated")
            new_status = ReviewStatus.ESCALATED
        elif req.action == ReviewActionType.DISMISS:
            if not req.reason_code:
                raise ValidationDomainError("DISMISS requires reason_code")
            try:
                DismissReasonCode(req.reason_code)
            except ValueError as exc:
                raise ValidationDomainError(f"Invalid reason_code: {req.reason_code}") from exc
            new_status = ReviewStatus.DISMISSED
            self.engine.mark_dismissed(
                ins.hypothesis_id, ins.confidence.p_mid, [e.signal_id for e in ins.evidence]
            )
        elif req.action == ReviewActionType.CONFIRM:
            new_status = ReviewStatus.CONFIRMED
        elif req.action == ReviewActionType.REOPEN:
            new_status = ReviewStatus.UNREVIEWED
            self.engine.mark_reopened(ins.hypothesis_id)

        wall_now = datetime.now(timezone.utc)
        action_id = "ACT-" + hashlib.sha1(
            f"{insight_id}|{ins.version}|{req.action}|{actor}|{wall_now.isoformat()}".encode("utf-8")
        ).hexdigest()[:12]
        act_rec = ReviewAction(
            action_id=action_id,
            insight_id=insight_id,
            insight_version=ins.version,
            actor=actor,
            role=role,
            action=req.action,
            reason_code=req.reason_code,
            reason_text=req.reason_text,
            payload=extra_payload,
            wall_time=wall_now,
            sim_time=sim_now,
        )
        self.review_repo.insert(act_rec)
        self.audit.append(
            "REVIEWER_ACTION",
            object_type="insight",
            object_id=insight_id,
            actor=actor,
            payload={
                "action_id": action_id,
                "action": str(req.action),
                "role": str(role),
                "reason_code": req.reason_code,
                "reason_text": req.reason_text,
                **extra_payload,
            },
            sim_time=sim_now,
        )

        if rescore_needed:
            self.engine.rescore_hypothesis_now(ins.hypothesis_id, sim_now)
            updated = self.builder.build(ins.hypothesis_id, sim_now, force_new_version=True)
            if updated is not None:
                updated.review_status = new_status
                self.insight_repo.save_version(updated, tick=sim_now)
                return updated

        ins.review_status = new_status
        ins.version += 1
        self.insight_repo.save_version(ins, tick=sim_now)
        self.insight_repo.update_head_review(insight_id, new_status, assignee=extra_payload.get("assignee"))
        return ins
