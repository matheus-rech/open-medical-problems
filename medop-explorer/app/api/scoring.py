"""API endpoints for the scoring engine (Stage 4)."""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.db import get_db_pool
from app.services.scoring.priority_engine import (
    load_active_config,
    score_all_clusters,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/scoring", tags=["scoring"])


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------

class ScoringRunRequest(BaseModel):
    incremental: bool = True
    config_name: Optional[str] = None


class ScoringRunResponse(BaseModel):
    run_id: str
    clusters_scored: int
    clusters_failed: int
    data_sources_status: dict[str, str]


class ScoringConfigCreate(BaseModel):
    name: str
    description: Optional[str] = None
    weights: dict[str, float] = Field(
        default_factory=lambda: {
            "impact": 0.30, "feasibility": 0.25,
            "uncertainty": 0.25, "neglect": 0.20,
        }
    )
    dimension_weights: dict[str, Any] = Field(default_factory=dict)
    min_thresholds: dict[str, float] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Scoring runs
# ---------------------------------------------------------------------------

@router.post("/runs", response_model=ScoringRunResponse)
async def create_scoring_run(req: ScoringRunRequest) -> ScoringRunResponse:
    """Trigger a scoring run using the active (or named) config."""
    config = await _resolve_config(req.config_name)

    result = await score_all_clusters(config, incremental=req.incremental)

    return ScoringRunResponse(
        run_id=result.run_id,
        clusters_scored=result.clusters_scored,
        clusters_failed=result.clusters_failed,
        data_sources_status=result.data_sources_status,
    )


@router.get("/runs")
async def list_scoring_runs(limit: int = Query(default=20, ge=1, le=100)):
    """List recent scoring runs."""
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT sr.scoring_run_id::text AS run_id, sr.run_type, sr.status,
                   sr.clusters_scored, sr.clusters_failed,
                   sr.started_at, sr.finished_at,
                   sc.name AS config_name
            FROM medop.scoring_run sr
            JOIN medop.scoring_config sc ON sr.scoring_config_id = sc.scoring_config_id
            ORDER BY sr.started_at DESC
            LIMIT $1
            """,
            limit,
        )
    return [dict(r) for r in rows]


@router.get("/runs/{run_id}")
async def get_scoring_run(run_id: str):
    """Get details for a specific scoring run."""
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT sr.*, sc.name AS config_name
            FROM medop.scoring_run sr
            JOIN medop.scoring_config sc ON sr.scoring_config_id = sc.scoring_config_id
            WHERE sr.scoring_run_id = $1::uuid
            """,
            run_id,
        )
    if not row:
        raise HTTPException(status_code=404, detail="Scoring run not found")
    return dict(row)


# ---------------------------------------------------------------------------
# Cluster scores
# ---------------------------------------------------------------------------

@router.get("/clusters/{cluster_id}/score")
async def get_cluster_score(cluster_id: str):
    """Get the latest score for a specific cluster."""
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT cs.*, sc.name AS config_name
            FROM medop.cluster_score cs
            JOIN medop.scoring_config sc ON cs.scoring_config_id = sc.scoring_config_id
            JOIN medop.scoring_run sr ON cs.scoring_run_id = sr.scoring_run_id
            WHERE cs.cluster_id = $1::uuid
              AND sr.status IN ('success', 'partial')
            ORDER BY cs.created_at DESC
            LIMIT 1
            """,
            cluster_id,
        )
    if not row:
        raise HTTPException(status_code=404, detail="No score found for this cluster")
    return dict(row)


@router.get("/leaderboard")
async def get_leaderboard(
    limit: int = Query(default=20, ge=1, le=100),
    min_completeness: float = Query(default=0.0, ge=0.0, le=1.0),
    bucket: Optional[str] = Query(default=None),
):
    """Get top-N clusters by priority score from the latest scoring run."""
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        # Find latest successful run with active config
        run_row = await conn.fetchrow(
            """
            SELECT sr.scoring_run_id::text
            FROM medop.scoring_run sr
            JOIN medop.scoring_config sc ON sr.scoring_config_id = sc.scoring_config_id
            WHERE sc.active = true AND sr.status IN ('success', 'partial')
            ORDER BY sr.finished_at DESC NULLS LAST
            LIMIT 1
            """
        )

        if not run_row:
            return {"run_id": None, "items": []}

        run_id = run_row["scoring_run_id"]

        query = """
            SELECT cs.cluster_id::text, cs.priority_score, cs.priority_percentile,
                   cs.impact_score, cs.feasibility_score,
                   cs.uncertainty_score, cs.neglect_score,
                   cs.score_ci_lower, cs.score_ci_upper, cs.score_stability,
                   cs.data_completeness,
                   pc.canonical_problem_short,
                   pc.fairness_bucket::text AS fairness_bucket,
                   pc.care_phase::text AS care_phase,
                   pc.why_open_tags::text[] AS why_open_tags
            FROM medop.cluster_score cs
            JOIN medop.problem_cluster pc ON cs.cluster_id = pc.cluster_id
            WHERE cs.scoring_run_id = $1::uuid
              AND cs.data_completeness >= $2
        """
        args: list[Any] = [run_id, min_completeness]

        if bucket:
            args.append(bucket)
            query += f" AND pc.fairness_bucket = ${len(args)}::medop.fairness_bucket_enum"

        query += " ORDER BY cs.priority_score DESC LIMIT $" + str(len(args) + 1)
        args.append(limit)

        rows = await conn.fetch(query, *args)

    return {"run_id": run_id, "items": [dict(r) for r in rows]}


# ---------------------------------------------------------------------------
# Scoring configs
# ---------------------------------------------------------------------------

@router.post("/configs")
async def create_scoring_config(req: ScoringConfigCreate):
    """Create a new scoring config (weight profile)."""
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        config_id = await conn.fetchval(
            """
            INSERT INTO medop.scoring_config
                (name, description, weights, dimension_weights, min_thresholds, active)
            VALUES ($1, $2, $3::jsonb, $4::jsonb, $5::jsonb, false)
            RETURNING scoring_config_id::text
            """,
            req.name,
            req.description,
            json.dumps(req.weights),
            json.dumps(req.dimension_weights),
            json.dumps(req.min_thresholds),
        )
    return {"scoring_config_id": config_id, "name": req.name}


@router.get("/configs")
async def list_scoring_configs():
    """List all scoring configs."""
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT scoring_config_id::text, name, description,
                   weights, active, created_at
            FROM medop.scoring_config
            ORDER BY active DESC, created_at DESC
            """
        )
    return [dict(r) for r in rows]


