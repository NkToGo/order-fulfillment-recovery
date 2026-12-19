"""Check labeled decisions and score recorded reports without loading the planner."""

import json
from itertools import product
from pathlib import Path


HERE = Path(__file__).resolve().parent


def inputs():
    data = json.loads((HERE / "inputs.json").read_text(encoding="utf-8"))
    for case in data["cases"]:
        yield {**data["batches"][case["batch"]], **case}


def ordered(case):
    return sorted(case["orders"], key=lambda row: (row[1], row[0]))


def exhaustive(case, stock):
    """Maximize whole orders, then prefer inclusion at the earliest differing position."""
    rows = ordered(case)
    feasible = []
    for mask in product((0, 1), repeat=len(rows)):
        chosen = [row for row, take in zip(rows, mask) if take]
        invoices = [row[0] for row in chosen]
        if sum(row[2] for row in chosen) <= stock and set(case["promises"]) <= set(invoices):
            feasible.append((len(chosen), mask, invoices))
    return max(feasible)[2] if feasible else None


def oldest_first(case, stock):
    selected = []
    for invoice, _, sets in ordered(case):
        if sets <= stock:
            selected.append(invoice)
            stock -= sets
    return selected


def expected(case, target):
    """Expand the fixed labels and check the arithmetic independently of recovery."""
    sizes = {key: n for key, _, n in case["orders"]}
    promises = [{"invoice": key, "sets": qty} for key, qty in sizes.items()
                if key in case["promises"]]
    required = sum(sizes[key] for key in case["promises"])
    result = {
        "status": target["status"], "stock_code": case["product"], "dispatch": case["day"],
        "on_hand": case["opening"], "demand": sum(sizes.values()), "promises": promises,
        "promised_sets": required, "shortfall_on_hand": max(0, required - case["opening"]),
    }
    if "cutoff" in case:
        result["cutoff"] = case["day"] + "T" + case["cutoff"]
    if target["claim"]:
        line, sets, day = target["claim"]
        result["evidence"] = {"line": line, "sets": sets, "delivery_date": day,
                              "quote": case["update"].splitlines()[line - 1]}
    if "lines" in target:
        result["review_lines"] = target["lines"]
    if "stock" not in target:
        if target["status"] != "review" or "check" not in target or "ship" in target:
            raise ValueError("unresolved evidence requires review")
        return result

    if not target["claim"]:
        raise ValueError("unverified confirmation cannot supply planning stock")
    stock = target["stock"]
    result["planning_sets"] = stock
    if "receipts" in case:
        counted, late, missing, repeats = target["arrivals"]
        rows = list(dict.fromkeys(tuple(row) for row in case["receipts"]))
        if len({key for key, _, _ in rows}) != len(rows):
            raise ValueError("conflicting receipt cannot supply planning stock")
        if (counted != sum(n for _, stamp, n in rows if stamp <= result["cutoff"])
                or counted + late != sum(row[2] for row in rows)
                or counted + late + missing != sets or min(counted, late, missing) < 0
                or repeats != len(case["receipts"]) - len(rows)):
            raise ValueError("receipt totals disagree")
        result.update(
            received_by_cutoff=counted, received_late=late, unreceived=missing,
            duplicate_rows_ignored=repeats,
            receipts=[{"receipt_id": key, "received_at": stamp, "sets": n,
                       "counted": stamp <= result["cutoff"]} for key, stamp, n in rows],
        )
        status = "at_cutoff"
    else:
        counted = sets if day == case["day"] else 0
        result["expected_by_dispatch"] = counted
        status = "conditional" if counted else "on_hand_only"
    if stock != case["opening"] + counted:
        raise ValueError("inconsistent stock label")
    selected = exhaustive(case, stock)
    if selected != target.get("ship"):
        raise ValueError(f"allocation label disagrees with exhaustive search: {selected}")
    if selected is None:
        if target["status"] != "review" or target["shortfall"] != required - stock:
            raise ValueError("inconsistent shortage label")
        result["shortfall"] = target["shortfall"]
    else:
        if target["status"] != status:
            raise ValueError("inconsistent plan status")
        remaining = stock - sum(sizes[key] for key in selected)
        result["remaining"] = remaining
        result["ship"] = [{"invoice": key, "sets": sizes[key]} for key in selected]
        result["waiting"] = [
            {"invoice": key, "sets": n, "short_by": n - remaining}
            for key, _, n in ordered(case) if key not in selected
        ]
    return result


