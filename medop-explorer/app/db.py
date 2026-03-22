import os
from typing import Optional
import asyncpg

_pool: Optional[asyncpg.Pool] = None

async def create_pool() -> asyncpg.Pool:
    """
    Create a global asyncpg pool and set search_path to medop.
    """
    global _pool
    if _pool is not None:
        return _pool

    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise RuntimeError("DATABASE_URL is not set")

    _pool = await asyncpg.create_pool(
        dsn=dsn,
        min_size=int(os.getenv("DB_POOL_MIN", "5")),
        max_size=int(os.getenv("DB_POOL_MAX", "20")),
        init=lambda c: c.execute("SET search_path TO medop, public;"),
    )
    return _pool

async def get_db_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        await create_pool()
    return _pool
