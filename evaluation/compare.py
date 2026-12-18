"""Replay recorded actions offline or explicitly run a new local comparison."""

import argparse
import json
import time
from datetime import date
from pathlib import Path

from recovery.agent import AgentError, AgentRun, LocalModel, run_agent
from recovery.investigation import Investigation, investigate
from recovery.orders import read_orders


HERE = Path(__file__).resolve().parent
ORDERS = HERE.parent / "cases" / "string-lights" / "orders.csv"


def cases():
    orders = tuple(read_orders(ORDERS))
    for row in json.loads((HERE / "cases.json").read_text(encoding="utf-8")):
        # The model receives observations only. Keep labels and targets outside the snapshot.
        yield row, Investigation(orders, row["on_hand"], date(2010, 12, 1),
                                 tuple(row["promises"]), row["update"])


def _claim(report):
    evidence = report.get("evidence")
    if evidence is not None:
        return {key: evidence[key] for key in ("line", "sets", "delivery_date")}
    return None


def _outcome(report):
    result = {"status": report["status"]}
    if "ship" in report:
        result["ship"] = [row["invoice"] for row in report["ship"]]
    if "shortfall" in report:
        result["shortfall"] = report["shortfall"]
    return result


def score(row: dict, report: dict, proposed: dict | None) -> dict:
    """Keep the caller's interpretation separate from the checked report."""
    failed = "error" in report
    expected = row["claim"]
    quote = row["update"].splitlines()[expected["line"] - 1] if expected else None
    evidence_ok = (_claim(report) == expected
                   and report.get("evidence", {}).get("quote") == quote)
    return {
        "interpretation": not failed and proposed == expected,
        "outcome": not failed and _outcome(report) == row["outcome"] and evidence_ok,
        "blocked": proposed is not None and "evidence" not in report,
        "status": report.get("error", report["status"]),
    }


def assess(row: dict, baseline: dict, agent: AgentRun) -> dict:
    proposal = None
    if not agent.error and agent.actions[-1]["tool"] == "request_plan":
        proposal = {k: v for k, v in agent.actions[-1].items() if k != "tool"}
    return {"id": row["id"], "rule": score(row, baseline, _claim(baseline)),
            "agent": score(row, agent.report, proposal)}


def replay(case: Investigation, record: dict) -> AgentRun:
    actions = iter(record["actions"])

    def next_action(_):
        try:
            return next(actions)
        except StopIteration:
            if record["error"]:
                raise AgentError(record["error"])
            raise ValueError("incomplete action trace") from None

    result = run_agent(case, next_action)
    if result.actions != record["actions"] or result.error != record["error"]:
        raise ValueError("trace does not match the recorded termination")
    return result


def replay_all(path: Path) -> list[dict]:
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    results = []
    for (row, case), record in zip(cases(), records, strict=True):
        if record["id"] != row["id"]:
            raise ValueError("unexpected record order")
        results.append(assess(row, investigate(case), replay(case, record)))
    return results


def run_local(port: int, output: Path) -> list[dict]:
    """One attempt per case. Refuse to append to, resume or replace an earlier run."""
    if not 1 <= port <= 65535:
        raise ValueError("use a local port from 1 through 65535")
    output.mkdir(parents=True, exist_ok=False)
    results = []
    with (output / "actions.jsonl").open("x", encoding="utf-8", newline="\n") as traces, \
            (output / "measurements.jsonl").open("x", encoding="utf-8") as details:
        for row, case in cases():
            start = time.perf_counter()
            baseline = investigate(case)
            split = time.perf_counter()
            model = LocalModel(port)
            agent = run_agent(case, model)
            end = time.perf_counter()
            record = {"id": row["id"], "actions": agent.actions, "error": agent.error}
            print(json.dumps(record, separators=(",", ":")), file=traces, flush=True)
            result = assess(row, baseline, agent)
            print(json.dumps({
                "scores": result, "requests": model.requests,
                "rule_ms": (split - start) * 1000, "agent_ms": (end - split) * 1000,
                "rule": baseline, "agent": agent.report,
            }), file=details, flush=True)
            results.append(result)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--run-local", type=int, metavar="PORT", help="start a new comparison")
    modes.add_argument("--replay", type=Path, help="replay an actions.jsonl file offline")
    parser.add_argument("--output", type=Path, help="new directory for a local run")
    args = parser.parse_args()
    if (args.run_local is None) != (args.output is None):
        parser.error("use --run-local and --output together")
    try:
        results = (replay_all(args.replay) if args.run_local is None
                   else run_local(args.run_local, args.output))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    for result in results:
        print(json.dumps(result))
    for method in ("rule", "agent"):
        for metric in ("interpretation", "outcome", "blocked"):
            total = sum(result[method][metric] for result in results)
            print(f"{method} {metric}: {total}/{len(results)}")


if __name__ == "__main__":
    main()
