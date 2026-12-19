"""Verify the frozen dispatch evidence without rerunning the cases."""

import hashlib
import unittest
from unittest.mock import patch

from evaluation.holdout.score import HERE, assess, summarize


class DispatchEvidenceTests(unittest.TestCase):
    def test_recorded_reports_reproduce_published_results(self):
        fingerprints = {
            "inputs.json": "cb716780c5ee8ef1de82156f804efe97ac76c544ee6e1e2a85456752f8144f1d",
            "targets.json": "d3cac2ed2e36555b12d572d0cf411eb6f1b3295df75358179c3464c9bf4729be",
            "observations.jsonl": "4771ba82269c7964a6eec1ec34e85d7562891e03953fbd5e98449b2c82a7fc6a",
        }
        for name, digest in fingerprints.items():
            self.assertEqual(hashlib.sha256((HERE / name).read_bytes()).hexdigest(), digest)
        with patch("subprocess.run", side_effect=AssertionError("unexpected execution")):
            rows = assess(HERE / "observations.jsonl")
        self.assertEqual([row["id"] for row in rows if not row["correct"]],
                         ["direct-assurance", "dispatch-notice"])
        self.assertEqual(summarize(rows), {
            "cases": 18, "correct": 16,
            "interpretations": {"correct": 16, "incorrect": 0, "missed": 2, "failed": 0},
            "unsupported": 0, "reviews": 10, "required_reviews": 8, "missed_reviews": 0,
            "extra_reviews": 2, "promises_under_review": 12, "matched_plans": 8,
            "planner": {"orders": 24, "kept": 11, "missed": 0},
            "oldest": {"orders": 18, "kept": 5, "missed": 6},
        })
