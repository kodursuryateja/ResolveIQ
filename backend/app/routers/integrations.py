"""Integration status and live connectivity checks.

Real checks only: the HTTP probe hits a real external endpoint, GitHub uses the
real REST API when configured, and the LLM check performs an authenticated model
metadata call.  When something is unconfigured we say so instead of faking it.
"""

from __future__ import annotations

import time

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..knowledge.service import stats as knowledge_stats
from ..models import IntegrationCheck, User
from ..schemas import IntegrationOut, IntegrationStatusResponse
from ..security import get_current_user, require
from ..services.audit import audit
from ..tools import ToolContext, registry

router = APIRouter(prefix="/integrations", tags=["Integrations"])

CAPABILITIES = {
    "gemini": ["interpretation", "planning", "analysis", "resolution", "verification-assist", "embeddings"],
    "github": ["repository", "issues", "commits", "workflow-runs", "create-issue (approval-gated)"],
    "http_health": ["availability", "latency", "status-code"],
    "knowledge": ["ingest", "chunk", "embed", "retrieve"],
    "database": ["persistence", "checkpoints", "audit"],
}


def _record(db: Session, name: str, status: str, mode: str, detail: str, latency: int | None = None) -> None:
    db.add(IntegrationCheck(name=name, status=status, mode=mode, detail=detail[:600], latency_ms=latency))
    db.commit()


def _check_gemini(db: Session) -> IntegrationOut:
    started = time.perf_counter()
    if not settings.llm_configured:
        _record(db, "gemini", "not_configured", "offline",
                "GEMINI_API_KEY is not set. Investigations use the labelled deterministic fallback.")
        return IntegrationOut(
            name="gemini", label="Google Gemini", status="not_configured", configured=False,
            detail="API key not configured", capabilities=CAPABILITIES["gemini"],
        )
    try:
        from google import genai

        client = genai.Client(api_key=settings.gemini_api_key)
        models = list(client.models.list())
        available = any((m.name or "").endswith(settings.llm_model) for m in models)
        latency = int((time.perf_counter() - started) * 1000)
        detail = (
            f"{settings.llm_model} available" if available
            else f"Key valid; configured model '{settings.llm_model}' not found in the model list"
        )
        _record(db, "gemini", "live" if available else "error", "live", detail, latency)
        return IntegrationOut(
            name="gemini", label="Google Gemini", status="live" if available else "error",
            configured=True, detail=detail, latency_ms=latency, capabilities=CAPABILITIES["gemini"],
        )
    except Exception as exc:  # noqa: BLE001
        latency = int((time.perf_counter() - started) * 1000)
        detail = str(exc)[:300]
        _record(db, "gemini", "error", "live", detail, latency)
        return IntegrationOut(
            name="gemini", label="Google Gemini", status="error", configured=True,
            detail=f"Connection failed: {detail}", latency_ms=latency,
            capabilities=CAPABILITIES["gemini"],
        )


def _check_github(db: Session) -> IntegrationOut:
    started = time.perf_counter()
    if not settings.enable_live_network:
        return IntegrationOut(
            name="github", label="GitHub", status="not_configured", configured=False,
            detail="Live network access is disabled", capabilities=CAPABILITIES["github"],
        )
    if not settings.github_repo:
        _record(db, "github", "demo", "demo",
                "No GITHUB_REPO configured — tools run through the labelled demo adapter.")
        return IntegrationOut(
            name="github", label="GitHub", status="demo", configured=False,
            detail="Demo adapter active (fictional data). Set GITHUB_TOKEN + GITHUB_REPO for live calls.",
            capabilities=CAPABILITIES["github"],
        )
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ResolveIQ-Agent/1.0"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    try:
        with httpx.Client(timeout=10.0, headers=headers, follow_redirects=False) as client:
            resp = client.get(f"{settings.github_api_base}/repos/{settings.github_repo}")
        latency = int((time.perf_counter() - started) * 1000)
        if resp.status_code == 200:
            data = resp.json()
            detail = f"{data.get('full_name')} · {data.get('open_issues_count', 0)} open issues"
            status = "live"
        elif resp.status_code in (401, 403):
            detail = "Authentication failed or rate-limited for this repository"
            status = "error"
        elif resp.status_code == 404:
            detail = f"Repository '{settings.github_repo}' not found or token lacks access"
            status = "error"
        else:
            detail = f"GitHub responded {resp.status_code}"
            status = "error"
        _record(db, "github", status, "live", detail, latency)
        return IntegrationOut(
            name="github", label="GitHub", status=status,
            configured=bool(settings.github_repo), detail=detail, latency_ms=latency,
            capabilities=CAPABILITIES["github"],
        )
    except Exception as exc:  # noqa: BLE001
        latency = int((time.perf_counter() - started) * 1000)
        _record(db, "github", "error", "live", str(exc)[:300], latency)
        return IntegrationOut(
            name="github", label="GitHub", status="error", configured=bool(settings.github_repo),
            detail=f"Connection failed: {str(exc)[:200]}", latency_ms=latency,
            capabilities=CAPABILITIES["github"],
        )


