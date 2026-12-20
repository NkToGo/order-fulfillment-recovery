"""Exercise a fresh folder and a transferred ZIP outside the source tree."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "install.py"


def snapshot(folder):
    return {path.relative_to(folder): path.read_bytes()
            for path in folder.rglob("*") if path.is_file()}


class InstallationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.app = self.work / "dispatch app"
        self.launch = self.app / "run.py"
        self.case = self.app / "cases/string-lights"
        self.command(INSTALL, self.app)

    def command(self, *args, cwd=None, answer="", status=0):
        # Ignore Python environment overrides and disable site packages. Leave
        # bytecode enabled to catch unintended writes inside the installation.
        result = subprocess.run(
            [sys.executable, "-E", "-s", "-S", *args], cwd=cwd or self.work,
            input=answer, text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, status, result.stderr + result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout + result.stderr

    def test_examples_and_evidence_run_without_writing_files(self):
        before = snapshot(self.work)
        demo = self.command(self.launch, "demo")
        self.assertIn("Ship 536398, 536488, 536557", demo)
        self.assertIn("oldest first | orders that fit: 2", demo)
        self.assertIn("ignoring promises | orders that fit: 4", demo)
        evidence = self.command(self.launch, "verify")
        for expected in ("Rule: 8/9", "Recorded agent: 0/9", "dispatch reports: 16/18",
                         "Mismatch: direct-assurance", "Mismatch: dispatch-notice"):
            self.assertIn(expected, evidence)
        args = [self.launch, "investigate", self.case / "orders.csv", "--on-hand", "2",
                "--dispatch", "2010-12-01", "--promise", "536398", "--json"]
        report = json.loads(self.command(*args, "--update", self.case / "supplier.txt",
                                         "--receipts", self.case / "receipts.csv", "--cutoff", "15:00"))
        self.assertEqual([row["invoice"] for row in report["ship"]], ["536398"])
        review = json.loads(self.command(*args, "--update", self.case / "supplier-conflict.txt",
                                         status=1))
        self.assertEqual(review["status"], "review")
        self.assertNotIn("ship", review)
        self.assertEqual(snapshot(self.work), before)

    def test_decisions_survive_replacement_and_use_the_working_directory(self):
        before = snapshot(self.app)
        orders = self.work / "my orders.csv"
        shutil.copyfile(self.case / "orders.csv", orders)
        self.command(self.launch, "plan", orders.name, "--promise", "536398", "--available", "6",
                     "--save", "morning", answer="APPROVE\n")
        self.assertEqual(snapshot(self.app), before)
        database = self.work / "local/decisions.sqlite3"
        saved = database.read_bytes()
        orders.unlink()
        self.app.rename(self.work / "previous")
        self.command(INSTALL, self.app)
        history = self.command(self.launch, "plan", "--open", "morning")
        self.assertIn("Approved allocation | orders that fit: 3", history)
        self.assertEqual(database.read_bytes(), saved)
        self.assertEqual(snapshot(self.app), before)

    def test_rejects_internal_database_and_existing_destinations(self):
        before = snapshot(self.app)
        args = [self.launch, "plan", "--set-stock", "22468", "--available", "6"]
        for extra, cwd in (([], self.app), (["--database", self.app / "data.db"], self.work)):
            self.assertIn("outside the application", self.command(*args, *extra, cwd=cwd, status=2))
        self.assertIn("already exists", self.command(INSTALL, self.app, status=1))
        target = self.work / "dispatch.zip"
        target.write_bytes(b"existing")
        self.assertIn("already exists", self.command(INSTALL, "--zip", target, status=1))
        self.assertEqual(target.read_bytes(), b"existing")
        self.assertEqual(snapshot(self.app), before)

    def test_transfer_contains_only_the_same_files_with_offline_links(self):
        expected = snapshot(self.app)
        # Build a second time with unrelated local files next to the named inputs.
        installer = self.app / "install.py"
        shutil.copyfile(INSTALL, installer)
        for name in (".env", "recovery/extra.py", "local/decisions.sqlite3",
                     "cases/string-lights/other.csv", "evaluation/measurements.jsonl"):
            path = self.app / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"unrelated")
        first = self.work / "copy.zip"
        second = self.work / "other.zip"
        self.command(installer, "--zip", first)
        self.command(INSTALL, "--zip", second)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        with zipfile.ZipFile(first) as archive:
            self.assertCountEqual(archive.namelist(),
                                  ["dispatch/" + path.as_posix() for path in expected])
            archive.extractall(self.work)
        installed = self.work / "dispatch"
        self.assertEqual(snapshot(installed), expected)
        self.assertEqual((installed / "walkthrough.html").read_bytes(),
                         (ROOT / "walkthrough.html").read_bytes())
        self.assertIn("Ship 536398", self.command("dispatch/run.py", "demo"))
        self.assertIn("16/18", self.command("dispatch/run.py", "verify"))
        for doc in installed.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
                if "://" not in link:
                    target = (doc.parent / link.split("#")[0]).resolve()
                    self.assertTrue(target.is_relative_to(installed.resolve()) and target.is_file(), link)
        credit = installed / "cases/string-lights/README.md"
        self.assertIn("CC BY 4.0", credit.read_text(encoding="utf-8"))

    def test_changed_example_stops_verification_and_packaging(self):
        (self.case / "supplier.txt").write_text("replacement", encoding="utf-8")
        self.assertIn("supplier.txt differs", self.command(self.launch, "verify", status=1))
        installer = self.app / "install.py"
        shutil.copyfile(INSTALL, installer)
        target = self.work / "copy.zip"
        self.assertIn("supplier.txt differs", self.command(installer, "--zip", target, status=1))
        self.assertFalse(target.exists())
