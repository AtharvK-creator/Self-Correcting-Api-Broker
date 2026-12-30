"""Explicitly scoped background maintenance. No default tenant and no HTTP execution."""
import argparse
import asyncio
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, text

from app.database import _get_session_factory
from app.embeddings.pipeline import EmbeddingPipeline
from app.models.application import Environment


async def run(scope, mode, batch=32):
    async with _get_session_factory().begin() as db:
        if not await db.scalar(select(Environment.id).filter_by(
                id=scope["environment_id"], application_id=scope["application_id"])):
            raise ValueError("Invalid application/environment")
        if mode == "status":
            return dict((await db.execute(text("""
                SELECT count(*) AS total, count(*) FILTER (WHERE is_stale) AS stale,
                       count(DISTINCT space_id) FILTER (WHERE NOT is_stale) AS active_spaces,
                       max(generated_at) AS last_generation
                FROM scap_embedding_status WHERE application_id=:application_id AND environment_id=:environment_id
            """), scope)).mappings().one())
        pipeline = EmbeddingPipeline(db, scope)
        if mode == "full":
            return await pipeline.run_full_pipeline()
        return {"embeddings_stored": await pipeline.refresh_stale(batch)}


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["status", "incremental", "full", "worker"])
    parser.add_argument("--application", type=uuid.UUID, required=True)
    parser.add_argument("--environment", type=uuid.UUID, required=True)
    parser.add_argument("--batch", type=int, choices=range(1, 65), default=32)
    args = parser.parse_args()
    scope = dict(application_id=args.application, environment_id=args.environment)
    consolidated = None
    while True:
        now = datetime.now(timezone.utc)
        mode = args.mode
        if mode == "worker":
            mode = "full" if now.hour == 2 and consolidated != now.date() else "incremental"
        try:
            stats = await run(scope, mode, args.batch)
            if mode == "full" and not stats.get("busy"):
                consolidated = now.date()
            print(json.dumps(dict(**scope, mode=mode, **stats), default=str), flush=True)
        except Exception as exc:
            if args.mode != "worker":
                raise
            print(json.dumps(dict(**scope, mode=mode, error=type(exc).__name__), default=str), flush=True)
        if args.mode != "worker":
            break
        await asyncio.sleep(900)


if __name__ == "__main__":
    asyncio.run(main())
