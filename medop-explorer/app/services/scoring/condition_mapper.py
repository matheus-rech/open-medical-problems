"""Map cluster MeSH terms to GBD causes and API query strings.

Uses the ``condition_mapping`` table for cached lookups, falling back
to partial text matching for unmapped terms.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from app.db import get_db_pool

logger = logging.getLogger(__name__)


@dataclass
class ConditionContext:
    """Resolved condition context for a problem cluster."""

    mesh_ids: list[str] = field(default_factory=list)
    mesh_labels: list[str] = field(default_factory=list)
    gbd_cause_ids: list[str] = field(default_factory=list)
    gbd_cause_names: list[str] = field(default_factory=list)
    icd10_codes: list[str] = field(default_factory=list)
    ct_gov_conditions: list[str] = field(default_factory=list)
    daly_global: float | None = None
    prevalence_global: float | None = None
    mapping_confidence: float = 0.0
    mapped_count: int = 0
    total_mesh: int = 0


async def resolve_cluster_conditions(cluster_id: str) -> ConditionContext:
    """Look up condition mappings for a cluster's MeSH terms.

    Returns a ``ConditionContext`` aggregating all resolved mappings.
    If no MeSH terms exist on the cluster, falls back to keyword
    matching against the canonical text.
    """
    pool = await get_db_pool()
    ctx = ConditionContext()

    async with pool.acquire() as conn:
        # 1. Get cluster MeSH IDs and canonical text
        row = await conn.fetchrow(
            """
            SELECT mesh_ids, mesh_labels, canonical_problem_text
            FROM medop.problem_cluster
            WHERE cluster_id = $1::uuid
            """,
            cluster_id,
        )

    if not row:
        return ctx

    mesh_ids = row["mesh_ids"] or []
    ctx.mesh_ids = list(mesh_ids)
    ctx.mesh_labels = list(row["mesh_labels"] or [])
    ctx.total_mesh = len(mesh_ids)

    if mesh_ids:
        ctx = await _resolve_by_mesh(mesh_ids, ctx)
    else:
        # Fallback: keyword match against condition_mapping labels
        canonical_text = row["canonical_problem_text"] or ""
        ctx = await _resolve_by_text(canonical_text, ctx)

    return ctx


async def _resolve_by_mesh(
    mesh_ids: list[str],
    ctx: ConditionContext,
) -> ConditionContext:
    """Resolve condition mappings by MeSH ID lookup."""
    pool = await get_db_pool()

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT mesh_id, mesh_label, gbd_cause_id, gbd_cause_name,
                   icd10_codes, ct_gov_condition, daly_global,
                   prevalence_global, mapping_confidence
            FROM medop.condition_mapping
            WHERE mesh_id = ANY($1::text[])
            """,
            mesh_ids,
        )

    best_daly: float | None = None
    best_prev: float | None = None
    total_conf = 0.0

    for r in rows:
        ctx.mapped_count += 1
        total_conf += float(r["mapping_confidence"])

        if r["gbd_cause_id"]:
            ctx.gbd_cause_ids.append(r["gbd_cause_id"])
        if r["gbd_cause_name"]:
            ctx.gbd_cause_names.append(r["gbd_cause_name"])
        for code in (r["icd10_codes"] or []):
            if code not in ctx.icd10_codes:
                ctx.icd10_codes.append(code)
        if r["ct_gov_condition"]:
            ctx.ct_gov_conditions.append(r["ct_gov_condition"])

        # Take the highest DALY / prevalence across mappings
        if r["daly_global"] is not None:
            if best_daly is None or r["daly_global"] > best_daly:
                best_daly = r["daly_global"]
        if r["prevalence_global"] is not None:
            if best_prev is None or r["prevalence_global"] > best_prev:
                best_prev = r["prevalence_global"]

    ctx.daly_global = best_daly
    ctx.prevalence_global = best_prev
    ctx.mapping_confidence = (total_conf / len(rows)) if rows else 0.0

    return ctx


async def _resolve_by_text(
    text: str,
    ctx: ConditionContext,
) -> ConditionContext:
    """Fallback: find condition mappings by keyword matching on labels."""
    if not text.strip():
        return ctx

    pool = await get_db_pool()

    async with pool.acquire() as conn:
        # Simple containment check against mesh_label and ct_gov_condition
        rows = await conn.fetch(
            """
            SELECT mesh_id, mesh_label, gbd_cause_id, gbd_cause_name,
                   icd10_codes, ct_gov_condition, daly_global,
                   prevalence_global, mapping_confidence
            FROM medop.condition_mapping
            WHERE lower($1) LIKE '%%' || lower(mesh_label) || '%%'
               OR lower($1) LIKE '%%' || lower(ct_gov_condition) || '%%'
            LIMIT 5
            """,
            text,
        )

    best_daly: float | None = None
    best_prev: float | None = None

    for r in rows:
        ctx.mapped_count += 1
        if r["gbd_cause_id"]:
            ctx.gbd_cause_ids.append(r["gbd_cause_id"])
        if r["ct_gov_condition"]:
            ctx.ct_gov_conditions.append(r["ct_gov_condition"])
        if r["daly_global"] is not None:
            if best_daly is None or r["daly_global"] > best_daly:
                best_daly = r["daly_global"]
        if r["prevalence_global"] is not None:
            if best_prev is None or r["prevalence_global"] > best_prev:
                best_prev = r["prevalence_global"]

    ctx.daly_global = best_daly
    ctx.prevalence_global = best_prev
    # Lower confidence for text-based matching
    ctx.mapping_confidence = 0.3 if rows else 0.0

    return ctx


async def update_cached_burden(
    mesh_id: str,
    daly_global: float | None = None,
    prevalence_global: float | None = None,
) -> None:
    """Update cached DALY/prevalence values after fetching from WHO GHO."""
    pool = await get_db_pool()

    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE medop.condition_mapping
            SET daly_global = COALESCE($2, daly_global),
                prevalence_global = COALESCE($3, prevalence_global),
                updated_at = NOW()
            WHERE mesh_id = $1
            """,
            mesh_id,
            daly_global,
            prevalence_global,
        )
