from __future__ import annotations
import os
import asyncio
from typing import Optional
from fastapi import HTTPException
from app.db import get_db_pool

# Must match migrations/002_vector_optional.sql
VECTOR_DB_DIM = 768

_embedding_column_exists: Optional[bool] = None
_lock = asyncio.Lock()

def vector_enabled_env() -> bool:
    return os.getenv("ENABLE_VECTOR_RERANK", "false").strip().lower() == "true"

def embedding_dim_env() -> int:
    return int(os.getenv("EMBEDDING_DIM", str(VECTOR_DB_DIM)))

async def db_has_embedding_column() -> bool:
    """
    Checks whether medop.problem_cluster.embedding exists.
    Cached after first evaluation.
    """
    global _embedding_column_exists

    if _embedding_column_exists is not None:
        return _embedding_column_exists

    async with _lock:
        if _embedding_column_exists is not None:
            return _embedding_column_exists

        pool = await get_db_pool()
        async with pool.acquire() as conn:
            try:
                await conn.execute("SELECT embedding FROM medop.problem_cluster LIMIT 0")
                _embedding_column_exists = True
            except Exception:
                _embedding_column_exists = False

        return _embedding_column_exists

async def assert_vector_ready() -> None:
    """
    Raises an HTTPException if vector search cannot be safely used.
    """
    if not vector_enabled_env():
        raise HTTPException(status_code=400, detail="Vector search is not enabled (ENABLE_VECTOR_RERANK=false).")

    dim = embedding_dim_env()
    if dim != VECTOR_DB_DIM:
        raise HTTPException(
            status_code=500,
            detail=f"EMBEDDING_DIM={dim} does not match DB embedding dimension {VECTOR_DB_DIM}.",
        )

    if not await db_has_embedding_column():
        raise HTTPException(
            status_code=503,
            detail=(
                "Vector search is enabled, but DB embedding column is missing. "
                "Ensure pgvector is available and apply migrations/002_vector_optional.sql."
            ),
        )
