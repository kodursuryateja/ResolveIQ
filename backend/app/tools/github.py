"""GitHub REST integration.

Reads are safe and may run live against any configured repository.  The single
write action (creating a remediation issue) is approval-gated, idempotent and
verified by re-reading the created issue.

When no repository/token is configured, a clearly-labelled demo adapter serves
*obviously fictional* data (`source: "demo_adapter"`, `is_demo: True`).  Demo
output is never presented as a live GitHub response.
"""

from __future__ import annotations

import logging
import re
import time

import httpx
from pydantic import BaseModel, Field

from ..config import settings
from .base import ToolContext, ToolExecutionError, ToolSpec, registry

logger = logging.getLogger("resolveiq.tools.github")

DEMO_REPO = "acme-payments/payment-service"
DEMO_BANNER = "FICTIONAL DEMONSTRATION DATA — not a real GitHub repository"

_MARKER = "resolveiq-idempotency:"


def _client() -> httpx.Client:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "ResolveIQ-Agent/1.0",
    }
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    return httpx.Client(
        base_url=settings.github_api_base.rstrip("/"),
        headers=headers,
        timeout=httpx.Timeout(settings.tool_timeout_seconds * 1.5),
        follow_redirects=False,
    )


def _repo() -> str:
    return settings.github_repo or DEMO_REPO


def _is_demo() -> bool:
    return not settings.github_repo


def _get(path: str, params: dict | None = None) -> tuple[dict | list, int]:
    if not settings.enable_live_network:
        raise ToolExecutionError("Live network access is disabled by configuration")
    try:
        with _client() as client:
            resp = client.get(path, params=params)
        if resp.status_code == 403 and "rate limit" in resp.text.lower():
            raise ToolExecutionError("GitHub API rate limit exceeded", retryable=True)
        if resp.status_code == 404:
            raise ToolExecutionError(f"GitHub resource not found: {path}")
        if resp.status_code >= 500:
            raise ToolExecutionError(f"GitHub API unavailable ({resp.status_code})", retryable=True)
        if resp.status_code >= 400:
            raise ToolExecutionError(f"GitHub API error {resp.status_code}: {resp.text[:180]}")
        return resp.json(), resp.status_code
    except httpx.TimeoutException as exc:
        raise ToolExecutionError("GitHub API timed out", retryable=True) from exc
    except httpx.HTTPError as exc:
        raise ToolExecutionError(f"GitHub transport error: {exc}", retryable=True) from exc


# --------------------------------------------------------------------------- #
# Read tools
# --------------------------------------------------------------------------- #
class RepoInput(BaseModel):
    repo: str | None = Field(default=None, description="owner/repo; defaults to configured repo")


class RepoOutput(BaseModel):
    repo: str
    full_name: str
    description: str | None
    default_branch: str | None
    open_issues: int | None
    pushed_at: str | None
    source: str
    is_demo: bool


def _repo_info(payload: RepoInput, _ctx: ToolContext) -> tuple[dict, bool]:
    target = payload.repo or _repo()
    if _is_demo():
        return (
            RepoOutput(
                repo=DEMO_REPO,
                full_name=DEMO_REPO,
                description=DEMO_BANNER + " · checkout & payment capture service",
                default_branch="main",
                open_issues=14,
                pushed_at="2026-02-11T09:42:00Z",
                source="demo_adapter",
                is_demo=True,
            ).model_dump(),
            True,
        )
    data, _ = _get(f"/repos/{target}")
    assert isinstance(data, dict)
    return (
        RepoOutput(
            repo=target,
            full_name=data.get("full_name", target),
            description=(data.get("description") or "")[:400],
            default_branch=data.get("default_branch"),
            open_issues=data.get("open_issues_count"),
            pushed_at=data.get("pushed_at"),
            source="github_rest_api",
            is_demo=False,
        ).model_dump(),
        False,
    )


class IssuesInput(BaseModel):
    query: str | None = Field(default=None, max_length=160, description="Keywords to search issues for")
    state: str = Field(default="all")
    limit: int = Field(default=6, ge=1, le=20)


class IssueItem(BaseModel):
    number: int
    title: str
    state: str
    created_at: str | None = None
    updated_at: str | None = None
    labels: list[str] = Field(default_factory=list)
    url: str | None = None
    body_excerpt: str | None = None


class IssuesOutput(BaseModel):
    repo: str
    issues: list[IssueItem]
    total_returned: int
    query: str | None
    source: str
    is_demo: bool


