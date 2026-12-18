"""Exercise the same entry point as the README from a clean Python process."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.verify_case import CASE


def run_planner(*args, answer=""):
    return subprocess.run(
        [sys.executable, "-B", "-m", "recovery", *args],
        cwd=Path(__file__).resolve().parents[1], input=answer, text=True, capture_output=True,
        timeout=10,
    )


class CommandTests(unittest.TestCase):
    def test_reference_example(self):
        run = run_planner(CASE / "orders.csv", "--available", "6", "--promise", "536398")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Ship 536398, 536488, 536557", run.stdout)
        self.assertIn("Wait 536412 | needs 2, short by 2", run.stdout)
        self.assertIn("Would miss promises for 536398", run.stdout)

    def test_infeasible_promises_return_a_distinct_review_status(self):
        run = run_planner(CASE / "orders.csv", "--available", "5",
                          "--promise", "536398", "--promise", "536412")
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("536398 (4), 536412 (2)", run.stdout)
        self.assertIn("REVIEW REQUIRED | extra sets needed to keep all promises: 1", run.stdout)
        self.assertIn("No plan recommended", run.stdout)
        self.assertNotIn("Keeps all promises", run.stdout)

    def test_local_file_without_promises(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "orders.csv"
            path.write_text("sets,invoice,stock_code,issued\n3,0001,X,2026-01-01T10:00\n",
                            encoding="utf-8-sig")
            run = run_planner(path, "--available", "4")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Most whole orders | orders that fit: 1 | sets left: 1", run.stdout)
        self.assertIn("Ship 0001", run.stdout)

    def test_invalid_csv_never_prints_a_partial_result(self):
        header = "invoice,issued,stock_code,sets"
        valid = "a,2026-01-01T08:30,X,1"
        cases = [
            "", header, "invoice,issued,sets\n" + valid, header + ",sets\n" + valid + ",2",
            header + "\n" + valid + ",2", header + "\n" + valid[:-2],
            header + "\n" + valid + '\n"unfinished',
            header + "\n" + valid.replace("08:30", "25:00"),
            header + "\n" + valid + "\nb,2026-01-01T08:40,X,1.5",
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "orders.csv"
            for content in cases:
                with self.subTest(content=content):
                    path.write_text(content, encoding="utf-8")
                    run = run_planner(path, "--available", "6")
                    self.assertEqual(run.returncode, 2, run.stderr)
                    self.assertEqual(run.stdout, "")
                    self.assertNotIn("Traceback", run.stderr)


class DecisionCommandTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.db = Path(work.name) / "local #1" / "plans.sqlite3"
        self.csv = Path(work.name) / "input.csv"
        self.csv.write_bytes((CASE / "orders.csv").read_bytes())

    def command(self, *args, answer=""):
        return run_planner(*args, "--database", self.db, answer=answer)

    def test_approval_and_reopening_across_processes_without_source(self):
        saved = self.command(self.csv, "--available", "6", "--promise", "536398",
                             "--save", "morning", answer="APPROVE\n")
        self.assertEqual(saved.returncode, 0, saved.stderr)
        self.assertLess(saved.stdout.index("Recommendation for approval"),
                        saved.stdout.index("Type APPROVE"))
        self.csv.unlink()
        before = self.db.read_bytes()
        listed = self.command("--list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("22468 | morning", listed.stdout)
        opened = self.command("--open", "morning")
        self.assertEqual(opened.returncode, 0, opened.stderr)
        self.assertIn("Historical snapshot", opened.stdout)
        self.assertIn("sets available: 6", opened.stdout)
        self.assertIn("Promised invoices (sets): 536398 (4)", opened.stdout)
        self.assertIn("Ship 536398 | sets: 4 | issued 2010-12-01 10:52", opened.stdout)
        self.assertIn("Wait 536412 | needs 2, short by 2", opened.stdout)
        self.assertNotIn("Comparison only", opened.stdout)
        reviewed = saved.stdout.split("Recommendation for approval")[1].split("Type APPROVE")[0]
        self.assertEqual(opened.stdout.split("Approved allocation")[1], reviewed)
        self.assertEqual(self.db.read_bytes(), before)

    def test_existing_name_fails_before_asking_for_another_approval(self):
        args = (self.csv, "--available", "6", "--save", "morning")
        first = self.command(*args, answer="APPROVE\n")
        self.assertEqual(first.returncode, 0, first.stderr)
        again = self.command(*args)
        self.assertEqual(again.returncode, 2, again.stderr)
        self.assertIn("already exists", again.stderr)
        self.assertNotIn("Type APPROVE", again.stdout)

    def test_cancellation_and_eof_never_create_a_database(self):
        for answer in ("", "\n", "yes\n", "approve\n"):
            with self.subTest(answer=answer):
                result = self.command(self.csv, "--available", "6", "--save", "test",
                                      answer=answer)
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertIn("Nothing saved", result.stdout)
                self.assertFalse(self.db.parent.exists())

    def test_conflict_cannot_be_approved(self):
        result = self.command(self.csv, "--available", "3", "--promise", "536398",
                              "--save", "test", answer="APPROVE\n")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("REVIEW REQUIRED", result.stdout)
        self.assertNotIn("Type APPROVE", result.stdout)
        self.assertFalse(self.db.exists())

    def test_local_count_is_used_across_processes_and_preserved_in_history(self):
        count = self.command("--set-stock", "22468", "--available", "6")
        self.assertEqual(count.returncode, 0, count.stderr)
        self.assertIn("6 sets (revision 1)", count.stdout)
        before = self.db.read_bytes()
        plan = self.command(self.csv, "--promise", "536398")
        self.assertEqual(plan.returncode, 0, plan.stderr)
        self.assertIn("Ship 536398, 536488, 536557", plan.stdout)
        self.assertEqual(self.db.read_bytes(), before)
        saved = self.command(self.csv, "--promise", "536398", "--save", "morning",
                             answer="APPROVE\n")
        self.assertEqual(saved.returncode, 0, saved.stderr)
        changed = self.command("--set-stock", "22468", "--available", "4")
        self.assertEqual(changed.returncode, 0, changed.stderr)
        opened = self.command("--open", "morning")
        self.assertEqual(opened.returncode, 0, opened.stderr)
        self.assertIn("Simulated stock revision 1 at approval", opened.stdout)
        self.assertIn("sets available: 6", opened.stdout)

    def test_explicit_count_cannot_override_local_stock_on_approval(self):
        self.assertEqual(self.command("--set-stock", "22468", "--available", "4").returncode, 0)
        result = self.command(self.csv, "--available", "6", "--save", "test", answer="APPROVE\n")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("local count for '22468' is 4", result.stderr)
        self.assertNotIn("Type APPROVE", result.stdout)
        self.assertNotIn("test", self.command("--list").stdout)

    def test_read_only_modes_and_argument_errors_never_create_a_database(self):
        self.assertIn("No decisions saved", self.command("--list").stdout)
        for args in (
            ("--open", "unknown"), ("--open", "test", "--available", "4"),
            ("--list", "--save", "test"), ("--list", self.csv), ("--list", "--promise", "A"),
            ("--set-stock", "X"), ("--set-stock", "X", "--available", "-1"),
            ("--set-stock", "X", "--available", "1", "--promise", "A"),
            (self.csv, "--set-stock", "X", "--available", "1"), (self.csv,),
            (self.csv, "--available", "6", "--save", " "), (self.csv, "--available", "6"),
        ):
            with self.subTest(args=args):
                run = self.command(*args, answer="APPROVE\n")
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertNotIn("Traceback", run.stderr)
                self.assertFalse(self.db.exists())
