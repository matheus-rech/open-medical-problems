"""CLI script: cluster extracted problem instances into problem_clusters.

Usage:
    python -m app.scripts.cluster_instances --threshold 0.70
    python -m app.scripts.cluster_instances --recluster-all
"""
from __future__ import annotations

import argparse
import asyncio
import logging

from dotenv import load_dotenv

load_dotenv()

from app.db import create_pool
from app.services.clusterer import cluster_unassigned_instances


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Cluster problem instances")
    parser.add_argument(
        "--threshold", "-t", type=float, default=0.70,
        help="Cosine similarity threshold for cluster assignment (default: 0.70)",
    )
    parser.add_argument(
        "--recluster-all", action="store_true",
        help="Clear memberships and recluster all instances",
    )
    args = parser.parse_args()

    await create_pool()

    result = await cluster_unassigned_instances(
        similarity_threshold=args.threshold,
        recluster_all=args.recluster_all,
    )

    print(f"\nClustering complete:")
    for k, v in result.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    asyncio.run(main())
