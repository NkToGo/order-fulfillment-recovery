"""Compare whole-order shipping plans for one product. No stock is reserved."""

import argparse
import csv
from datetime import datetime
from pathlib import Path

from .planner import Order, Plan, compare


def read_orders(path: Path) -> list[Order]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        fields = reader.fieldnames or []
        required = {"invoice", "issued", "stock_code", "sets"}
        if not required.issubset(fields) or len(fields) != len(set(fields)):
            raise ValueError("use unique CSV headers including invoice, issued, stock_code, sets")

        orders = []
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"line {reader.line_num}: wrong number of columns")
            try:
                issued = datetime.strptime(row["issued"], "%Y-%m-%dT%H:%M")
                if issued.isoformat(timespec="minutes") != row["issued"]:
                    raise ValueError
            except ValueError:
                raise ValueError(f"line {reader.line_num}: use YYYY-MM-DDTHH:MM for issued") from None
            if not row["sets"].isascii() or not row["sets"].isdecimal():
                raise ValueError(f"line {reader.line_num}: expected a whole number of sets")
            orders.append(Order(row["invoice"], issued, row["stock_code"], int(row["sets"])))
        return orders


def show_plan(title: str, plan: Plan) -> None:
    print(f"\n{title} | orders that fit: {len(plan.ship)} | sets left: {plan.remaining}")
    if plan.missed_promises:
        print("  Would miss promises for " + ", ".join(plan.missed_promises))
    print("  Ship " + (", ".join(order.invoice for order in plan.ship) or "none"))
    for wait in plan.waiting:
        print(f"  Wait {wait.order.invoice} | needs {wait.order.sets}, "
              f"short by {wait.short_by} after allocation")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m recovery", description=__doc__,
                                     allow_abbrev=False)
    parser.add_argument("orders", type=Path, help="CSV with invoice, issued, stock_code, sets")
    parser.add_argument("--available", type=int, required=True, help="sets on hand")
    parser.add_argument("--promise", action="append", default=[], metavar="INVOICE",
                        help="protect this invoice (repeat for each promise)")
    args = parser.parse_args()
    try:
        rows = read_orders(args.orders)
        result = compare(rows, args.available, args.promise)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))

    print(f"Product {rows[0].stock_code} | sets available: {args.available} | "
          f"sets requested: {sum(row.sets for row in rows)}")
    if result.commitments:
        print("Promised invoices (sets): " + ", ".join(
            f"{row.invoice} ({row.sets})" for row in result.commitments
        ))
    if result.protected is None:
        print(f"REVIEW REQUIRED | extra sets needed to keep all promises: {result.shortfall}")
        print("No plan recommended. Review the stock or commitments before proceeding.")
    elif result.commitments:
        show_plan("Keeps all promises", result.protected)
    else:
        show_plan("Most whole orders", result.most_orders)

    show_plan("Comparison only: oldest first", result.oldest_first)
    if result.commitments:
        show_plan("Comparison only: most orders ignoring promises", result.most_orders)
    return 1 if result.protected is None else 0


if __name__ == "__main__":
    raise SystemExit(main())
