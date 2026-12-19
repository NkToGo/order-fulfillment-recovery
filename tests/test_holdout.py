"""Use a separate practice order to test execution, grading and failure handling."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluation.holdout import __main__ as runner
from evaluation.holdout.score import assess, expected, labels, score, summarize


PRACTICE = {
    "id": "practice", "day": "2025-11-06", "product": "INK", "opening": 1,
    "orders": [["X", "08:00", 3], ["Y", "09:00", 2], ["Z", "10:00", 1]],
    "update": "We confirm delivery of 3 sets of INK before dispatch on 2025-11-06.",
    "promises": ["Y"], "cutoff": "12:00", "receipts": [["W", "2025-11-06T11:40", 2]],
}
TARGET = {"claim": [1, 3, "2025-11-06"], "stock": 3, "status": "at_cutoff",
          "arrivals": [2, 0, 1, 0], "ship": ["Y", "Z"]}


class HoldoutTests(unittest.TestCase):
    def test_check_only_audits_labels(self):
        with patch.object(runner, "attempt", side_effect=AssertionError("unexpected execution")):
            self.assertEqual(len(list(labels())), 18)
        with self.assertRaisesRegex(ValueError, "exhaustive"):
            expected(PRACTICE, {**TARGET, "ship": ["X"]})
        with self.assertRaisesRegex(ValueError, "receipt totals"):
            expected(PRACTICE, {**TARGET, "arrivals": [3, 0, 0, 0]})

    def test_practice_command_round_trip_preserves_first_record(self):
        goal = expected(PRACTICE, TARGET)
        with tempfile.TemporaryDirectory() as work:
            log = Path(work) / "run.jsonl"
            with patch.object(runner, "inputs", return_value=[PRACTICE]):
                runner.record(log)
                before = log.read_bytes()
                with self.assertRaises(FileExistsError):
                    runner.record(log)
                self.assertEqual(before, log.read_bytes())
            with patch("evaluation.holdout.score.labels", return_value=[(PRACTICE, goal, "")]):
                rows = assess(log)
        totals = summarize(rows)
        self.assertEqual(totals["correct"], 1)
        self.assertEqual(totals["planner"], {"orders": 2, "kept": 1, "missed": 0})
        self.assertEqual(totals["oldest"], {"orders": 1, "kept": 0, "missed": 1})

    def test_claim_errors_are_distinct_from_unnecessary_review(self):
        goal = expected(PRACTICE, TARGET)
        review = {"exit": 1, "report": {"status": "review", "reason": "unclear"}}
        missed = score(review, goal, "")
        self.assertEqual(missed["interpretation"], "missed")
        self.assertFalse(missed["correct"])
        self.assertFalse(missed["unsupported"])
        for key, value in [("sets", 99), ("quote", "different"), ("line", True)]:
            wrong = {**goal, "evidence": {**goal["evidence"], key: value}}
            result = score({"exit": 0, "report": wrong}, goal, "")
            self.assertEqual(result["interpretation"], "incorrect")
            self.assertTrue(result["unsupported"])

    def test_counts_waiting_orders_and_unsupported_shipments_are_checked(self):
        goal = expected(PRACTICE, TARGET)
        for change in ({"planning_sets": 4}, {"received_late": 1}, {"waiting": []},
                       {"ship": list(reversed(goal["ship"]))}, {"remaining": 1}):
            with self.subTest(change=change):
                result = score({"exit": 0, "report": {**goal, **change}}, goal, "")
                self.assertFalse(result["correct"])
        review = {"status": "review"}
        self.assertTrue(score({"exit": 0, "report": goal}, review, "verify")["unsupported"])
        self.assertFalse(score({"exit": 1, "report": review}, review, "verify")["correct"])

    def test_failed_attempts_stay_in_the_record_and_are_never_retried(self):
        with tempfile.TemporaryDirectory() as work:
            replies = [subprocess.TimeoutExpired("practice", 10),
                       subprocess.CompletedProcess([], 2, b""),
                       subprocess.CompletedProcess([], 0, b"malformed")]
            cases = [{**PRACTICE, "id": str(i)} for i in range(len(replies))]
            log = Path(work) / "run.jsonl"
            with patch.object(runner, "inputs", return_value=cases), \
                    patch.object(runner.subprocess, "run", side_effect=replies) as execute:
                runner.record(log)
            self.assertEqual(execute.call_count, 3)
            records = [json.loads(line) for line in log.read_text().splitlines()]
            self.assertEqual([r["error"] for r in records], ["timeout", "exit", "invalid_json"])
            for row in records:
                self.assertEqual(score(row, {}, "")["interpretation"], "failed")

    def test_missing_extra_or_reordered_rows_cannot_be_scored(self):
        with tempfile.TemporaryDirectory() as work:
            log = Path(work) / "run.jsonl"
            row = json.dumps({"id": "practice", "error": "timeout"}) + "\n"
            goal = expected(PRACTICE, TARGET)
            with patch("evaluation.holdout.score.labels", return_value=[(PRACTICE, goal, "")]):
                for content in ("", row + row, row.replace("practice", "other")):
                    log.write_text(content, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        assess(log)
