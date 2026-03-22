"""API endpoints for PubMed/PMC ingestion."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.ingest import ingest_from_search, ingest_from_pmids

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


class SearchIngestRequest(BaseModel):
    query: str
    max_results: int = Field(default=100, ge=1, le=1000)


class PMIDIngestRequest(BaseModel):
    pmids: list[int]


@router.post("/search")
async def ingest_search(req: SearchIngestRequest) -> dict[str, Any]:
    """Search PubMed and ingest matching articles."""
    return await ingest_from_search(req.query, max_results=req.max_results)


@router.post("/pmids")
async def ingest_pmids(req: PMIDIngestRequest) -> dict[str, Any]:
    """Ingest specific PMIDs."""
    return await ingest_from_pmids(req.pmids)
