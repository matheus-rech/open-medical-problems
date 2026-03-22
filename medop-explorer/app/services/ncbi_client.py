"""Async client for NCBI E-utilities (esearch + efetch).

Parses PubMed XML into structured article dicts suitable for inserting
into the ``medop.work`` table.
"""
from __future__ import annotations

import os
import logging
from typing import Any

import httpx
from lxml import etree

from app.services.ncbi_rate_limiter import get_ncbi_limiter

logger = logging.getLogger(__name__)

_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"


class NCBIClient:
    """Async context-managed client for NCBI E-utilities."""

    def __init__(self) -> None:
        self._api_key: str | None = os.getenv("NCBI_API_KEY", "").strip() or None
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "NCBIClient":
        self._client = httpx.AsyncClient(timeout=30.0)
        return self

    async def __aexit__(self, *exc: Any) -> None:
        if self._client:
            await self._client.aclose()

    def _params(self, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        p: dict[str, Any] = {"retmode": "xml"}
        if self._api_key:
            p["api_key"] = self._api_key
        if extra:
            p.update(extra)
        return p

    async def search(
        self,
        term: str,
        retmax: int = 100,
        retstart: int = 0,
    ) -> dict[str, Any]:
        """ESearch: returns ``{"pmids": [...], "total_count": int}``."""
        limiter = get_ncbi_limiter()
        await limiter.acquire()

        assert self._client is not None
        resp = await self._client.get(
            f"{_BASE}/esearch.fcgi",
            params=self._params({
                "db": "pubmed",
                "term": term,
                "retmax": retmax,
                "retstart": retstart,
                "usehistory": "n",
            }),
        )
        resp.raise_for_status()

        tree = etree.fromstring(resp.content)
        count_el = tree.find(".//Count")
        total_count = int(count_el.text) if count_el is not None and count_el.text else 0
        pmids = [int(el.text) for el in tree.findall(".//IdList/Id") if el.text]

        return {"pmids": pmids, "total_count": total_count}

    async def fetch_metadata(self, pmids: list[int]) -> list[dict[str, Any]]:
        """EFetch: retrieve PubMed article metadata for a list of PMIDs."""
        if not pmids:
            return []

        limiter = get_ncbi_limiter()
        articles: list[dict[str, Any]] = []

        # Batch in groups of 200 (NCBI limit)
        for i in range(0, len(pmids), 200):
            batch = pmids[i : i + 200]
            await limiter.acquire()

            assert self._client is not None
            resp = await self._client.get(
                f"{_BASE}/efetch.fcgi",
                params=self._params({
                    "db": "pubmed",
                    "id": ",".join(str(p) for p in batch),
                }),
            )
            resp.raise_for_status()
            articles.extend(_parse_pubmed_xml(resp.content))

        return articles


def _parse_pubmed_xml(xml_bytes: bytes) -> list[dict[str, Any]]:
    """Parse PubMed efetch XML into article dicts."""
    tree = etree.fromstring(xml_bytes)
    results: list[dict[str, Any]] = []

    for article_el in tree.findall(".//PubmedArticle"):
        try:
            results.append(_parse_one_article(article_el))
        except Exception:
            logger.warning("Failed to parse article element", exc_info=True)
    return results


def _parse_one_article(el: Any) -> dict[str, Any]:
    """Extract fields from a single PubmedArticle element."""
    medline = el.find(".//MedlineCitation")
    article = medline.find(".//Article") if medline is not None else None

    # PMID
    pmid_el = medline.find("PMID") if medline is not None else None
    pmid = int(pmid_el.text) if pmid_el is not None and pmid_el.text else None

    # Title
    title_el = article.find("ArticleTitle") if article is not None else None
    title = _text_content(title_el) if title_el is not None else "Untitled"

    # Abstract
    abstract_parts: list[str] = []
    if article is not None:
        for abs_text in article.findall(".//Abstract/AbstractText"):
            label = abs_text.get("Label", "")
            text = _text_content(abs_text)
            if label:
                abstract_parts.append(f"{label}: {text}")
            else:
                abstract_parts.append(text)
    abstract = "\n".join(abstract_parts) if abstract_parts else None

    # Journal
    journal_el = article.find(".//Journal/Title") if article is not None else None
    journal = journal_el.text if journal_el is not None else None

    # Year
    year = None
    year_el = article.find(".//Journal/JournalIssue/PubDate/Year") if article is not None else None
    if year_el is not None and year_el.text:
        try:
            year = int(year_el.text)
        except ValueError:
            pass

    # Authors
    authors: list[dict[str, str]] = []
    if article is not None:
        for au in article.findall(".//AuthorList/Author"):
            ln = au.find("LastName")
            fn = au.find("ForeName")
            if ln is not None and ln.text:
                authors.append({
                    "last_name": ln.text,
                    "fore_name": fn.text if fn is not None else "",
                })

    # DOI
    doi = None
    for aid in el.findall(".//PubmedData/ArticleIdList/ArticleId"):
        if aid.get("IdType") == "doi" and aid.text:
            doi = aid.text
            break

    # PMCID
    pmcid = None
    for aid in el.findall(".//PubmedData/ArticleIdList/ArticleId"):
        if aid.get("IdType") == "pmc" and aid.text:
            pmcid = aid.text
            break

    return {
        "pmid": pmid,
        "pmcid": pmcid,
        "doi": doi,
        "title": title,
        "journal": journal,
        "year": year,
        "authors": authors,
        "abstract_text": abstract,
    }


def _text_content(el: Any) -> str:
    """Recursively extract plain text from an lxml element (strips tags)."""
    return "".join(el.itertext()).strip() if el is not None else ""
