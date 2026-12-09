"""Service health diagnostics — a genuine external HTTP probe.

SSRF is blocked in three layers:
1. host must be on the explicit allowlist (exact match, no wildcards),
2. only http/https and no embedded credentials,
3. DNS resolution must not land in private / loopback / link-local / reserved
   address space.

Redirects are never followed, so an allowlisted host cannot bounce the probe to
an internal address.
"""

from __future__ import annotations

import ipaddress
import socket
import time
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field, field_validator

from ..config import settings
from .base import ToolContext, ToolExecutionError, ToolSpec, registry

MAX_BODY_PREVIEW = 700


class HealthCheckInput(BaseModel):
    url: str = Field(description="Allowlisted http(s) URL, e.g. https://httpbin.org/status/200")
    method: str = Field(default="GET")
    expect_status: int | None = Field(default=None, ge=100, le=599)

    @field_validator("method")
    @classmethod
    def _method(cls, v: str) -> str:
        v = v.upper().strip()
        if v not in {"GET", "HEAD"}:
            raise ValueError("Only GET and HEAD probes are permitted")
        return v


class HealthCheckOutput(BaseModel):
    ok: bool
    status_code: int | None
    latency_ms: int
    url: str
    error_category: str | None = None
    body_preview: str | None = None
    content_type: str | None = None
    source: str = "live_http_probe"
    untrusted_content: bool = True


def assert_safe_url(raw: str) -> str:
    if not raw or len(raw) > 500:
        raise ToolExecutionError("URL missing or too long")
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        raise ToolExecutionError("Only http/https URLs are permitted")
    if parsed.username or parsed.password:
        raise ToolExecutionError("URLs with embedded credentials are not permitted")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ToolExecutionError("URL has no host")
    if host not in settings.allowed_hosts:
        raise ToolExecutionError(
            f"Host '{host}' is not on the outbound allowlist. Allowed: {', '.join(settings.allowed_hosts)}"
        )
    if parsed.port and parsed.port not in {80, 443, 8080}:
        raise ToolExecutionError("Port not permitted for health probes")

    # Resolve and block internal address space (SSRF).
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise ToolExecutionError(f"DNS resolution failed for {host}", retryable=True) from exc
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ToolExecutionError(f"Resolved address {addr} is in a blocked internal range")
    return raw


def _classify(exc: Exception) -> str:
    text = f"{exc.__class__.__name__}: {exc}".lower()
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if "connect" in text or "connection" in text:
        return "connection_refused"
    if "ssl" in text or "certificate" in text:
        return "tls_error"
    if "dns" in text or "resolve" in text:
        return "dns_error"
    return "network_error"


def _handle(payload: HealthCheckInput, _ctx: ToolContext) -> tuple[dict, bool]:
    if not settings.enable_live_network:
        raise ToolExecutionError(
            "Live network access is disabled by configuration (ENABLE_LIVE_NETWORK=false)"
        )
    url = assert_safe_url(payload.url)
    started = time.perf_counter()
    try:
        with httpx.Client(
            timeout=httpx.Timeout(settings.tool_timeout_seconds),
            follow_redirects=False,
            headers={"User-Agent": "ResolveIQ-Diagnostics/1.0 (+incident-investigation)"},
        ) as client:
            response = client.request(payload.method, url)
        elapsed = int((time.perf_counter() - started) * 1000)
        expected = payload.expect_status
        ok = (
            response.status_code == expected
            if expected is not None
            else 200 <= response.status_code < 400
        )
        preview = ""
        if payload.method == "GET":
            preview = response.text[:MAX_BODY_PREVIEW]
        output = HealthCheckOutput(
            ok=ok,
            status_code=response.status_code,
            latency_ms=elapsed,
            url=url,
            body_preview=preview or None,
            content_type=response.headers.get("content-type"),
            error_category=None if ok else "unexpected_status",
        ).model_dump()
        return output, False
    except httpx.TimeoutException as exc:
        elapsed = int((time.perf_counter() - started) * 1000)
        raise ToolExecutionError(f"Health probe timed out after {elapsed}ms", retryable=True) from exc
    except httpx.HTTPError as exc:
        raise ToolExecutionError(
            f"Health probe failed ({_classify(exc)}): {exc}", retryable=True
        ) from exc


registry.register(
    ToolSpec(
        name="check_service_health",
        description=(
            "Probe an allowlisted service endpoint and return HTTP status, latency and "
            "availability classification. Read-only network diagnostic."
        ),
        input_schema=HealthCheckInput,
        output_schema=HealthCheckOutput,
        permission="diagnostic:read",
        risk="low",
        handler=_handle,
        timeout_seconds=settings.tool_timeout_seconds,
        max_retries=2,
        tags=("diagnostic", "network", "live"),
    )
)
