"""Ingestion-time PII scrubber (PLAN.md §10.2, §24, EC-43)."""

from __future__ import annotations

import re
from typing import Any

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<!\d)(?:\+1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?!\d)")
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
CARD_RE = re.compile(r"\b\d{13,19}\b")
FORMATTED_CARD_RE = re.compile(r"\b(?:\d{4}[-\s]){3}\d{1,4}(?:[-\s]\d{1,3})?\b")
IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
IPV4_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")
JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
AWS_KEY_RE = re.compile(r"\b(?:[A][K]IA|[A][S]IA)[0-9A-Z]{16}\b")
BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._-]{10,}\b", re.IGNORECASE)


def luhn_valid(digits: str) -> bool:
    """Return True if a digit string satisfies the Luhn checksum."""
    if not digits.isdigit() or not (13 <= len(digits) <= 19):
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        d = int(ch)
        if idx % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def is_test_net_ip(ip: str) -> bool:
    """Return True for RFC 5737 TEST-NET documentation IPs."""
    parts = [int(p) for p in ip.split(".")]
    if any(p > 255 for p in parts):
        return False
    return (
        (parts[0] == 192 and parts[1] == 0 and parts[2] == 2)
        or (parts[0] == 198 and parts[1] == 51 and parts[2] == 100)
        or (parts[0] == 203 and parts[1] == 0 and parts[2] == 113)
    )


def mask_text(text: str) -> tuple[str, bool]:
    """Scrub PII and secret patterns from text; return (scrubbed_text, changed)."""
    out = text
    out = EMAIL_RE.sub("[EMAIL]", out)
    out = SSN_RE.sub("[SSN]", out)
    out = PHONE_RE.sub("[PHONE]", out)
    out = IBAN_RE.sub("[IBAN]", out)
    out = JWT_RE.sub("[TOKEN]", out)
    out = AWS_KEY_RE.sub("[KEY]", out)
    out = BEARER_RE.sub("Bearer [TOKEN]", out)

    def _replace_card(match: re.Match[str]) -> str:
        digits = re.sub(r"[-\s]", "", match.group(0))
        return "[PAN]" if luhn_valid(digits) else match.group(0)

    out = CARD_RE.sub(_replace_card, out)
    out = FORMATTED_CARD_RE.sub(_replace_card, out)

    def _replace_ip(match: re.Match[str]) -> str:
        ip = match.group(1)
        parts = [int(p) for p in ip.split(".")]
        if any(p > 255 for p in parts):
            return ip
        return ip if is_test_net_ip(ip) else "[IP]"

    out = IPV4_RE.sub(_replace_ip, out)
    return out, (out != text)


def _mask_value(val: Any) -> tuple[Any, bool]:
    if isinstance(val, str):
        return mask_text(val)
    if isinstance(val, list):
        changed_any = False
        items = []
        for item in val:
            new_item, ch = _mask_value(item)
            items.append(new_item)
            changed_any = changed_any or ch
        return items, changed_any
    if isinstance(val, dict):
        changed_any = False
        sub: dict[str, Any] = {}
        for k, v in val.items():
            new_v, ch = _mask_value(v)
            sub[k] = new_v
            changed_any = changed_any or ch
        return sub, changed_any
    return val, False


def mask_payload(payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Mask PII recursively across string, list, and nested dict fields."""
    masked: dict[str, Any] = {}
    masked_fields: list[str] = []
    for key, val in payload.items():
        new_val, changed = _mask_value(val)
        masked[key] = new_val
        if changed:
            masked_fields.append(str(key))
    return masked, masked_fields
