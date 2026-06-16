# tracereplay-cli

Failed requests leave JSONL traces behind, but the log alone does not say
whether a retry would have helped. This tool replays those traces under a
fixed retry budget so the answer is reproducible instead of guessed.

## Behaviour

- Reads one JSON object per line; blank lines are skipped.
- Required fields: `request_id`, `url`, `status`. `method` and `attempt` are optional.
- Statuses 408, 425, 429, 500, 502, 503 and 504 count as retryable.
- `--max-retries N` allows at most N + 1 attempts, clamped to 8.
- Non-retryable statuses are never retried, even with budget left.
- Outcomes: `ok`, `recovered`, `exhausted`, `not_retryable`.

## Usage

```
PYTHONPATH=src python -m tracereplay.cli failures.jsonl --max-retries 2
```

One input line looks like this:

```
{"request_id": "r-1042", "method": "POST", "url": "/rpc/ledger", "status": 503}
```

Output is tab separated: request id, final status, attempts, outcome.

## Caveats

- Replay is offline by default: the recorded status stands in for the endpoint.
- A transport callable can be passed from Python to probe a live endpoint.
- With `--db`, rows sharing a `request_id` are overwritten on each run.
- The retry ceiling of 8 is a constant, not a flag.

## Tests

```
PYTHONPATH=src python -m unittest discover -s tests -v
```
