from __future__ import annotations
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.config import load_scheduler_config
from app.db import get_db_pool

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/scheduler", tags=["scheduler"])

FAIRNESS_BUCKETS = [f"F{i}" for i in range(1, 10)] + ["F10"]

class SchedulerRunRequest(BaseModel):
    run_type: str = "daily"
    scheduler_version: str = "v1"
    config_override: Dict[str, Any] = Field(default_factory=dict)

class BucketStat(BaseModel):
    bucket: str
    backlog: int
    allocated: int
    selected: int

class SchedulerRunResponse(BaseModel):
    run_id: str
    enqueued: int
    budget: int
    q_min: int
    alpha: float
    sla_days: int
    bucket_stats: List[BucketStat]

@router.post("/runs", response_model=SchedulerRunResponse)
async def create_scheduler_run(req: SchedulerRunRequest) -> SchedulerRunResponse:
    pool = await get_db_pool()

    base_config = load_scheduler_config()
    config = {**(base_config or {}), **(req.config_override or {})}

    run_id: Optional[str] = None

    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                r = await conn.fetchrow(
                    """
                    INSERT INTO medop.scheduler_run (run_type, scheduler_version, config_snapshot, status)
                    VALUES ($1, $2, $3::jsonb, 'running')
                    RETURNING run_id::text
                    """,
                    req.run_type,
                    req.scheduler_version,
                    config,
                )
                run_id = r["run_id"]

                total_budget = int(config.get("daily_budget", 40))
                q_min = int(config.get("q_min", 1))
                alpha = float(config.get("alpha", 0.7))
                sla_days = int(config.get("sla_days", 7))

                if total_budget < 0:
                    raise HTTPException(status_code=400, detail="daily_budget must be >= 0")
                if q_min < 0:
                    raise HTTPException(status_code=400, detail="q_min must be >= 0")
                if not (0.0 <= alpha <= 1.0):
                    raise HTTPException(status_code=400, detail="alpha must be in [0, 1]")
                if sla_days < 0:
                    raise HTTPException(status_code=400, detail="sla_days must be >= 0")

                # backlog per bucket
                rows = await conn.fetch(
                    """
                    SELECT fairness_bucket::text as b, count(*) as c
                    FROM medop.problem_cluster
                    WHERE review_state IN ('draft_auto','needs_review')
                    GROUP BY b
                    """
                )
                backlog = {row["b"]: int(row["c"]) for row in rows}

                stats = [{"bucket": b, "backlog": backlog.get(b, 0), "alloc": 0} for b in FAIRNESS_BUCKETS]
                remaining = total_budget

                # 1) Minimums
                for s in stats:
                    if remaining <= 0:
                        break
                    if s["backlog"] > 0:
                        take = min(q_min, s["backlog"], remaining)
                        s["alloc"] += take
                        remaining -= take

                # 2) Weighted distribution
                if remaining > 0:
                    candidates = [s for s in stats if s["backlog"] > s["alloc"]]
                    if candidates:
                        total_w = sum((s["backlog"] ** alpha) for s in candidates)
                        if total_w > 0:
                            distributable = remaining
                            for s in candidates:
                                if remaining <= 0:
                                    break
                                share = int(distributable * ((s["backlog"] ** alpha) / total_w))
                                if share <= 0:
                                    continue
                                cap = s["backlog"] - s["alloc"]
                                take = min(share, cap, remaining)
                                s["alloc"] += take
                                remaining -= take

                # 3) Greedy dust (ensures 100% budget utilization if capacity exists)
                if remaining > 0:
                    candidates = sorted(
                        [s for s in stats if s["backlog"] > s["alloc"]],
                        key=lambda x: x["backlog"] - x["alloc"],
                        reverse=True,
                    )
                    for s in candidates:
                        if remaining <= 0:
                            break
                        cap = s["backlog"] - s["alloc"]
                        take = min(cap, remaining)
                        s["alloc"] += take
                        remaining -= take

                # 4) Enqueue
                enqueued_count = 0
                bucket_stats_out: List[BucketStat] = []

                for s in stats:
                    if s["alloc"] <= 0:
                        bucket_stats_out.append(BucketStat(bucket=s["bucket"], backlog=s["backlog"], allocated=0, selected=0))
                        continue

                    await conn.execute(
                        """
                        INSERT INTO medop.scheduler_bucket_stat
                          (run_id, fairness_bucket, backlog_count, allocated_quota, selected_count, q_min, alpha, details)
                        VALUES ($1::uuid, $2::medop.fairness_bucket_enum, $3, $4, 0, $5, $6, '{}'::jsonb)
                        """,
                        run_id,
                        s["bucket"],
                        s["backlog"],
                        s["alloc"],
                        q_min,
                        alpha,
                    )

                    clusters = await conn.fetch(
                        """
                        SELECT cluster_id, extraction_confidence, created_at
                        FROM medop.problem_cluster
                        WHERE fairness_bucket = $1::medop.fairness_bucket_enum
                          AND review_state IN ('draft_auto','needs_review')
                          AND NOT EXISTS (
                            SELECT 1 FROM medop.review_queue_item
                            WHERE cluster_id = problem_cluster.cluster_id
                              AND queue_state IN ('queued','assigned')
                          )
                        ORDER BY created_at ASC
                        LIMIT $2
                        """,
                        s["bucket"],
                        s["alloc"],
                    )

                    due = datetime.now(timezone.utc) + timedelta(days=sla_days)

                    for c in clusters:
                        age_days = (datetime.now(timezone.utc) - c["created_at"]).days
                        prio = float(c["extraction_confidence"]) + (0.1 * age_days)

                        await conn.execute(
                            """
                            INSERT INTO medop.review_queue_item
                              (run_id, cluster_id, fairness_bucket, priority_score, due_at, reason)
                            VALUES
                              ($1::uuid, $2::uuid, $3::medop.fairness_bucket_enum, $4, $5, $6)
                            """,
                            run_id,
                            c["cluster_id"],
                            s["bucket"],
                            prio,
                            due,
                            f"Scheduled by run {run_id}",
                        )
                        enqueued_count += 1

                    await conn.execute(
                        """
                        UPDATE medop.scheduler_bucket_stat
                        SET selected_count = $1
                        WHERE run_id = $2::uuid AND fairness_bucket = $3::medop.fairness_bucket_enum
                        """,
                        len(clusters),
                        run_id,
                        s["bucket"],
                    )

                    bucket_stats_out.append(
                        BucketStat(bucket=s["bucket"], backlog=s["backlog"], allocated=s["alloc"], selected=len(clusters))
                    )

                await conn.execute(
                    "UPDATE medop.scheduler_run SET status='success', finished_at=NOW() WHERE run_id=$1::uuid",
                    run_id,
                )

                return SchedulerRunResponse(
                    run_id=run_id,
                    enqueued=enqueued_count,
                    budget=total_budget,
                    q_min=q_min,
                    alpha=alpha,
                    sla_days=sla_days,
                    bucket_stats=bucket_stats_out,
                )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Scheduler run failed")
        if run_id:
            async with pool.acquire() as conn:
                await conn.execute(
                    "UPDATE medop.scheduler_run SET status='failed', notes=$2, finished_at=NOW() WHERE run_id=$1::uuid",
                    run_id,
                    str(e),
                )
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/queue")
async def get_queue(limit: int = 100):
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM medop.v_current_queue ORDER BY priority_score DESC LIMIT $1", limit)
    return [dict(r) for r in rows]

@router.get("/backlog")
async def get_bucket_backlog():
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM medop.v_bucket_backlog ORDER BY fairness_bucket")
    return [dict(r) for r in rows]

@router.get("/sla-breaches")
async def get_sla_breaches():
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM medop.v_sla_breaches ORDER BY due_at ASC")
    return [dict(r) for r in rows]

@router.get("/reviewer-workload")
async def get_reviewer_workload():
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM medop.v_reviewer_workload ORDER BY active_assignments DESC")
    return [dict(r) for r in rows]
