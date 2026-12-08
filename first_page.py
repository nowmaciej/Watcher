"""Fetch only the first catalog page from every store in stores.yaml.

Usage:
    python first_page.py
    python first_page.py --out data --concurrency 1 --delay 5
    python first_page.py --store timex --store topwatch
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from types import SimpleNamespace

from watcher.cli import run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="first_page",
        description="Fetch only the first catalog page from every store.",
    )
    parser.add_argument(
        "--config", type=Path, default=Path("stores.yaml"), help="path to stores.yaml"
    )
    parser.add_argument(
        "--out", type=Path, default=Path("data"), help="output directory"
    )
    parser.add_argument(
        "--store",
        action="append",
        metavar="NAME",
        help="only fetch the named store(s); repeatable",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=1,
        help="number of stores fetched in parallel (default: 1)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=5.0,
        help="seconds to wait between page requests",
    )
    parser.add_argument(
        "--min-interval",
        type=float,
        default=4.0,
        help="minimum seconds between any requests (shared rate limit)",
    )
    parser.add_argument(
        "--jitter",
        type=float,
        default=1.5,
        help="random extra seconds added to request spacing",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=4,
        help="max retries per request",
    )
    parser.add_argument(
        "--base-backoff",
        type=float,
        default=5.0,
        help="base seconds for exponential backoff",
    )
    parser.add_argument(
        "--max-backoff",
        type=float,
        default=30.0,
        help="max seconds for a single backoff wait",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="reuse existing raw pages as cache",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    run_args = SimpleNamespace(
        config=args.config,
        out=args.out,
        store=args.store,
        concurrency=args.concurrency,
        max_pages=1,
        delay=args.delay,
        min_interval=args.min_interval,
        jitter=args.jitter,
        retries=args.retries,
        base_backoff=args.base_backoff,
        max_backoff=args.max_backoff,
        resume=args.resume,
        reparse=False,
    )
    asyncio.run(run(run_args))


if __name__ == "__main__":
    main()
