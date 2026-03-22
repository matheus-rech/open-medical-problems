"""Async client for the OpenAlex REST API.

Retrieves bibliometric data for impact and neglect scoring.
Endpoint: https://api.openalex.org/
Optional API key (OPENALEX_API_KEY) for higher rate limits.
"""
from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from .rate_limiter import get_limiter

logger = logging.getLogger(__name__)

_BASE = "https://api.openalex.org"


class OpenAlexClient:
    """Retrieve bibliometric data from OpenAlex."""

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None
        self._limiter = get_limiter("openalex")
        self._api_key = os.getenv("OPENALEX_API_KEY", "").strip() or None
        self._email = os.getenv("OPENALEX_EMAIL", "").strip() or None

    async def __aenter__(self) -> "OpenAlexClient":
        headers: dict[str, str] = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        if self._email:
            headers["User-Agent"] = f"medop-explorer/1.0 (mailto:{self._email})"
        self._client = httpx.AsyncClient(timeout=30.0, headers=headers)
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client:
            await self._client.aclose()

    async def search_works(
        self,
        query: str,
        per_page: int = 25,
        sort: str = "cited_by_count:desc",
    ) -> dict[str, Any] | None:
        """Search for works matching a query."""
        await self._limiter.acquire()
        assert self._client is not None

        try:
            resp = await self._client.get(
                f"{_BASE}/works",
                params={
                    "search": query,
                    "per_page": per_page,
                    "sort": sort,
                },
            )
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPStatusError, httpx.RequestError):
            logger.warning("OpenAlex search failed for %s", query, exc_info=True)
            return None

    async def get_topic_trends(
        self,
        query: str,
    ) -> dict[str, Any] | None:
        """Get publication counts by year for a topic (trend analysis)."""
        await self._limiter.acquire()
        assert self._client is not None

        try:
            resp = await self._client.get(
                f"{_BASE}/works",
                params={
                    "search": query,
                    "group_by": "publication_year",
                },
            )
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPStatusError, httpx.RequestError):
            logger.warning("OpenAlex trend query failed for %s", query, exc_info=True)
            return None

    async def get_bibliometric_profile(
        self,
        query: str,
    ) -> dict[str, Any] | None:
        """High-level: get bibliometric signals for scoring.

        Returns citation stats, FWCI, publication trends, and
        review-to-primary ratio.
        """
        works_data = await self.search_works(query, per_page=50)
        if not works_data:
            return None

        results = works_data.get("results", [])
        meta = works_data.get("meta", {})
        total_works = meta.get("count", 0)

        if not results:
            return {"total_works": 0}

        # Aggregate citation stats
        citations = [r.get("cited_by_count", 0) for r in results]
        fwcis = [
            r.get("fwci", 0.0) for r in results
            if r.get("fwci") is not None
        ]

        # Count systematic reviews vs primary studies
        review_count = 0
        primary_count = 0
        for r in results:
            pub_type = r.get("type", "")
            if pub_type in ("review", "systematic-review"):
                review_count += 1
            elif pub_type == "article":
                primary_count += 1

        # Publication year distribution (from top results)
        years = [r.get("publication_year") for r in results if r.get("publication_year")]
        most_recent_year = max(years) if years else None

        return {
            "total_works": total_works,
            "sample_size": len(results),
            "total_citations": sum(citations),
            "mean_citations": sum(citations) / len(citations) if citations else 0,
            "max_citations": max(citations) if citations else 0,
            "mean_fwci": sum(fwcis) / len(fwcis) if fwcis else None,
            "review_count": review_count,
            "primary_count": primary_count,
            "review_to_primary_ratio": (
                review_count / primary_count if primary_count > 0 else None
            ),
            "most_recent_year": most_recent_year,
        }
