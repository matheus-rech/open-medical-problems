"""Two-pass gap extraction: regex pre-filter -> Claude API classification.

Pass 1 (regex): Scans work_section text for uncertainty language, creating
``open_problem_candidate`` rows with exact character offsets.

Pass 2 (Claude API): Sends candidate sentences to Claude for classification,
PICO extraction, and taxonomy tagging. Creates ``open_problem_instance``
rows for confirmed gaps.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

import asyncpg

from app.db import get_db_pool
from app.services.uncertainty_patterns import find_candidate_sentences

logger = logging.getLogger(__name__)


async def extract_gaps_for_work(
    work_id: str,
    regex_only: bool = False,
) -> dict[str, Any]:
    """Run gap extraction for a single work.

    Returns: ``{"candidates_found": N, "instances_created": M}``
    """
    pool = await get_db_pool()

    async with pool.acquire() as conn:
        sections = await conn.fetch(
            """
            SELECT work_section_id, section_type::text, text_content
            FROM medop.work_section
            WHERE work_id = $1::uuid
            ORDER BY created_at
            """,
            work_id,
        )

    if not sections:
        return {"candidates_found": 0, "instances_created": 0}

    # Pass 1: Regex pre-filter
    all_candidates: list[dict[str, Any]] = []

    for section in sections:
        section_id = str(section["work_section_id"])
        text = section["text_content"]

        candidates = find_candidate_sentences(text)
        for c in candidates:
            # Convert 0-based Python offsets to 1-based DB offsets
            db_start = c.start_offset + 1
            db_end = c.end_offset + 1  # exclusive in Python -> also +1 for DB

            # Pre-validate offset invariant (what the DB would check)
            actual = text[c.start_offset : c.end_offset]
            if actual != c.sentence:
                logger.warning(
                    "Offset mismatch for section %s: expected %r, got %r",
                    section_id, c.sentence[:50], actual[:50],
                )
                continue

            all_candidates.append({
                "work_id": work_id,
                "work_section_id": section_id,
                "section_type": section["section_type"],
                "sentence_text": c.sentence,
                "sentence_start_offset": db_start,
                "sentence_end_offset": db_end,
                "trigger_pattern": c.trigger_pattern,
                "candidate_score": c.score,
                "text_content": text,  # kept for Pass 2, not stored
            })

    # Store candidates
    candidate_ids: list[str] = []
    pool = await get_db_pool()

    async with pool.acquire() as conn:
        for cand in all_candidates:
            cid = await conn.fetchval(
                """
                INSERT INTO medop.open_problem_candidate
                    (work_id, work_section_id, sentence_text,
                     sentence_start_offset, sentence_end_offset,
                     trigger_pattern, candidate_score)
                VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7)
                RETURNING candidate_id::text
                """,
                cand["work_id"],
                cand["work_section_id"],
                cand["sentence_text"],
                cand["sentence_start_offset"],
                cand["sentence_end_offset"],
                cand["trigger_pattern"],
                cand["candidate_score"],
            )
            candidate_ids.append(cid)
            cand["candidate_id"] = cid

    if regex_only or not all_candidates:
        return {"candidates_found": len(all_candidates), "instances_created": 0}

    # Pass 2: Claude API classification
    instances_created = await _classify_candidates(all_candidates)

    return {"candidates_found": len(all_candidates), "instances_created": instances_created}


async def extract_gaps_batch(
    limit: int = 50,
    regex_only: bool = False,
) -> dict[str, Any]:
    """Run gap extraction on unprocessed works.

    Returns: ``{"works_processed": N, "total_candidates": M, "total_instances": K}``
    """
    pool = await get_db_pool()

    async with pool.acquire() as conn:
        # Find works that haven't been processed yet
        rows = await conn.fetch(
            """
            SELECT w.work_id::text
            FROM medop.work w
            WHERE NOT EXISTS (
                SELECT 1 FROM medop.open_problem_candidate c
                WHERE c.work_id = w.work_id
            )
            ORDER BY w.created_at
            LIMIT $1
            """,
            limit,
        )

    if not rows:
        return {"works_processed": 0, "total_candidates": 0, "total_instances": 0}

    total_candidates = 0
    total_instances = 0

    for row in rows:
        result = await extract_gaps_for_work(row["work_id"], regex_only=regex_only)
        total_candidates += result["candidates_found"]
        total_instances += result["instances_created"]

    return {
        "works_processed": len(rows),
        "total_candidates": total_candidates,
        "total_instances": total_instances,
    }


async def _classify_candidates(candidates: list[dict[str, Any]]) -> int:
    """Pass 2: Use Claude API to classify candidates and create instances."""
    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        logger.warning("ANTHROPIC_API_KEY not set, skipping Claude classification")
        return 0

    try:
        import anthropic
    except ImportError:
        logger.warning("anthropic package not installed, skipping classification")
        return 0

    client = anthropic.Anthropic(api_key=api_key)
    pool = await get_db_pool()

    instances_created = 0

    # Batch candidates (up to 20 per API call)
    for i in range(0, len(candidates), 20):
        batch = candidates[i : i + 20]

        # Build prompt
        numbered = "\n".join(
            f'{j+1}. [Section: {c["section_type"]}] "{c["sentence_text"]}"'
            for j, c in enumerate(batch)
        )

        try:
            response = client.messages.create(
                model="claude-sonnet-4-5-20250929",
                max_tokens=4096,
                system=(
                    "You are a medical research gap classifier. Given candidate sentences "
                    "from medical literature, classify each as a genuine research gap or not.\n\n"
                    "For each sentence, return a JSON object with:\n"
                    '- "index": the 1-based sentence number\n'
                    '- "is_gap": true if this is a genuine research gap/uncertainty, false if it\'s '
                    "a study limitation, general background, or not a real gap\n"
                    '- "extracted_statement": a clean restatement of the research gap (1-2 sentences)\n'
                    '- "pico": {"population": ..., "intervention": ..., "comparison": ..., "outcome": ...} '
                    "(use null for fields that don't apply)\n"
                    '- "why_open_tags": array of applicable tags from: '
                    "C1 (insufficient sample size), C2 (no RCT), C3 (conflicting results), "
                    "C4 (heterogeneity), C5 (short follow-up), C6 (surrogate endpoints), "
                    "C7 (population gaps), C8 (no head-to-head), C9 (implementation gap), "
                    "C10 (other)\n"
                    '- "confidence": 0.0 to 1.0 confidence in the classification\n\n'
                    "Return a JSON array of objects. Only include entries where is_gap is true."
                ),
                messages=[{"role": "user", "content": f"Candidates:\n{numbered}"}],
            )

            # Parse response
            text = response.content[0].text if response.content else "[]"
            # Extract JSON from response (handle markdown code blocks, extra text)
            text = text.strip()
            if text.startswith("```"):
                lines = text.split("\n")
                text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
            # Try direct parse, then extract JSON array
            try:
                gaps = json.loads(text)
            except json.JSONDecodeError:
                import re
                match = re.search(r"\[[\s\S]*?\]", text)
                if match:
                    gaps = json.loads(match.group(0))
                else:
                    logger.warning("Could not parse JSON from Claude response")
                    gaps = []

        except Exception:
            logger.warning("Claude API call failed for batch %d", i // 20, exc_info=True)
            continue

        # Store instances
        async with pool.acquire() as conn:
            for gap in gaps:
                if not isinstance(gap, dict) or not gap.get("is_gap"):
                    continue

                idx = gap.get("index", 0) - 1  # 1-based to 0-based
                if idx < 0 or idx >= len(batch):
                    continue

                cand = batch[idx]
                why_tags = gap.get("why_open_tags", [])
                # Validate tags are in C1-C10 range
                valid_tags = [t for t in why_tags if t in {f"C{i}" for i in range(1, 11)}]

                pico = gap.get("pico", {})
                if not isinstance(pico, dict):
                    pico = {}

                confidence = float(gap.get("confidence", 0.5))
                confidence = max(0.0, min(1.0, confidence))

                try:
                    await conn.execute(
                        """
                        INSERT INTO medop.open_problem_instance
                            (work_id, work_section_id, candidate_id,
                             extracted_statement, pico, why_open_tags,
                             extraction_confidence, pipeline_version)
                        VALUES ($1::uuid, $2::uuid, $3::uuid,
                                $4, $5::jsonb, $6::medop.why_open_tag_enum[],
                                $7, 'v1_regex_claude')
                        """,
                        cand["work_id"],
                        cand["work_section_id"],
                        cand["candidate_id"],
                        gap.get("extracted_statement", cand["sentence_text"]),
                        json.dumps(pico),
                        valid_tags,
                        confidence,
                    )
                    instances_created += 1
                except Exception:
                    logger.warning(
                        "Failed to insert instance for candidate %s",
                        cand["candidate_id"],
                        exc_info=True,
                    )

    return instances_created
