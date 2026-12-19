"""Verify reservation receipts, competing confirmations and rollback on failure."""

import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from recovery.decisions import (
    ReservationConflict, Stock, decision_record, open_decision, read_stock, reserve_stock,
    save_decision, set_stock,
)
from recovery.planner import Order, compare


def wait_for_prompt(process):
    output = ""
    while not output.endswith("press Enter to cancel: "):
        char = process.stdout.read(1)
        if not char:
            raise AssertionError(output)
        output += char
    return output


class ReservationTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.db = Path(work.name) / "dispatch #1.sqlite3"
        self.stock = set_stock(self.db, "X", 6)
        self.first = self.approve("first", "A", 4)

    def approve(self, name, invoice, sets, code="X"):
        stock = read_stock(self.db, code)
        order = Order(invoice, datetime(2026, 1, 5, 9), code, sets)
        save_decision(self.db, name, compare([order], stock.available), stock=stock)
        return open_decision(self.db, name)

    def command(self, *args):
        return [sys.executable, "-B", "-u", "-m", "recovery", "--database", self.db, *args]

    def run_command(self, *args, answer=""):
        return subprocess.run(self.command(*args), text=True, input=answer, capture_output=True,
                              cwd=Path(__file__).resolve().parents[1], timeout=10)

    def compete(self, *names):
        # Both processes must see the same count and reach the real CLI prompt
        # before either can write. No sleeps or assumptions about who wins.
        with ExitStack() as stack, ThreadPoolExecutor(max_workers=2) as workers:
            processes = []
            try:
                for name in names:
                    processes.append(stack.enter_context(subprocess.Popen(
                        self.command("--reserve", name), cwd=Path(__file__).resolve().parents[1],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True,
                    )))
                prompts = [workers.submit(wait_for_prompt, p) for p in processes]
                for prompt in prompts:
                    self.assertIn("Type RESERVE", prompt.result(timeout=10))
                confirmations = [workers.submit(p.communicate, "RESERVE\n") for p in processes]
                outputs = [c.result(timeout=10)[0] for c in confirmations]
                return [(p.returncode, out) for p, out in zip(processes, outputs)]
            finally:
                for process in processes:
                    if process.poll() is None:
                        process.kill()

    def test_competing_decisions_cannot_both_claim_the_same_sets(self):
        self.approve("other", "B", 4)
        results = self.compete("first", "other")
        self.assertEqual(sorted(status for status, _ in results), [0, 1], results)
        for name, (status, output) in zip(("first", "other"), results):
            decision, receipt = decision_record(self.db, name)
            self.assertEqual(decision.available, 6)
            if status == 0:
                self.assertIn("Sets reserved: 4", output)
                self.assertEqual(receipt.sets, 4)
            else:
                self.assertIn("Stock changed", output)
                self.assertIn("now 2 at revision 2", output)
                self.assertIsNone(receipt)
        self.assertEqual(read_stock(self.db, "X"), Stock("X", 2, 2))
        next_plan = self.approve("smaller", "C", 2)
        self.assertEqual(reserve_stock(self.db, next_plan).remaining, 0)
        self.assertEqual(read_stock(self.db, "X"), Stock("X", 0, 3))

    def test_competing_retries_return_one_receipt_and_deduct_once(self):
        results = self.compete("first", "first")
        self.assertEqual(results[0][0], 0, results)
        self.assertIn("Sets reserved: 4", results[0][1])
        self.assertEqual(results[0], results[1])
        self.assertEqual(read_stock(self.db, "X"), Stock("X", 2, 2))
        self.assertEqual(open_decision(self.db, "first"), self.first)
        # Simulate the original caller missing its response, then retrying
        # after another recount. The old balance must never replace today's.
        later = set_stock(self.db, "X", 8)
        before = self.db.read_bytes()
        retry = self.run_command("--reserve", "first")
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertIn("Already reserved", retry.stdout)
        self.assertNotIn("Type RESERVE", retry.stdout)
        self.assertIn(results[0][1], retry.stdout)
        history = self.run_command("--open", "first")
        self.assertIn(results[0][1], history.stdout)
        self.assertIn("sets available: 6", history.stdout)
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual(read_stock(self.db, "X"), later)

    def test_only_selected_orders_are_reserved(self):
        rows = [Order(i, datetime(2026, 1, 5, 9), "X", n)
                for i, n in [("A", 4), ("B", 3), ("C", 1)]]
        save_decision(self.db, "batch", compare(rows, 6, ["A"]), stock=self.stock)
        saved = open_decision(self.db, "batch")
        self.assertEqual(read_stock(self.db, "X"), self.stock)
        receipt = reserve_stock(self.db, saved)
        self.assertEqual((receipt.sets, receipt.remaining, receipt.stock_revision), (5, 1, 2))
        self.assertEqual(reserve_stock(self.db, saved), receipt)
        self.assertEqual(read_stock(self.db, "X"), Stock("X", 1, 2))
        set_stock(self.db, "X", 4)
        self.assertEqual(reserve_stock(self.db, self.approve("later", "B", 3)).remaining, 1)

    def test_new_name_cannot_reserve_the_same_invoice_twice_for_a_product(self):
        reserve_stock(self.db, self.first)
        current = set_stock(self.db, "X", 6)
        repeat = self.approve("repeat", "A", 4)
        with self.assertRaisesRegex(ReservationConflict, "Invoice A already reserved"):
            reserve_stock(self.db, repeat)
        self.assertEqual(read_stock(self.db, "X"), current)
        set_stock(self.db, "Y", 9)
        self.assertEqual(reserve_stock(self.db, self.approve("other", "A", 4, "Y")).remaining, 5)

    def test_receipt_write_failure_rolls_back_stock_and_allows_retry(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("""
                CREATE TRIGGER interrupt BEFORE INSERT ON reservations
                BEGIN SELECT RAISE(ABORT, 'interrupted'); END
            """)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "interrupted"):
            reserve_stock(self.db, self.first)
        self.assertEqual(read_stock(self.db, "X"), self.stock)
        self.assertEqual(decision_record(self.db, "first"), (self.first, None))
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("DROP TRIGGER interrupt")
        self.assertEqual(reserve_stock(self.db, self.first).remaining, 2)
        self.assertEqual(read_stock(self.db, "X"), Stock("X", 2, 2))

    def test_silently_skipped_writes_cannot_leave_one_half_of_a_reservation(self):
        for action in ("UPDATE ON stock", "INSERT ON reservations"):
            with self.subTest(action=action), closing(sqlite3.connect(self.db)) as db:
                db.execute(f"CREATE TRIGGER skip BEFORE {action} BEGIN SELECT RAISE(IGNORE); END")
                with self.assertRaisesRegex(ValueError, "could not"):
                    reserve_stock(self.db, self.first)
                self.assertEqual(read_stock(self.db, "X"), self.stock)
                self.assertEqual(decision_record(self.db, "first"), (self.first, None))
                db.execute("DROP TRIGGER skip")

    def test_tracked_decision_from_version_two_upgrades_only_on_confirmation(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript("DROP TABLE reservations; PRAGMA user_version = 2;")
        before = self.db.read_bytes()
        cancelled = self.run_command("--reserve", "first")
        self.assertEqual(cancelled.returncode, 3, cancelled.stderr)
        self.assertEqual(open_decision(self.db, "first"), self.first)
        self.assertEqual(self.db.read_bytes(), before)
        confirmed = self.run_command("--reserve", "first", answer="RESERVE\n")
        self.assertEqual(confirmed.returncode, 0, confirmed.stderr)
        saved, receipt = decision_record(self.db, "first")
        self.assertEqual(saved, self.first)
        self.assertEqual(receipt.sets, 4)
        self.assertEqual(read_stock(self.db, "X"), Stock("X", 2, 2))

    def test_changed_review_and_restored_count_are_rejected(self):
        with self.assertRaisesRegex(ReservationConflict, "Decision changed"):
            reserve_stock(self.db, replace(self.first, available=8))
        set_stock(self.db, "X", 3)
        restored = set_stock(self.db, "X", 6)
        with self.assertRaisesRegex(ReservationConflict, "Stock changed"):
            reserve_stock(self.db, self.first)
        result = self.run_command("--reserve", "first", answer="RESERVE\n")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("Type RESERVE", result.stdout)
        self.assertEqual(read_stock(self.db, "X"), restored)

    def test_explicit_reservation_confirmation_is_required(self):
        for answer in ("", "\n", "APPROVE\n", "reserve\n"):
            with self.subTest(answer=answer):
                result = self.run_command("--reserve", "first", answer=answer)
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertIn("reduce simulated stock from 6 to 2", result.stdout)
                self.assertIn("Reservation cancelled", result.stdout)
        self.assertEqual(decision_record(self.db, "first"), (self.first, None))
        self.assertEqual(read_stock(self.db, "X"), self.stock)

    def test_manual_or_empty_plans_cannot_reserve(self):
        order = Order("M", datetime(2026, 1, 5, 9), "M", 4)
        save_decision(self.db, "manual", compare([order], 6))
        set_stock(self.db, "M", 6)
        self.approve("empty", "E", 9)
        for name in ("manual", "empty"):
            result = self.run_command("--reserve", name, answer="RESERVE\n")
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertNotIn("Type RESERVE", result.stdout)
            self.assertIsNone(decision_record(self.db, name)[1])
        self.assertEqual(read_stock(self.db, "M"), Stock("M", 6, 1))
        self.assertEqual(read_stock(self.db, "X"), self.stock)

    def test_reservation_rejects_replacement_inputs_and_unknown_names(self):
        for args in (("missing",), ("first", "--available", "6"), ("first", "other.csv"),
                     ("first", "--promise", "A"), ("first", "--save", "other")):
            result = self.run_command("--reserve", *args, answer="RESERVE\n")
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertNotIn("Type RESERVE", result.stdout)
        self.assertEqual(read_stock(self.db, "X"), self.stock)
