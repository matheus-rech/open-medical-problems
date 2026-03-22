"""Async client for the Europe PMC full-text REST API.

Europe PMC provides open-access JATS XML for papers that have a PMC ID.
This is the primary source for full-text retrieval (not gated behind
NCBI's FTP bulk access).
"""
from __future__ import annotations

import logging

import httpx

logger = logging.getLogger(__name__)

_BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest"


class EuropePMCClient:
    """Retrieve full-text JATS XML from Europe PMC."""

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "EuropePMCClient":
        self._client = httpx.AsyncClient(timeout=30.0)
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client:
            await self._client.aclose()

    async def get_full_text_xml(self, pmcid: str) -> str | None:
        """Fetch JATS XML for a given PMC ID.  Returns None if unavailable."""
        if not pmcid:
            return None

        assert self._client is not None
        url = f"{_BASE}/{pmcid}/fullTextXML"

        try:
            resp = await self._client.get(url)
            if resp.status_code == 404:
                logger.debug("No full text available for %s", pmcid)
                return None
            resp.raise_for_status()
            return resp.text
        except httpx.HTTPStatusError:
            logger.warning("Europe PMC HTTP error for %s", pmcid, exc_info=True)
            return None
        except httpx.RequestError:
            logger.warning("Europe PMC request error for %s", pmcid, exc_info=True)
            return None
