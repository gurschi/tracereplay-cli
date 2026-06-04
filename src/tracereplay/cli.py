"""Command line entry point for the trace replayer."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tracereplay.replay import TraceError, load_records, replay, summarize
from tracereplay.store import connect, save_results

EXIT_OK = 0
EXIT_RESIDUAL_FAILURES = 1
EXIT_USAGE = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tracereplay",
        description="Replay failed HTTP traces from a JSONL log under a capped retry budget.",
    )
    parser.add_argument("logfile", type=Path, help="JSONL file with recorded requests")
    parser.add_argument(
        "--max-retries",
        type=int,
        default=2,
        metavar="N",
        help="retry budget per record, clamped to 8 (default: 2)",
    )
    parser.add_argument("--db", type=Path, default=None, help="optional sqlite file for run results")
    parser.add_argument("--summary", action="store_true", help="print outcome counts after the run")
    return parser


def run(args: argparse.Namespace) -> int:
    if not args.logfile.exists():
        print(f"tracereplay: no such file: {args.logfile}", file=sys.stderr)
        return EXIT_USAGE
    try:
        records = load_records(args.logfile)
        results = replay(records, args.max_retries)
    except TraceError as exc:
        print(f"tracereplay: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if args.db is not None:
        connection = connect(args.db)
        try:
            save_results(connection, results)
        finally:
            connection.close()
    for result in results:
        print(f"{result.request_id}\t{result.final_status}\t{result.attempts}\t{result.outcome}")
    if args.summary:
        counts = summarize(results)
        for outcome in sorted(counts):
            print(f"{outcome}: {counts[outcome]}")
    if any(result.exhausted for result in results):
        return EXIT_RESIDUAL_FAILURES
    return EXIT_OK


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
