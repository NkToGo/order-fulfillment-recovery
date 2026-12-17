"""Check the small string-light example offline, optionally against UCI's ZIP."""

import argparse
import csv
import hashlib
import io
import json
from decimal import Decimal
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile


CASE = Path(__file__).resolve().parents[1] / "cases" / "string-lights"
EXTRACT_SHA256 = "dbfd6ce0fa31bda8e618ba190060cb971c88b9e69522c6b6932fbd038cfb8f76"
ARCHIVE_SHA256 = "f5385cbb54bbebf7196389109c6b0621faab0c304e3702548165e71c84aede8b"


def checked_bytes(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"{path.name} differs from the reference file")
    return data


def verify_archive(path, orders):
    """Check all invoice lines for the five selected baskets in the pinned workbook."""
    archive = checked_bytes(path, ARCHIVE_SHA256)
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ValueError("Install openpyxl to check the original archive") from exc

    with ZipFile(io.BytesIO(archive)) as source:
        workbook = load_workbook(io.BytesIO(source.read("Online Retail.xlsx")),
                                 read_only=True, data_only=True)
    try:
        sheet = workbook["Online Retail"]
        # The last selected invoice ends at row 2103 in this exact edition.
        totals = {row["invoice"]: Decimal(0) for row in orders}
        selected = []
        for line in sheet.iter_rows(min_row=2, max_row=2103, values_only=True):
            invoice, code, _, qty, issued, price, _, country = line
            invoice = str(invoice)
            if invoice not in totals:
                continue
            totals[invoice] += Decimal(str(price)) * qty * 100
            if str(code) == "22468" and country == "United Kingdom":
                selected.append((invoice, issued.isoformat(timespec="minutes"), str(code), qty))
    finally:
        workbook.close()

    expected = [(r["invoice"], r["issued"], r["stock_code"], int(r["sets"])) for r in orders]
    if selected != expected or any(totals[r["invoice"]] != int(r["basket_pence"]) for r in orders):
        raise ValueError("The order extract does not match the published invoices")


def verify_examples(orders, scenario):
    """Enumerate all 32 subsets as a small independent reference for future planners."""
    demand = {r["invoice"]: int(r["sets"]) for r in orders}
    stock = scenario["sets_available"]
    promise = scenario["promised_invoice"]
    examples = scenario["examples"]
    if any(row["stock_code"] != scenario["stock_code"] for row in orders):
        raise ValueError("The simulated shortage must use the recorded product")
    if type(stock) is not int or stock != 6 or promise != "536398":
        raise ValueError("The example needs six sets and a promise to the 10:52 order")

    oldest = []
    remaining = stock
    for invoice, quantity in demand.items():
        if quantity <= remaining:
            oldest.append(invoice)
            remaining -= quantity
    if examples["oldest_first"] != oldest:
        raise ValueError("Oldest first must take each whole order that fits in turn")

    feasible = [
        group for n in range(len(demand) + 1) for group in combinations(demand, n)
        if sum(demand[invoice] for invoice in group) <= stock
    ]
    # Combinations follow invoice order, so an earlier invoice wins a tie.
    best = max(feasible, key=len)
    protected = max((group for group in feasible if promise in group), key=len)
    if examples["most_orders_without_promise"] != list(best):
        raise ValueError("Incorrect maximum without a promise")
    if examples["most_orders_with_promise"] != list(protected):
        raise ValueError("Incorrect maximum with the promise protected")
    return len(oldest), len(best), len(protected)


def verify(directory=CASE, archive=None):
    raw = checked_bytes(directory / "orders.csv", EXTRACT_SHA256)
    orders = list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
    scenario = json.loads((directory / "scenario.json").read_text(encoding="utf-8"))
    if archive is not None:
        verify_archive(archive, orders)
    return verify_examples(orders, scenario)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Original UCI Online Retail ZIP file")
    args = parser.parse_args()
    try:
        oldest, best, protected = verify(archive=args.archive)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Verification failed: {exc}\n")
    print("Verified five UK invoices against the original workbook." if args.archive else
          "Verified the fingerprint of the five-invoice extract.")
    print("Simulation: 10 sets requested, 6 available. Whole orders only.")
    print(f"Oldest first: {oldest} orders ship.")
    print(f"Most orders without a promise: {best} ship.")
    print(f"Most orders keeping the 10:52 promise: {protected} ship.")


if __name__ == "__main__":
    main()
