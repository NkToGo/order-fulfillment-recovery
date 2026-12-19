"""Read-only investigation of a single dispatch snapshot and supplier update."""

import re
from dataclasses import dataclass
from datetime import date

from .planner import Order, compare, validate_orders


# Match the entire confirmation. A substring could omit a cancellation or condition.
_CONFIRMATION = re.compile(
    r"We confirm delivery of (?P<sets>[1-9][0-9]*) sets? of (?P<code>\S+) "
    r"before dispatch on (?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2})\.?"
)


def _review(reason: str) -> dict:
    return {"status": "review", "reason": reason}


def parse_confirmation(lines: list[dict], code: str) -> dict:
    """Require one unambiguous supplier commitment for the product."""
    notices = [line for line in lines if line["text"].strip()]
    references = [line["line"] for line in notices]

    def unclear(reason: str) -> dict:
        return {**_review(reason), "review_lines": references}

    if len(notices) > 1:
        matches = [_CONFIRMATION.fullmatch(line["text"].strip()) for line in notices]
        if all(matches) and len({match.groups() for match in matches}) > 1:
            return unclear("Supplier confirmations disagree. Verify the product, quantity and date.")
    if len(notices) != 1:
        return unclear("Check the supplier update. Expected one delivery confirmation.")
    source = notices[0]
    match = _CONFIRMATION.fullmatch(source["text"].strip())
    if not match:
        return unclear("Verify the product, quantity and delivery date with the supplier.")
    if match["code"] != code:
        return unclear("The confirmed product differs from the product on the orders.")
    try:
        delivery = date.fromisoformat(match["day"])
        sets = int(match["sets"])
    except ValueError:
        return unclear("Check the delivery date and number of sets.")
    return {"line": source["line"], "sets": sets, "delivery_date": delivery.isoformat()}


@dataclass(frozen=True)
class Investigation:
    """The host supplies the data once. Tool calls cannot select files or change it."""

    orders: tuple[Order, ...]
    on_hand: int
    dispatch: date
    promises: tuple[str, ...]
    update: str

    def __post_init__(self):
        if type(self.on_hand) is not int or self.on_hand < 0:
            raise ValueError("stock on hand must be a nonnegative integer")
        if type(self.dispatch) is not date:
            raise ValueError("provide a dispatch date")
        if not isinstance(self.update, str):
            raise ValueError("provide a text update")
        if not isinstance(self.orders, tuple) or not isinstance(self.promises, tuple):
            raise ValueError("supply orders and promises as tuples")
        validate_orders(list(self.orders), self.promises)
        if any(order.issued.date() > self.dispatch for order in self.orders):
            raise ValueError("dispatch cannot precede an invoice date")

    def call(self, name: str, arguments: dict) -> dict:
        """Dispatch only the four supported calls with JSON-compatible arguments."""
        if not isinstance(arguments, dict):
            raise ValueError("tool arguments must be an object")
        if name == "request_plan":
            if arguments.keys() != {"line", "sets", "delivery_date"}:
                raise ValueError("request_plan takes line, sets and delivery_date")
            return self._request_plan(arguments)
        if arguments:
            raise ValueError("unexpected tool arguments")
        if name == "inspect_update":
            return {"lines": [
                {"line": n, "text": text}
                for n, text in enumerate(self.update.splitlines(), start=1)
            ]}
        if name == "check_stock":
            return {
                "stock_code": self.orders[0].stock_code,
                "dispatch": self.dispatch.isoformat(),
                "on_hand": self.on_hand,
                "demand": sum(row.sets for row in self.orders),
            }
        if name == "check_commitments":
            required = set(self.promises)
            promises = [
                {"invoice": row.invoice, "sets": row.sets}
                for row in self.orders if row.invoice in required
            ]
            total = sum(row["sets"] for row in promises)
            return {"promises": promises, "promised_sets": total,
                    "shortfall_on_hand": max(0, total - self.on_hand)}
        raise ValueError("unknown investigation tool")

    def _request_plan(self, claim: dict) -> dict:
        lines = self.call("inspect_update", {})["lines"]
        verified = parse_confirmation(lines, self.orders[0].stock_code)
        if "reason" in verified:
            return verified
        if (type(claim["line"]) is not int or type(claim["sets"]) is not int
                or claim != verified):
            return _review("The cited line does not support the proposed quantity and date.")

        delivery = date.fromisoformat(verified["delivery_date"])
        evidence = {**verified, "quote": lines[verified["line"] - 1]["text"]}
        if delivery < self.dispatch:
            return {**_review("Check whether the earlier delivery is already in stock."),
                    "evidence": evidence}

        incoming = verified["sets"] if delivery == self.dispatch else 0
        available = self.on_hand + incoming
        status = "conditional" if incoming else "on_hand_only"
        return {"evidence": evidence, "expected_by_dispatch": incoming,
                **shipment_report(self, available, status)}


def shipment_report(case: Investigation, available: int, status: str) -> dict:
    """Apply the same whole-order and promise rules to a verified stock basis."""
    result = compare(case.orders, available, case.promises)
    plan = result.protected
    if plan is None:
        return {"planning_sets": available, **_review("Stock cannot cover all dispatch promises."),
                "shortfall": result.shortfall}
    return {
        "planning_sets": available,
        "status": status,
        "ship": [{"invoice": row.invoice, "sets": row.sets} for row in plan.ship],
        "waiting": [
            {"invoice": wait.order.invoice, "sets": wait.order.sets, "short_by": wait.short_by}
            for wait in plan.waiting
        ],
        "remaining": plan.remaining,
    }


def investigate(case: Investigation) -> dict:
    """Use a deterministic rule to propose a claim through the same tool interface."""
    update = case.call("inspect_update", {})
    stock = case.call("check_stock", {})
    commitments = case.call("check_commitments", {})
    claim = parse_confirmation(update["lines"], stock["stock_code"])
    result = claim if "reason" in claim else case.call("request_plan", claim)
    return {**stock, **commitments, **result}
