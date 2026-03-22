"""Priority engine: orchestrate data enrichment, dimension scoring, and Monte Carlo sensitivity.

This is Stage 4 of the medop-explorer pipeline. It takes clustered problem
clusters from Stage 3 and produces ranked priority scores grounded in the
CHNRI framework (WHO research priority-setting methodology).

Composite formula:
  Priority = w_I * Impact + w_F * Feasibility + w_U * Uncertainty + w_N * Neglect

Each dimension is computed from external API data (WHO GHO, ClinicalTrials.gov,
OpenAlex, Semantic Scholar, NIH Reporter) with graceful degradation when
sources are unavailable.

Monte Carlo sensitivity analysis perturbs weights to produce credible intervals
and ranking stability metrics.
"""
from __future__ import annotations

import json
import logging
import os
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from app.db import get_db_pool
from app.services.scoring.condition_mapper import (
    ConditionContext,
    resolve_cluster_conditions,
)
from app.services.scoring.impact_scorer import compute_impact_score
from app.services.scoring.feasibility_scorer import compute_feasibility_score
from app.services.scoring.uncertainty_scorer import compute_uncertainty_score
from app.services.scoring.neglect_scorer import compute_neglect_score

logger = logging.getLogger(__name__)


@dataclass
class ScoringConfig:
    """Loaded scoring configuration."""

    config_id: str
    name: str
    weights: dict[str, float] = field(default_factory=dict)
    dimension_weights: dict[str, dict[str, float]] = field(default_factory=dict)
    min_thresholds: dict[str, float] = field(default_factory=dict)
    mc_simulations: int = 1000
    mc_noise_std: float = 0.05
    mc_ci_percentiles: list[float] = field(default_factory=lambda: [5.0, 95.0])
    cache_ttl_days: dict[str, int] = field(default_factory=dict)


@dataclass
class ClusterScoreResult:
    """Result of scoring a single cluster."""

    cluster_id: str
    impact_score: float = 0.0
    feasibility_score: float = 0.0
    uncertainty_score: float = 0.0
    neglect_score: float = 0.0
    priority_score: float = 0.0
    score_ci_lower: float | None = None
    score_ci_upper: float | None = None
    score_stability: float | None = None
    dimension_details: dict[str, Any] = field(default_factory=dict)
    data_completeness: float = 0.0


@dataclass
class ScoringRunResult:
    """Result of a full scoring run."""

    run_id: str
    clusters_scored: int = 0
    clusters_failed: int = 0
    data_sources_status: dict[str, str] = field(default_factory=dict)


def _parse_jsonb(val: Any) -> dict:
    """Parse a jsonb value that asyncpg may return as str or dict."""
    if isinstance(val, dict):
        return val
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            if isinstance(parsed, dict):
                return parsed
        except (json.JSONDecodeError, TypeError):
            pass
    return {}


