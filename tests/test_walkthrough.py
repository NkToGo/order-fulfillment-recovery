"""Compare the offline walkthrough's calculations with the dispatch commands."""

import json
import shutil
import subprocess
import unittest
from datetime import time

from recovery.investigation import Investigation, investigate
from recovery.orders import read_orders
from recovery.planner import compare
from recovery.receipts import read_receipts, reconcile
from scripts.verify_case import CASE


PAGE = CASE.parents[1] / "walkthrough.html"
NODE = shutil.which("node") or shutil.which("node.exe")


@unittest.skipUnless(NODE, "Node.js is needed to exercise the browser calculations")
class WalkthroughTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Run the actual inline model, without a DOM or external dependencies.
        html = PAGE.read_text(encoding="utf-8")
        model = html.split('<script id="model">', 1)[1].split("</script>", 1)[0]
        exercise = """
        console.log(JSON.stringify({
          orders, receipts, updates, opening, promise,
          counts: Array.from({length: 11}, (_, n) => evaluate(0, n)),
          forecast: evaluate(1, 0, true),
          shelf: evaluate(1, 0, false),
          arrivals: ["14:45", "15:00", "15:20"].map(t => [t, evaluate(2, 0, true, t)]),
          conflict: evaluate(3, 10, true)
        }));
        """
        run = subprocess.run([NODE, "-"], input=model + exercise, capture_output=True,
                             text=True, timeout=10)
        if run.returncode:
            raise AssertionError(run.stderr)
        cls.demo = json.loads(run.stdout)
        cls.orders = tuple(read_orders(CASE / "orders.csv"))
        cls.receipts = list(read_receipts(CASE / "receipts.csv"))
        scenario = json.loads((CASE / "scenario.json").read_text(encoding="utf-8"))
        cls.promise = scenario["promised_invoice"]

    def case(self, filename="supplier.txt"):
        return Investigation(self.orders, 2, self.orders[0].issued.date(), (self.promise,),
                             (CASE / filename).read_text(encoding="utf-8"))

    def test_published_inputs(self):
        self.assertEqual(self.demo["orders"], [
            {"id": row.invoice, "time": row.issued.strftime("%H:%M"), "sets": row.sets}
            for row in self.orders
        ])
        self.assertEqual(self.demo["promise"]["id"], self.promise)
        self.assertEqual(self.demo["opening"], self.case().on_hand)
        self.assertEqual(self.demo["receipts"], [
            {"time": row.received_at.strftime("%H:%M"), "sets": row.sets} for row in self.receipts
        ])
        self.assertEqual(self.demo["updates"][0], self.case().update.strip())
        self.assertEqual(self.demo["updates"], self.case("supplier-conflict.txt").update.splitlines())

    def assert_plans(self, result, available):
        self.assertEqual(result["available"], available)
        comparison = compare(self.orders, available, [self.promise])
        if comparison.protected is None:
            self.assertEqual(result["review"], "shortage")
            self.assertEqual(result["shortfall"], comparison.shortfall)
            self.assertNotIn("plans", result)
            return
        expected = [comparison.protected, comparison.oldest_first, comparison.most_orders]
        for group, plan in zip(result["plans"], expected, strict=True):
            self.assertEqual([row["id"] for row in group], [row.invoice for row in plan.ship])
            self.assertEqual(available - sum(row["sets"] for row in group), plan.remaining)

    def test_every_stock_count_and_comparison(self):
        for count, result in enumerate(self.demo["counts"]):
            with self.subTest(count=count):
                self.assert_plans(result, count)
                self.assertFalse(result.get("conditional"))

    def test_expected_delivery_and_stock_alone(self):
        report = investigate(self.case())
        self.assertEqual(report["status"], "conditional")
        self.assertTrue(self.demo["forecast"]["conditional"])
        self.assert_plans(self.demo["forecast"], report["planning_sets"])
        self.assert_plans(self.demo["shelf"], report["on_hand"])

    def test_receipts_at_all_cutoffs(self):
        for cutoff, result in self.demo["arrivals"]:
            with self.subTest(cutoff=cutoff):
                report = reconcile(self.case(), self.receipts, time.fromisoformat(cutoff))
                self.assertEqual("review" in result, report["status"] == "review")
                self.assertFalse(result.get("conditional"))
                self.assert_plans(result, report["planning_sets"])

    def test_conflicting_updates_withhold_the_entire_plan(self):
        report = investigate(self.case("supplier-conflict.txt"))
        self.assertEqual(report["status"], "review")
        self.assertEqual(report["review_lines"], [1, 2])
        self.assertNotIn("planning_sets", report)
        self.assertEqual(self.demo["conflict"], {"available": None, "review": "conflict"})
