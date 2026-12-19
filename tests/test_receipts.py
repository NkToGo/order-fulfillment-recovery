"""Verify dispatch decisions against recorded arrivals and conflicting evidence."""

import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import date, datetime, time
from pathlib import Path
from unittest.mock import patch

from recovery.investigation import Investigation, investigate
from recovery.orders import read_orders
from recovery.receipts import Receipt, read_receipts, reconcile
from scripts.verify_case import CASE


CONFIRMED = (CASE / "supplier.txt").read_text(encoding="utf-8").strip()
RECEIPTS = CASE / "receipts.csv"
CUTOFF = time(15)


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.case = Investigation(tuple(read_orders(CASE / "orders.csv")), 2,
                                  date(2010, 12, 1), ("536398",), CONFIRMED)
        self.early, self.late = read_receipts(RECEIPTS)

    def test_partial_delivery_replaces_conditional_supply(self):
        forecast = investigate(self.case)
        self.assertEqual(len(forecast["ship"]), 3)
        report = reconcile(self.case, [self.early, self.late], CUTOFF)
        self.assertEqual(report["status"], "at_cutoff")
        self.assertEqual(report["evidence"], forecast["evidence"])
        self.assertNotIn("expected_by_dispatch", report)
        self.assertEqual(report["planning_sets"], 4)
        self.assertEqual(report["ship"], [{"invoice": "536398", "sets": 4}])
        self.assertEqual([row["invoice"] for row in report["waiting"]],
                         ["536412", "536488", "536523", "536557"])
        self.assertEqual([row["counted"] for row in report["receipts"]], [True, False])
        self.assertEqual(report["remaining"], 0)
        self.assertEqual(investigate(self.case), forecast)

    def test_cutoff_includes_the_named_minute_and_excludes_later_days(self):
        for cutoff, available in [(time(14, 45), 2), (time(14, 50), 4),
                                  (time(15, 19), 4), (time(15, 20), 6)]:
            with self.subTest(cutoff=cutoff):
                result = reconcile(self.case, [self.late, self.early], cutoff)
                self.assertEqual(result["planning_sets"], available)
                self.assertEqual(result["received_late"], 6 - available)
        tomorrow = replace(self.late, received_at=datetime(2010, 12, 2, 8))
        report = reconcile(self.case, [tomorrow], CUTOFF)
        self.assertEqual(report["status"], "review")
        self.assertEqual(report["received_late"], 2)
        self.assertEqual(report["unreceived"], 2)
        self.assertEqual(report["shortfall"], 2)
        self.assertNotIn("ship", report)

    def test_receipt_time_controls_availability_when_the_estimate_changes(self):
        later = replace(self.case, update=CONFIRMED.replace("12-01", "12-02"))
        self.assertEqual(investigate(later)["shortfall"], 2)
        actual = reconcile(later, [self.early], CUTOFF)
        self.assertEqual(actual["evidence"]["delivery_date"], "2010-12-02")
        self.assertEqual(actual["planning_sets"], 4)
        self.assertEqual(actual["status"], "at_cutoff")
        self.assertEqual(actual["ship"], [{"invoice": "536398", "sets": 4}])

    def test_all_splits_of_four_confirmed_sets_balance_and_protect_promises(self):
        for counted in range(5):
            for late in range(5 - counted):
                with self.subTest(counted=counted, late=late):
                    rows = [replace(row, sets=n) for row, n in
                            [(self.early, counted), (self.late, late)] if n]
                    result = reconcile(self.case, rows, CUTOFF)
                    self.assertEqual(result["received_by_cutoff"], counted)
                    self.assertEqual(result["received_late"], late)
                    self.assertEqual(result["unreceived"], 4 - counted - late)
                    self.assertEqual(result["planning_sets"], 2 + counted)
                    if counted < 2:
                        self.assertEqual(result["shortfall"], 2 - counted)
                        self.assertNotIn("ship", result)
                    else:
                        self.assertEqual(result["ship"][0]["invoice"], "536398")
                        self.assertEqual(len(result["ship"]), counted - 1)

    def test_no_receipts_and_multiple_promises_use_only_available_sets(self):
        result = reconcile(replace(self.case, promises=()), [], CUTOFF)
        self.assertEqual(result["status"], "at_cutoff")
        self.assertEqual([r["invoice"] for r in result["ship"]], ["536488", "536557"])
        self.assertEqual(result["unreceived"], 4)
        promised = replace(self.case, promises=("536398", "536412"))
        conflict = reconcile(promised, [self.early], CUTOFF)
        self.assertEqual(conflict["promised_sets"], 6)
        self.assertEqual(conflict["shortfall"], 2)
        self.assertNotIn("ship", conflict)

    def test_stable_ids_distinguish_replays_from_identical_arrivals(self):
        rows = [self.early, self.early]
        result = reconcile(self.case, rows, CUTOFF)
        self.assertEqual(result["duplicate_rows_ignored"], 1)
        self.assertEqual(result["planning_sets"], 4)
        self.assertEqual(len(result["receipts"]), 1)
        self.assertEqual(reconcile(self.case, rows, CUTOFF), result)
        rows.append(replace(self.early, receipt_id="R-003"))
        self.assertEqual(reconcile(self.case, rows, CUTOFF)["planning_sets"], 6)

    def test_conflicting_rows_products_and_excess_totals_stop_before_planning(self):
        with patch("recovery.investigation.compare") as planner:
            for row, reason in [
                (replace(self.early, sets=1), "Conflicting entries"),
                (replace(self.early, received_at=self.late.received_at), "Conflicting entries"),
                (replace(self.late, stock_code="022468"), "different product"),
                (replace(self.late, sets=3), "above the confirmed"),
            ]:
                with self.subTest(row=row):
                    report = reconcile(self.case, [self.early, row], CUTOFF)
                    self.assertEqual(report["status"], "review")
                    self.assertIn(reason, report["reason"])
                    self.assertNotIn("planning_sets", report)
                    self.assertNotIn("ship", report)
            planner.assert_not_called()

    def test_ambiguous_or_conflicting_messages_withhold_even_a_feasible_plan(self):
        for update in ("Four sets, probably.", CONFIRMED + "\nCancelled.",
                       CONFIRMED + "\n\n" + CONFIRMED.replace("4 sets", "3 sets"),
                       CONFIRMED + "\n" + CONFIRMED.replace("12-01", "12-02")):
            with self.subTest(update=update):
                report = reconcile(replace(self.case, update=update), [self.early], CUTOFF)
                self.assertEqual(report["status"], "review")
                self.assertNotIn("evidence", report)
                self.assertNotIn("ship", report)
                self.assertNotIn(update, json.dumps(report))

    def test_invalid_times_or_quantities_are_rejected(self):
        for cutoff in (time(14, 40), time(15, 0, 1), "15:00"):
            with self.subTest(cutoff=cutoff), self.assertRaises(ValueError):
                reconcile(self.case, [], cutoff)
        for change in ({"sets": False}, {"sets": 0}, {"sets": 1.5}, {"receipt_id": " "},
                       {"received_at": datetime(2010, 12, 1, 15, 0, 1)}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(self.early, **change)


class ReceiptCommandTests(unittest.TestCase):
    def run_report(self, *args, update="supplier.txt"):
        return subprocess.run(
            [sys.executable, "-B", "-m", "recovery.investigate", CASE / "orders.csv",
             "--update", CASE / update, "--on-hand", "2", "--dispatch", "2010-12-01",
             "--promise", "536398", *args],
            cwd=CASE.parents[1], text=True, capture_output=True, timeout=10,
        )

    def test_text_and_repeated_file_json_reports(self):
        args = ("--receipts", RECEIPTS, "--cutoff", "15:00")
        result = self.run_report(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("2 on hand + 2 received by cutoff = 4", result.stdout)
        self.assertIn("R-002 | 2010-12-01T15:20 | sets: 2 | late, excluded", result.stdout)
        self.assertIn("Orders that fit: 1", result.stdout)
        self.assertNotIn("expected by dispatch", result.stdout)
        repeated = self.run_report(*args, "--receipts", RECEIPTS, "--json")
        self.assertEqual(repeated.returncode, 0, repeated.stderr)
        data = json.loads(repeated.stdout)
        self.assertEqual(data["duplicate_rows_ignored"], 2)
        self.assertEqual(data["planning_sets"], 4)
        self.assertNotIn("receipts.csv", repeated.stdout)

    def test_conflicting_messages_and_shortfalls_return_review(self):
        args = ("--receipts", RECEIPTS, "--cutoff", "15:00")
        conflict = self.run_report(*args, update="supplier-conflict.txt")
        self.assertEqual(conflict.returncode, 1, conflict.stderr)
        self.assertIn("Supplier confirmations disagree", conflict.stdout)
        self.assertIn("Check supplier lines 1, 2", conflict.stdout)
        self.assertNotIn("Ship ", conflict.stdout)
        multiple = self.run_report(*args, "--update", CASE / "supplier.txt", "--json",
                                   update="supplier-conflict.txt")
        self.assertEqual(multiple.returncode, 1, multiple.stderr)
        self.assertNotIn("ship", json.loads(multiple.stdout))
        short = self.run_report("--receipts", RECEIPTS, "--cutoff", "14:45")
        self.assertEqual(short.returncode, 1, short.stderr)
        self.assertIn("Extra sets needed for the promised orders: 2", short.stdout)

    def test_incomplete_or_incompatible_options_never_fall_back_to_forecast(self):
        for args in [("--receipts", RECEIPTS), ("--cutoff", "15:00"),
                     ("--receipts", RECEIPTS, "--cutoff", "15:00:00"),
                     ("--receipts", RECEIPTS, "--cutoff", "15:00", "--local-agent", "1")]:
            with self.subTest(args=args):
                result = self.run_report(*args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_csv_fields_and_empty_log(self):
        header = "receipt_id,stock_code,received_at,sets\n"
        row = "X,22468,2010-12-01T14:50,2"
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "log.csv"
            path.write_text(header, encoding="utf-8-sig")
            self.assertEqual(read_receipts(path), [])
            path.write_text(header.strip() + ",note\n" + row + ",unused", encoding="utf-8-sig")
            self.assertEqual(read_receipts(path), [Receipt("X", "22468", datetime(2010, 12, 1, 14, 50), 2)])
            for content in ("", header.strip() + ",sets\n", header + row + ",extra",
                            header + row[:-2], header + row[:-1] + "1.5",
                            header + row.replace("14:50", "14:50Z"), header + row[:-1] + "0"):
                with self.subTest(content=content), self.assertRaises(ValueError):
                    path.write_text(content, encoding="utf-8")
                    read_receipts(path)
