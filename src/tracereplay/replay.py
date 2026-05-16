"""Read recorded HTTP traces from a JSONL log.

Each line holds one observed request. Parsing stays offline so a replay can
be planned without touching the network.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})
MAX_ATTEMPTS_CEILING = 8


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
