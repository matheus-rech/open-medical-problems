from __future__ import annotations
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.db import get_db_pool
from app.services.bucket_router import BucketRouter

router = APIRouter(prefix="/api/router", tags=["router"])

class RouteRequest(BaseModel):
    text: str
    mesh_ids: List[str] = []

@router.post("/route")
async def route_text(req: RouteRequest) -> Dict[str, Any]:
    br = BucketRouter()
    return br.route(req.text, req.mesh_ids)

@router.post("/clusters/{cluster_id}/route")
async def route_cluster(
    cluster_id: str,
    apply: bool = Query(default=False, description="If true, update problem_cluster.fairness_bucket to the routed bucket"),
) -> Dict[str, Any]:
    pool = await get_db_pool()
    br = BucketRouter()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT canonical_problem_text, mesh_ids, fairness_bucket::text AS current_bucket
            FROM medop.problem_cluster
            WHERE cluster_id = $1::uuid
            """,
            cluster_id,
        )
        if not row:
            raise HTTPException(status_code=404, detail="cluster_id not found")

        routed = br.route(row["canonical_problem_text"], row["mesh_ids"] or [])
        bucket = routed["bucket"]

        # persist routing explanation
        await conn.execute(
            """
            INSERT INTO medop.bucket_routing_explanation
              (cluster_id, router_version, bucket_selected, override_applied, override_reason,
               matched_keywords, matched_mesh_ids, scores_by_bucket, debug)
            VALUES
              ($1::uuid, $2, $3::medop.fairness_bucket_enum, $4, $5,
               $6::text[], $7::text[], $8::jsonb, $9::jsonb)
            """,
            cluster_id,
            routed.get("router_version", "v1"),
            bucket,
            bool(routed.get("override_applied", False)),
            routed.get("override_reason"),
            routed.get("matched_keywords", []) or [],
            routed.get("matched_mesh_ids", []) or [],
            routed.get("scores", {}) or {},
            {"reason": routed.get("reason")},
        )

        updated = False
        if apply and bucket != row["current_bucket"]:
            await conn.execute(
                """
                UPDATE medop.problem_cluster
                SET fairness_bucket = $2::medop.fairness_bucket_enum
                WHERE cluster_id = $1::uuid
                """,
                cluster_id,
                bucket,
            )
            updated = True

    return {
        "cluster_id": cluster_id,
        "current_bucket": row["current_bucket"],
        "routed": routed,
        "applied": apply,
        "updated_cluster_bucket": updated,
    }
