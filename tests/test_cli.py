"""Exercise the same entry point as the README from a clean Python process."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.verify_case import CASE


def run_planner(*args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "recovery", *args],
        cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True, timeout=10,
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
