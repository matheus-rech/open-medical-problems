"""Threshold-based greedy clustering with incremental assignment.

Each unassigned ``open_problem_instance`` is either matched to an existing
``problem_cluster`` (if cosine similarity >= threshold) or spawns a new cluster.
After assignment, clusters are routed through the BucketRouter for fairness
bucket assignment.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

from app.db import get_db_pool
from app.services.canonical_text import generate_canonical, _cosine_sim
from app.services.bucket_router import BucketRouter

logger = logging.getLogger(__name__)


async def cluster_unassigned_instances(
    similarity_threshold: float = 0.70,
    recluster_all: bool = False,
) -> dict[str, Any]:
    """Cluster unassigned problem instances into problem_clusters.

    Returns: ``{"instances_processed": N, "clusters_created": M, "clusters_updated": K}``
    """
    pool = await get_db_pool()

    async with pool.acquire() as conn:
        # 1. Fetch unassigned instances
        if recluster_all:
            instances = await conn.fetch(
                """
                SELECT i.instance_id::text, i.extracted_statement,
                       i.pico, i.why_open_tags::text[] AS why_open_tags,
                       i.extraction_confidence, i.work_id::text
                FROM medop.open_problem_instance i
                ORDER BY i.created_at
                """
            )
            # Clear existing cluster memberships if reclustering
            await conn.execute("DELETE FROM medop.cluster_member")
        else:
            instances = await conn.fetch(
                """
                SELECT i.instance_id::text, i.extracted_statement,
                       i.pico, i.why_open_tags::text[] AS why_open_tags,
                       i.extraction_confidence, i.work_id::text
                FROM medop.open_problem_instance i
                WHERE NOT EXISTS (
                    SELECT 1 FROM medop.cluster_member cm
                    WHERE cm.instance_id = i.instance_id
                )
                ORDER BY i.created_at
                """
            )

    if not instances:
        return {"instances_processed": 0, "clusters_created": 0, "clusters_updated": 0}

    # 2. Compute embeddings for instances (best-effort)
    instance_embeddings = await _compute_instance_embeddings(
        [r["extracted_statement"] for r in instances]
    )

    # 3. Load existing cluster centroids
    existing_clusters = await _load_cluster_centroids()

    # 4. Greedy assignment
    clusters_created = 0
    clusters_updated = 0
    router = BucketRouter()

    async with pool.acquire() as conn:
        for idx, inst in enumerate(instances):
            inst_embedding = instance_embeddings[idx] if instance_embeddings else None

            best_cluster_id = None
            best_sim = -1.0

            # Compare against existing clusters
            if inst_embedding and existing_clusters:
                for cid, centroid in existing_clusters.items():
                    if centroid is None:
                        continue
                    sim = _cosine_sim(inst_embedding, centroid)
                    if sim > best_sim:
                        best_sim = sim
                        best_cluster_id = cid

            if best_cluster_id and best_sim >= similarity_threshold:
                # Assign to existing cluster
                async with conn.transaction():
                    await conn.execute(
                        """
                        INSERT INTO medop.cluster_member
                            (cluster_id, instance_id, match_confidence)
                        VALUES ($1::uuid, $2::uuid, $3)
                        ON CONFLICT (cluster_id, instance_id) DO NOTHING
                        """,
                        best_cluster_id,
                        inst["instance_id"],
                        best_sim,
                    )

                    # Update cluster metadata
                    await _update_cluster_metadata(conn, best_cluster_id, router)

                    # Update last_seen_at
                    await conn.execute(
                        "UPDATE medop.problem_cluster SET last_seen_at = NOW() WHERE cluster_id = $1::uuid",
                        best_cluster_id,
                    )

                clusters_updated += 1

                # Update centroid cache
                if inst_embedding and best_cluster_id in existing_clusters:
                    old_c = existing_clusters[best_cluster_id]
                    if old_c:
                        # Simple running average (approximate centroid update)
                        existing_clusters[best_cluster_id] = [
                            (a + b) / 2.0 for a, b in zip(old_c, inst_embedding)
                        ]

            else:
                # Create new cluster
                why_tags = inst["why_open_tags"] or []
                valid_tags = [t for t in why_tags if t in {f"C{i}" for i in range(1, 11)}]

                text = inst["extracted_statement"]
                short = text[:120].rstrip(".,;:") + "..." if len(text) > 120 else text

                # Route to bucket
                routed = router.route(text)
                bucket = routed["bucket"]

                async with conn.transaction():
                    cluster_id = await conn.fetchval(
                        """
                        INSERT INTO medop.problem_cluster
                            (canonical_problem_text, canonical_problem_short,
                             care_phase, problem_category, fairness_bucket,
                             why_open_tags, pico, extraction_confidence,
                             review_state)
                        VALUES ($1, $2,
                                $3::medop.care_phase_enum,
                                $4::medop.problem_category_enum,
                                $5::medop.fairness_bucket_enum,
                                $6::medop.why_open_tag_enum[],
                                $7::jsonb, $8,
                                'draft_auto'::medop.review_state_enum)
                        RETURNING cluster_id::text
                        """,
                        text,
                        short,
                        "A2",  # default care phase
                        "B1",  # default problem category
                        bucket,
                        valid_tags,
                        json.dumps(inst["pico"] if isinstance(inst["pico"], dict) else {}),
                        float(inst["extraction_confidence"]),
                    )

                    await conn.execute(
                        """
                        INSERT INTO medop.cluster_member
                            (cluster_id, instance_id, match_confidence)
                        VALUES ($1::uuid, $2::uuid, $3)
                        """,
                        cluster_id,
                        inst["instance_id"],
                        1.0,
                    )

                    # Store routing explanation
                    await conn.execute(
                        """
                        INSERT INTO medop.bucket_routing_explanation
                            (cluster_id, router_version, bucket_selected,
                             override_applied, override_reason,
                             matched_keywords, matched_mesh_ids,
                             scores_by_bucket, debug)
                        VALUES ($1::uuid, $2, $3::medop.fairness_bucket_enum,
                                $4, $5, $6::text[], $7::text[],
                                $8::jsonb, $9::jsonb)
                        """,
                        cluster_id,
                        routed.get("router_version", "v1"),
                        bucket,
                        bool(routed.get("override_applied", False)),
                        routed.get("override_reason"),
                        routed.get("matched_keywords", []) or [],
                        routed.get("matched_mesh_ids", []) or [],
                        json.dumps(routed.get("scores", {}) or {}),
                        json.dumps({"reason": routed.get("reason")}),
                    )

                clusters_created += 1

                # Add to centroid cache
                if inst_embedding:
                    existing_clusters[cluster_id] = inst_embedding

    return {
        "instances_processed": len(instances),
        "clusters_created": clusters_created,
        "clusters_updated": clusters_updated,
    }


async def _update_cluster_metadata(
    conn: Any,
    cluster_id: str,
    router: BucketRouter,
) -> None:
    """Recompute canonical text and bucket for a cluster after new member added."""
    members = await conn.fetch(
        """
        SELECT i.extracted_statement, i.why_open_tags::text[], i.pico,
               i.extraction_confidence
        FROM medop.cluster_member cm
        JOIN medop.open_problem_instance i USING (instance_id)
        WHERE cm.cluster_id = $1::uuid
        """,
        cluster_id,
    )

    if not members:
        return

    texts = [m["extracted_statement"] for m in members]
    canonical, short = generate_canonical(texts)

    # Merge why_open_tags from all members
    all_tags: set[str] = set()
    for m in members:
        for t in (m["why_open_tags"] or []):
            if t in {f"C{i}" for i in range(1, 11)}:
                all_tags.add(t)

    # Average confidence
    avg_conf = sum(float(m["extraction_confidence"]) for m in members) / len(members)

    # Re-route bucket
    routed = router.route(canonical)

    await conn.execute(
        """
        UPDATE medop.problem_cluster
        SET canonical_problem_text = $2,
            canonical_problem_short = $3,
            why_open_tags = $4::medop.why_open_tag_enum[],
            extraction_confidence = $5,
            fairness_bucket = $6::medop.fairness_bucket_enum
        WHERE cluster_id = $1::uuid
        """,
        cluster_id,
        canonical,
        short,
        sorted(all_tags),
        avg_conf,
        routed["bucket"],
    )


async def _load_cluster_centroids() -> dict[str, list[float] | None]:
    """Load existing cluster centroids (embedding column if available)."""
    pool = await get_db_pool()
    centroids: dict[str, list[float] | None] = {}

    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT cluster_id::text, embedding::text
                FROM medop.problem_cluster
                WHERE embedding IS NOT NULL
                """
            )
            for r in rows:
                emb_str = r["embedding"]
                if emb_str:
                    # Parse pgvector format "[0.1,0.2,...]"
                    emb_str = emb_str.strip("[]")
                    centroids[r["cluster_id"]] = [float(x) for x in emb_str.split(",")]
    except Exception:
        # Embedding column might not exist (pgvector not installed)
        logger.debug("Could not load cluster embeddings", exc_info=True)

    return centroids


async def _compute_instance_embeddings(
    texts: list[str],
) -> list[list[float] | None]:
    """Compute embeddings for a list of texts (best-effort, returns None per text on failure)."""
    provider = os.getenv("EMBEDDING_PROVIDER", "none").lower().strip()
    if provider == "none":
        return [None] * len(texts)

    dim = int(os.getenv("EMBEDDING_DIM", "768"))

    try:
        from app.embeddings import embed_text
        results: list[list[float] | None] = []
        for text in texts:
            try:
                results.append(embed_text(text, dim))
            except Exception:
                results.append(None)
        return results
    except Exception:
        logger.debug("Embedding computation unavailable", exc_info=True)
        return [None] * len(texts)
