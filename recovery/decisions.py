"""Local records of reviewed plans. No stock or customer records are changed."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .planner import Comparison, Order, Plan, describe_plan, validate_orders


@dataclass(frozen=True)
class Decision:
    name: str
    approved_utc: datetime
    orders: tuple[Order, ...]
    available: int
    commitments: tuple[Order, ...]
    plan: Plan


def _validate_name(name: str) -> None:
    if not name or not name.isprintable() or name != name.strip():
        raise ValueError("use a nonempty decision name without surrounding spaces")


def _check_schema(db: sqlite3.Connection) -> None:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if version != 1 or not {"decisions", "allocations"} <= tables:
        raise ValueError("unrecognized or unsupported decision database")


def _initialize(db: sqlite3.Connection) -> None:
    if (db.execute("PRAGMA user_version").fetchone()[0] != 0
            or db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()):
        _check_schema(db)
        return
    db.execute("""
        CREATE TABLE decisions (
            name TEXT PRIMARY KEY NOT NULL,
            approved_utc TEXT NOT NULL,
            stock_code TEXT NOT NULL,
            available INTEGER NOT NULL,
            remaining INTEGER NOT NULL,
            order_count INTEGER NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE allocations (
            decision TEXT NOT NULL REFERENCES decisions(name),
            invoice TEXT NOT NULL,
            issued TEXT NOT NULL,
            sets INTEGER NOT NULL,
            promised INTEGER NOT NULL CHECK (promised IN (0, 1)),
            ship INTEGER NOT NULL CHECK (ship IN (0, 1)),
            CHECK (promised <= ship),
            PRIMARY KEY (decision, invoice)
        )
    """)
    db.execute("PRAGMA user_version = 1")


def _check_unused(db: sqlite3.Connection, name: str) -> None:
    if db.execute("SELECT 1 FROM decisions WHERE name = ?", (name,)).fetchone():
        raise ValueError(f"decision {name!r} already exists. Choose a new name")


def _validate_destination(path: Path, name: str) -> None:
    _validate_name(name)
    if str(path) == ":memory:" or (path.exists() and not path.is_file()):
        raise ValueError("choose a persistent database file")


def check_destination(path: Path, name: str) -> None:
    """Catch name collisions before requesting approval, without creating files."""
    _validate_destination(path, name)
    if path.exists() and path.stat().st_size:
        with closing(_read_only(path)) as db:
            _check_schema(db)
            _check_unused(db, name)


def save_decision(path: Path, name: str, result: Comparison) -> None:
    """Persist only the reviewed recommendation in a single transaction."""
    _validate_destination(path, name)
    plan = result.protected
    if plan is None or plan.missed_promises:
        raise ValueError("resolve all promises before saving a decision")
    rows = [*plan.ship, *(wait.order for wait in plan.waiting)]
    required = validate_orders(rows, [row.invoice for row in result.commitments])
    selected = {row.invoice for row in plan.ship}
    available = plan.remaining + sum(row.sets for row in plan.ship)
    if (not required <= selected or plan.remaining < 0
            or describe_plan(rows, available, required, selected) != plan
            or any(wait.short_by <= 0 for wait in plan.waiting)):
        raise ValueError("invalid shipment selection")

    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path.resolve())) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")
        _initialize(db)
        # Another process may have used this name while the operator reviewed it.
        _check_unused(db, name)
        db.execute(
            """INSERT INTO decisions
               (name, approved_utc, stock_code, available, remaining, order_count)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (name, datetime.now(timezone.utc).isoformat(), rows[0].stock_code,
             available, plan.remaining, len(rows)),
        )
        db.executemany(
            """INSERT INTO allocations (decision, invoice, issued, sets, promised, ship)
               VALUES (?, ?, ?, ?, ?, ?)""",
            ((name, row.invoice, row.issued.isoformat(), row.sets,
              row.invoice in required, row.invoice in selected) for row in rows),
        )


def _read_only(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise ValueError(f"no decision database at {path}")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def list_decisions(path: Path) -> list[tuple[str, str, str]]:
    """Return name, approval time and product code with the newest first."""
    with closing(_read_only(path)) as db:
        _check_schema(db)
        return db.execute("""
            SELECT name, approved_utc, stock_code FROM decisions
            ORDER BY approved_utc DESC, name
        """).fetchall()


def open_decision(path: Path, name: str) -> Decision:
    """Rebuild the approved allocation from its snapshot, without rerunning selection."""
    _validate_name(name)
    with closing(_read_only(path)) as db:
        db.execute("BEGIN")
        _check_schema(db)
        header = db.execute("""
            SELECT approved_utc, stock_code, available, remaining, order_count
            FROM decisions WHERE name = ?
        """, (name,)).fetchone()
        if header is None:
            raise ValueError(f"unknown decision {name!r}")
        approved, code, available, remaining, count = header
        items = db.execute("""
            SELECT invoice, issued, sets, promised, ship FROM allocations
            WHERE decision = ? ORDER BY issued, invoice
        """, (name,)).fetchall()

    if (not isinstance(approved, str) or not approved.endswith("+00:00")
            or not all(type(n) is int and n >= 0 for n in (available, remaining, count))
            or len(items) != count):
        raise ValueError("incomplete or invalid decision record")
    rows = []
    promises = []
    selected = set()
    for invoice, issued, sets, promised, ship in items:
        if not isinstance(issued, str) or promised not in (0, 1) or ship not in (0, 1):
            raise ValueError("invalid allocation record")
        rows.append(Order(invoice, datetime.fromisoformat(issued), code, sets))
        if promised:
            promises.append(invoice)
        if ship:
            selected.add(invoice)
    required = validate_orders(rows, promises)
    plan = describe_plan(rows, available, required, selected)
    if (plan.remaining != remaining
            or plan.missed_promises or any(w.short_by <= 0 for w in plan.waiting)):
        raise ValueError("inconsistent decision record. Check the original database")
    commitments = tuple(row for row in rows if row.invoice in required)
    return Decision(name, datetime.fromisoformat(approved), tuple(rows), available, commitments, plan)
