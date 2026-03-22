"""Ingestion orchestrator: search PubMed -> fetch metadata -> fetch full text -> store.

Populates ``medop.work`` and ``medop.work_section`` tables with idempotent
upsert logic (ON CONFLICT DO NOTHING on the unique PMID index).
"""
from __future__ import annotations

import json
import logging
from typing import Any

import asyncpg

from app.db import get_db_pool
from app.services.ncbi_client import NCBIClient
from app.services.europe_pmc_client import EuropePMCClient
from app.services.jats_parser import JATSParser

logger = logging.getLogger(__name__)


async def ingest_from_search(query: str, max_results: int = 100) -> dict[str, Any]:
    """Search PubMed and ingest articles into the database.

    Returns: ``{"ingested": N, "skipped_existing": M, "failed": K, "total_found": T}``
    """
    pool = await get_db_pool()

    async with NCBIClient() as ncbi:
        # 1. Search PubMed for PMIDs
        search_result = await ncbi.search(query, retmax=max_results)
        pmids = search_result["pmids"]
        total_found = search_result["total_count"]

        if not pmids:
            return {"ingested": 0, "skipped_existing": 0, "failed": 0, "total_found": total_found}

        # 2. Filter out already-ingested PMIDs
        async with pool.acquire() as conn:
            existing_rows = await conn.fetch(
                "SELECT pmid FROM medop.work WHERE pmid = ANY($1::int[])",
                pmids,
            )
        existing_pmids = {r["pmid"] for r in existing_rows}
        new_pmids = [p for p in pmids if p not in existing_pmids]

        if not new_pmids:
            return {
                "ingested": 0,
                "skipped_existing": len(existing_pmids),
                "failed": 0,
                "total_found": total_found,
            }

        # 3. Fetch metadata for new PMIDs
        articles = await ncbi.fetch_metadata(new_pmids)

    # 4. Fetch full text and store
    ingested = 0
    failed = 0

    async with EuropePMCClient() as epmc:
        for article in articles:
            try:
                await _ingest_one_article(pool, epmc, article)
                ingested += 1
            except Exception:
                logger.warning(
                    "Failed to ingest PMID %s", article.get("pmid"), exc_info=True,
                )
                failed += 1

    return {
        "ingested": ingested,
        "skipped_existing": len(existing_pmids),
        "failed": failed,
        "total_found": total_found,
    }


async def ingest_from_pmids(pmids: list[int]) -> dict[str, Any]:
    """Ingest specific PMIDs into the database."""
    pool = await get_db_pool()

    # Filter existing
    async with pool.acquire() as conn:
        existing_rows = await conn.fetch(
            "SELECT pmid FROM medop.work WHERE pmid = ANY($1::int[])",
            pmids,
        )
    existing_pmids = {r["pmid"] for r in existing_rows}
    new_pmids = [p for p in pmids if p not in existing_pmids]

    if not new_pmids:
        return {"ingested": 0, "skipped_existing": len(existing_pmids), "failed": 0}

    async with NCBIClient() as ncbi:
        articles = await ncbi.fetch_metadata(new_pmids)

    ingested = 0
    failed = 0

    async with EuropePMCClient() as epmc:
        for article in articles:
            try:
                await _ingest_one_article(pool, epmc, article)
                ingested += 1
            except Exception:
                logger.warning(
                    "Failed to ingest PMID %s", article.get("pmid"), exc_info=True,
                )
                failed += 1

    return {
        "ingested": ingested,
        "skipped_existing": len(existing_pmids),
        "failed": failed,
    }


async def _ingest_one_article(
    pool: asyncpg.Pool,
    epmc: EuropePMCClient,
    article: dict[str, Any],
) -> None:
    """Ingest a single article: fetch full text if available, then store."""
    pmcid = article.get("pmcid")

    # Try to fetch full-text JATS XML
    sections = []
    if pmcid:
        xml = await epmc.get_full_text_xml(pmcid)
        if xml:
            sections = JATSParser.parse_sections(xml)

    async with pool.acquire() as conn:
        async with conn.transaction():
            # Insert work row
            work_id = await conn.fetchval(
                """
                INSERT INTO medop.work
                    (pmid, pmcid, doi, source, title, journal, year,
                     authors, abstract_text, metadata)
                VALUES
                    ($1, $2, $3, $4::medop.work_source_enum, $5, $6, $7,
                     $8::jsonb, $9, '{}'::jsonb)
                ON CONFLICT (pmid) WHERE pmid IS NOT NULL DO NOTHING
                RETURNING work_id
                """,
                article.get("pmid"),
                article.get("pmcid"),
                article.get("doi"),
                "pubmed",
                article.get("title", "Untitled"),
                article.get("journal"),
                article.get("year"),
                json.dumps(article.get("authors", [])),
                article.get("abstract_text"),
            )

            if work_id is None:
                # Already existed (race condition on concurrent ingests)
                return

            # Always store abstract as a section (even if full text was retrieved)
            abstract = article.get("abstract_text")
            if abstract and abstract.strip():
                await conn.execute(
                    """
                    INSERT INTO medop.work_section
                        (work_id, section_type, heading, text_content)
                    VALUES ($1, $2::medop.section_type_enum, $3, $4)
                    """,
                    work_id,
                    "abstract",
                    "Abstract",
                    abstract.strip(),
                )

            # Store full-text sections
            for sec in sections:
                # Skip duplicate abstract from JATS (already stored above)
                if sec.section_type == "abstract":
                    continue
                if not sec.text_content.strip():
                    continue

                await conn.execute(
                    """
                    INSERT INTO medop.work_section
                        (work_id, section_type, heading, text_content)
                    VALUES ($1, $2::medop.section_type_enum, $3, $4)
                    """,
                    work_id,
                    sec.section_type,
                    sec.heading,
                    sec.text_content,
                )

    logger.info(
        "Ingested PMID %s (%s sections)",
        article.get("pmid"),
        len(sections) + (1 if abstract else 0),
    )
