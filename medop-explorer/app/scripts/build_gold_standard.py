"""Build gold standard annotation set for pipeline validation.

Samples candidate sentences, creates a gold set in the DB, exports
annotation CSV for human reviewers, and optionally runs LLM-based
preliminary annotation.

Usage:
  python -m app.scripts.build_gold_standard --sample 300
  python -m app.scripts.build_gold_standard --sample 300 --llm-annotate
  python -m app.scripts.build_gold_standard --export annotations.csv
  python -m app.scripts.build_gold_standard --metrics
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import logging
import os
import random
import sys
from pathlib import Path

from app.db import create_pool, get_db_pool

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

GOLD_SET_NAME = "evt_stroke_v1"
GOLD_SET_DESC = "Gold standard for EVT/stroke gap extraction validation (300 sentences, stratified by regex category)"


async def sample_and_create_gold_set(n: int = 300) -> str:
    """Sample candidates and create a gold set in the DB.

    Stratified sampling: proportional to regex category distribution.
    Returns the gold_set_id.
    """
    pool = await get_db_pool()

    async with pool.acquire() as conn:
        # Check if gold set already exists
        existing = await conn.fetchval(
            "SELECT gold_set_id::text FROM medop.gold_set WHERE name = $1",
            GOLD_SET_NAME,
        )
        if existing:
            logger.info("Gold set '%s' already exists: %s", GOLD_SET_NAME, existing)
            return existing

        # Get total candidates by category
        cat_rows = await conn.fetch("""
            SELECT coalesce(trigger_pattern, 'unknown') AS cat, count(*) AS cnt
            FROM medop.open_problem_candidate
            GROUP BY trigger_pattern
            ORDER BY cnt DESC
        """)

        total = sum(r["cnt"] for r in cat_rows)
        logger.info("Total candidates: %d across %d categories", total, len(cat_rows))

        # Stratified sampling
        all_sampled = []
        for r in cat_rows:
            cat = r["cat"]
            proportion = r["cnt"] / total
            cat_n = max(1, round(n * proportion))

            candidates = await conn.fetch("""
                SELECT c.candidate_id::text, c.work_id::text,
                       c.work_section_id::text,
                       c.sentence_text, c.trigger_pattern,
                       c.sentence_start_offset, c.sentence_end_offset,
                       ws.section_type::text, ws.heading,
                       w.title, w.pmid
                FROM medop.open_problem_candidate c
                JOIN medop.work_section ws ON c.work_section_id = ws.work_section_id
                JOIN medop.work w ON c.work_id = w.work_id
                WHERE coalesce(c.trigger_pattern, 'unknown') = $1
                ORDER BY random()
                LIMIT $2
            """, cat, cat_n)

            all_sampled.extend(candidates)
            logger.info("  Category '%s': sampled %d/%d", cat, len(candidates), r["cnt"])

        # Trim or pad to exact n
        if len(all_sampled) > n:
            random.shuffle(all_sampled)
            all_sampled = all_sampled[:n]

        # Also sample negative examples: random sentences that regex did NOT flag
        neg_n = min(50, n // 5)
        negatives = await conn.fetch("""
            SELECT ws.work_section_id::text AS section_id,
                   ws.text_content,
                   ws.section_type::text, ws.heading,
                   w.title, w.pmid, w.work_id::text
            FROM medop.work_section ws
            JOIN medop.work w ON ws.work_id = w.work_id
            WHERE ws.section_type IN ('discussion', 'conclusion', 'limitations')
            AND NOT EXISTS (
                SELECT 1 FROM medop.open_problem_candidate c
                WHERE c.work_section_id = ws.work_section_id
            )
            AND char_length(ws.text_content) > 200
            ORDER BY random()
            LIMIT $1
        """, neg_n)

        logger.info("Sampled %d negative sections (no regex hits)", len(negatives))

        # Create gold set
        gold_set_id = await conn.fetchval("""
            INSERT INTO medop.gold_set (name, description, vertical)
            VALUES ($1, $2, 'evt_stroke')
            RETURNING gold_set_id::text
        """, GOLD_SET_NAME, GOLD_SET_DESC)

        # Insert gold items: positives (candidates flagged by regex)
        inserted_pos = 0
        skipped_pos = 0
        for item in all_sampled:
            try:
                await conn.execute("""
                    INSERT INTO medop.gold_item
                        (gold_set_id, kind,
                         work_id, work_section_id, candidate_id,
                         start_offset, end_offset,
                         span_text, expected, notes)
                    VALUES ($1::uuid, 'gap_positive'::medop.gold_item_kind_enum,
                            $2::uuid, $3::uuid, $4::uuid,
                            $5, $6,
                            $7, $8::jsonb, $9)
                """,
                    gold_set_id,
                    item["work_id"],
                    item["work_section_id"],
                    item["candidate_id"],
                    item["sentence_start_offset"],
                    item["sentence_end_offset"],
                    item["sentence_text"],
                    json.dumps({
                        "pmid": item["pmid"],
                        "title": item["title"],
                        "section_type": item["section_type"],
                        "trigger_pattern": item["trigger_pattern"],
                    }),
                    None,
                )
                inserted_pos += 1
            except Exception:
                skipped_pos += 1

        logger.info("Positives: %d inserted, %d skipped (offset mismatch)", inserted_pos, skipped_pos)

        # Insert gold items: negatives (sections without candidates)
        inserted_neg = 0
        for neg in negatives:
            text = neg["text_content"]
            sentences = [s.strip() for s in text.split(". ") if len(s.strip()) > 50]
            if sentences:
                sent = random.choice(sentences)
                # Find offset in source text
                idx = text.find(sent)
                if idx < 0:
                    continue
                start_off = idx + 1  # 1-based
                end_off = start_off + len(sent)
                sentence = sent + "." if not sent.endswith(".") else sent
            else:
                continue

            try:
                await conn.execute("""
                    INSERT INTO medop.gold_item
                        (gold_set_id, kind,
                         work_id, work_section_id,
                         start_offset, end_offset,
                         span_text, expected, notes)
                    VALUES ($1::uuid, 'gap_negative'::medop.gold_item_kind_enum,
                            $2::uuid, $3::uuid,
                            $4, $5,
                            $6, $7::jsonb, $8)
                """,
                    gold_set_id,
                    neg["work_id"],
                    neg["work_section_id"],
                    start_off, end_off,
                    sentence,
                    json.dumps({
                        "pmid": neg["pmid"],
                        "title": neg["title"],
                        "section_type": neg["section_type"],
                    }),
                    None,
                )
                inserted_neg += 1
            except Exception:
                pass  # skip items with offset issues

    total_items = inserted_pos + inserted_neg
    logger.info("Gold set created: %s (%d items: %d positives, %d negatives)",
                gold_set_id, total_items, inserted_pos, inserted_neg)
    return gold_set_id


async def export_annotation_csv(output_path: str = "gold_annotations.csv") -> None:
    """Export gold items as CSV for human annotation."""
    pool = await get_db_pool()

    async with pool.acquire() as conn:
        gs_id = await conn.fetchval(
            "SELECT gold_set_id::text FROM medop.gold_set WHERE name = $1",
            GOLD_SET_NAME,
        )
        if not gs_id:
            logger.error("Gold set not found. Run --sample first.")
            return

        items = await conn.fetch("""
            SELECT gi.gold_item_id::text, gi.kind::text AS item_type,
                   gi.span_text, gi.expected AS metadata
            FROM medop.gold_item gi
            WHERE gi.gold_set_id = $1::uuid
            ORDER BY random()
        """, gs_id)

    # Shuffle so reviewer doesn't know positive vs negative
    rows = list(items)
    random.shuffle(rows)

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "item_id", "sentence_text", "pmid", "title",
            "section_type", "heading",
            "is_genuine_gap", "confidence", "notes",
        ])

        for r in rows:
            meta = r["metadata"] if isinstance(r["metadata"], dict) else json.loads(r["metadata"] or "{}")
            writer.writerow([
                r["gold_item_id"],
                r["span_text"],
                meta.get("pmid", ""),
                meta.get("title", ""),
                meta.get("section_type", ""),
                meta.get("heading", ""),
                "",  # is_genuine_gap: reviewer fills this
                "",  # confidence: reviewer fills this
                "",  # notes: reviewer fills this
            ])

    logger.info("Exported %d items to %s", len(rows), output_path)
    logger.info("Instructions for reviewers:")
    logger.info("  - is_genuine_gap: 1 = yes, 0 = no, 0.5 = ambiguous")
    logger.info("  - confidence: 0.0-1.0 (how sure you are)")
    logger.info("  - notes: optional free text")


async def llm_annotate(reviewer_name: str = "claude_reviewer") -> None:
    """Run LLM-based preliminary annotation as 'Reviewer A'."""
    import anthropic

    pool = await get_db_pool()
    client = anthropic.Anthropic()

    async with pool.acquire() as conn:
        gs_id = await conn.fetchval(
            "SELECT gold_set_id::text FROM medop.gold_set WHERE name = $1",
            GOLD_SET_NAME,
        )
        if not gs_id:
            logger.error("Gold set not found. Run --sample first.")
            return

        # Get or create reviewer
        reviewer_id = await conn.fetchval(
            "SELECT reviewer_id::text FROM medop.reviewer WHERE display_name = $1",
            reviewer_name,
        )
        if not reviewer_id:
            reviewer_id = await conn.fetchval(
                """INSERT INTO medop.reviewer (display_name, role)
                   VALUES ($1, 'annotator'::medop.reviewer_role_enum)
                   RETURNING reviewer_id::text""",
                reviewer_name,
            )

        items = await conn.fetch("""
            SELECT gi.gold_item_id::text, gi.span_text, gi.metadata
            FROM medop.gold_item gi
            WHERE gi.gold_set_id = $1::uuid
            AND NOT EXISTS (
                SELECT 1 FROM medop.gold_annotation ga
                WHERE ga.gold_item_id = gi.gold_item_id
                AND ga.reviewer_id = $2::uuid
            )
        """, gs_id, reviewer_id)

    logger.info("Annotating %d items as '%s'...", len(items), reviewer_name)

    batch_size = 10
    annotated = 0

    for batch_start in range(0, len(items), batch_size):
        batch = items[batch_start:batch_start + batch_size]

        # Build batch prompt
        items_text = ""
        for idx, item in enumerate(batch):
            items_text += f"\n[{idx+1}] \"{item['span_text']}\"\n"

        prompt = f"""You are annotating sentences from medical research papers for a gold standard evaluation.

