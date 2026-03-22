from __future__ import annotations
from typing import Any, Dict, Optional

from app.db import get_db_pool
from app.validation.models import GoldDuplicateGroup, GoldTrueProblem

def _dump_model(obj: Any) -> Dict[str, Any]:
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    return obj.dict()

class ValidationRepository:
    def __init__(self, pool=None):
        self._pool = pool

    async def get_pool(self):
        if not self._pool:
            self._pool = await get_db_pool()
        return self._pool

    async def create_gold_set(self, name: str, vertical: str, description: str = "", created_by: Optional[str] = None) -> str:
        pool = await self.get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO medop.gold_set (name, vertical, description, created_by)
                VALUES ($1, $2, $3, $4::uuid)
                RETURNING gold_set_id::text
                """,
                name, vertical, description, created_by
            )
            return row["gold_set_id"]

    async def _fetch_span(self, conn, sec_id: str, start: int, end: int) -> str:
        if start is None or end is None or end <= start:
            raise ValueError("Invalid start/end offsets for span fetch")
        row = await conn.fetchrow(
            """
            SELECT substring(text_content FROM $2 FOR ($3 - $2)) AS t
            FROM medop.work_section
            WHERE work_section_id = $1::uuid
            """,
            sec_id, start, end
        )
        if not row or row["t"] is None:
            raise ValueError("Span fetch failed (section not found or offsets invalid)")
        return row["t"]

    async def save_gold_true_problem(self, p: GoldTrueProblem, set_id: str) -> str:
        pool = await self.get_pool()
        if not p.quote_spans:
            raise ValueError("GoldTrueProblem.quote_spans must be non-empty")

        q = p.quote_spans[0]

        async with pool.acquire() as conn:
            async with conn.transaction():
                # Always use DB as source of truth for span_text to satisfy trigger
                span_text = await self._fetch_span(conn, q.section_id, q.start_offset, q.end_offset)

                row = await conn.fetchrow(
                    """
                    INSERT INTO medop.gold_item
                      (gold_set_id, kind, work_id, work_section_id, start_offset, end_offset, span_text, expected, notes)
                    VALUES
                      ($1::uuid, 'gap_positive', $2::uuid, $3::uuid, $4, $5, $6, $7::jsonb, $8)
                    RETURNING gold_item_id::text
                    """,
                    set_id,
                    p.work_id,
                    q.section_id,
                    q.start_offset,
                    q.end_offset,
                    span_text,
                    _dump_model(p),
                    p.sampling_reason,
                )
                return row["gold_item_id"]

    async def save_gold_duplicate_group(self, g: GoldDuplicateGroup, set_id: str) -> str:
        pool = await self.get_pool()

        async with pool.acquire() as conn:
            async with conn.transaction():
                gr = await conn.fetchrow(
                    """
                    INSERT INTO medop.gold_duplicate_group (gold_set_id, description)
                    VALUES ($1::uuid, $2)
                    RETURNING duplicate_group_id::text
                    """,
                    set_id,
                    g.canonical_uncertainty,
                )
                group_id = gr["duplicate_group_id"]

                for m in g.member_instances:
                    # derive span from instance->candidate sentence offsets
                    r = await conn.fetchrow(
                        """
                        SELECT
                          i.work_id::text AS work_id,
                          c.work_section_id::text AS work_section_id,
                          c.sentence_start_offset AS start_offset,
                          c.sentence_end_offset AS end_offset
                        FROM medop.open_problem_instance i
                        JOIN medop.open_problem_candidate c ON i.candidate_id = c.candidate_id
                        WHERE i.instance_id = $1::uuid
                        """,
                        m.instance_id,
                    )
                    if not r:
                        raise ValueError(f"Instance not found or missing candidate_id: {m.instance_id}")

                    span_text = await self._fetch_span(conn, r["work_section_id"], r["start_offset"], r["end_offset"])

                    await conn.execute(
                        """
                        INSERT INTO medop.gold_item
                          (gold_set_id, kind, duplicate_group_id, work_id, work_section_id, start_offset, end_offset, span_text, instance_id)
                        VALUES
                          ($1::uuid, 'duplicate_member', $2::uuid, $3::uuid, $4::uuid, $5, $6, $7, $8::uuid)
                        """,
                        set_id,
                        group_id,
                        r["work_id"],
                        r["work_section_id"],
                        r["start_offset"],
                        r["end_offset"],
                        span_text,
                        m.instance_id,
                    )

                return group_id
