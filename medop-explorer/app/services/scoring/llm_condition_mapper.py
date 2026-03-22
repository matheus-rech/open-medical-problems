"""LLM-powered condition mapper for cross-domain generalization.

Automatically maps cluster canonical text to:
- MeSH terms
- GBD cause IDs and names
- ICD-10 codes
- ClinicalTrials.gov condition strings

This replaces manual seed data for new clinical verticals.
Results are stored in the condition_mapping table with source='llm'.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

from app.db import get_db_pool

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """You are a medical ontology expert specializing in mapping clinical
research problems to standardized classification systems. You have deep knowledge of:
- MeSH (Medical Subject Headings) terminology
- IHME Global Burden of Disease (GBD) cause hierarchy
- ICD-10-CM diagnostic codes
- ClinicalTrials.gov condition taxonomy

Your task is to map a research problem description to these systems accurately.
Be precise. Only include codes/terms you are confident about. If uncertain, use
a broader/parent code rather than a specific one."""

_USER_PROMPT_TEMPLATE = """Map the following research problem to medical classification systems.

## Research Problem
{problem_text}

## Additional Context
- Care phase: {care_phase}
- Current MeSH terms on cluster: {current_mesh}

## Instructions
Map this problem to the most specific applicable terms in each system.
If the problem spans multiple conditions, list the PRIMARY condition first.

Respond with ONLY valid JSON:
```json
{{
  "mesh_terms": [
    {{"mesh_id": "D...", "mesh_label": "...", "confidence": 0.0-1.0}}
  ],
  "gbd_cause": {{
    "cause_id": "...",
    "cause_name": "...",
    "confidence": 0.0-1.0
  }},
  "icd10_codes": ["I63", "I63.0"],
  "ct_gov_condition": "Primary condition string for ClinicalTrials.gov search",
  "reasoning": "Brief explanation of mapping choices"
}}
```"""


async def map_cluster_conditions(
    cluster_id: str,
    force: bool = False,
) -> dict[str, Any]:
    """Map a cluster's conditions using Claude.

    Args:
        cluster_id: The cluster to map.
        force: If True, re-map even if mappings already exist.

    Returns:
        Dict with mapping results and number of new mappings created.
    """
    pool = await get_db_pool()

    # Load cluster data
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT canonical_problem_text,
                   care_phase::text AS care_phase,
                   mesh_ids, mesh_labels
            FROM medop.problem_cluster
            WHERE cluster_id = $1::uuid
            """,
            cluster_id,
        )

    if not row:
        raise ValueError(f"Cluster {cluster_id} not found")

    current_mesh = row["mesh_ids"] or []

    # Check existing mappings unless force
    if not force and current_mesh:
        async with pool.acquire() as conn:
            existing = await conn.fetchval(
                """
                SELECT count(*) FROM medop.condition_mapping
                WHERE mesh_id = ANY($1::text[])
                """,
                current_mesh,
            )
        if existing and existing > 0:
            logger.debug("Cluster %s already has %d mappings", cluster_id, existing)
            return {"status": "existing", "count": existing}

    # Call Claude for mapping
    import anthropic
    client = anthropic.Anthropic()

    current_mesh_str = ", ".join(
        f"{mid} ({lbl})" for mid, lbl in zip(
            row["mesh_ids"] or [],
            row["mesh_labels"] or [],
        )
    ) or "None"

    user_prompt = _USER_PROMPT_TEMPLATE.format(
        problem_text=row["canonical_problem_text"] or "",
        care_phase=row["care_phase"] or "Unknown",
        current_mesh=current_mesh_str,
    )

    message = client.messages.create(
        model="claude-sonnet-4-5-20250929",
        max_tokens=1500,
        system=_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_prompt}],
    )

    response_text = message.content[0].text.strip()
    parsed = _parse_json_response(response_text)

    if not parsed:
        return {"status": "parse_error", "count": 0}

    # Persist mappings
    new_count = await _persist_mappings(parsed, cluster_id)

    return {
        "status": "mapped",
        "count": new_count,
        "mapping": parsed,
    }


async def map_unmapped_clusters(limit: int = 50) -> dict[str, Any]:
    """Map all clusters that don't have condition mappings yet."""
    pool = await get_db_pool()

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT pc.cluster_id::text
            FROM medop.problem_cluster pc
            WHERE NOT EXISTS (
                SELECT 1 FROM medop.condition_mapping cm
                WHERE cm.mesh_id = ANY(pc.mesh_ids)
            )
            AND pc.mesh_ids IS NOT NULL
            AND array_length(pc.mesh_ids, 1) > 0
            ORDER BY pc.created_at
            LIMIT $1
            """,
            limit,
        )

    results = {"mapped": 0, "failed": 0, "skipped": 0}

    for row in rows:
        cid = row["cluster_id"]
        try:
            result = await map_cluster_conditions(cid)
            if result["status"] == "mapped":
                results["mapped"] += 1
                logger.info("Mapped cluster %s: %d new entries", cid, result["count"])
            else:
                results["skipped"] += 1
        except Exception:
            results["failed"] += 1
            logger.warning("Failed to map cluster %s", cid, exc_info=True)

    return results


def _parse_json_response(text: str) -> dict | None:
    """Extract JSON from LLM response."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass

    logger.warning("Failed to parse condition mapping response: %s", text[:200])
    return None


async def _persist_mappings(parsed: dict, cluster_id: str) -> int:
    """Insert new condition mappings from LLM response."""
    pool = await get_db_pool()
    new_count = 0

    mesh_terms = parsed.get("mesh_terms", [])
    gbd = parsed.get("gbd_cause", {})
    icd_codes = parsed.get("icd10_codes", [])
    ct_condition = parsed.get("ct_gov_condition", "")

    async with pool.acquire() as conn:
        for term in mesh_terms:
            mesh_id = term.get("mesh_id", "").strip()
            if not mesh_id:
                continue

            confidence = min(1.0, max(0.0, float(term.get("confidence", 0.5))))

            try:
                await conn.execute(
                    """
                    INSERT INTO medop.condition_mapping
                        (mesh_id, mesh_label, gbd_cause_id, gbd_cause_name,
                         icd10_codes, ct_gov_condition, mapping_confidence, source)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, 'llm')
                    ON CONFLICT (mesh_id) DO UPDATE SET
                        gbd_cause_id = COALESCE(EXCLUDED.gbd_cause_id, condition_mapping.gbd_cause_id),
                        gbd_cause_name = COALESCE(EXCLUDED.gbd_cause_name, condition_mapping.gbd_cause_name),
                        icd10_codes = CASE
                            WHEN array_length(EXCLUDED.icd10_codes, 1) > 0 THEN EXCLUDED.icd10_codes
                            ELSE condition_mapping.icd10_codes
                        END,
                        ct_gov_condition = COALESCE(NULLIF(EXCLUDED.ct_gov_condition, ''), condition_mapping.ct_gov_condition),
                        mapping_confidence = GREATEST(EXCLUDED.mapping_confidence, condition_mapping.mapping_confidence),
                        updated_at = NOW()
                    """,
                    mesh_id,
                    term.get("mesh_label", ""),
                    gbd.get("cause_id"),
                    gbd.get("cause_name"),
                    icd_codes if icd_codes else [],
                    ct_condition,
                    confidence,
                )
                new_count += 1
            except Exception:
                logger.warning("Failed to insert mapping for %s", mesh_id, exc_info=True)

    return new_count
