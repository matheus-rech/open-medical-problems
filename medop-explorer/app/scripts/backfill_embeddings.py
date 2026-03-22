import asyncio
import os
from typing import List

from app.db import get_db_pool
from app.embeddings import embed_text
from app.services.vector_ready import VECTOR_DB_DIM, db_has_embedding_column

def to_pgvector(vec: List[float]) -> str:
    return "[" + ",".join(f"{float(x):.8f}" for x in vec) + "]"

async def main():
    dim = int(os.getenv("EMBEDDING_DIM", str(VECTOR_DB_DIM)))
    if dim != VECTOR_DB_DIM:
        raise RuntimeError(f"EMBEDDING_DIM={dim} must match DB embedding dim {VECTOR_DB_DIM} for this schema.")

    pool = await get_db_pool()

    if not await db_has_embedding_column():
        print("Vector column missing; did you apply migrations/002_vector_optional.sql?")
        return

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT cluster_id, canonical_problem_text
            FROM medop.problem_cluster
            WHERE embedding IS NULL
            LIMIT 200
            """
        )

        if not rows:
            print("No clusters with NULL embeddings found.")
            return

        updated = 0
        for r in rows:
            vec = embed_text(r["canonical_problem_text"], dim)
            await conn.execute(
                """
                UPDATE medop.problem_cluster
                SET embedding = $1::vector
                WHERE cluster_id = $2::uuid
                """,
                to_pgvector(vec),
                r["cluster_id"],
            )
            updated += 1

        print(f"Backfilled embeddings for {updated} clusters.")

if __name__ == "__main__":
    asyncio.run(main())
