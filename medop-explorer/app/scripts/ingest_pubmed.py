"""CLI script: ingest PubMed articles into medop.work + medop.work_section.

Usage:
    python -m app.scripts.ingest_pubmed --query "EVT stroke" --max 200
    python -m app.scripts.ingest_pubmed --pmids 35486828,36100234
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from dotenv import load_dotenv

load_dotenv()

from app.db import create_pool
from app.services.ingest import ingest_from_search, ingest_from_pmids


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest PubMed articles")
    parser.add_argument("--query", "-q", type=str, help="PubMed search query")
    parser.add_argument("--max", "-m", type=int, default=100, help="Max results to fetch")
    parser.add_argument("--pmids", type=str, help="Comma-separated PMIDs")
    args = parser.parse_args()

    if not args.query and not args.pmids:
        parser.error("Provide --query or --pmids")

    await create_pool()

    if args.pmids:
        pmid_list = [int(p.strip()) for p in args.pmids.split(",") if p.strip()]
        result = await ingest_from_pmids(pmid_list)
    else:
        result = await ingest_from_search(args.query, max_results=args.max)

    print(f"\nIngestion complete:")
    for k, v in result.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    asyncio.run(main())
