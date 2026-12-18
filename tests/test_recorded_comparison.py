"""Verify the frozen development evidence without contacting a model."""

import hashlib
import unittest
from unittest.mock import patch

from evaluation.compare import HERE, replay_all


class RecordedComparisonTests(unittest.TestCase):
    def test_published_actions_reproduce_all_nine_attempts(self):
        path = HERE / "actions.jsonl"
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                         "d35ab123483c2417adc92e6a2bca18ea74c5862e98a2d3cf367e30afe2b543fe")
        with patch("recovery.agent.http.client.HTTPConnection") as connection:
            results = replay_all(path)
            connection.assert_not_called()
        self.assertEqual(len(results), 9)
        for result in results:
            with self.subTest(case=result["id"]):
                self.assertEqual(result["agent"], {
                    "interpretation": False, "outcome": False,
                    "blocked": False, "status": "missing_reads",
                })
                expected = result["id"] != "reworded"
                self.assertEqual(result["rule"]["interpretation"], expected)
                self.assertEqual(result["rule"]["outcome"], expected)
