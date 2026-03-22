"""CLI script: extract research gaps from ingested works.

Usage:
    python -m app.scripts.extract_gaps --work-id <uuid>
    python -m app.scripts.extract_gaps --unprocessed --limit 50
    python -m app.scripts.extract_gaps --unprocessed --regex-only
"""
from __future__ import annotations

import argparse
import asyncio
import logging

from dotenv import load_dotenv

load_dotenv()

from app.db import create_pool
from app.services.gap_extractor import extract_gaps_for_work, extract_gaps_batch


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Extract research gaps")
    parser.add_argument("--work-id", type=str, help="Extract from a specific work")
    parser.add_argument("--unprocessed", action="store_true", help="Process unextracted works")
    parser.add_argument("--limit", type=int, default=50, help="Max works to process")
    parser.add_argument("--regex-only", action="store_true", help="Skip Claude API (regex pass only)")
    args = parser.parse_args()

    if not args.work_id and not args.unprocessed:
        parser.error("Provide --work-id or --unprocessed")

    await create_pool()

    if args.work_id:
        result = await extract_gaps_for_work(args.work_id, regex_only=args.regex_only)
    else:
        result = await extract_gaps_batch(limit=args.limit, regex_only=args.regex_only)

    print(f"\nExtraction complete:")
    for k, v in result.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    asyncio.run(main())
