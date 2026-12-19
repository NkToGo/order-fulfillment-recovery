"""Read stock quantities and local times from order and receipt exports."""

import csv
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from .planner import Order


def stock_rows(
    path: Path, identifier: str, timestamp: str
) -> Iterator[tuple[str, datetime, str, int]]:
    """Read the four shared fields, ignoring any unrelated columns."""
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        fields = reader.fieldnames or []
        required = (identifier, timestamp, "stock_code", "sets")
        if not set(required).issubset(fields) or len(fields) != len(set(fields)):
            raise ValueError("use unique CSV headers including " + ", ".join(required))

        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"line {reader.line_num}: wrong number of columns")
            try:
                when = datetime.strptime(row[timestamp], "%Y-%m-%dT%H:%M")
                if when.isoformat(timespec="minutes") != row[timestamp]:
                    raise ValueError
            except ValueError:
                raise ValueError(f"line {reader.line_num}: use YYYY-MM-DDTHH:MM for {timestamp}") from None
            if not row["sets"].isascii() or not row["sets"].isdecimal():
                raise ValueError(f"line {reader.line_num}: expected a whole number of sets")
            yield row[identifier], when, row["stock_code"], int(row["sets"])


def read_orders(path: Path) -> list[Order]:
    return [Order(*row) for row in stock_rows(path, "invoice", "issued")]
