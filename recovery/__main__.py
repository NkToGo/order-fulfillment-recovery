"""Plan whole orders for one product and optionally reserve simulated stock."""

import argparse
import csv
import sqlite3
from collections.abc import Sequence
from pathlib import Path

from .decisions import (
    Reservation, ReservationConflict, StockChanged, check_destination, decision_record,
    list_decisions, read_stock, reserve_stock, save_decision, set_stock,
)
from .orders import read_orders
from .planner import Comparison, Order, Plan, compare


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


def show_options(result: Comparison, *, saving: bool) -> None:
    if result.protected is None:
        print(f"REVIEW REQUIRED | extra sets needed to keep all promises: {result.shortfall}")
        print("No plan recommended. Review the stock or commitments before proceeding.")
    elif not saving:
        title = "Keeps all promises" if result.commitments else "Most whole orders"
        show_plan(title, result.protected)

    show_plan("Comparison only: oldest first", result.oldest_first)
    if result.commitments:
        show_plan("Comparison only: most orders ignoring promises", result.most_orders)


def approve(plan: Plan, database: Path, name: str) -> bool:
    print(f"\nReview {name!r} for {database}. No stock will be reserved.")
    show_plan("Recommendation for approval", plan, detail=True)
    try:
        return input("Type APPROVE to save this decision, or press Enter to cancel: ") == "APPROVE"
    except (EOFError, KeyboardInterrupt):
        return False


def plan_orders(args: argparse.Namespace, database: Path) -> int:
    if args.orders is None:
        raise ValueError("planning requires an orders CSV")
    saving = args.save is not None
    if saving:
        check_destination(database, args.save)
    elif args.database is not None and args.available is not None:
        raise ValueError("omit --available to plan with stock from --database")
    rows = read_orders(args.orders)
    if not rows:
        raise ValueError("provide at least one order")
    code = rows[0].stock_code
    stock = read_stock(database, code) if saving or args.available is None else None
    if stock is None and args.available is None:
        raise ValueError(f"no local count for {code!r}. Supply --available or use --set-stock first")
    if stock is not None and args.available is not None and args.available != stock.available:
        raise ValueError(f"local count for {code!r} is {stock.available}. "
                         "Omit --available to use it or update it with --set-stock")

    while True:
        available = stock.available if stock else args.available
        result = compare(rows, available, args.promise)
        show_inputs(rows, available, result.commitments)
        if stock:
            print(f"Simulated stock revision {stock.revision} in {database}")
        elif saving:
            print("Manual count. No local stock recorded for this product.")
        show_options(result, saving=saving)
        if result.protected is None:
            return 1
        if not saving:
            return 0
        if not approve(result.protected, database, args.save):
            print("Decision cancelled. Nothing saved.")
            return 3
        try:
            save_decision(database, args.save, result, stock=stock)
        except StockChanged as change:
            previous = f"revision {stock.revision}" if stock else "manual count"
            stock = change.current
            print(f"\nStock changed during review for {code}: {available} -> {stock.available} sets "
                  f"({previous} -> revision {stock.revision}).")
            print("Previous approval discarded. Nothing saved. Rechecking promises.\n")
            continue
        print(f"Saved decision {args.save!r} in {database}.")
        return 0


def show_receipt(receipt: Reservation) -> None:
    print(f"Reservation {receipt.decision!r} | recorded {receipt.reserved_utc.isoformat()}")
    print(f"Sets reserved: {receipt.sets} | sets left at reservation: {receipt.remaining} | "
          f"stock revision: {receipt.stock_revision}")


def reserve(database: Path, name: str) -> int:
    try:
        saved, receipt = decision_record(database, name, for_reservation=True)
        if receipt is not None:
            print("Already reserved. No additional stock deducted.")
            show_receipt(receipt)
            return 0

        print(f"Review reservation {name!r} in {database}.")
        show_inputs(saved.orders, saved.available, saved.commitments)
        show_plan("Approved allocation", saved.plan, detail=True)
        quantity = saved.available - saved.plan.remaining
        print(f"Reserving {quantity} sets will reduce simulated stock from "
              f"{saved.available} to {saved.plan.remaining}.")
        try:
            answer = input("Type RESERVE to confirm, or press Enter to cancel: ")
        except (EOFError, KeyboardInterrupt):
            answer = ""
        if answer != "RESERVE":
            print("Reservation cancelled.")
            return 3
        show_receipt(reserve_stock(database, saved))
        return 0
    except ReservationConflict as conflict:
        print(f"REVIEW REQUIRED | {conflict}")
        print("No reservation made.")
        return 1


def run(args: argparse.Namespace, *, application: Path | None = None) -> int:
    database = args.database or Path("local/decisions.sqlite3")
    uses_database = args.available is None or args.save is not None or args.set_stock is not None
    if application is not None and uses_database and database.resolve().is_relative_to(application):
        raise ValueError("use a working folder or --database outside the application folder")
    if args.set_stock is not None:
        if args.orders is not None or args.promise or args.available is None:
            raise ValueError("use --set-stock CODE with --available COUNT and no orders or promises")
        stock = set_stock(database, args.set_stock, args.available)
        print(f"Simulated stock for {stock.stock_code}: {stock.available} sets "
              f"(revision {stock.revision}) in {database}.")
        return 0
    if args.open is not None or args.list or args.reserve is not None:
        if args.orders is not None or args.available is not None or args.promise:
            raise ValueError("use a saved decision without new order or stock inputs")
        if args.reserve is not None:
            return reserve(database, args.reserve)
        if args.list:
            if not database.exists():
                print(f"No decisions saved in {database}.")
                return 0
            for name, approved, code in list_decisions(database):
                print(f"{approved} | {code} | {name}")
        else:
            saved, receipt = decision_record(database, args.open)
            print(f"Decision {saved.name!r} | approved {saved.approved_utc.isoformat()}")
            print("Historical snapshot. Check current stock before using this plan.")
            if saved.stock_revision is not None:
                print(f"Simulated stock revision {saved.stock_revision} at approval")
            if receipt is not None:
                show_receipt(receipt)
            show_inputs(saved.orders, saved.available, saved.commitments)
            show_plan("Approved allocation", saved.plan, detail=True)
        return 0

    return plan_orders(args, database)


def main(argv=None, *, prog="python -m recovery", application: Path | None = None) -> int:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__, allow_abbrev=False)
    parser.add_argument("orders", type=Path, nargs="?", help="CSV with invoice, issued, stock_code, sets")
    parser.add_argument("--available", type=int, help="sets on hand (default: stored local count)")
    parser.add_argument("--promise", action="append", default=[], metavar="INVOICE",
                        help="protect this invoice (repeat for each promise)")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--set-stock", metavar="CODE",
                        help="set this product's simulated count to --available")
    action.add_argument("--save", metavar="NAME", help="review and approve a new decision")
    action.add_argument("--reserve", metavar="NAME",
                        help="confirm a simulated stock reservation for a saved decision")
    action.add_argument("--open", metavar="NAME", help="reopen a saved decision")
    action.add_argument("--list", action="store_true", help="list saved decisions")
    parser.add_argument("--database", type=Path, help="SQLite file (default: local/decisions.sqlite3)")
    try:
        return run(parser.parse_args(argv), application=application)
    except (OSError, ValueError, csv.Error, sqlite3.Error, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
