"""Text normalization utilities for semantic matching (PLAN.md §11.5, EC-11)."""

from __future__ import annotations

import re
import unicodedata

MAX_TEXT_CHARS = 4000

_ID_TOKEN_RE = re.compile(r"\b(?:SIG|INC|ISS|ORE|DEF|ALT|CMP|CHG|EVT|CT|EP|HYP|INS)-[A-Za-z0-9-]+\b", re.IGNORECASE)
_LONG_NUM_RE = re.compile(r"\b\d{5,}\b")
_WS_RE = re.compile(r"\s+")


def normalize_text(text: str, *, max_chars: int = MAX_TEXT_CHARS) -> str:
    """Apply NFKC normalization, lowercase, strip synthetic record IDs, and clamp length."""
    if not text:
        return ""
    clipped = text[:max_chars]
    norm = unicodedata.normalize("NFKC", clipped).lower()
    norm = _ID_TOKEN_RE.sub(" ", norm)
    norm = _LONG_NUM_RE.sub(" ", norm)
    norm = re.sub(r"[_/]+", " ", norm)
    norm = _WS_RE.sub(" ", norm).strip()
    return norm
