from __future__ import annotations

import os
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Query
from dotenv import load_dotenv

from app.db import create_pool, get_db_pool
from app.search import build_search_sql, SearchQuery, SortMode
from app.embeddings import embed_text
from app.services.vector_ready import assert_vector_ready, embedding_dim_env
from app.api import scheduler, validation, router as router_api
from app.api import ingest as ingest_api, extract as extract_api, cluster as cluster_api
from app.api import scoring as scoring_api

load_dotenv()

app = FastAPI(
    title="Medicine Open Problems API",
    description=(
        "Surfaces actionable open problems in medicine — specific, unanswered "
        "research questions that are important enough to matter and feasible "
        "enough to pursue. Designed for funders, clinician-researchers, guideline "
        "authors, and health systems deciding where to direct scientific effort."
    ),
)

app.include_router(scheduler.router)
app.include_router(validation.router)
app.include_router(router_api.router)
app.include_router(ingest_api.router)
app.include_router(extract_api.router)
app.include_router(cluster_api.router)
app.include_router(scoring_api.router)

@app.on_event("startup")
async def startup():
    await create_pool()

@app.on_event("shutdown")
async def shutdown():
    pool = await get_db_pool()
    await pool.close()

@app.get("/health")
async def health():
    pool = await get_db_pool()
    async with pool.acquire() as conn:
        v = await conn.fetchval("SELECT 1")
    return {"ok": bool(v == 1)}

@app.get("/v1/problems/search")
async def search(
    q: Optional[str] = None,
    review_state: Optional[str] = Query(default=None, description="draft_auto|needs_review|reviewed_published|suppressed"),
    bucket: Optional[str] = Query(default=None, description="F1..F10"),
    care_phase: Optional[str] = Query(default=None, description="A1..A7"),
    category: Optional[str] = Query(default=None, description="B1..B9"),
    why_open: List[str] = Query(default=[], description="List of C1..C10 tags"),
    mesh_ids: List[str] = Query(default=[], description="List of MeSH IDs"),
    has_trials: Optional[bool] = Query(default=None),
    min_confidence: Optional[float] = Query(default=None, ge=0.0, le=1.0),
    sort: SortMode = Query(default="relevance"),
    use_vector: bool = Query(default=False),
    alpha: float = Query(default=0.35, ge=0.0, le=1.0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    if use_vector:
        if not q:
            raise HTTPException(status_code=400, detail="Query string required for vector search.")
        await assert_vector_ready()

    q_vec = None
    if use_vector and q:
        dim = embedding_dim_env()
        try:
            q_vec = embed_text(q, dim)
        except NotImplementedError as e:
            raise HTTPException(status_code=503, detail=str(e))
        except (ImportError, ModuleNotFoundError) as e:
            raise HTTPException(
                status_code=503,
                detail="Embeddings backend not installed. Install requirements-vector.txt and rebuild image.",
            )
        except ValueError as e:
            raise HTTPException(status_code=500, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Embedding failure: {e}")

    params = SearchQuery(
        q=q,
        review_state=review_state,
        bucket=bucket,
        care_phase=care_phase,
        category=category,
        why_open=why_open,
        mesh_ids=mesh_ids,
        has_trials=has_trials,
        min_confidence=min_confidence,
        sort=sort,
        limit=limit,
        offset=offset,
        use_vector=use_vector,
        alpha=alpha,
        query_vec=q_vec,
    )

    count_sql, count_args, data_sql, data_args = build_search_sql(params)

    pool = await get_db_pool()
    async with pool.acquire() as conn:
        total = await conn.fetchval(count_sql, *count_args)
        rows = await conn.fetch(data_sql, *data_args)

    return {"total": int(total), "items": [dict(r) for r in rows]}