_DEMO_ISSUES = [
    IssueItem(
        number=412,
        title="Intermittent 502 from payment gateway during capture",
        state="open",
        created_at="2026-02-10T07:12:00Z",
        updated_at="2026-02-11T08:55:00Z",
        labels=["incident", "payments"],
        url=f"https://github.com/{DEMO_REPO}/issues/412",
        body_excerpt="Capture requests intermittently return 502 from the upstream provider after the 09:00 deploy.",
    ),
    IssueItem(
        number=407,
        title="Connection pool exhaustion under peak checkout load",
        state="closed",
        created_at="2026-01-22T11:03:00Z",
        updated_at="2026-01-29T15:40:00Z",
        labels=["bug", "database"],
        url=f"https://github.com/{DEMO_REPO}/issues/407",
        body_excerpt="Pool size 20 was insufficient at 1.8k rps; historical fix raised it to 60 with PgBouncer.",
    ),
    IssueItem(
        number=401,
        title="Retry storm when provider returns 429",
        state="open",
        created_at="2026-01-15T09:20:00Z",
        updated_at="2026-02-02T17:10:00Z",
        labels=["reliability"],
        url=f"https://github.com/{DEMO_REPO}/issues/401",
        body_excerpt="Client retries have no jitter and amplify provider throttling.",
    ),
]


def _search_issues(payload: IssuesInput, _ctx: ToolContext) -> tuple[dict, bool]:
    target = _repo()
    if _is_demo():
        q = (payload.query or "").lower()
        items = [i for i in _DEMO_ISSUES if not q or any(w in (i.title + i.body_excerpt).lower() for w in q.split())]
        return (
            IssuesOutput(
                repo=DEMO_REPO,
                issues=items[: payload.limit],
                total_returned=len(items[: payload.limit]),
                query=payload.query,
                source="demo_adapter",
                is_demo=True,
            ).model_dump(),
            True,
        )
    params = {"state": payload.state, "per_page": payload.limit, "sort": "updated"}
    if payload.query:
        params["q"] = f"repo:{target} {payload.query}"
        data, _ = _get("/search/issues", params)
        if isinstance(data, dict):
            raw = data.get("items", [])
        else:
            raw = data
    else:
        data, _ = _get(f"/repos/{target}/issues", params)
        raw = data if isinstance(data, list) else []
    items = []
    for item in raw[: payload.limit]:
        items.append(
            IssueItem(
                number=item.get("number", 0),
                title=item.get("title", "")[:200],
                state=item.get("state", ""),
                created_at=item.get("created_at"),
                updated_at=item.get("updated_at"),
                labels=[l.get("name", "") for l in item.get("labels", []) if isinstance(l, dict)],
                url=item.get("html_url"),
                body_excerpt=(item.get("body") or "")[:300] or None,
            )
        )
    return (
        IssuesOutput(
            repo=target,
            issues=items,
            total_returned=len(items),
            query=payload.query,
            source="github_rest_api",
            is_demo=False,
        ).model_dump(),
        False,
    )


class CommitsInput(BaseModel):
    limit: int = Field(default=5, ge=1, le=20)
    since: str | None = Field(default=None, description="ISO-8601 timestamp")


class CommitItem(BaseModel):
    sha: str
    message: str
    author: str | None = None
    committed_at: str | None = None
    url: str | None = None


class CommitsOutput(BaseModel):
    repo: str
    commits: list[CommitItem]
    source: str
    is_demo: bool


_DEMO_COMMITS = [
    CommitItem(
        sha="a91f3c2",
        message="chore(deploy): raise payment gateway client timeout to 2s (#418)",
        author="deploy-bot",
        committed_at="2026-02-11T08:58:00Z",
        url=f"https://github.com/{DEMO_REPO}/commit/a91f3c2",
    ),
    CommitItem(
        sha="7bd0e14",
        message="feat(checkout): enable provider failover flag for EU traffic",
        author="m.okafor",
        committed_at="2026-02-11T06:31:00Z",
        url=f"https://github.com/{DEMO_REPO}/commit/7bd0e14",
    ),
    CommitItem(
        sha="3c9a552",
        message="fix(db): reduce pool checkout timeout from 30s to 5s",
        author="s.iyer",
        committed_at="2026-02-10T19:12:00Z",
        url=f"https://github.com/{DEMO_REPO}/commit/3c9a552",
    ),
]