def _check_http(db: Session) -> IntegrationOut:
    started = time.perf_counter()
    ctx = ToolContext(db=db)
    result = registry.execute(
        "check_service_health", {"url": settings.default_probe_url, "method": "GET"}, ctx,
        phase="integration", record=False,
    )
    latency = result.latency_ms or int((time.perf_counter() - started) * 1000)
    if result.ok:
        out = result.output
        detail = f"Probe {out.get('url')} → {out.get('status_code')} in {latency}ms"
        status = "live"
    else:
        detail = result.error or "Probe failed"
        status = "error"
    _record(db, "http_health", status, "live", detail, latency)
    return IntegrationOut(
        name="http_health", label="Service Health Diagnostics", status=status, configured=True,
        detail=detail, latency_ms=latency, capabilities=CAPABILITIES["http_health"],
    )


def _check_local(db: Session, name: str) -> IntegrationOut:
    if name == "knowledge":
        s = knowledge_stats(db)
        detail = f"{s['indexed']}/{s['documents']} documents indexed · {s['chunks']} chunks · {s['backend']}"
        _record(db, "knowledge", "live" if s["documents"] > 0 else "error", s["backend"], detail)
        return IntegrationOut(name="knowledge", label="Enterprise Knowledge (RAG)", status="live",
                              configured=True, detail=detail, capabilities=CAPABILITIES["knowledge"])
    from sqlalchemy import text

    try:
        db.execute(text("SELECT 1"))
        detail = "Database reachable"
        status = "live"
    except Exception as exc:  # noqa: BLE001
        detail = str(exc)[:200]
        status = "error"
    _record(db, "database", status, "local", detail)
    return IntegrationOut(name="database", label="Database & Checkpoints", status=status,
                          configured=True, detail=detail, capabilities=CAPABILITIES["database"])


@router.get("/status", response_model=IntegrationStatusResponse)
def status(
    db: Session = Depends(get_db),
    user: User = Depends(require("settings:read")),
):
    last = {}
    for row in db.scalars(select(IntegrationCheck).order_by(IntegrationCheck.checked_at.desc()).limit(50)).all():
        last.setdefault(row.name, row)

    def build(name: str, label: str, capabilities: list[str], configured: bool) -> IntegrationOut:
        row = last.get(name)
        if row:
            return IntegrationOut(
                name=name, label=label, status=row.status, configured=configured,
                detail=row.detail, checked_at=row.checked_at, latency_ms=row.latency_ms,
                capabilities=capabilities,
            )
        return IntegrationOut(
            name=name, label=label, status="not_checked", configured=configured,
            detail="Run a connectivity check to verify this integration.", capabilities=capabilities,
        )

    integrations = [
        build("gemini", "Google Gemini", CAPABILITIES["gemini"], settings.llm_configured),
        build("github", "GitHub", CAPABILITIES["github"], bool(settings.github_repo)),
        build("http_health", "Service Health Diagnostics", CAPABILITIES["http_health"], True),
        build("knowledge", "Enterprise Knowledge (RAG)", CAPABILITIES["knowledge"], True),
        build("database", "Database & Checkpoints", CAPABILITIES["database"], True),
    ]
    return IntegrationStatusResponse(
        integrations=integrations,
        llm_model=settings.llm_model,
        llm_configured=settings.llm_configured,
        mode="live" if settings.llm_configured else "deterministic-fallback",
    )


@router.post("/check", response_model=IntegrationStatusResponse)
def run_checks(
    db: Session = Depends(get_db),
    user: User = Depends(require("integration:check")),
):
    _check_gemini(db)
    _check_github(db)
    _check_http(db)
    _check_local(db, "knowledge")
    _check_local(db, "database")
    audit(db, actor=user.email, actor_role=user.role, action="integrations.check",
          outcome="ok", detail="Ran live connectivity checks")
    return status(db=db, user=user)
