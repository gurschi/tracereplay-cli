"""Replay recorded HTTP traces against a capped retry budget.

Each JSONL line holds one observed request. Replay is offline by default: the
recorded status stands in for the endpoint, and a transport callable can be
supplied when a live probe is wanted.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})
MAX_ATTEMPTS_CEILING = 8

Transport = Callable[["TraceRecord", int], int]


class TraceError(ValueError):
    """Raised when a JSONL record cannot be interpreted."""


@dataclass(frozen=True)
class TraceRecord:
    request_id: str
    method: str
    url: str
    status: int
    attempt: int = 1

    @property
    def retryable(self) -> bool:
        return self.status in RETRYABLE_STATUS


@dataclass(frozen=True)
class ReplayResult:
    request_id: str
    url: str
    attempts: int
    final_status: int
    outcome: str

    @property
    def exhausted(self) -> bool:
        return self.outcome == "exhausted"


def parse_record(raw: dict) -> TraceRecord:
    try:
        return TraceRecord(
            request_id=str(raw["request_id"]),
            method=str(raw.get("method", "GET")).upper(),
            url=str(raw["url"]),
            status=int(raw["status"]),
            attempt=int(raw.get("attempt", 1)),
        )
    except KeyError as exc:
        raise TraceError(f"missing field: {exc.args[0]}") from exc
    except (TypeError, ValueError) as exc:
        raise TraceError(f"bad field value: {exc}") from exc


def load_records(path: Path) -> list[TraceRecord]:
    records: list[TraceRecord] = []
    with path.open("r", encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                raise TraceError(f"line {number}: invalid json") from exc
            if not isinstance(raw, dict):
                raise TraceError(f"line {number}: expected an object")
            records.append(parse_record(raw))
    return records


def clamp_retries(max_retries: int) -> int:
    if max_retries < 0:
        raise TraceError("max retries must be zero or greater")
    return min(max_retries, MAX_ATTEMPTS_CEILING)


def retry_budget(record: TraceRecord, max_retries: int) -> int:
    if not record.retryable:
        return 0
    return clamp_retries(max_retries)


def default_transport(record: TraceRecord, attempt: int) -> int:
    return record.status


def classify(status: int, attempts: int) -> str:
    if status < 400:
        return "recovered" if attempts > 1 else "ok"
    if status in RETRYABLE_STATUS:
        return "exhausted"
    return "not_retryable"


def replay_record(
    record: TraceRecord,
    max_retries: int,
    transport: Transport | None = None,
) -> ReplayResult:
    call = transport or default_transport
    budget = retry_budget(record, max_retries)
    status = record.status
    attempts = 0
    for attempt in range(1, budget + 2):
        attempts = attempt
        status = call(record, attempt)
        if status not in RETRYABLE_STATUS:
            break
    return ReplayResult(
        request_id=record.request_id,
        url=record.url,
        attempts=attempts,
        final_status=status,
        outcome=classify(status, attempts),
    )


def replay(
    records: Iterable[TraceRecord],
    max_retries: int,
    transport: Transport | None = None,
) -> list[ReplayResult]:
    return [replay_record(record, max_retries, transport) for record in records]


def summarize(results: Iterable[ReplayResult]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for result in results:
        counts[result.outcome] = counts.get(result.outcome, 0) + 1
    return counts
