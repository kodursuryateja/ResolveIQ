"""Typed tool contracts.

Every external capability is a ``ToolSpec``: schema-validated input and output,
declared permission, risk level, timeout, retry policy and audit metadata.  The
LLM may *choose* a tool by name, but it can never invent one, pass unvalidated
arguments or execute a write action without an approval record.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from ..models import ToolInvocation
from ..services.redact import redact, safe_error

logger = logging.getLogger("resolveiq.tools")

RiskLevel = str  # low | medium | high | critical


class ToolExecutionError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class ToolPermissionError(RuntimeError):
    pass


@dataclass
class ToolResult:
    status: str  # success | error | timeout
    output: dict
    latency_ms: int
    is_demo: bool = False
    attempts: int = 1
    error: str | None = None
    invocation_id: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == "success"


@dataclass
class ToolContext:
    db: Session
    investigation_id: str | None = None
    actor: str = "agent"
    actor_role: str = "system"
    fault_injection: dict[str, str] = field(default_factory=dict)


Handler = Callable[[BaseModel, ToolContext], tuple[dict, bool]]


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel] | dict
    permission: str
    risk: RiskLevel
    handler: Handler
    timeout_seconds: float = 10.0
    max_retries: int = 2
    requires_approval: bool = False
    side_effects: str = "none"
    tags: tuple[str, ...] = ()

    def public_spec(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "permission": self.permission,
            "risk": self.risk,
            "requires_approval": self.requires_approval,
            "timeout_seconds": self.timeout_seconds,
            "max_retries": self.max_retries,
            "side_effects": self.side_effects,
            "input_schema": self.input_schema.model_json_schema(),
            "tags": list(self.tags),
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"duplicate tool registration: {spec.name}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise ToolPermissionError(f"Tool '{name}' is not registered in the allowlist") from exc

    def names(self) -> list[str]:
        return sorted(self._tools)

    def all(self) -> list[ToolSpec]:
        return [self._tools[n] for n in self.names()]

    def describe(self) -> list[dict]:
        return [t.public_spec() for t in self.all()]

    def validate_args(self, name: str, args: dict) -> BaseModel:
        spec = self.get(name)
        try:
            return spec.input_schema.model_validate(args or {})
        except ValidationError as exc:
            raise ToolExecutionError(
                f"Invalid arguments for tool '{name}': {exc.errors()[:2]}", retryable=False
            ) from exc

    # ------------------------------------------------------------------ #
    def execute(
        self,
        name: str,
        args: dict,
        ctx: ToolContext,
        *,
        phase: str = "diagnostic",
        record: bool = True,
        max_attempts: int | None = None,
    ) -> ToolResult:
        spec = self.get(name)
        validated = self.validate_args(name, args)

        injected = ctx.fault_injection.get(name)
        if injected:
            result = ToolResult(
                status="error" if injected != "timeout" else "timeout",
                output={"source": "fault_injection", "injected_failure": injected,
                        "message": "Deliberately injected failure for evaluation/demonstration."},
                latency_ms=0,
                is_demo=False,
                attempts=1,
                error=f"Injected {injected} for tool '{name}'",
            )
            if record:
                self._persist(ctx, spec, validated, result, phase)
            return result

        attempts_allowed = max_attempts or (spec.max_retries + 1)
        last_exc: Exception | None = None
        for attempt in range(1, attempts_allowed + 1):
            started = time.perf_counter()
            try:
                output, is_demo = spec.handler(validated, ctx)
                latency = int((time.perf_counter() - started) * 1000)
                result = ToolResult(
                    status="success",
                    output=output,
                    latency_ms=latency,
                    is_demo=is_demo,
                    attempts=attempt,
                )
                if record:
                    self._persist(ctx, spec, validated, result, phase)
                return result
            except ToolExecutionError as exc:
                last_exc = exc
                latency = int((time.perf_counter() - started) * 1000)
                retryable = exc.retryable and attempt < attempts_allowed
                logger.warning("tool %s attempt %s failed: %s", name, attempt, exc)
                if not retryable:
                    result = ToolResult(
                        status="timeout" if "timed out" in str(exc).lower() else "error",
                        output={"source": "tool_error", "tool": name},
                        latency_ms=latency,
                        attempts=attempt,
                        error=safe_error(exc),
                    )
                    if record:
                        self._persist(ctx, spec, validated, result, phase)
                    return result
                time.sleep(min(0.6 * 2 ** (attempt - 1), 3.0))
            except Exception as exc:  # defensive: a tool must never crash the graph
                logger.exception("unexpected tool failure %s", name)
                result = ToolResult(
                    status="error",
                    output={"source": "tool_error", "tool": name},
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    attempts=attempt,
                    error=safe_error(exc),
                )
                if record:
                    self._persist(ctx, spec, validated, result, phase)
                return result

        result = ToolResult(
            status="error",
            output={"source": "tool_error", "tool": name},
            latency_ms=0,
            attempts=attempts_allowed,
            error=safe_error(last_exc or Exception("tool failed")),
        )
        if record:
            self._persist(ctx, spec, validated, result, phase)
        return result

    def _persist(
        self,
        ctx: ToolContext,
        spec: ToolSpec,
        validated: BaseModel,
        result: ToolResult,
        phase: str,
    ) -> None:
        try:
            ctx.db.add(
                ToolInvocation(
                    investigation_id=ctx.investigation_id,
                    phase=phase,
                    tool_name=spec.name,
                    args=redact(validated.model_dump(mode="json")),
                    output=redact(result.output),
                    status=result.status,
                    risk=spec.risk,
                    permission=spec.permission,
                    is_demo=result.is_demo,
                    attempts=result.attempts,
                    latency_ms=result.latency_ms,
                    error=result.error,
                )
            )
            ctx.db.commit()
            row = ctx.db.query(ToolInvocation).filter(
                ToolInvocation.investigation_id == ctx.investigation_id
            ).order_by(ToolInvocation.created_at.desc(), ToolInvocation.id.desc()).first()
            if row is not None:
                result.invocation_id = row.id
        except Exception:  # pragma: no cover
            logger.exception("failed to persist tool invocation %s", spec.name)
            ctx.db.rollback()


registry = ToolRegistry()
