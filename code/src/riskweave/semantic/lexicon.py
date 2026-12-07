"""Domain lexicon loader and text expander (PLAN.md §11.5)."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from riskweave.semantic.text import normalize_text


def load_lexicon(config_dir: str | Path) -> dict[str, str]:
    path = Path(config_dir) / "lexicon.yaml"
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    raw = data.get("synonyms", {})
    return {str(k).lower().strip(): str(v).lower().strip() for k, v in raw.items()}


def compile_lexicon(lexicon: dict[str, str]) -> list[tuple[bool, str, re.Pattern[str] | None, str]]:
    """Pre-compile lexicon entries once so expand_lexicon does zero runtime regex compilation."""
    compiled: list[tuple[bool, str, re.Pattern[str] | None, str]] = []
    for abbr, expansion in sorted(lexicon.items()):
        if " " in abbr:
            compiled.append((True, abbr, None, expansion))
        else:
            compiled.append((False, abbr, re.compile(rf"\b{re.escape(abbr)}\b"), expansion))
    return compiled


def expand_lexicon(
    text: str,
    lexicon: dict[str, str],
    compiled: list[tuple[bool, str, re.Pattern[str] | None, str]] | None = None,
) -> str:
    """Normalize text and append domain synonym expansions without dropping original tokens."""
    norm = normalize_text(text)
    if not norm or not lexicon:
        return norm
    entries = compiled if compiled is not None else compile_lexicon(lexicon)
    additions: list[str] = []
    for is_phrase, abbr, pat, expansion in entries:
        if is_phrase:
            if abbr in norm:
                additions.append(expansion)
        elif pat is not None and pat.search(norm):
            additions.append(expansion)
    if additions:
        return f"{norm} " + " ".join(additions)
    return norm
