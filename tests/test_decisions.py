"""Verify that saved allocations survive edits and failed writes."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from recovery.decisions import list_decisions, open_decision, save_decision
from recovery.planner import Order, compare


class DecisionTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.db = Path(work.name) / "decisions.sqlite3"
        self.rows = [
            Order("001", datetime(2026, 1, 5, 9), "LIGHTS", 4),
            Order("002", datetime(2026, 1, 5, 10), "LIGHTS", 3),
            Order("003", datetime(2026, 1, 5, 11), "LIGHTS", 1),
        ]
        self.first = compare(reversed(self.rows), 6, ["001", "003"])

    def test_multiple_snapshots_round_trip_without_replanning(self):
        name = "Monday's orders"
        save_decision(self.db, name, self.first)
        second = compare(self.rows, 0)
        save_decision(self.db, "stock correction", second)
        self.assertEqual({row[0] for row in list_decisions(self.db)}, {name, "stock correction"})
        with patch("recovery.planner._most_orders", side_effect=AssertionError("replanned")):
            saved = open_decision(self.db, name)
            self.assertEqual(saved.name, name)
            self.assertEqual(saved.approved_utc.tzinfo, timezone.utc)
            self.assertEqual(saved.available, 6)
            self.assertEqual(saved.orders, tuple(self.rows))
            self.assertEqual(saved.commitments, self.first.commitments)
            self.assertEqual(saved.plan, self.first.protected)
            self.assertEqual(open_decision(self.db, "stock correction").plan, second.protected)
        with self.assertRaisesRegex(ValueError, "unknown decision"):
            open_decision(self.db, "absent")

    def test_name_collision_keeps_original_decision(self):
        save_decision(self.db, "morning", self.first)
        original = open_decision(self.db, "morning")
        with self.assertRaisesRegex(ValueError, "already exists"):
            save_decision(self.db, "morning", compare(self.rows, 8))
        self.assertEqual(open_decision(self.db, "morning"), original)
        self.assertEqual(len(list_decisions(self.db)), 1)

    def test_impossible_promises_are_rejected_by_storage(self):
        with self.assertRaisesRegex(ValueError, "resolve all promises"):
            save_decision(self.db, "conflict", compare(self.rows, 4, ["001", "003"]))
        self.assertFalse(self.db.exists())

    def test_mid_write_failure_rolls_back_the_entire_new_decision(self):
        save_decision(self.db, "morning", self.first)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("""
                CREATE TRIGGER interrupt_save BEFORE INSERT ON allocations
                WHEN NEW.invoice = '002'
                BEGIN SELECT RAISE(ABORT, 'interrupted'); END
            """)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "interrupted"):
            save_decision(self.db, "later", compare(self.rows, 8))
        self.assertEqual([row[0] for row in list_decisions(self.db)], ["morning"])
        self.assertEqual(open_decision(self.db, "morning").plan, self.first.protected)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM allocations").fetchone(), (3,))

    def test_missing_allocation_cannot_look_like_a_complete_record(self):
        save_decision(self.db, "morning", self.first)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM allocations WHERE invoice = '002'")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            open_decision(self.db, "morning")

    def test_unrelated_database_is_left_untouched(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TABLE inventory (sku TEXT)")
        before = self.db.read_bytes()
        with self.assertRaisesRegex(ValueError, "unsupported"):
            save_decision(self.db, "morning", self.first)
        self.assertEqual(self.db.read_bytes(), before)
