"""Read the four planning fields from a local order export."""

import csv
from datetime import datetime
from pathlib import Path

from .planner import Order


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
