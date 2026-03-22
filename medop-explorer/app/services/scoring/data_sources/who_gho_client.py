"""Async client for the WHO Global Health Observatory OData API.

Retrieves DALY and prevalence data for disease burden scoring.
Endpoint: https://ghoapi.azureedge.net/api/
No authentication required.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from .rate_limiter import get_limiter

logger = logging.getLogger(__name__)

_BASE = "https://ghoapi.azureedge.net/api"


class WHOGHOClient:
    """Retrieve disease burden data from WHO GHO."""

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None
        self._limiter = get_limiter("who_gho")

    async def __aenter__(self) -> "WHOGHOClient":
        self._client = httpx.AsyncClient(timeout=30.0)
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client:
            await self._client.aclose()

    async def get_daly_data(
        self,
        indicator: str = "DALY_0000",
        spatial_dim: str = "GLOBAL",
        year: int | None = None,
    ) -> dict[str, Any] | None:
        """Fetch DALY data for a given indicator.

        Returns raw OData response dict or None on failure.
        """
        await self._limiter.acquire()
        assert self._client is not None

        filters = [f"SpatialDim eq '{spatial_dim}'"]
        if year:
            filters.append(f"TimeDim eq {year}")

        url = f"{_BASE}/{indicator}"
        params: dict[str, str] = {}
        if filters:
            params["$filter"] = " and ".join(filters)
        params["$top"] = "10"
        params["$orderby"] = "TimeDim desc"

        try:
            resp = await self._client.get(url, params=params)
            if resp.status_code == 404:
                logger.debug("WHO GHO indicator %s not found", indicator)
                return None
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPStatusError, httpx.RequestError):
            logger.warning("WHO GHO request failed for %s", indicator, exc_info=True)
            return None

    async def search_indicators(self, keyword: str) -> list[dict[str, Any]]:
        """Search for indicators containing a keyword."""
        await self._limiter.acquire()
        assert self._client is not None

        try:
            resp = await self._client.get(
                f"{_BASE}/Indicator",
                params={"$filter": f"contains(IndicatorName,'{keyword}')"},
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("value", [])
        except (httpx.HTTPStatusError, httpx.RequestError):
            logger.warning("WHO GHO indicator search failed for %s", keyword, exc_info=True)
            return []

    async def get_burden_for_condition(
        self,
        condition_name: str,
    ) -> dict[str, Any] | None:
        """High-level: attempt to find DALY data for a named condition.

        Searches indicators, then fetches the best match. Returns
        ``{"daly_value": float, "year": int, "indicator": str}`` or None.
        """
        indicators = await self.search_indicators(condition_name)
        if not indicators:
            return None

        # Prefer indicators with "DALY" in the name
        daly_indicators = [
            i for i in indicators
            if "DALY" in (i.get("IndicatorName", "") or "").upper()
        ]
        target = daly_indicators[0] if daly_indicators else indicators[0]
        code = target.get("IndicatorCode")
        if not code:
            return None

        data = await self.get_daly_data(indicator=code)
        if not data:
            return None

        values = data.get("value", [])
        if not values:
            return None

        # Take the most recent entry
        entry = values[0]
        numeric = entry.get("NumericValue")
        if numeric is None:
            return None

        return {
            "daly_value": float(numeric),
            "year": entry.get("TimeDim"),
            "indicator": code,
            "indicator_name": target.get("IndicatorName"),
        }
