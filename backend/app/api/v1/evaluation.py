"""
Evaluation endpoints — FEAT-043+.

POST /api/v1/evaluation/runs
GET  /api/v1/evaluation/runs/{run_id}
"""

import uuid
from datetime import datetime

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.auth.scope import scope_of
from app.models.recovery import EvaluationRun

router = APIRouter()
logger = structlog.get_logger(__name__)


class EvaluationRunCreate(BaseModel):
    name: str
    baseline: str = Field(pattern="^(B0|B1|B2|B3|P1|B3-(GEMINI|GROQ)(-5TRIAL)?)$")
    scenario_set: str
    model_version: str | None = None
    graph_version: str | None = None
    confidence_threshold: float | None = None
    ranking_weights: dict | None = None


@router.post(
    "/evaluation/runs",
    status_code=status.HTTP_201_CREATED,
    summary="Create an evaluation run",
)
async def create_evaluation_run(
    payload: EvaluationRunCreate, db: AsyncSession = Depends(get_db)
):
    run = EvaluationRun(**scope_of(db), **payload.model_dump())
    db.add(run)
    await db.flush()
    await db.refresh(run)
    logger.info("evaluation_run_created", run_id=str(run.id), name=run.name)
    return {
        "id": str(run.id),
        "name": run.name,
        "baseline": run.baseline,
        "scenario_set": run.scenario_set,
        "status": run.status,
        "created_at": run.created_at.isoformat(),
    }


@router.get("/evaluation/runs")
async def list_runs(offset: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(EvaluationRun).filter_by(**scope_of(db))
        .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id).offset(offset).limit(20))
    return [dict(id=r.id, name=r.name, baseline=r.baseline, status=r.status,
                 created_at=r.created_at, results={"mode": (r.results or {}).get("mode"),
                 "summary": {k: v for k, v in ((r.results or {}).get("summary") or {}).items()
                             if isinstance(v, (int, float))}} if r.results else None) for r in rows]


@router.get("/evaluation/runs/latest")
async def latest_evaluation_run(db: AsyncSession = Depends(get_db)):
    run_id = await db.scalar(select(EvaluationRun.id).filter_by(**scope_of(db))
                             .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id).limit(1))
    if not run_id:
        raise HTTPException(404, "Evaluation run not found")
    return await get_evaluation_run(run_id, db)


@router.get("/evaluation/runs/{run_id}", summary="Get evaluation run")
async def get_evaluation_run(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    run = await db.scalar(select(EvaluationRun).filter_by(**scope_of(db), id=run_id))
    if not run:
        raise HTTPException(status_code=404, detail="Evaluation run not found")
    return {
        "id": str(run.id),
        "name": run.name,
        "baseline": run.baseline,
        "scenario_set": run.scenario_set,
        "model_version": run.model_version,
        "graph_version": run.graph_version,
        "confidence_threshold": run.confidence_threshold,
        "ranking_weights": run.ranking_weights,
        "results": run.results,
        "status": run.status,
        "created_at": run.created_at.isoformat(),
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
    }


@router.post("/evaluation/runs/{run_id}/execute", summary="Execute evaluation run")
async def execute_run_endpoint(run_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    from app.evaluation.runner import EvaluationRunner
    baseline = await db.scalar(select(EvaluationRun.baseline).filter_by(**scope_of(db), id=run_id))
    if baseline and baseline.upper() not in ("B0", "B1", "B2", "B3", "P1"):
        raise HTTPException(403, "Provider benchmarks require the budgeted offline operator command")
    runner = EvaluationRunner(db)
    try:
        run = await runner.execute_run(run_id, scope=scope_of(db))
        return {
            "id": str(run.id),
            "status": run.status,
            "results": run.results,
        }
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