@router.put("/configs/{config_id}/activate")
async def activate_scoring_config(config_id: str):
    """Set a scoring config as the active one (deactivates others)."""
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "UPDATE medop.scoring_config SET active = false WHERE active = true"
            )
            result = await conn.execute(
                "UPDATE medop.scoring_config SET active = true WHERE scoring_config_id = $1::uuid",
                config_id,
            )
            if result == "UPDATE 0":
                raise HTTPException(status_code=404, detail="Config not found")
    return {"activated": config_id}


# ---------------------------------------------------------------------------
# CHNRI panel
# ---------------------------------------------------------------------------

@router.post("/chnri/run")
async def run_chnri_panel(
    cluster_ids: list[str] | None = None,
    limit: int = Query(default=10, ge=1, le=50),
):
    """Run CHNRI proxy expert panel for clusters."""
    from app.services.scoring.chnri_panel import run_panel_batch, run_panel_for_cluster

    if cluster_ids:
        results = await run_panel_batch(cluster_ids)
    else:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT pc.cluster_id::text
                FROM medop.problem_cluster pc
                WHERE NOT EXISTS (
                    SELECT 1 FROM medop.chnri_panel_score cps
                    WHERE cps.cluster_id = pc.cluster_id
                )
                ORDER BY pc.created_at
                LIMIT $1
                """,
                limit,
            )
        ids = [r["cluster_id"] for r in rows]
        results = await run_panel_batch(ids)

    return {
        "panels_completed": len(results),
        "results": [
            {
                "cluster_id": r.cluster_id,
                "rps": r.rps,
                "criteria": r.aggregated_criteria,
                "agreement": r.expert_agreement,
                "personas_completed": len(r.responses),
            }
            for r in results
        ],
    }


@router.get("/chnri/clusters/{cluster_id}")
async def get_chnri_score(cluster_id: str):
    """Get CHNRI panel results for a cluster."""
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        score = await conn.fetchrow(
            """
            SELECT * FROM medop.chnri_panel_score
            WHERE cluster_id = $1::uuid
            ORDER BY created_at DESC
            LIMIT 1
            """,
            cluster_id,
        )
        responses = await conn.fetch(
            """
            SELECT persona, responses, criterion_scores, rps, reasoning
            FROM medop.chnri_panel_response
            WHERE cluster_id = $1::uuid
            ORDER BY created_at DESC
            LIMIT 5
            """,
            cluster_id,
        )

    if not score:
        raise HTTPException(status_code=404, detail="No CHNRI score for this cluster")

    return {
        "aggregated": dict(score),
        "persona_responses": [dict(r) for r in responses],
    }


# ---------------------------------------------------------------------------
# Condition mapping
# ---------------------------------------------------------------------------

@router.post("/conditions/map")
async def map_conditions(
    cluster_ids: list[str] | None = None,
    limit: int = Query(default=20, ge=1, le=100),
):
    """Run LLM condition mapper for clusters without mappings."""
    from app.services.scoring.llm_condition_mapper import (
        map_cluster_conditions,
        map_unmapped_clusters,
    )

    if cluster_ids:
        results = []
        for cid in cluster_ids:
            result = await map_cluster_conditions(cid, force=True)
            results.append({"cluster_id": cid, **result})
        return {"results": results}
    else:
        summary = await map_unmapped_clusters(limit=limit)
        return summary


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _resolve_config(config_name: str | None):
    """Load config by name or fall back to active config."""
    if config_name:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT scoring_config_id::text, name, weights, dimension_weights,
                       min_thresholds, monte_carlo
                FROM medop.scoring_config
                WHERE name = $1
                """,
                config_name,
            )
        if not row:
            raise HTTPException(status_code=404, detail=f"Config '{config_name}' not found")

        from app.services.scoring.priority_engine import ScoringConfig
        from app.config import load_scoring_config as load_yaml
        yaml_cfg = load_yaml()
        mc = row["monte_carlo"] if isinstance(row["monte_carlo"], dict) else {}

        return ScoringConfig(
            config_id=row["scoring_config_id"],
            name=row["name"],
            weights=row["weights"] if isinstance(row["weights"], dict) else {},
            dimension_weights=row["dimension_weights"] if isinstance(row["dimension_weights"], dict) else {},
            min_thresholds=row["min_thresholds"] if isinstance(row["min_thresholds"], dict) else {},
            mc_simulations=mc.get("n_simulations", 1000),
            mc_noise_std=mc.get("weight_noise_std", 0.05),
            mc_ci_percentiles=mc.get("ci_percentiles", [5, 95]),
            cache_ttl_days=yaml_cfg.get("cache_ttl_days", {}),
        )

    config = await load_active_config()
    if not config:
        raise HTTPException(
            status_code=400,
            detail="No active scoring config. Create one first via POST /api/scoring/configs",
        )
    return config
