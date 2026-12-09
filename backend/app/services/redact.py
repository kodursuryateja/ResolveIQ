"""Data redaction helpers.

Secrets must never reach logs, the audit trail, API responses or reports.
"""

from __future__ import annotations

import re

SECRET_KEY_HINTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "private_key",
    "access_key",
    "client_secret",
    "session",
)

# Common credential shapes: Google API keys, GitHub PATs, JWTs, bearer headers.
_PATTERNS = [
    (re.compile(r"AIza[0-9A-Za-z\-_]{30,}"), "[REDACTED_GOOGLE_KEY]"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"), "[REDACTED_JWT]"),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{12,}"), "Bearer [REDACTED]"),
    (re.compile(r"(?i)(postgres(?:ql)?|mysql|mongodb)://[^\s\"']+"), "[REDACTED_DSN]"),
]

MAX_STRING = 4000


def redact_text(value: str, limit: int = MAX_STRING) -> str:
    out = value
    for pattern, replacement in _PATTERNS:
        out = pattern.sub(replacement, out)
    if len(out) > limit:
        out = out[:limit] + "…[truncated]"
    return out


def redact(value, depth: int = 0):
    """Recursively redact a JSON-compatible structure."""
    if depth > 8:
        return "[depth-limit]"
    if isinstance(value, dict):
        cleaned = {}
        for k, v in value.items():
            key = str(k)
            if any(hint in key.lower() for hint in SECRET_KEY_HINTS):
                cleaned[key] = "[REDACTED]"
            else:
                cleaned[key] = redact(v, depth + 1)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [redact(v, depth + 1) for v in value[:200]]
    if isinstance(value, str):
        return redact_text(value)
    return value


def safe_error(exc: Exception) -> str:
    """Client-safe error text — never a stack trace, never a credential."""
    msg = redact_text(str(exc) or exc.__class__.__name__)
    return msg[:600]