async def load_active_config() -> ScoringConfig | None:
    """Load the currently active scoring config from the database."""
    pool = await get_db_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT scoring_config_id::text, name, weights, dimension_weights,
                   min_thresholds, monte_carlo
            FROM medop.scoring_config
            WHERE active = true
            LIMIT 1
            """
        )

    if not row:
        return None

    weights = _parse_jsonb(row["weights"])
    dimension_weights = _parse_jsonb(row["dimension_weights"])
    min_thresholds = _parse_jsonb(row["min_thresholds"])
    mc = _parse_jsonb(row["monte_carlo"])

    from app.config import load_scoring_config as load_yaml_config
    yaml_cfg = load_yaml_config()
    cache_ttl = yaml_cfg.get("cache_ttl_days", {})

    return ScoringConfig(
        config_id=row["scoring_config_id"],
        name=row["name"],
        weights=weights,
        dimension_weights=dimension_weights,
        min_thresholds=min_thresholds,
        mc_simulations=mc.get("n_simulations", 1000),
        mc_noise_std=mc.get("weight_noise_std", 0.05),
        mc_ci_percentiles=mc.get("ci_percentiles", [5, 95]),
        cache_ttl_days=cache_ttl,
    )


async def score_cluster(
    cluster_id: str,
    config: ScoringConfig,
) -> ClusterScoreResult:
    """Score a single cluster: enrich -> compute dimensions -> composite -> MC sensitivity."""
    result = ClusterScoreResult(cluster_id=cluster_id)

    # 1. Resolve condition context (MeSH -> GBD mapping)
    condition_ctx = await resolve_cluster_conditions(cluster_id)

    # 2. Load cluster data
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        cluster_row = await conn.fetchrow(
            """
            SELECT canonical_problem_text, why_open_tags::text[] AS why_open_tags,
                   extraction_confidence, mesh_ids, fairness_bucket::text AS fairness_bucket
            FROM medop.problem_cluster
            WHERE cluster_id = $1::uuid
            """,
            cluster_id,
        )

    if not cluster_row:
        return result

    cluster = dict(cluster_row)

    # 3. Fetch/load cached external data
    who_data, trial_data, openalex_data, semantic_data, nih_data = (
        await _fetch_enrichment_data(cluster_id, cluster, condition_ctx, config)
    )

    # Track data completeness
    sources = {
        "who_gho": who_data,
        "clinicaltrials": trial_data,
        "openalex": openalex_data,
        "semantic_scholar": semantic_data,
        "nih_reporter": nih_data,
    }
    available = sum(1 for v in sources.values() if v is not None)
    result.data_completeness = available / len(sources)

    # 4. Compute dimension scores
    condition_dict = {
        "daly_global": condition_ctx.daly_global,
        "prevalence_global": condition_ctx.prevalence_global,
    }

    impact, impact_details = compute_impact_score(
        condition_dict,
        who_data,
        openalex_data,
        semantic_data,
        config.dimension_weights.get("impact", {}),
    )

    feasibility, feasibility_details = compute_feasibility_score(
        trial_data,
        openalex_data,
        config.dimension_weights.get("feasibility", {}),
    )

    uncertainty, uncertainty_details = compute_uncertainty_score(
        cluster,
        openalex_data,
        config.dimension_weights.get("uncertainty", {}),
    )

    neglect, neglect_details = compute_neglect_score(
        condition_dict,
        trial_data,
        nih_data,
        openalex_data,
        config.dimension_weights.get("neglect", {}),
    )

    result.impact_score = impact
    result.feasibility_score = feasibility
    result.uncertainty_score = uncertainty
    result.neglect_score = neglect

    # 5. Check minimum thresholds (CHNRI-style disqualification)
    dimensions = {
        "impact": impact,
        "feasibility": feasibility,
        "uncertainty": uncertainty,
        "neglect": neglect,
    }
    for dim_name, threshold in config.min_thresholds.items():
        if dim_name in dimensions and dimensions[dim_name] < threshold:
            result.priority_score = 0.0
            result.dimension_details = {
                "impact": impact_details,
                "feasibility": feasibility_details,
                "uncertainty": uncertainty_details,
                "neglect": neglect_details,
                "disqualified_by": dim_name,
                "threshold": threshold,
                "actual": dimensions[dim_name],
            }
            return result

    # 6. Compute composite score
    w = config.weights
    result.priority_score = (
        w.get("impact", 0.30) * impact
        + w.get("feasibility", 0.25) * feasibility
        + w.get("uncertainty", 0.25) * uncertainty
        + w.get("neglect", 0.20) * neglect
    )

    # 7. Monte Carlo sensitivity analysis
    mc_result = monte_carlo_sensitivity(dimensions, config)
    result.score_ci_lower = mc_result["ci_lower"]
    result.score_ci_upper = mc_result["ci_upper"]
    result.score_stability = mc_result["stability"]

    result.dimension_details = {
        "impact": impact_details,
        "feasibility": feasibility_details,
        "uncertainty": uncertainty_details,
        "neglect": neglect_details,
        "monte_carlo": {
            "n_simulations": config.mc_simulations,
            "ci_lower": mc_result["ci_lower"],
            "ci_upper": mc_result["ci_upper"],
            "stability": mc_result["stability"],
        },
    }

    return result


def monte_carlo_sensitivity(
    dimensions: dict[str, float],
    config: ScoringConfig,
) -> dict[str, float | None]:
    """Perturb weights and recompute composite to get CI and stability.

    Returns ``{"ci_lower": float, "ci_upper": float, "stability": float}``.
    Stability = fraction of simulations where this problem stays in
    the same relative position (within 20% of its nominal score).
    """
    n = int(os.getenv("SCORING_MC_SIMULATIONS", str(config.mc_simulations)))
    noise_std = config.mc_noise_std
    base_weights = config.weights

    if n <= 0 or not base_weights:
        return {"ci_lower": None, "ci_upper": None, "stability": None}

    # Compute nominal score
    nominal = sum(
        base_weights.get(dim, 0.0) * val
        for dim, val in dimensions.items()
    )

    scores: list[float] = []
    stable_count = 0
    stability_band = 0.20  # within 20% of nominal

    for _ in range(n):
        # Perturb weights with Gaussian noise, then renormalize
        perturbed: dict[str, float] = {}
        for dim in ["impact", "feasibility", "uncertainty", "neglect"]:
            base = base_weights.get(dim, 0.25)
            noisy = max(0.01, base + random.gauss(0, noise_std))
            perturbed[dim] = noisy

        total_w = sum(perturbed.values())
        for dim in perturbed:
            perturbed[dim] /= total_w

        score = sum(
            perturbed.get(dim, 0.0) * dimensions.get(dim, 0.0)
            for dim in perturbed
        )
        scores.append(score)

        # Check stability
        if nominal > 0 and abs(score - nominal) / nominal <= stability_band:
            stable_count += 1

    scores.sort()
    lower_idx = max(0, int(n * (config.mc_ci_percentiles[0] / 100.0)) - 1)
    upper_idx = min(n - 1, int(n * (config.mc_ci_percentiles[1] / 100.0)))

    return {
        "ci_lower": scores[lower_idx],
        "ci_upper": scores[upper_idx],
        "stability": stable_count / n if n > 0 else None,
    }


async def score_all_clusters(
    config: ScoringConfig,
    incremental: bool = True,
) -> ScoringRunResult:
    """Score all clusters (or only unscored ones if incremental).

    Creates a scoring_run record, scores each cluster, computes
    percentile ranks, and persists results.
    """
    pool = await get_db_pool()

    # 1. Create scoring run
    async with pool.acquire() as conn:
        run_id = await conn.fetchval(
            """
            INSERT INTO medop.scoring_run
                (scoring_config_id, run_type, pipeline_version, status)
            VALUES ($1::uuid, $2, 'v1', 'running')
            RETURNING scoring_run_id::text
            """,
            config.config_id,
            "incremental" if incremental else "full",
        )

    result = ScoringRunResult(run_id=run_id)
    data_sources_status: dict[str, str] = {}

    try:
        # 2. Get clusters to score
        async with pool.acquire() as conn:
            if incremental:
                rows = await conn.fetch(
                    """
                    SELECT pc.cluster_id::text
                    FROM medop.problem_cluster pc
                    WHERE NOT EXISTS (
                        SELECT 1 FROM medop.cluster_score cs
                        JOIN medop.scoring_run sr ON cs.scoring_run_id = sr.scoring_run_id
                        WHERE cs.cluster_id = pc.cluster_id
                          AND sr.status IN ('success', 'partial')
                    )
                    ORDER BY pc.created_at
                    """
                )
            else:
                rows = await conn.fetch(
                    "SELECT cluster_id::text FROM medop.problem_cluster ORDER BY created_at"
                )

        # 3. Score each cluster
        all_scores: list[ClusterScoreResult] = []

        for row in rows:
            cid = row["cluster_id"]
            try:
                score_result = await score_cluster(cid, config)
                all_scores.append(score_result)
                result.clusters_scored += 1
            except Exception:
                logger.warning("Failed to score cluster %s", cid, exc_info=True)
                result.clusters_failed += 1

        # 4. Compute percentile ranks
        if all_scores:
            sorted_scores = sorted(all_scores, key=lambda s: s.priority_score)
            n = len(sorted_scores)
            for i, s in enumerate(sorted_scores):
                s.priority_score  # already set
                # Percentile = fraction of scores below this one
                percentile = (i / n) * 100.0 if n > 1 else 50.0
                # Store as a lookup
                _percentiles = {ss.cluster_id: (idx / n * 100.0 if n > 1 else 50.0) for idx, ss in enumerate(sorted_scores)}

        # 5. Persist scores
        async with pool.acquire() as conn:
            for s in all_scores:
                percentile = None
                if all_scores:
                    sorted_by_score = sorted(all_scores, key=lambda x: x.priority_score)
                    rank = next(
                        (i for i, x in enumerate(sorted_by_score) if x.cluster_id == s.cluster_id),
                        0,
                    )
                    percentile = (rank / len(all_scores)) * 100.0 if len(all_scores) > 1 else 50.0

                await conn.execute(
                    """
                    INSERT INTO medop.cluster_score
                        (scoring_run_id, cluster_id, scoring_config_id,
                         impact_score, feasibility_score, uncertainty_score, neglect_score,
                         priority_score, priority_percentile,
                         score_ci_lower, score_ci_upper, score_stability,
                         dimension_details, data_completeness)
                    VALUES ($1::uuid, $2::uuid, $3::uuid,
                            $4, $5, $6, $7,
                            $8, $9,
                            $10, $11, $12,
                            $13::jsonb, $14)
                    """,
                    run_id,
                    s.cluster_id,
                    config.config_id,
                    s.impact_score,
                    s.feasibility_score,
                    s.uncertainty_score,
                    s.neglect_score,
                    s.priority_score,
                    percentile,
                    s.score_ci_lower,
                    s.score_ci_upper,
                    s.score_stability,
                    json.dumps(s.dimension_details),
                    s.data_completeness,
                )

        # 6. Finalize run
        status = "success" if result.clusters_failed == 0 else "partial"
        async with pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE medop.scoring_run
                SET status = $2, finished_at = NOW(),
                    clusters_scored = $3, clusters_failed = $4,
                    data_sources_status = $5::jsonb
                WHERE scoring_run_id = $1::uuid
                """,
                run_id,
                status,
                result.clusters_scored,
                result.clusters_failed,
                json.dumps(data_sources_status),
            )

        result.data_sources_status = data_sources_status
        return result

    except Exception as e:
        logger.exception("Scoring run %s failed", run_id)
        async with pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE medop.scoring_run
                SET status = 'failed', finished_at = NOW(), notes = $2
                WHERE scoring_run_id = $1::uuid
                """,
                run_id,
                str(e),
            )
        raise


async def _fetch_enrichment_data(
    cluster_id: str,
    cluster: dict[str, Any],
    condition_ctx: ConditionContext,
    config: ScoringConfig,
) -> tuple[
    dict[str, Any] | None,
    dict[str, Any] | None,
    dict[str, Any] | None,
    dict[str, Any] | None,
    dict[str, Any] | None,
]:
    """Fetch data from all external sources, using cache when available.

    Returns: (who_data, trial_data, openalex_data, semantic_data, nih_data)
    """
    pool = await get_db_pool()
    query_text = cluster.get("canonical_problem_text", "")
    ct_condition = (
        condition_ctx.ct_gov_conditions[0]
        if condition_ctx.ct_gov_conditions
        else query_text[:100]
    )

    # Check cache first
    cached = await _load_cached_data(cluster_id)

    who_data = cached.get("who_gho")
    trial_data = cached.get("clinicaltrials")
    openalex_data = cached.get("openalex")
    semantic_data = cached.get("semantic_scholar")
    nih_data = cached.get("nih_reporter")

    # Fetch missing data from APIs
    if who_data is None and condition_ctx.gbd_cause_names:
        try:
            from app.services.scoring.data_sources.who_gho_client import WHOGHOClient
            async with WHOGHOClient() as client:
                who_data = await client.get_burden_for_condition(
                    condition_ctx.gbd_cause_names[0]
                )
            await _cache_data(cluster_id, "who_gho", who_data, config)
        except Exception:
            logger.debug("WHO GHO fetch failed for cluster %s", cluster_id, exc_info=True)

    if trial_data is None:
        try:
            from app.services.scoring.data_sources.clinicaltrials_client import ClinicalTrialsClient
            async with ClinicalTrialsClient() as client:
                trial_data = await client.get_trial_landscape(ct_condition)
            await _cache_data(cluster_id, "clinicaltrials", trial_data, config)
        except Exception:
            logger.debug("ClinicalTrials fetch failed for cluster %s", cluster_id, exc_info=True)

    if openalex_data is None:
        try:
            from app.services.scoring.data_sources.openalex_client import OpenAlexClient
            async with OpenAlexClient() as client:
                openalex_data = await client.get_bibliometric_profile(query_text[:200])
            await _cache_data(cluster_id, "openalex", openalex_data, config)
        except Exception:
            logger.debug("OpenAlex fetch failed for cluster %s", cluster_id, exc_info=True)

    if semantic_data is None:
        try:
            from app.services.scoring.data_sources.semantic_scholar_client import SemanticScholarClient
            async with SemanticScholarClient() as client:
                semantic_data = await client.get_citation_profile(query_text[:200])
            await _cache_data(cluster_id, "semantic_scholar", semantic_data, config)
        except Exception:
            logger.debug("Semantic Scholar fetch failed for cluster %s", cluster_id, exc_info=True)

    if nih_data is None:
        try:
            from app.services.scoring.data_sources.nih_reporter_client import NIHReporterClient
            async with NIHReporterClient() as client:
                nih_data = await client.get_funding_profile(query_text[:200])
            await _cache_data(cluster_id, "nih_reporter", nih_data, config)
        except Exception:
            logger.debug("NIH Reporter fetch failed for cluster %s", cluster_id, exc_info=True)

    return who_data, trial_data, openalex_data, semantic_data, nih_data


async def _load_cached_data(cluster_id: str) -> dict[str, dict[str, Any] | None]:
    """Load non-expired cached data for a cluster."""
    pool = await get_db_pool()
    result: dict[str, dict[str, Any] | None] = {}

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT data_source, response_data, status
            FROM medop.score_data_cache
            WHERE cluster_id = $1::uuid
              AND status = 'ok'
              AND (expires_at IS NULL OR expires_at > NOW())
            """,
            cluster_id,
        )

    for r in rows:
        data = r["response_data"]
        if isinstance(data, dict) and data:
            result[r["data_source"]] = data

    return result


async def _cache_data(
    cluster_id: str,
    data_source: str,
    data: dict[str, Any] | None,
    config: ScoringConfig,
) -> None:
    """Cache API response data with TTL."""
    pool = await get_db_pool()
    ttl_days = config.cache_ttl_days.get(data_source, 30)
    expires_at = datetime.now(timezone.utc) + timedelta(days=ttl_days)
    status = "ok" if data else "empty"

    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO medop.score_data_cache
                (cluster_id, data_source, response_data, fetched_at, expires_at, status)
            VALUES ($1::uuid, $2, $3::jsonb, NOW(), $4, $5)
            ON CONFLICT (cluster_id, data_source)
            DO UPDATE SET
                response_data = EXCLUDED.response_data,
                fetched_at = NOW(),
                expires_at = EXCLUDED.expires_at,
                status = EXCLUDED.status
            """,
            cluster_id,
            data_source,
            json.dumps(data or {}),
            expires_at,
            status,
        )
