"""Compare whole-order shipping plans for one product. No stock is reserved."""

import argparse
import csv
import sqlite3
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from .decisions import check_destination, list_decisions, open_decision, save_decision
from .planner import Comparison, Order, Plan, compare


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


def show_plan(title: str, plan: Plan, *, detail: bool = False) -> None:
    print(f"\n{title} | orders that fit: {len(plan.ship)} | sets left: {plan.remaining}")
    if plan.missed_promises:
        print("  Would miss promises for " + ", ".join(plan.missed_promises))
    if detail and plan.ship:
        for order in plan.ship:
            print(f"  Ship {order.invoice} | sets: {order.sets} | issued {order.issued:%Y-%m-%d %H:%M}")
    else:
        print("  Ship " + (", ".join(order.invoice for order in plan.ship) or "none"))
    for wait in plan.waiting:
        issued = f" | issued {wait.order.issued:%Y-%m-%d %H:%M}" if detail else ""
        print(f"  Wait {wait.order.invoice} | needs {wait.order.sets}, "
              f"short by {wait.short_by} after allocation{issued}")


def show_inputs(rows: Sequence[Order], available: int, commitments: tuple[Order, ...]) -> None:
    print(f"Product {rows[0].stock_code} | sets available: {available} | "
          f"sets requested: {sum(row.sets for row in rows)}")
    if commitments:
        print("Promised invoices (sets): " + ", ".join(
            f"{row.invoice} ({row.sets})" for row in commitments
        ))


def review(result: Comparison, database: Path, name: str) -> int:
    if result.protected is None:
        return 1
    print(f"\nReview {name!r} for {database}. No stock will be reserved.")
    show_plan("Recommendation for approval", result.protected, detail=True)
    try:
        answer = input("Type APPROVE to save this decision, or press Enter to cancel: ")
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer != "APPROVE":
        print("Decision cancelled. Nothing saved.")
        return 3
    save_decision(database, name, result)
    print(f"Saved decision {name!r} in {database}.")
    return 0


def run(args: argparse.Namespace) -> int:
    database = args.database or Path("local/decisions.sqlite3")
    if args.open is not None or args.list:
        if args.orders is not None or args.available is not None or args.promise:
            raise ValueError("open or list saved decisions without new order or stock inputs")
        if args.list:
            if not database.exists():
                print(f"No decisions saved in {database}.")
                return 0
            for name, approved, code in list_decisions(database):
                print(f"{approved} | {code} | {name}")
        else:
            saved = open_decision(database, args.open)
            print(f"Decision {saved.name!r} | approved {saved.approved_utc.isoformat()}")
            print("Historical snapshot. Check current stock before using this plan.")
            show_inputs(saved.orders, saved.available, saved.commitments)
            show_plan("Approved allocation", saved.plan, detail=True)
        return 0

    if args.orders is None or args.available is None:
        raise ValueError("planning requires an orders CSV and --available")
    if args.save is not None:
        check_destination(database, args.save)
    elif args.database is not None:
        raise ValueError("use --database with --save, --open or --list")
    rows = read_orders(args.orders)
    result = compare(rows, args.available, args.promise)
    show_inputs(rows, args.available, result.commitments)
    if result.protected is None:
        print(f"REVIEW REQUIRED | extra sets needed to keep all promises: {result.shortfall}")
        print("No plan recommended. Review the stock or commitments before proceeding.")
    elif args.save is None:
        title = "Keeps all promises" if result.commitments else "Most whole orders"
        show_plan(title, result.protected)

    show_plan("Comparison only: oldest first", result.oldest_first)
    if result.commitments:
        show_plan("Comparison only: most orders ignoring promises", result.most_orders)
    if result.protected is None:
        return 1
    if args.save is not None:
        return review(result, database, args.save)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m recovery", description=__doc__,
                                     allow_abbrev=False)
    parser.add_argument("orders", type=Path, nargs="?", help="CSV with invoice, issued, stock_code, sets")
    parser.add_argument("--available", type=int, help="sets on hand")
    parser.add_argument("--promise", action="append", default=[], metavar="INVOICE",
                        help="protect this invoice (repeat for each promise)")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--save", metavar="NAME", help="review and approve a new decision")
    action.add_argument("--open", metavar="NAME", help="reopen a saved decision")
    action.add_argument("--list", action="store_true", help="list saved decisions")
    parser.add_argument("--database", type=Path, help="SQLite file (default: local/decisions.sqlite3)")
    try:
        return run(parser.parse_args())
    except (OSError, ValueError, csv.Error, sqlite3.Error, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
