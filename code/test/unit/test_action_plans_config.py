"""Guard: category action plans (code/config/action_plans.yaml) are display-only strings for every risk theme."""

from __future__ import annotations

from pathlib import Path

import yaml

CFG = Path(__file__).resolve().parents[2] / "config"


def test_action_plans_cover_every_risk_theme_and_items_are_strings() -> None:
    plans = yaml.safe_load((CFG / "action_plans.yaml").read_text(encoding="utf-8"))
    taxonomy = yaml.safe_load((CFG / "taxonomy.yaml").read_text(encoding="utf-8"))
    theme_ids = {t["id"] for t in taxonomy["risk_themes"]}
    assert theme_ids <= set(plans["themes"]), "every risk theme needs an action plan"
    for plan in [*plans["themes"].values(), plans["default"]]:
        assert isinstance(plan["owner"], str) and plan["owner"]
        for key in ("immediate", "investigate", "contain", "escalate_when"):
            items = plan.get(key, [])
            assert all(isinstance(x, str) for x in items), f"{key}: quote items containing ': '"
