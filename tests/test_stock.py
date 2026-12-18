"""Change local stock while a coordinator is reviewing an allocation."""

import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from recovery.__main__ import main
from recovery.decisions import (
    Stock, StockChanged, list_decisions, open_decision, read_stock, save_decision, set_stock,
)
from recovery.orders import read_orders
from recovery.planner import compare
from scripts.verify_case import CASE


class StockTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.db = Path(work.name) / "plans.sqlite3"
        self.orders = CASE / "orders.csv"
        self.plan = compare(read_orders(self.orders), 6, ["536398"])

    def count(self, sets):
        return set_stock(self.db, "22468", sets)

    def review(self, *updates, manual=False, cancel=False):
        """Perform the supplied stock updates at successive approval prompts."""
        command = ["recovery", str(self.orders), "--promise", "536398",
                   "--save", "dispatch", "--database", str(self.db)]
        if manual:
            command.extend(["--available", "6"])
        changes = iter(updates)
        output = io.StringIO()

        def respond(prompt):
            self.assertIn("Type APPROVE", prompt)
            if self.db.exists():
                self.assertNotIn("dispatch", [row[0] for row in list_decisions(self.db)])
            for count in next(changes):
                self.count(count)
            if cancel and ask.call_count == len(updates):
                raise EOFError
            return "APPROVE"

        with patch.object(sys, "argv", command), redirect_stdout(output):
            with patch("builtins.input", side_effect=respond) as ask:
                status = main()
        self.assertEqual(ask.call_count, len(updates))
        return status, output.getvalue()

    def test_six_to_four_requires_approval_of_the_one_order_plan(self):
        original = self.count(6)
        save_decision(self.db, "earlier", self.plan, stock=original)
        before = open_decision(self.db, "earlier")
        status, text = self.review([4], [])
        self.assertEqual(status, 0)
        first, revised = text.split("Previous approval discarded")
        self.assertIn("Recommendation for approval | orders that fit: 3", first)
        self.assertIn("6 -> 4 sets", first)
        self.assertIn("Recommendation for approval | orders that fit: 1", revised)
        self.assertIn("Wait 536488 | needs 1, short by 1", revised)
        self.assertIn("Wait 536557 | needs 1, short by 1", revised)
        self.assertEqual(text.count("Saved decision"), 1)
        saved = open_decision(self.db, "dispatch")
        self.assertEqual((saved.available, saved.stock_revision), (4, 2))
        self.assertEqual(saved.plan.ship, self.plan.commitments)
        self.assertEqual(saved.commitments, self.plan.commitments)
        self.assertEqual(read_stock(self.db, "22468"), Stock("22468", 4, 2))
        self.assertEqual(open_decision(self.db, "earlier"), before)

    def test_one_approval_cannot_authorize_a_revised_plan(self):
        self.count(6)
        status, text = self.review([4], [], cancel=True)
        self.assertEqual(status, 3)
        self.assertIn("Decision cancelled", text)
        self.assertEqual(list_decisions(self.db), [])
        self.assertEqual(read_stock(self.db, "22468"), Stock("22468", 4, 2))

    def test_new_shortfall_stops_review_even_after_a_second_change(self):
        self.count(6)
        status, text = self.review([4], [3])
        self.assertEqual(status, 1)
        self.assertIn("4 -> 3 sets", text)
        self.assertIn("extra sets needed to keep all promises: 1", text)
        self.assertIn("536398 (4)", text.split("4 -> 3 sets")[1])
        self.assertEqual(list_decisions(self.db), [])

    def test_increase_and_return_to_original_count_both_invalidate_review(self):
        self.count(6)
        status, text = self.review([4, 6], [10], [])
        self.assertEqual(status, 0)
        self.assertEqual(text.count("Previous approval discarded"), 2)
        saved = open_decision(self.db, "dispatch")
        self.assertEqual((saved.available, saved.stock_revision), (10, 4))
        self.assertEqual(len(saved.plan.ship), 5)

    def test_first_local_count_during_manual_review_requires_fresh_approval(self):
        status, text = self.review([4], [], manual=True)
        self.assertEqual(status, 0)
        self.assertIn("Manual count", text)
        self.assertIn("Simulated stock revision 1", text)
        self.assertEqual(open_decision(self.db, "dispatch").available, 4)

    def test_other_products_and_repeated_counts_leave_review_valid(self):
        original = self.count(6)
        set_stock(self.db, "022468", 0)
        self.assertEqual(read_stock(self.db, "022468"), Stock("022468", 0, 1))
        self.assertEqual(self.count(6), original)
        save_decision(self.db, "dispatch", self.plan, stock=original)
        self.assertEqual(read_stock(self.db, "22468"), original)

    def test_storage_rejects_stale_missing_or_mismatched_review_evidence(self):
        old = self.count(6)
        current = self.count(4)
        for stock in (None, old):
            with self.assertRaises(StockChanged) as caught:
                save_decision(self.db, "dispatch", self.plan, stock=stock)
            self.assertEqual(caught.exception.current, current)
        for stock in (current, set_stock(self.db, "OTHER", 6)):
            with self.assertRaisesRegex(ValueError, "does not match"):
                save_decision(self.db, "dispatch", self.plan, stock=stock)
        self.assertEqual(list_decisions(self.db), [])

    def test_missing_stock_cannot_silently_become_a_manual_count(self):
        seen = self.count(6)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM stock")
        with self.assertRaisesRegex(ValueError, "stock is missing"):
            save_decision(self.db, "dispatch", self.plan, stock=seen)
        self.assertEqual(list_decisions(self.db), [])

    def test_invalid_counts_do_not_create_a_database(self):
        for code, count in [("", 1), (" X", 2), ("X", True), ("X", 1.5), ("X", -1)]:
            with self.subTest(code=code, count=count), self.assertRaises(ValueError):
                set_stock(self.db, code, count)
        self.assertFalse(self.db.exists())

    def test_stock_update_cannot_upgrade_an_unrelated_database(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executescript("""
                CREATE TABLE decisions (id INTEGER);
                CREATE TABLE allocations (id INTEGER);
                PRAGMA user_version = 1;
            """)
        before = self.db.read_bytes()
        with self.assertRaisesRegex(ValueError, "unsupported"):
            self.count(6)
        self.assertEqual(self.db.read_bytes(), before)

    def test_original_format_is_read_only_until_first_write(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executescript("""
                CREATE TABLE decisions (name TEXT PRIMARY KEY, approved_utc TEXT,
                    stock_code TEXT, available INTEGER, remaining INTEGER, order_count INTEGER);
                CREATE TABLE allocations (decision TEXT, invoice TEXT, issued TEXT,
                    sets INTEGER, promised INTEGER, ship INTEGER, PRIMARY KEY (decision, invoice));
                PRAGMA user_version = 1;
                INSERT INTO decisions VALUES ('first', '2026-01-05T12:00:00+00:00', '22468', 6, 2, 1);
                INSERT INTO allocations VALUES ('first', 'A', '2026-01-05T10:00:00', 4, 1, 1);
            """)
        before = self.db.read_bytes()
        first = open_decision(self.db, "first")
        self.assertIsNone(first.stock_revision)
        self.assertIsNone(read_stock(self.db, "22468"))
        self.assertEqual(self.db.read_bytes(), before)
        self.count(4)
        self.assertEqual(open_decision(self.db, "first"), first)
        self.assertEqual(read_stock(self.db, "22468"), Stock("22468", 4, 1))