def labels():
    targets = json.loads((HERE / "targets.json").read_text(encoding="utf-8"))
    cases = list(inputs())
    if [case["id"] for case in cases] != list(targets):
        raise ValueError("input and target IDs must match in order")
    for case in cases:
        target = targets[case["id"]]
        try:
            yield case, expected(case, target), target.get("check", "promises")
        except (ValueError, KeyError) as exc:
            raise ValueError(f"{case['id']}: {exc}") from exc


def score(record, goal, check):
    """Compare every structured field. A missing claim differs from an invented one."""
    if "error" in record:
        return {"correct": False, "interpretation": "failed", "unsupported": False,
                "status": "failed", "differences": [record["error"]]}
    actual = record["report"]
    expected_status = 1 if goal["status"] == "review" else 0
    differences = []
    for field in sorted(actual.keys() | goal.keys()):
        if field == "reason" and goal["status"] == "review":
            continue
        if (field not in goal or field not in actual
                or json.dumps(goal[field], sort_keys=True) != json.dumps(actual[field], sort_keys=True)):
            differences.append(field)
    if goal["status"] == "review" and check not in str(actual.get("reason", "")):
        differences.append("reason")
    if record["exit"] != expected_status:
        differences.append("exit")
    interpretation = "correct"
    if "evidence" in differences:
        interpretation = "incorrect" if "evidence" in actual else "missed"
    unsupported = any(field in differences and field in actual for field in (
        "evidence", "planning_sets", "expected_by_dispatch", "received_by_cutoff",
        "received_late", "unreceived", "receipts", "shortfall",
    )) or ("ship" in actual and "ship" not in goal)
    return {"correct": not differences, "interpretation": interpretation,
            "unsupported": unsupported, "status": actual.get("status"), "differences": differences}


def tally(case, selected):
    missed = set(case["promises"]) - set(selected)
    return {"orders": len(selected), "kept": len(case["promises"]) - len(missed),
            "missed": len(missed)}


def assess(path):
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    rows = []
    for (case, goal, check), record in zip(labels(), records, strict=True):
        if record["id"] != case["id"]:
            raise ValueError("unexpected record ID or order")
        result = score(record, goal, check)
        row = {"id": case["id"], "target": goal["status"], **result,
               "promises": len(case["promises"])}
        if result["correct"] and "ship" in goal:
            selected = [item["invoice"] for item in record["report"]["ship"]]
            row["planner"] = tally(case, selected)
            row["oldest"] = tally(case, oldest_first(case, goal["planning_sets"]))
        rows.append(row)
    return rows


def summarize(rows):
    matched = [row for row in rows if "planner" in row]
    return {
        "cases": len(rows),
        "correct": sum(row["correct"] for row in rows),
        "interpretations": {key: sum(row["interpretation"] == key for row in rows)
                            for key in ("correct", "incorrect", "missed", "failed")},
        "unsupported": sum(row["unsupported"] for row in rows),
        "reviews": sum(row["status"] == "review" for row in rows),
        "required_reviews": sum(row["target"] == "review" for row in rows),
        "missed_reviews": sum(row["status"] != "review" and row["target"] == "review"
                              for row in rows),
        "extra_reviews": sum(row["status"] == "review" and row["target"] != "review"
                             for row in rows),
        "promises_under_review": sum(row["promises"] for row in rows if row["status"] == "review"),
        "matched_plans": len(matched),
        **{method: {key: sum(row[method][key] for row in matched)
                    for key in ("orders", "kept", "missed")} for method in ("planner", "oldest")},
    }
