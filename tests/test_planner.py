"""Check allocation policy independently of the CSV and terminal interface."""

import json
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from itertools import product

from recovery.__main__ import read_orders
from recovery.planner import Order, compare
from scripts.verify_case import CASE


def demand(*sizes):
    start = datetime(2026, 1, 1, 9)
    return [
        Order(str(i), start + timedelta(minutes=i), "lights", size)
        for i, size in enumerate(sizes)
    ]


def shipped(plan):
    return [row.invoice for row in plan.ship]


class PlannerTests(unittest.TestCase):
    def test_exact_reference_invoices_with_shuffled_input(self):
        rows = read_orders(CASE / "orders.csv")
        case = json.loads((CASE / "scenario.json").read_text(encoding="utf-8"))
        result = compare(reversed(rows), case["sets_available"], [case["promised_invoice"]])
        expected = case["examples"]
        self.assertEqual(shipped(result.oldest_first), expected["oldest_first"])
        self.assertEqual(shipped(result.most_orders), expected["most_orders_without_promise"])
        self.assertEqual(shipped(result.protected), expected["most_orders_with_promise"])
        self.assertEqual(result.most_orders.missed_promises, ("536398",))
        self.assertEqual(result.protected.missed_promises, ())

    def test_replan_from_zero_to_surplus_without_mutating_previous_results(self):
        rows = demand(4, 3, 2)
        none = compare(rows, 0)
        limited = compare(rows, 6)
        full = compare(rows, 12)
        self.assertEqual(shipped(none.protected), [])
        self.assertEqual(shipped(limited.oldest_first), ["0", "2"])
        self.assertEqual(shipped(limited.protected), ["0", "2"])
        self.assertEqual(shipped(full.protected), ["0", "1", "2"])
        self.assertEqual(full.protected.remaining, 3)
        self.assertEqual(full.protected.waiting, ())

    def test_wait_shortages_are_individual_after_all_allocations(self):
        result = compare(demand(5, 2, 4), 3)
        for plan in (result.oldest_first, result.most_orders, result.protected):
            self.assertEqual(plan.remaining, 1)
            self.assertEqual([(w.order.invoice, w.short_by) for w in plan.waiting],
                             [("0", 4), ("2", 3)])

    def test_older_wins_even_if_a_later_choice_would_use_less_stock(self):
        # Two valid swaps should use the spare sets on the earliest invoices.
        result = compare(demand(4, 4, 4, 3, 3, 3), 11)
        self.assertEqual(shipped(result.protected), ["0", "1", "3"])

    def test_simultaneous_invoices_use_identifier_order(self):
        first, second = demand(2, 2)
        second = replace(second, issued=first.issued)
        result = compare([second, first], 2)
        self.assertEqual(shipped(result.protected), ["0"])
        self.assertEqual(shipped(result.oldest_first), ["0"])

    def test_later_promises_take_precedence_over_the_order_count(self):
        result = compare(demand(1, 1, 1, 2, 3), 5, ["4", "3"])
        self.assertEqual(shipped(result.protected), ["3", "4"])
        self.assertEqual(result.shortfall, 0)
        self.assertEqual(result.oldest_first.missed_promises, ("4",))
        self.assertEqual(result.most_orders.missed_promises, ("4",))

    def test_conflict_does_not_choose_a_promise_to_break(self):
        rows = demand(2, 3, 4)
        for stock, promised, shortfall in [(1, ["1"], 2), (5, ["1", "2"], 2)]:
            with self.subTest(stock=stock):
                result = compare(rows, stock, promised)
                self.assertIsNone(result.protected)
                self.assertEqual(result.shortfall, shortfall)
                self.assertEqual([o.invoice for o in result.commitments], promised)
                self.assertTrue(result.oldest_first.missed_promises)
                self.assertTrue(result.most_orders.missed_promises)

    def test_invalid_inputs(self):
        a, b = demand(1, 2)
        for bad in (-1, 1.5, True, "2", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                compare([a], bad)
        for bad in (0, -1, 1.5, True, "2", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                compare([replace(a, sets=bad)], 3)
        for rows in (
            [], [None], [a, a], [replace(a, invoice="")], [replace(a, stock_code=" ")],
            [replace(a, invoice="0\n")], [a, replace(b, stock_code="other")],
            [replace(a, issued="09:00")], [replace(a, issued=a.issued.replace(tzinfo=timezone.utc))],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                compare(rows, 3)
        for promises in (["missing"], ["0", "0"], "0", [None]):
            with self.subTest(promises=promises), self.assertRaises(ValueError):
                compare([a], 3, promises)

    def test_all_four_order_cases_against_exhaustive_search(self):
        # Each mask records whole orders in time order. Among equal counts,
        # True at the first differing position favors the earlier invoice.
        masks = list(product((False, True), repeat=4))
        for sizes in product(range(1, 5), repeat=4):
            rows = demand(*sizes)
            candidates = [
                (sum(size for size, keep in zip(sizes, mask) if keep), mask)
                for mask in masks
            ]
            for promises in masks:
                required = [row.invoice for row, flag in zip(rows, promises) if flag]
                eligible = [
                    (cost, mask) for cost, mask in candidates
                    if all(not p or keep for p, keep in zip(promises, mask))
                ]
                for stock in range(sum(sizes) + 1):
                    best = max((mask for cost, mask in eligible if cost <= stock),
                               key=lambda mask: (sum(mask), mask), default=None)
                    plan = compare(rows, stock, required).protected
                    actual = None if plan is None else tuple(row in plan.ship for row in rows)
                    self.assertEqual(actual, best, (sizes, required, stock))