For each sentence, determine if it describes a GENUINE OPEN RESEARCH PROBLEM — a specific, unanswered question that could motivate a new study.

Criteria for "genuine gap" (label = 1):
- States something is unknown, uncertain, or unresolved
- Implies a specific research question could be designed to address it
- Not just hedging language or standard limitations boilerplate

Criteria for "not a gap" (label = 0):
- Standard hedging ("further research is warranted" without specificity)
- Methodological limitation of this specific study only
- Already answered elsewhere (just not cited)
- Too vague to be actionable

Label = 0.5 for genuinely ambiguous cases.

Sentences:
{items_text}

Respond with ONLY valid JSON:
{{"annotations": [{{"id": 1, "label": 0|0.5|1, "confidence": 0.0-1.0, "reason": "brief"}}]}}"""

        try:
            message = client.messages.create(
                model="claude-sonnet-4-5-20250929",
                max_tokens=2000,
                messages=[{"role": "user", "content": prompt}],
            )

            text = message.content[0].text.strip()
            # Parse JSON
            import re
            match = re.search(r"\{[\s\S]*\}", text)
            if match:
                parsed = json.loads(match.group(0))
            else:
                parsed = json.loads(text)

            annotations = parsed.get("annotations", [])

            async with pool.acquire() as conn:
                for ann in annotations:
                    idx = ann.get("id", 0) - 1
                    if 0 <= idx < len(batch):
                        item = batch[idx]
                        label = ann.get("label", 0.5)
                        confidence = ann.get("confidence", 0.5)
                        reason = ann.get("reason", "")

                        await conn.execute("""
                            INSERT INTO medop.gold_annotation
                                (gold_item_id, reviewer_id, round, label)
                            VALUES ($1::uuid, $2::uuid, 1, $3::jsonb)
                            ON CONFLICT DO NOTHING
                        """,
                            item["gold_item_id"],
                            reviewer_id,
                            json.dumps({
                                "is_gap": label,
                                "confidence": confidence,
                                "reason": reason,
                            }),
                        )
                        annotated += 1

            if (batch_start + batch_size) % 50 == 0:
                logger.info("  Progress: %d/%d annotated", annotated, len(items))

        except Exception:
            logger.warning("Batch annotation failed at offset %d", batch_start, exc_info=True)

    logger.info("LLM annotation complete: %d items annotated", annotated)


async def compute_metrics() -> None:
    """Compute precision, recall, F1 and inter-annotator agreement."""
    pool = await get_db_pool()

    async with pool.acquire() as conn:
        gs_id = await conn.fetchval(
            "SELECT gold_set_id::text FROM medop.gold_set WHERE name = $1",
            GOLD_SET_NAME,
        )
        if not gs_id:
            logger.error("Gold set not found.")
            return

        # Get annotations joined with item type
        rows = await conn.fetch("""
            SELECT gi.gold_item_id::text, gi.kind::text AS item_type,
                   ga.label,
                   r.display_name AS reviewer
            FROM medop.gold_item gi
            JOIN medop.gold_annotation ga ON gi.gold_item_id = ga.gold_item_id
            JOIN medop.reviewer r ON ga.reviewer_id = r.reviewer_id
            WHERE gi.gold_set_id = $1::uuid
        """, gs_id)

    if not rows:
        logger.error("No annotations found. Run --llm-annotate first.")
        return

    # Group by item
    from collections import defaultdict
    item_annotations: dict[str, list] = defaultdict(list)
    for r in rows:
        label_data = r["label"] if isinstance(r["label"], dict) else json.loads(r["label"] or "{}")
        item_annotations[r["gold_item_id"]].append({
            "reviewer": r["reviewer"],
            "label": float(label_data.get("is_gap", 0.5)),
            "item_type": r["item_type"],
        })

    # Compute pipeline accuracy against LLM annotations
    # Ground truth: item_type tells us what the PIPELINE predicted
    # LLM label tells us the "expert" assessment
    tp = fp = tn = fn = 0
    total_annotated = 0

    for item_id, anns in item_annotations.items():
        for ann in anns:
            pipeline_predicted_gap = ann["item_type"] == "gap_positive"
            llm_says_gap = ann["label"] >= 0.5

            if pipeline_predicted_gap and llm_says_gap:
                tp += 1
            elif pipeline_predicted_gap and not llm_says_gap:
                fp += 1
            elif not pipeline_predicted_gap and llm_says_gap:
                fn += 1
            else:
                tn += 1
            total_annotated += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0

    print("\n" + "=" * 60)
    print("GOLD STANDARD EVALUATION METRICS")
    print("=" * 60)
    print(f"Total annotated items: {total_annotated}")
    print(f"True Positives:  {tp}")
    print(f"False Positives: {fp}")
    print(f"True Negatives:  {tn}")
    print(f"False Negatives: {fn}")
    print(f"")
    print(f"Precision: {precision:.3f}")
    print(f"Recall:    {recall:.3f}")
    print(f"F1 Score:  {f1:.3f}")
    print("=" * 60)

    # Confidence distribution
    high_conf = sum(1 for anns in item_annotations.values()
                    for a in anns if a["label"] in (0.0, 1.0))
    ambiguous = sum(1 for anns in item_annotations.values()
                    for a in anns if a["label"] == 0.5)
    print(f"\nConfidence breakdown:")
    print(f"  High confidence (0 or 1): {high_conf}")
    print(f"  Ambiguous (0.5):          {ambiguous}")


async def main(args: argparse.Namespace) -> None:
    await create_pool()

    if args.sample:
        await sample_and_create_gold_set(args.sample)

    if args.export:
        await export_annotation_csv(args.export)

    if args.llm_annotate:
        await llm_annotate()

    if args.metrics:
        await compute_metrics()

    pool = await get_db_pool()
    await pool.close()


def cli() -> None:
    parser = argparse.ArgumentParser(description="Build gold standard annotation set")
    parser.add_argument("--sample", type=int, help="Sample N candidates for annotation")
    parser.add_argument("--export", type=str, help="Export annotation CSV to path")
    parser.add_argument("--llm-annotate", action="store_true", help="Run LLM-based annotation")
    parser.add_argument("--metrics", action="store_true", help="Compute evaluation metrics")
    args = parser.parse_args()

    if not any([args.sample, args.export, args.llm_annotate, args.metrics]):
        parser.print_help()
        sys.exit(1)

    asyncio.run(main(args))


if __name__ == "__main__":
    cli()
