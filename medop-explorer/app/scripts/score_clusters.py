"""CLI: Score problem clusters using the CHNRI-aligned priority engine.

Usage:
  python -m app.scripts.score_clusters                    # incremental, active config
  python -m app.scripts.score_clusters --full             # rescore all
  python -m app.scripts.score_clusters --config equity    # use named config
  python -m app.scripts.score_clusters --dry-run          # show what would be scored
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from app.db import create_pool, get_db_pool

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


async def main(args: argparse.Namespace) -> None:
    await create_pool()

    from app.services.scoring.priority_engine import (
        load_active_config,
        score_all_clusters,
        ScoringConfig,
    )

    # Resolve config
    config: ScoringConfig | None = None
    if args.config:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT scoring_config_id::text, name, weights, dimension_weights,
                       min_thresholds, monte_carlo
                FROM medop.scoring_config
                WHERE name = $1
                """,
                args.config,
            )
        if not row:
            logger.error("Config '%s' not found", args.config)
            sys.exit(1)

        from app.config import load_scoring_config as load_yaml
        yaml_cfg = load_yaml()
        mc = row["monte_carlo"] if isinstance(row["monte_carlo"], dict) else {}

        config = ScoringConfig(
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
    else:
        config = await load_active_config()
        if not config:
            logger.error("No active scoring config found. Create one first.")
            sys.exit(1)

    incremental = not args.full

    logger.info(
        "Scoring clusters: config=%s, mode=%s",
        config.name,
        "full" if args.full else "incremental",
    )

    if args.dry_run:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            if incremental:
                count = await conn.fetchval(
                    """
                    SELECT COUNT(*)
                    FROM medop.problem_cluster pc
                    WHERE NOT EXISTS (
                        SELECT 1 FROM medop.cluster_score cs
                        JOIN medop.scoring_run sr ON cs.scoring_run_id = sr.scoring_run_id
                        WHERE cs.cluster_id = pc.cluster_id
                          AND sr.status IN ('success', 'partial')
                    )
                    """
                )
            else:
                count = await conn.fetchval("SELECT COUNT(*) FROM medop.problem_cluster")
        logger.info("Dry run: would score %d clusters", count)
        return

    result = await score_all_clusters(config, incremental=incremental)

    logger.info(
        "Scoring complete: run_id=%s, scored=%d, failed=%d",
        result.run_id,
        result.clusters_scored,
        result.clusters_failed,
    )

    # Close pool
    pool = await get_db_pool()
    await pool.close()


def cli() -> None:
    parser = argparse.ArgumentParser(description="Score problem clusters")
    parser.add_argument("--full", action="store_true", help="Rescore all clusters")
    parser.add_argument("--config", type=str, help="Named config to use (default: active)")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be scored")
    args = parser.parse_args()
    asyncio.run(main(args))


if __name__ == "__main__":
    cli()
