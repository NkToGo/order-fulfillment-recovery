"""Regression checks for the historical extract and the simulated dispatch rules."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts import verify_case


class ReferenceCaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.case = shutil.copytree(verify_case.CASE, Path(temp.name) / "case")
        self.scenario = self.case / "scenario.json"

    def test_reference_counts(self):
        self.assertEqual(verify_case.verify(self.case), (2, 4, 3))

    def test_changed_input_fails_before_planning(self):
        path = self.case / "orders.csv"
        path.write_bytes(path.read_bytes().replace(b"42656", b"42657"))
        with self.assertRaisesRegex(ValueError, "orders.csv"):
            verify_case.verify(self.case)

    def test_unknown_archive_fails_before_parsing(self):
        path = self.case / "wrong.zip"
        path.write_bytes(b"unexpected response")
        with self.assertRaisesRegex(ValueError, "wrong.zip"):
            verify_case.verify(self.case, path)

    def test_simulation_cannot_change_the_source_product_or_commitment(self):
        initial = json.loads(self.scenario.read_text(encoding="utf-8"))
        for key, value in (("stock_code", "other"), ("sets_available", 7),
                           ("promised_invoice", "536488")):
            with self.subTest(key=key):
                self.scenario.write_text(json.dumps({**initial, key: value}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    verify_case.verify(self.case)

    def test_invalid_shipments_are_rejected(self):
        initial = self.scenario.read_text(encoding="utf-8")
        for reason, policy, plan in [
            ("skipped older order", "oldest_first", ["536398", "536523"]),
            ("duplicate", "most_orders_without_promise", ["536488"] * 4),
            ("over stock", "most_orders_without_promise", ["536398", "536412", "536488", "536557"]),
            ("broken promise", "most_orders_with_promise", ["536412", "536488", "536557"]),
            ("avoidable delay", "most_orders_with_promise", ["536398", "536412"]),
        ]:
            with self.subTest(reason=reason):
                scenario = json.loads(initial)
                scenario["examples"][policy] = plan
                self.scenario.write_text(json.dumps(scenario), encoding="utf-8")
                with self.assertRaises(ValueError):
                    verify_case.verify(self.case)
