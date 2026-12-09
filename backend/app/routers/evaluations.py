"""Evaluation lab endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..evaluation.dataset import CASES, DATASET_VERSION
from ..evaluation.runner import start_evaluation
from ..models import EvaluationCaseResult, EvaluationRun, User
from ..schemas import (
    EvaluationResultOut,
    EvaluationRunDetail,
    EvaluationRunOut,
    EvaluationStartResponse,
)
from ..security import require
from ..services.audit import audit

router = APIRouter(prefix="/evaluations", tags=["Evaluation"])


@router.get("/dataset")
def dataset(user: User = Depends(require("evaluation:read"))):
    return {
        "version": DATASET_VERSION,
        "count": len(CASES),
        "cases": [
            {
                "id": c.id, "name": c.name, "category": c.category, "kind": c.kind,
                "expected": c.expected, "requires_llm": c.requires_llm,
            }
            for c in CASES
        ],
    }


@router.post("/run", response_model=EvaluationStartResponse, status_code=202)
def run_evaluation(
    db: Session = Depends(get_db),
    user: User = Depends(require("evaluation:run")),
    include_workflow: bool = Query(True, description="Run full investigations (consumes LLM credits)"),
    categories: str | None = Query(None, description="Comma-separated category filter"),
):
    running = db.scalar(
        select(func.count(EvaluationRun.id)).where(EvaluationRun.status == "running")
    )
    if running:
        raise HTTPException(status_code=409, detail="An evaluation run is already in progress")
    cats = [c.strip() for c in categories.split(",")] if categories else None
    run_id = start_evaluation(user.id, cats, include_workflow)
    audit(db, actor=user.email, actor_role=user.role, action="evaluation.run",
          resource_type="evaluation_run", resource_id=run_id,
          detail=f"include_workflow={include_workflow} categories={cats}")
    return EvaluationStartResponse(
        run_id=run_id, status="running",
        message="Evaluation started. Results appear as cases complete.",
    )


@router.get("/runs", response_model=list[EvaluationRunOut])
def list_runs(
    db: Session = Depends(get_db),
    user: User = Depends(require("evaluation:read")),
    limit: int = Query(20, ge=1, le=100),
):
    rows = db.scalars(
        select(EvaluationRun)
        .where(EvaluationRun.org_id == user.org_id)
        .order_by(EvaluationRun.started_at.desc())
        .limit(limit)
    ).all()
    return [EvaluationRunOut.model_validate(r) for r in rows]


@router.get("/runs/{run_id}", response_model=EvaluationRunDetail)
def get_run(
    run_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require("evaluation:read")),
):
    run = db.get(EvaluationRun, run_id)
    if run is None or run.org_id != user.org_id:
        raise HTTPException(status_code=404, detail="Evaluation run not found")
    results = db.scalars(
        select(EvaluationCaseResult)
        .where(EvaluationCaseResult.run_id == run_id)
        .order_by(EvaluationCaseResult.category)
    ).all()
    base = EvaluationRunOut.model_validate(run).model_dump()
    return EvaluationRunDetail(
        **base,
        results=[EvaluationResultOut.model_validate(r) for r in results],
    )


@router.get("/latest")
def latest(db: Session = Depends(get_db), user: User = Depends(require("evaluation:read"))):
    run = db.scalar(
        select(EvaluationRun)
        .where(EvaluationRun.org_id == user.org_id)
        .order_by(EvaluationRun.started_at.desc())
    )
    if run is None:
        return {"available": False, "message": "No evaluation has been run yet."}
    return {
        "available": True,
        "run_id": run.id,
        "status": run.status,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "summary": run.summary,
        "mode": run.mode,
        "dataset_version": run.dataset_version,
    }
