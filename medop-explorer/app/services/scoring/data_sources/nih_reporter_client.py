"""Async client for the NIH Reporter API.

Retrieves funding landscape data for neglect scoring.
Endpoint: https://api.reporter.nih.gov/
No authentication required.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from .rate_limiter import get_limiter

logger = logging.getLogger(__name__)

_BASE = "https://api.reporter.nih.gov/v2"


class NIHReporterClient:
    """Retrieve NIH funding data from the Reporter API."""

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None
        self._limiter = get_limiter("nih_reporter")

    async def __aenter__(self) -> "NIHReporterClient":
        self._client = httpx.AsyncClient(timeout=30.0)
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client:
            await self._client.aclose()

    async def search_projects(
        self,
        query: str,
        fiscal_years: list[int] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any] | None:
        """Search funded NIH projects by text query.

        Returns ``{"results": [...], "meta": {"total": int}}`` or None.
        """
        await self._limiter.acquire()
        assert self._client is not None

        import datetime
        if fiscal_years is None:
            current_year = datetime.datetime.now().year
            fiscal_years = list(range(current_year - 5, current_year + 1))

        payload: dict[str, Any] = {
            "criteria": {
                "advanced_text_search": {
                    "operator": "and",
                    "search_field": "projecttitle,terms",
                    "search_text": query,
                },
                "fiscal_years": fiscal_years,
            },
            "offset": offset,
            "limit": limit,
            "sort_field": "project_start_date",
            "sort_order": "desc",
        }

        try:
            resp = await self._client.post(
                f"{_BASE}/projects/search",
                json=payload,
            )
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPStatusError, httpx.RequestError):
            logger.warning("NIH Reporter search failed for %s", query, exc_info=True)
            return None

    async def get_funding_profile(
        self,
        query: str,
    ) -> dict[str, Any] | None:
        """High-level: get funding landscape signals for scoring.

        Returns project counts, total funding, and active project indicators.
        """
        data = await self.search_projects(query, limit=100)
        if not data:
            return None

        results = data.get("results", [])
        meta = data.get("meta", {})
        total_projects = meta.get("total", len(results))

        if not results:
            return {"total_projects": 0, "total_funding": 0}

        total_funding = 0.0
        active_count = 0
        agencies: dict[str, int] = {}

        import datetime
        current_year = datetime.datetime.now().year

        for proj in results:
            # Sum award amounts
            amount = proj.get("award_amount")
            if amount:
                try:
                    total_funding += float(amount)
                except (ValueError, TypeError):
                    pass

            # Count active projects
            end_date = proj.get("project_end_date", "")
            if end_date and str(current_year) in str(end_date):
                active_count += 1

            # Agency distribution
            agency = proj.get("agency_ic_fundings", [])
            for a in agency:
                name = a.get("abbreviation", "UNKNOWN")
                agencies[name] = agencies.get(name, 0) + 1

        return {
            "total_projects": total_projects,
            "sample_size": len(results),
            "total_funding": total_funding,
            "mean_funding": total_funding / len(results) if results else 0,
            "active_projects": active_count,
            "top_agencies": dict(
                sorted(agencies.items(), key=lambda x: x[1], reverse=True)[:5]
            ),
        }
