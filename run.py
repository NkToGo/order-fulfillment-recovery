"""Plan a dispatch, investigate a delivery or check the offline examples."""

import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def verify() -> None:
    from evaluation import compare
    from evaluation.holdout import score
    from scripts.published import published_inputs
    from scripts.verify_case import verify as verify_case

    published_inputs()
    oldest, best, protected = verify_case()
    print(f"Five invoices verified. Oldest first: {oldest}, most orders: {best}, "
          f"keeping the promise: {protected}.")
    results = compare.replay_all(compare.HERE / "actions.jsonl")
    print("Simulated supplier updates (offline replay)")
    for label, key in (("Rule", "rule"), ("Recorded agent", "agent")):
        matched = sum(row[key]["outcome"] for row in results)
        print(f"  {label}: {matched}/{len(results)} outcomes matched.")
    rows = score.assess(score.HERE / "observations.jsonl")
    totals = score.summarize(rows)
    print(f"Recorded dispatch reports: {totals['correct']}/{totals['cases']} matched.")
    for row in rows:
        if not row["correct"]:
            print(f"  Mismatch: {row['id']}")


def main() -> int:
    # Keep a portable installation read-only, including on the first run.
    sys.dont_write_bytecode = True
    prog = f"python {sys.argv[0]}"
    # Keep the same options and help text as the module commands.
    if sys.argv[1:2] == ["plan"]:
        from recovery.__main__ import main as plan
        return plan(sys.argv[2:], prog=f"{prog} plan", application=ROOT)
    if sys.argv[1:2] == ["investigate"]:
        from recovery.investigate import main as investigate
        return investigate(sys.argv[2:], prog=f"{prog} investigate")

    parser = argparse.ArgumentParser(prog=prog, description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="compare three plans for the five example orders")
    commands.add_parser("verify", help="check the invoices and score the recorded evidence")
    commands.add_parser("plan", help="plan orders and manage local decisions")
    commands.add_parser("investigate", help="check supplier updates and warehouse receipts")
    command = parser.parse_args().command
    try:
        if command == "verify":
            verify()
            return 0
        from recovery.__main__ import main as plan
        from scripts.verify_case import CASE, verify as verify_case
        verify_case()
        print("Five historical invoices. Simulated stock and dispatch promise.")
        return plan([str(CASE / "orders.csv"), "--available", "6", "--promise", "536398"],
                    prog=f"{prog} demo", application=ROOT)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Example check failed: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
