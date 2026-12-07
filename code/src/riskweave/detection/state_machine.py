"""Table-driven hypothesis state machine with hysteresis, mute, and re-raise (PLAN.md §13.8)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from riskweave.models.common import HypothesisState
from riskweave.models.detection import GateResults


@dataclass(frozen=True)
class StateMachineContext:
    current_state: HypothesisState
    p_mid: float
    p_opt: float
    p_pess: float
    gates: GateResults
    n_items_w01: int
    n_types: int
    n_contra: int
    below_downgrade_streak: int = 0
    below_watch_streak: int = 0
    dismissed: bool = False
    muted_p_mid: float | None = None
    new_evidence_since_dismiss: int = 0
    ambiguous_gap_ok: bool = False
    total_items: int = 0
    emerging_momentum_ok: bool = True


@dataclass(frozen=True)
class StateMachineOutput:
    next_state: HypothesisState
    below_downgrade_streak: int
    below_watch_streak: int
    unmuted_reraise: bool
    reasons: list[str]


def transition_state(ctx: StateMachineContext, rules: dict[str, Any]) -> StateMachineOutput:
    """Evaluate next HypothesisState deterministically from rules.yaml thresholds."""
    th = rules.get("thresholds", {})
    g_cfg = rules.get("gates", {})
    theta_emerge = float(th.get("emerge", 0.70))
    theta_watch = float(th.get("watch", 0.30))
    investigate_mid = float(th.get("investigate_mid", 0.50))
    downgrade_th = float(th.get("downgrade", 0.50))
    downgrade_ticks = int(th.get("downgrade_ticks", 3))
    close_days = int(th.get("close_days", 7))
    watch_expire = int(th.get("watch_expire_days", 5))
    rerais_delta = float(th.get("rerais_delta", 0.15))
    rerais_min_new = int(th.get("rerais_min_new", 2))
    min_watch_items = int(th.get("min_watch_items", 2))
    min_types_ni = int(g_cfg.get("min_types_investigate", 2))

    # Handle muted/dismissed hypotheses (EC-33)
    if ctx.dismissed:
        base_p = float(ctx.muted_p_mid or 0.0)
        if ctx.p_mid >= base_p + rerais_delta and ctx.new_evidence_since_dismiss >= rerais_min_new:
            unmuted = True
        else:
            return StateMachineOutput(
                next_state=ctx.current_state,
                below_downgrade_streak=ctx.below_downgrade_streak,
                below_watch_streak=ctx.below_watch_streak,
                unmuted_reraise=False,
                reasons=["Muted after reviewer dismissal; waiting for delta_p and new evidence"],
            )
    else:
        unmuted = False

    # Base candidate state from rules (§13.8)
    gates = ctx.gates
    only_thin_gate_fail = (not gates.all_pass()) and gates.G1 and gates.G4 and gates.G5
    ni_types_ok = ctx.n_types >= min_types_ni

    raw_state: HypothesisState
    reasons: list[str] = []
    if ctx.p_pess >= theta_emerge and gates.all_pass() and ctx.emerging_momentum_ok:
        raw_state = HypothesisState.EMERGING
        reasons.append(f"p_pess={ctx.p_pess:.2f} >= {theta_emerge:.2f} and all gates G1-G6 pass")
    elif (
        (
            ctx.p_opt >= theta_emerge
            and ctx.p_pess < theta_emerge
            and ni_types_ok
            and (gates.G1 or (ctx.ambiguous_gap_ok and (ctx.p_opt - ctx.p_pess) >= 0.20 and ctx.total_items >= 2))
            and gates.G4
        )
        or (ctx.p_mid >= investigate_mid and ctx.n_contra >= 1 and ni_types_ok and (ctx.p_opt - ctx.p_pess) >= 0.20)
        or (ctx.p_mid >= theta_emerge and only_thin_gate_fail and ni_types_ok)
    ):
        raw_state = HypothesisState.NEEDS_INVESTIGATION
        reasons.append(
            f"Ambiguous/uncertain evidence (p_opt={ctx.p_opt:.2f}, p_mid={ctx.p_mid:.2f}, p_pess={ctx.p_pess:.2f}, n_contra={ctx.n_contra})"
        )
    elif ctx.p_mid >= theta_watch and ctx.n_items_w01 >= min_watch_items:
        raw_state = HypothesisState.WATCH
        reasons.append(f"p_mid={ctx.p_mid:.2f} >= {theta_watch:.2f} with {ctx.n_items_w01} items")
    else:
        raw_state = HypothesisState.NONE
        reasons.append(f"Below watch criteria (p_mid={ctx.p_mid:.2f})")

    # Hysteresis and anti-flapping (§13.8 a-d)
    cur = ctx.current_state
    down_streak = ctx.below_downgrade_streak + 1 if ctx.p_mid < downgrade_th else 0
    watch_streak = ctx.below_watch_streak + 1 if ctx.p_mid < theta_watch else 0

    if cur in {HypothesisState.EMERGING, HypothesisState.NEEDS_INVESTIGATION}:
        if raw_state == HypothesisState.EMERGING:
            return StateMachineOutput(HypothesisState.EMERGING, 0, 0, unmuted, reasons)
        if raw_state == HypothesisState.NEEDS_INVESTIGATION:
            # Stay EMERGING unless hysteresis downgrades or contradiction explicitly entered from WATCH
            if cur == HypothesisState.EMERGING and ctx.p_mid >= downgrade_th:
                return StateMachineOutput(HypothesisState.EMERGING, 0, 0, unmuted, ["Hysteresis holds EMERGING"])
            return StateMachineOutput(HypothesisState.NEEDS_INVESTIGATION, 0, 0, unmuted, reasons)
        # raw_state is WATCH or NONE -> hold until p_mid < downgrade for downgrade_ticks
        if down_streak >= downgrade_ticks:
            return StateMachineOutput(
                HypothesisState.RESOLVING,
                down_streak,
                watch_streak,
                unmuted,
                [f"p_mid < {downgrade_th:.2f} for {down_streak} consecutive ticks -> RESOLVING"],
            )
        return StateMachineOutput(
            cur,
            down_streak,
            watch_streak,
            unmuted,
            [f"Hysteresis holds {cur} ({down_streak}/{downgrade_ticks} below downgrade threshold)"],
        )

    if cur == HypothesisState.RESOLVING:
        if raw_state in {HypothesisState.EMERGING, HypothesisState.NEEDS_INVESTIGATION}:
            return StateMachineOutput(raw_state, 0, 0, unmuted, reasons)
        if watch_streak >= close_days:
            return StateMachineOutput(
                HypothesisState.CLOSED,
                down_streak,
                watch_streak,
                unmuted,
                [f"p_mid < {theta_watch:.2f} for {watch_streak} days -> CLOSED"],
            )
        return StateMachineOutput(HypothesisState.RESOLVING, down_streak, watch_streak, unmuted, ["Resolving"])

    if cur == HypothesisState.WATCH:
        if raw_state in {HypothesisState.EMERGING, HypothesisState.NEEDS_INVESTIGATION, HypothesisState.WATCH}:
            return StateMachineOutput(raw_state, 0, 0, unmuted, reasons)
        if watch_streak >= watch_expire:
            return StateMachineOutput(
                HypothesisState.NONE,
                0,
                watch_streak,
                unmuted,
                [f"WATCH decayed after {watch_streak} days below {theta_watch:.2f}"],
            )
        return StateMachineOutput(HypothesisState.WATCH, 0, watch_streak, unmuted, ["Hysteresis holds WATCH"])

    # NONE or CLOSED: immediate promotion if raw_state >= WATCH
    if raw_state != HypothesisState.NONE:
        return StateMachineOutput(raw_state, 0, 0, unmuted, reasons)
    return StateMachineOutput(HypothesisState.NONE, down_streak, watch_streak, unmuted, reasons)
