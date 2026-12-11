import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tracereplay.cli import main as cli_main
from tracereplay.replay import (
    TraceError,
    TraceRecord,
    clamp_retries,
    load_records,
    replay,
    replay_record,
    summarize,
)
from tracereplay.store import connect, load_results, save_results


def make_record(status: int = 503, request_id: str = "r-1") -> TraceRecord:
    return TraceRecord(request_id=request_id, method="GET", url="/rpc/health", status=status)


class RetryBudgetTest(unittest.TestCase):
    def test_retryable_status_uses_budget(self):
        result = replay_record(make_record(503), max_retries=2)
        self.assertEqual(result.attempts, 3)
        self.assertEqual(result.outcome, "exhausted")

    def test_success_is_not_retried(self):
        result = replay_record(make_record(200), max_retries=4)
        self.assertEqual(result.attempts, 1)
        self.assertEqual(result.outcome, "ok")

    def test_non_retryable_client_error(self):
        result = replay_record(make_record(404), max_retries=4)
        self.assertEqual(result.outcome, "not_retryable")
        self.assertEqual(result.attempts, 1)

    def test_recovery_after_transport_flip(self):
        def transport(record: TraceRecord, attempt: int) -> int:
            return 503 if attempt < 3 else 200

        result = replay_record(make_record(503), max_retries=3, transport=transport)
        self.assertEqual(result.attempts, 3)
        self.assertEqual(result.outcome, "recovered")

    def test_clamp_rejects_negative(self):
        with self.assertRaises(TraceError):
            clamp_retries(-1)

    def test_clamp_ceiling(self):
        self.assertEqual(clamp_retries(99), 8)

    def test_budget_zero_means_single_attempt(self):
        result = replay_record(make_record(503), max_retries=0)
        self.assertEqual(result.attempts, 1)
        self.assertEqual(result.outcome, "exhausted")


class JsonlTest(unittest.TestCase):
    def test_blank_lines_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "failures.jsonl"
            path.write_text(
                '{"request_id": "a", "url": "/rpc/a", "status": 503}\n\n'
                '{"request_id": "b", "url": "/rpc/b", "status": 200}\n',
                encoding="utf-8",
            )
            records = load_records(path)
        self.assertEqual([r.request_id for r in records], ["a", "b"])

    def test_missing_field_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.jsonl"
            path.write_text('{"url": "/rpc/a", "status": 500}\n', encoding="utf-8")
            with self.assertRaises(TraceError):
                load_records(path)


class StoreTest(unittest.TestCase):
    def test_roundtrip(self):
        results = replay([make_record(503), make_record(200, "r-2")], max_retries=1)
        with tempfile.TemporaryDirectory() as tmp:
            connection = connect(Path(tmp) / "runs.db")
            save_results(connection, results)
            stored = load_results(connection)
            connection.close()
        self.assertEqual(len(stored), 2)
        self.assertEqual(summarize(results), {"exhausted": 1, "ok": 1})


class CliTest(unittest.TestCase):
    def test_exit_code_when_exhausted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "failures.jsonl"
            path.write_text('{"request_id": "a", "url": "/rpc/a", "status": 503}\n', encoding="utf-8")
            code = cli_main([str(path), "--max-retries", "1"])
        self.assertEqual(code, 1)

    def test_exit_code_when_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ok.jsonl"
            path.write_text('{"request_id": "a", "url": "/rpc/a", "status": 200}\n', encoding="utf-8")
            code = cli_main([str(path), "--max-retries", "1"])
        self.assertEqual(code, 0)