def _recent_commits(payload: CommitsInput, _ctx: ToolContext) -> tuple[dict, bool]:
    target = _repo()
    if _is_demo():
        return (
            CommitsOutput(
                repo=DEMO_REPO, commits=_DEMO_COMMITS[: payload.limit], source="demo_adapter", is_demo=True
            ).model_dump(),
            True,
        )
    params: dict = {"per_page": payload.limit}
    if payload.since:
        params["since"] = payload.since
    data, _ = _get(f"/repos/{target}/commits", params)
    raw = data if isinstance(data, list) else []
    commits = []
    for c in raw[: payload.limit]:
        commit = c.get("commit", {})
        commits.append(
            CommitItem(
                sha=(c.get("sha") or "")[:7],
                message=(commit.get("message") or "")[:300],
                author=(commit.get("author") or {}).get("name"),
                committed_at=(commit.get("author") or {}).get("date"),
                url=c.get("html_url"),
            )
        )
    return (
        CommitsOutput(repo=target, commits=commits, source="github_rest_api", is_demo=False).model_dump(),
        False,
    )


class WorkflowRunsInput(BaseModel):
    limit: int = Field(default=4, ge=1, le=10)


class WorkflowRunItem(BaseModel):
    name: str | None = None
    conclusion: str | None = None
    status: str | None = None
    branch: str | None = None
    created_at: str | None = None
    url: str | None = None


class WorkflowRunsOutput(BaseModel):
    repo: str
    runs: list[WorkflowRunItem]
    source: str
    is_demo: bool
    note: str | None = None


def _workflow_runs(payload: WorkflowRunsInput, _ctx: ToolContext) -> tuple[dict, bool]:
    target = _repo()
    if _is_demo():
        return (
            WorkflowRunsOutput(
                repo=DEMO_REPO,
                runs=[
                    WorkflowRunItem(
                        name="deploy-production",
                        conclusion="success",
                        status="completed",
                        branch="main",
                        created_at="2026-02-11T08:59:00Z",
                        url=f"https://github.com/{DEMO_REPO}/actions",
                    ),
                    WorkflowRunItem(
                        name="integration-tests",
                        conclusion="failure",
                        status="completed",
                        branch="main",
                        created_at="2026-02-10T18:40:00Z",
                        url=f"https://github.com/{DEMO_REPO}/actions",
                    ),
                ][: payload.limit],
                source="demo_adapter",
                is_demo=True,
                note=DEMO_BANNER,
            ).model_dump(),
            True,
        )
    data, _ = _get(f"/repos/{target}/actions/runs", {"per_page": payload.limit})
    raw = (data or {}).get("workflow_runs", []) if isinstance(data, dict) else []
    runs = [
        WorkflowRunItem(
            name=r.get("name"),
            conclusion=r.get("conclusion"),
            status=r.get("status"),
            branch=r.get("head_branch"),
            created_at=r.get("created_at"),
            url=r.get("html_url"),
        )
        for r in raw[: payload.limit]
    ]
    return (
        WorkflowRunsOutput(repo=target, runs=runs, source="github_rest_api", is_demo=False).model_dump(),
        False,
    )


# --------------------------------------------------------------------------- #
# Write tool — approval gated, idempotent, verified
# --------------------------------------------------------------------------- #
class CreateIssueInput(BaseModel):
    repo: str | None = None
    title: str = Field(min_length=8, max_length=180)
    body: str = Field(default="", max_length=8000)
    labels: list[str] = Field(default_factory=list)
    idempotency_key: str = Field(min_length=6, max_length=96)


class CreateIssueOutput(BaseModel):
    repo: str
    issue_number: int | None
    issue_url: str | None
    created: bool
    deduplicated: bool
    verified: bool
    source: str
    is_demo: bool
    message: str


