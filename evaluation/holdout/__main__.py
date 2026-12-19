"""Record one pass through the dispatch CLI, or score a saved pass offline."""

import argparse
import csv
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .score import HERE, assess, inputs, labels, summarize


def command(case, work):
    """Prepare only the normal operator inputs, without case IDs or targets."""
    with (work / "orders.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["invoice", "issued", "stock_code", "sets"])
        for key, clock, qty in case["orders"]:
            writer.writerow([key, case["day"] + "T" + clock, case["product"], qty])
    (work / "supplier.txt").write_text(case["update"], encoding="utf-8")
    args = [sys.executable, "-B", "-E", "-s", "-m", "recovery.investigate", "orders.csv",
            "--update", "supplier.txt", "--on-hand", str(case["opening"]),
            "--dispatch", case["day"], "--json"]
    for invoice in case["promises"]:
        args.extend(["--promise", invoice])
    if "receipts" in case:
        with (work / "arrivals.csv").open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(["receipt_id", "stock_code", "received_at", "sets"])
            for key, stamp, qty in case["receipts"]:
                writer.writerow([key, case["product"], stamp, qty])
        args.extend(["--receipts", "arrivals.csv", "--cutoff", case["cutoff"]])
    return args


def attempt(case):
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        package = work / "recovery"
        package.mkdir()
        for source in (HERE.parents[1] / "recovery").glob("*.py"):
            shutil.copyfile(source, package / source.name)
        try:
            run = subprocess.run(command(case, work), cwd=work, capture_output=True,
                                 stdin=subprocess.DEVNULL, timeout=10)
        except subprocess.TimeoutExpired:
            return {"error": "timeout"}
        except OSError:
            return {"error": "execution"}
    if run.returncode not in (0, 1):
        return {"error": "exit", "exit": run.returncode}
    try:
        report = json.loads(run.stdout)
    except ValueError:
        return {"error": "invalid_json", "exit": run.returncode}
    if not isinstance(report, dict) or report.get("status") not in (
            "review", "conditional", "on_hand_only", "at_cutoff"):
        return {"error": "invalid_report", "exit": run.returncode}
    return {"exit": run.returncode, "report": report}


def record(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as output:
        for case in inputs():
            row = {"id": case["id"], **attempt(case)}
            print(json.dumps(row, separators=(",", ":")), file=output, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="audit labels without running the product")
    mode.add_argument("--record", type=Path, help="execute all cases into a new JSONL file")
    mode.add_argument("--score", type=Path, help="grade an existing JSONL file without execution")
    args = parser.parse_args()
    try:
        if args.check:
            print(f"Checked {len(list(labels()))} targets.")
        elif args.record:
            record(args.record)
        else:
            rows = assess(args.score)
            for row in rows:
                print(json.dumps(row))
            print(json.dumps(summarize(rows), indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
