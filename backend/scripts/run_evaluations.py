"""
Script to run the full evaluation suite across all baselines (B0, B1, B2, B3, P1).

Executes the scenario lab, persists EvaluationRun records, and prints the measured metrics.
"""

import asyncio
import uuid
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.database import Base
from app.models import *  # ensure all models are registered
from app.models.recovery import EvaluationRun
from app.evaluation.runner import EvaluationRunner

BASELINES = ["B0", "B1", "B2", "B3", "P1"]

async def main():
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with async_session() as db:
        runner = EvaluationRunner(db)
        eval_results = {}

        print("=" * 80)
        print("RUNNING EVALUATION SUITE FOR BASELINES B0, B1, B2, B3, P1")
        print("=" * 80)

        for b in BASELINES:
            run = EvaluationRun(
                name=f"Offline simulation {b}",
                baseline=b,
                scenario_set="scenario_lab_v1",
            )
            db.add(run)
            await db.flush()
            await db.refresh(run)

            completed_run = await runner.execute_run(run.id)
            eval_results[b] = completed_run.results["summary"]
            print("Offline simulation", b, eval_results[b])

        await db.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