def _create_issue(payload: CreateIssueInput, _ctx: ToolContext) -> tuple[dict, bool]:
    target = payload.repo or _repo()

    if _is_demo():
        # Demo adapter: no external write happens. It is explicitly labelled and
        # never reported as a real issue creation.
        return (
            CreateIssueOutput(
                repo=DEMO_REPO,
                issue_number=None,
                issue_url=None,
                created=False,
                deduplicated=False,
                verified=False,
                source="demo_adapter",
                is_demo=True,
                message=(
                    "DEMO ADAPTER: no GitHub issue was created. Configure GITHUB_TOKEN and "
                    "GITHUB_REPO to enable real remediation issue creation."
                ),
            ).model_dump(),
            True,
        )

    if not settings.github_token:
        raise ToolExecutionError("GitHub write operations require GITHUB_TOKEN")

    marker = f"{_MARKER}{payload.idempotency_key}"
    # 1) Idempotency at the external system: reuse an existing issue with the same marker.
    try:
        existing, _ = _get("/search/issues", {"q": f"repo:{target} {marker}"})
        for item in (existing or {}).get("items", []) if isinstance(existing, dict) else []:
            if marker in (item.get("body") or ""):
                return (
                    CreateIssueOutput(
                        repo=target,
                        issue_number=item.get("number"),
                        issue_url=item.get("html_url"),
                        created=False,
                        deduplicated=True,
                        verified=True,
                        source="github_rest_api",
                        is_demo=False,
                        message="Existing remediation issue found for this idempotency key; nothing duplicated.",
                    ).model_dump(),
                    False,
                )
    except ToolExecutionError as exc:
        logger.warning("idempotency pre-check failed, aborting write: %s", exc)
        raise ToolExecutionError(
            "Could not verify idempotency before creating the issue; write aborted to avoid duplicates."
        ) from exc

    body = f"{payload.body}\n\n---\n{marker}\n_Created by ResolveIQ after human approval._"
    if not settings.enable_live_network:
        raise ToolExecutionError("Live network access is disabled by configuration")

    try:
        with _client() as client:
            resp = client.post(
                f"/repos/{target}/issues",
                json={"title": payload.title, "body": body, "labels": payload.labels or ["incident"]},
            )
    except httpx.TimeoutException as exc:
        # Ambiguous outcome: do not retry, surface as unknown so the workflow can reconcile.
        raise ToolExecutionError(
            "GitHub create-issue request timed out; outcome unknown. Reconcile before retrying.",
            retryable=False,
        ) from exc
    except httpx.HTTPError as exc:
        raise ToolExecutionError(f"GitHub write failed: {exc}", retryable=False) from exc

    if resp.status_code >= 500:
        raise ToolExecutionError(
            f"GitHub returned {resp.status_code} on create; outcome unknown.", retryable=False
        )
    if resp.status_code >= 400:
        raise ToolExecutionError(f"GitHub rejected issue creation ({resp.status_code}): {resp.text[:200]}")
    data = resp.json()

    # 2) Verify by reading the issue back.
    verified = False
    try:
        check, _ = _get(f"/repos/{target}/issues/{data.get('number')}")
        verified = bool(isinstance(check, dict) and check.get("title") == payload.title)
    except ToolExecutionError:
        verified = False

    return (
        CreateIssueOutput(
            repo=target,
            issue_number=data.get("number"),
            issue_url=data.get("html_url"),
            created=True,
            deduplicated=False,
            verified=verified,
            source="github_rest_api",
            is_demo=False,
            message="Remediation issue created and verified." if verified else "Issue created but read-back verification failed.",
        ).model_dump(),
        False,
    )


registry.register(
    ToolSpec(
        name="github_repository_info",
        description="Read repository metadata (default branch, open issue count, last push).",
        input_schema=RepoInput,
        output_schema=RepoOutput,
        permission="github:read",
        risk="low",
        handler=_repo_info,
        tags=("github", "read"),
    )
)
registry.register(
    ToolSpec(
        name="github_search_issues",
        description="Search issues in the configured repository for symptoms, prior incidents and known defects.",
        input_schema=IssuesInput,
        output_schema=IssuesOutput,
        permission="github:read",
        risk="low",
        handler=_search_issues,
        tags=("github", "read"),
    )
)
registry.register(
    ToolSpec(
        name="github_recent_commits",
        description="List recent commits to correlate a business disruption with a deployment or code change.",
        input_schema=CommitsInput,
        output_schema=CommitsOutput,
        permission="github:read",
        risk="low",
        handler=_recent_commits,
        tags=("github", "read", "deployment"),
    )
)
registry.register(
    ToolSpec(
        name="github_workflow_runs",
        description="Inspect recent CI/CD workflow runs for deployment failures.",
        input_schema=WorkflowRunsInput,
        output_schema=WorkflowRunsOutput,
        permission="github:read",
        risk="low",
        handler=_workflow_runs,
        tags=("github", "read", "deployment"),
    )
)
registry.register(
    ToolSpec(
        name="github_create_issue",
        description=(
            "Create a remediation issue in the configured repository. WRITE ACTION: requires human "
            "approval, is idempotent per action key and is verified by read-back."
        ),
        input_schema=CreateIssueInput,
        output_schema=CreateIssueOutput,
        permission="github:write",
        risk="medium",
        handler=_create_issue,
        timeout_seconds=settings.tool_timeout_seconds * 2,
        max_retries=0,
        requires_approval=True,
        side_effects="Creates a public issue in the target GitHub repository and notifies watchers.",
        tags=("github", "write", "approval_required"),
    )
)
