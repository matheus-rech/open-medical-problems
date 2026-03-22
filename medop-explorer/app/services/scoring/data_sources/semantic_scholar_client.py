"""Async client for the Semantic Scholar Academic Graph API.

Retrieves citation velocity and influential citation data for scoring.
Endpoint: https://api.semanticscholar.org/graph/v1/
Optional API key (SEMANTIC_SCHOLAR_API_KEY) for higher rate limits.
"""
from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from .rate_limiter import get_limiter

logger = logging.getLogger(__name__)

_BASE = "https://api.semanticscholar.org/graph/v1"


class SemanticScholarClient:
    """Retrieve citation velocity data from Semantic Scholar."""

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None
        self._limiter = get_limiter("semantic_scholar")
        self._api_key = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "").strip() or None

    async def __aenter__(self) -> "SemanticScholarClient":
        headers: dict[str, str] = {}
        if self._api_key:
            headers["x-api-key"] = self._api_key
        self._client = httpx.AsyncClient(timeout=30.0, headers=headers)
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client:
            await self._client.aclose()

    async def search_papers(
        self,
        query: str,
        limit: int = 20,
        fields: str = "title,citationCount,influentialCitationCount,year,fieldsOfStudy",
    ) -> list[dict[str, Any]]:
        """Search for papers matching a query."""
        await self._limiter.acquire()
        assert self._client is not None

        try:
            resp = await self._client.get(
                f"{_BASE}/paper/search",
                params={
                    "query": query,
                    "limit": limit,
                    "fields": fields,
                },
            )
            if resp.status_code == 429:
                logger.warning("Semantic Scholar rate limited")
                return []
            resp.raise_for_status()
            data = resp.json()
            return data.get("data", [])
        except (httpx.HTTPStatusError, httpx.RequestError):
            logger.warning("Semantic Scholar search failed for %s", query, exc_info=True)
            return []

    async def get_citation_profile(
        self,
        query: str,
    ) -> dict[str, Any] | None:
        """High-level: get citation velocity signals for scoring.

        Returns total citations, influential citations, and
        approximate citation velocity.
        """
        papers = await self.search_papers(query, limit=50)
        if not papers:
            return None

        total_citations = 0
        total_influential = 0
        years: list[int] = []

        for p in papers:
            total_citations += p.get("citationCount", 0) or 0
            total_influential += p.get("influentialCitationCount", 0) or 0
            yr = p.get("year")
            if yr:
                years.append(yr)

        # Approximate citation velocity: citations per paper per year
        # from recent papers (last 3 years)
        import datetime
        current_year = datetime.datetime.now().year
        recent_papers = [
            p for p in papers
            if p.get("year") and p["year"] >= current_year - 3
        ]
        recent_citations = sum(p.get("citationCount", 0) or 0 for p in recent_papers)
        citation_velocity = (
            recent_citations / len(recent_papers) if recent_papers else 0.0
        )

        return {
            "papers_found": len(papers),
            "total_citations": total_citations,
            "total_influential_citations": total_influential,
            "mean_citations": total_citations / len(papers) if papers else 0,
            "influential_ratio": (
                total_influential / total_citations
                if total_citations > 0 else 0.0
            ),
            "citation_velocity_3yr": citation_velocity,
            "most_recent_year": max(years) if years else None,
            "oldest_year": min(years) if years else None,
        }
