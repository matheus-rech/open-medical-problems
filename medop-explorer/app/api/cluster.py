"""API endpoint for clustering problem instances."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.clusterer import cluster_unassigned_instances

router = APIRouter(prefix="/api/cluster", tags=["cluster"])


class ClusterRunRequest(BaseModel):
    similarity_threshold: float = Field(default=0.70, ge=0.0, le=1.0)
    recluster_all: bool = False


@router.post("/run")
async def run_clustering(req: ClusterRunRequest) -> dict[str, Any]:
    """Cluster unassigned problem instances."""
    return await cluster_unassigned_instances(
        similarity_threshold=req.similarity_threshold,
        recluster_all=req.recluster_all,
    )
