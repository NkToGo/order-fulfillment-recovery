"""Reconcile one confirmed delivery with a read-only warehouse receipt log."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path

from .investigation import Investigation, parse_confirmation, shipment_report
from .orders import stock_rows
from .planner import is_identifier


@dataclass(frozen=True)
class Receipt:
    receipt_id: str
    stock_code: str
    received_at: datetime
    sets: int

    def __post_init__(self):
        if not is_identifier(self.receipt_id) or not is_identifier(self.stock_code):
            raise ValueError("use nonempty, unpadded receipt and product identifiers")
        if (type(self.received_at) is not datetime or self.received_at.tzinfo is not None
                or self.received_at.second or self.received_at.microsecond):
            raise ValueError("use warehouse local time to the minute for received_at")
        if type(self.sets) is not int or self.sets <= 0:
            raise ValueError("received sets must be a positive whole number")


def read_receipts(path: Path) -> list[Receipt]:
    return [Receipt(key, code, when, sets)
            for key, when, code, sets in stock_rows(path, "receipt_id", "received_at")]


def reconcile(case: Investigation, receipts: Iterable[Receipt], cutoff: time) -> dict:
    """Count distinct receipts through the cutoff, excluding any unreceived balance."""
    if type(cutoff) is not time or cutoff.tzinfo is not None or cutoff.second or cutoff.microsecond:
        raise ValueError("use warehouse local time to the minute for the cutoff")
    deadline = datetime.combine(case.dispatch, cutoff)
    if any(order.issued > deadline for order in case.orders):
        raise ValueError("the cutoff cannot precede an invoice time")
    report = {
        **case.call("check_stock", {}),
        **case.call("check_commitments", {}),
        "cutoff": deadline.isoformat(timespec="minutes"),
    }
    lines = case.call("inspect_update", {})["lines"]
    claim = parse_confirmation(lines, report["stock_code"])
    if "reason" in claim:
        return {**report, **claim}
    report["evidence"] = {**claim, "quote": lines[claim["line"] - 1]["text"]}

    unique = {}
    duplicates = 0
    for row in receipts:
        if not isinstance(row, Receipt):
            raise ValueError("expected a Receipt for each arrival")
        if row.stock_code != report["stock_code"]:
            return {**report, "status": "review",
                    "reason": f"Receipt {row.receipt_id} is for a different product."}
        if row.receipt_id in unique:
            if unique[row.receipt_id] != row:
                return {**report, "status": "review",
                        "reason": f"Conflicting entries for receipt {row.receipt_id}."}
            duplicates += 1
        else:
            unique[row.receipt_id] = row

    total = sum(row.sets for row in unique.values())
    if total > claim["sets"]:
        return {**report, "status": "review",
                "reason": f"Receipts total {total} sets, above the confirmed {claim['sets']}. "
                          "Check which receipts belong to this delivery."}

    counted = sum(row.sets for row in unique.values() if row.received_at <= deadline)
    return {
        **report,
        "receipts": [
            {"receipt_id": row.receipt_id, "sets": row.sets,
             "received_at": row.received_at.isoformat(timespec="minutes"),
             "counted": row.received_at <= deadline}
            for row in unique.values()
        ],
        "duplicate_rows_ignored": duplicates,
        "received_by_cutoff": counted,
        "received_late": total - counted,
        "unreceived": claim["sets"] - total,
        **shipment_report(case, case.on_hand + counted, "at_cutoff"),
    }
