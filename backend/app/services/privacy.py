from __future__ import annotations

import hashlib
import hmac
import re


def fingerprint_subject(subject_id: str, secret: str) -> str:
    """HMAC-SHA256 hex digest. Raw subject id must never be stored."""
    digest = hmac.new(
        secret.encode("utf-8"),
        subject_id.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return digest


def mask_subject_id(subject_id: str) -> str:
    """Mask for UI display, e.g. CUST-0042 -> CUST-••42."""
    if len(subject_id) <= 4:
        return "••••"
    return f"{subject_id[:4]}••{subject_id[-2:]}"


_SUBJECT_PATTERNS = (
    re.compile(r"CUST-\d+", re.IGNORECASE),
    re.compile(r"\b[A-Z]{2,}-\d{3,}\b"),
)


def redact_text(text: str, known_subject: str | None = None) -> str:
    out = text
    if known_subject:
        out = out.replace(known_subject, mask_subject_id(known_subject))
    for pat in _SUBJECT_PATTERNS:
        out = pat.sub(lambda m: mask_subject_id(m.group(0)), out)
    return out


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
