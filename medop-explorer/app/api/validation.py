from __future__ import annotations
from fastapi import APIRouter
from app.db import get_db_pool

router = APIRouter(prefix="/api/validation", tags=["validation"])

@router.get("/gold-sets")
async def list_gold_sets():
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT
              gs.gold_set_id::text AS gold_set_id,
              gs.name,
              gs.vertical,
              gs.description,
              gs.created_at,
              COUNT(*) FILTER (WHERE gi.kind = 'gap_positive') AS n_positive,
              COUNT(*) FILTER (WHERE gi.kind = 'gap_negative') AS n_negative,
              COUNT(DISTINCT gi.duplicate_group_id) FILTER (WHERE gi.kind = 'duplicate_member') AS n_duplicate_groups
            FROM medop.gold_set gs
            LEFT JOIN medop.gold_item gi ON gs.gold_set_id = gi.gold_set_id
            GROUP BY gs.gold_set_id, gs.name, gs.vertical, gs.description, gs.created_at
            ORDER BY gs.created_at DESC
            """
        )
    return [dict(r) for r in rows]

@router.get("/gold-sets/{gold_set_id}/evaluation-runs")
async def list_eval_runs(gold_set_id: str):
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT
              evaluation_run_id::text AS evaluation_run_id,
              gold_set_id::text AS gold_set_id,
              name,
              description,
              git_commit,
              pipeline_versions,
              config_versions,
              metrics,
              artifacts_uri,
              created_at
            FROM medop.evaluation_run
            WHERE gold_set_id = $1::uuid
            ORDER BY created_at DESC
            """,
            gold_set_id,
        )
    return [dict(r) for r in rows]
