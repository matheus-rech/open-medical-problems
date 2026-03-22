"""API endpoints for research gap extraction."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.gap_extractor import extract_gaps_for_work, extract_gaps_batch

router = APIRouter(prefix="/api/extract", tags=["extract"])


class BatchExtractRequest(BaseModel):
    limit: int = Field(default=50, ge=1, le=500)
    regex_only: bool = False


@router.post("/work/{work_id}")
async def extract_work(work_id: str, regex_only: bool = False) -> dict[str, Any]:
    """Extract research gaps from a specific work."""
    return await extract_gaps_for_work(work_id, regex_only=regex_only)


@router.post("/batch")
async def extract_batch(req: BatchExtractRequest) -> dict[str, Any]:
    """Extract gaps from unprocessed works."""
    return await extract_gaps_batch(limit=req.limit, regex_only=req.regex_only)
