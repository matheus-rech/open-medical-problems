"""Async client for ClinicalTrials.gov API v2.

Retrieves trial landscape data for feasibility scoring.
Endpoint: https://clinicaltrials.gov/api/v2/
No authentication required.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from .rate_limiter import get_limiter

logger = logging.getLogger(__name__)

_BASE = "https://clinicaltrials.gov/api/v2"


class ClinicalTrialsClient:
    """Retrieve trial landscape data from ClinicalTrials.gov."""

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None
        self._limiter = get_limiter("clinicaltrials")

    async def __aenter__(self) -> "ClinicalTrialsClient":
        self._client = httpx.AsyncClient(timeout=30.0)
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client:
            await self._client.aclose()

    async def search_trials(
        self,
        condition: str,
        intervention: str | None = None,
        status: list[str] | None = None,
        phase: list[str] | None = None,
        page_size: int = 100,
    ) -> dict[str, Any] | None:
        """Search for clinical trials matching a condition.

        Returns ``{"studies": [...], "totalCount": int}`` or None.
        """
        await self._limiter.acquire()
        assert self._client is not None

        params: dict[str, Any] = {
            "query.cond": condition,
            "format": "json",
            "pageSize": page_size,
            "fields": (
                "NCTId,BriefTitle,OverallStatus,Phase,"
                "EnrollmentCount,StartDate,PrimaryCompletionDate,"
                "StudyType,Condition,InterventionName"
            ),
        }
        if intervention:
            params["query.intr"] = intervention
        if status:
            params["filter.overallStatus"] = ",".join(status)
        if phase:
            params["filter.phase"] = ",".join(phase)

        try:
            resp = await self._client.get(f"{_BASE}/studies", params=params)
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPStatusError, httpx.RequestError):
            logger.warning(
                "ClinicalTrials.gov search failed for %s", condition, exc_info=True
            )
            return None

    async def get_trial_count(
        self,
        condition: str,
        status: list[str] | None = None,
    ) -> int | None:
        """Get total count of matching trials."""
        await self._limiter.acquire()
        assert self._client is not None

        params: dict[str, Any] = {
            "query.cond": condition,
            "format": "json",
            "countTotal": "true",
            "pageSize": 0,
        }
        if status:
            params["filter.overallStatus"] = ",".join(status)

        try:
            resp = await self._client.get(f"{_BASE}/studies", params=params)
            resp.raise_for_status()
            data = resp.json()
            return data.get("totalCount", 0)
        except (httpx.HTTPStatusError, httpx.RequestError):
            logger.warning("ClinicalTrials.gov count failed for %s", condition, exc_info=True)
            return None

    async def get_trial_landscape(
        self,
        condition: str,
    ) -> dict[str, Any] | None:
        """High-level: get a structured summary of the trial landscape.

        Returns counts by status, phase, and enrollment for scoring.
        """
        all_trials = await self.search_trials(condition, page_size=100)
        if all_trials is None:
            return None

        studies = all_trials.get("studies", [])
        total = all_trials.get("totalCount", len(studies))

        # Parse phase and status distribution
        status_counts: dict[str, int] = {}
        phase_counts: dict[str, int] = {}
        total_enrollment = 0
        completed = 0
        terminated = 0

        for study in studies:
            proto = study.get("protocolSection", {})
            status_mod = proto.get("statusModule", {})
            design_mod = proto.get("designModule", {})

            status = status_mod.get("overallStatus", "UNKNOWN")
            status_counts[status] = status_counts.get(status, 0) + 1

            if status == "COMPLETED":
                completed += 1
            elif status in ("TERMINATED", "WITHDRAWN"):
                terminated += 1

            phases = design_mod.get("phases", [])
            for p in phases:
                phase_counts[p] = phase_counts.get(p, 0) + 1

            enrollment = design_mod.get("enrollmentInfo", {})
            count = enrollment.get("count")
            if count:
                try:
                    total_enrollment += int(count)
                except (ValueError, TypeError):
                    pass

        completion_rate = (
            completed / (completed + terminated)
            if (completed + terminated) > 0
            else None
        )

        active_count = sum(
            v for k, v in status_counts.items()
            if k in ("RECRUITING", "ACTIVE_NOT_RECRUITING", "ENROLLING_BY_INVITATION", "NOT_YET_RECRUITING")
        )

        return {
            "total_trials": total,
            "active_trials": active_count,
            "completed": completed,
            "terminated": terminated,
            "completion_rate": completion_rate,
            "total_enrollment": total_enrollment,
            "status_distribution": status_counts,
            "phase_distribution": phase_counts,
            "phase3_count": phase_counts.get("PHASE3", 0),
            "phase2_count": phase_counts.get("PHASE2", 0),
        }
