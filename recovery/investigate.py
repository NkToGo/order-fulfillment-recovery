"""Check one supplier confirmation against stock and promises without saving a plan."""

import argparse
import csv
import json
from datetime import date
from pathlib import Path

from .agent import LocalModel, run_agent
from .investigation import Investigation, investigate
from .orders import read_orders


def show_report(report: dict) -> None:
    if "error" in report:
        print(f"REVIEW REQUIRED | {report['reason']} ({report['error']})")
        return
    print(f"Product {report['stock_code']} | dispatch {report['dispatch']} | "
          f"sets requested: {report['demand']} | on hand: {report['on_hand']}")
    promised = ", ".join(f"{p['invoice']} ({p['sets']})" for p in report["promises"])
    print(f"Promised invoices (sets): {promised or 'none'}")
    if report["promises"]:
        print(f"Sets promised: {report['promised_sets']} | "
              f"shortfall before delivery: {report['shortfall_on_hand']}")
    if "evidence" in report:
        source = report["evidence"]
        print(f"Supplier update, line {source['line']} | {source['quote']}")
    if "planning_sets" in report:
        print(f"Planning stock: {report['on_hand']} on hand + "
              f"{report['expected_by_dispatch']} expected by dispatch = {report['planning_sets']}")
    if report["status"] == "review":
        print(f"REVIEW REQUIRED | {report['reason']}")
        if report.get("review_lines"):
            print("Check supplier lines " + ", ".join(map(str, report["review_lines"])))
        if "shortfall" in report:
            print(f"Extra sets needed for the promised orders: {report['shortfall']}")
        return
    if report["status"] == "conditional":
        print("Conditional plan. Verify receipt before relying on these shipments.")
    else:
        print("The delivery is later than dispatch. Only stock on hand counts.")
    for row in report["ship"]:
        print(f"  Ship {row['invoice']} | sets: {row['sets']}")
    for row in report["waiting"]:
        print(f"  Wait {row['invoice']} | needs {row['sets']}, short by {row['short_by']}")
    print(f"Orders that fit: {len(report['ship'])} | sets left: {report['remaining']}")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m recovery.investigate",
                                     description=__doc__, allow_abbrev=False)
    parser.add_argument("orders", type=Path, help="single-product orders CSV")
    parser.add_argument("--update", type=Path, required=True, help="local supplier text file")
    parser.add_argument("--on-hand", type=int, required=True, help="sets excluding this delivery")
    parser.add_argument("--dispatch", required=True, help="dispatch day (YYYY-MM-DD)")
    parser.add_argument("--promise", action="append", default=[], metavar="INVOICE",
                        help="repeat for every promised order")
    parser.add_argument("--json", action="store_true", help="print a structured report")
    parser.add_argument("--local-agent", type=int, metavar="PORT",
                        help="use a trusted local model on 127.0.0.1 instead of the rule")
    args = parser.parse_args()
    try:
        dispatch = date.fromisoformat(args.dispatch)
        if dispatch.isoformat() != args.dispatch:
            raise ValueError("use YYYY-MM-DD for the dispatch day")
        case = Investigation(
            orders=tuple(read_orders(args.orders)), on_hand=args.on_hand, dispatch=dispatch,
            promises=tuple(args.promise), update=args.update.read_text(encoding="utf-8-sig"),
        )
        if args.local_agent is None:
            report = investigate(case)
        else:
            run = run_agent(case, LocalModel(args.local_agent))
            report = {**run.report, "actions": run.actions}
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        show_report(report)
    return 1 if report["status"] == "review" else 0


if __name__ == "__main__":
    raise SystemExit(main())
