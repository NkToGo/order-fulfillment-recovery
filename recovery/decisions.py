"""Local simulated stock and historical records of reviewed plans."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .planner import Comparison, Order, Plan, describe_plan, is_identifier, validate_orders


@dataclass(frozen=True)
class Stock:
    stock_code: str
    available: int
    revision: int


class StockChanged(ValueError):
    """The reviewed count has been superseded. No decision was written."""

    def __init__(self, current: Stock):
        super().__init__(f"stock changed for {current.stock_code}. Review the new count")
        self.current = current


@dataclass(frozen=True)
class Decision:
    name: str
    approved_utc: datetime
    orders: tuple[Order, ...]
    available: int
    commitments: tuple[Order, ...]
    plan: Plan
    stock_revision: int | None = None


@dataclass(frozen=True)
class Reservation:
    decision: str
    reserved_utc: datetime
    sets: int
    remaining: int
    stock_revision: int


class ReservationConflict(ValueError):
    """A saved plan cannot be reserved against the current simulated stock."""


def _validate_name(name: str) -> None:
    if not is_identifier(name):
        raise ValueError("use a nonempty decision name without surrounding spaces")


def _validate_path(path: Path) -> None:
    if str(path) == ":memory:" or (path.exists() and not path.is_file()):
        raise ValueError("choose a persistent database file")


def _check_schema(db: sqlite3.Connection) -> int:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    # Check the decision columns before allowing a stock update to upgrade an old file.
    headers = {r[1] for r in db.execute("PRAGMA table_info(decisions)")}
    items = {r[1] for r in db.execute("PRAGMA table_info(allocations)")}
    if (version not in (1, 2, 3) or not {"decisions", "allocations"} <= tables
            or not {"name", "approved_utc", "stock_code", "available", "remaining", "order_count"} <= headers
            or not {"decision", "invoice", "issued", "sets", "promised", "ship"} <= items
            or ("stock_revision" in headers) != (version >= 2)
            or ("stock" in tables) != (version >= 2)
            or ("reservations" in tables) != (version == 3)):
        raise ValueError("unrecognized or unsupported decision database")
    return version


def _create_decisions(db: sqlite3.Connection) -> None:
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


@contextmanager
def _write(path: Path) -> Iterator[sqlite3.Connection]:
    """Serialize stock updates and approval checks. Upgrade old files on write only."""
    _validate_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path.resolve())) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")
        if (db.execute("PRAGMA user_version").fetchone()[0] == 0
                and not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()):
            _create_decisions(db)
            version = 1
        else:
            version = _check_schema(db)
        if version == 1:
            db.execute("ALTER TABLE decisions ADD COLUMN stock_revision INTEGER")
            db.execute("""
                CREATE TABLE stock (
                    stock_code TEXT PRIMARY KEY NOT NULL,
                    available INTEGER NOT NULL CHECK (available >= 0),
                    revision INTEGER NOT NULL CHECK (revision > 0)
                )
            """)
        if version < 3:
            db.execute("""
                CREATE TABLE reservations (
                    decision TEXT PRIMARY KEY NOT NULL REFERENCES decisions(name),
                    reserved_utc TEXT NOT NULL,
                    sets INTEGER NOT NULL CHECK (sets > 0),
                    remaining INTEGER NOT NULL CHECK (remaining >= 0),
                    stock_revision INTEGER NOT NULL CHECK (stock_revision > 1)
                )
            """)
            db.execute("PRAGMA user_version = 3")
        yield db


def _stock(db: sqlite3.Connection, code: str) -> Stock | None:
    row = db.execute("SELECT available, revision FROM stock WHERE stock_code = ?", (code,)).fetchone()
    if row is None:
        return None
    available, revision = row
    if type(available) is not int or available < 0 or type(revision) is not int or revision < 1:
        raise ValueError("invalid simulated stock record")
    return Stock(code, available, revision)


def read_stock(path: Path, code: str) -> Stock | None:
    """Return the product's latest local count without creating a database."""
    if not path.exists() or not path.stat().st_size:
        return None
    with closing(_read_only(path)) as db:
        db.execute("BEGIN")
        return _stock(db, code) if _check_schema(db) >= 2 else None


def set_stock(path: Path, code: str, available: int) -> Stock:
    """Set an absolute simulated count. Repeating the same count is a no-op."""
    if not is_identifier(code):
        raise ValueError("use a nonempty stock code without surrounding spaces")
    if type(available) is not int or available < 0:
        raise ValueError("available stock must be a nonnegative integer")
    with _write(path) as db:
        previous = _stock(db, code)
        if previous is not None and previous.available == available:
            return previous
        revision = 1 if previous is None else previous.revision + 1
        db.execute("""
            INSERT INTO stock (stock_code, available, revision) VALUES (?, ?, ?)
            ON CONFLICT(stock_code) DO UPDATE SET
                available = excluded.available, revision = excluded.revision
        """, (code, available, revision))
        return Stock(code, available, revision)


def _check_unused(db: sqlite3.Connection, name: str) -> None:
    if db.execute("SELECT 1 FROM decisions WHERE name = ?", (name,)).fetchone():
        raise ValueError(f"decision {name!r} already exists. Choose a new name")


def check_destination(path: Path, name: str) -> None:
    """Catch name collisions before requesting approval, without creating files."""
    _validate_name(name)
    _validate_path(path)
    if path.exists() and path.stat().st_size:
        with closing(_read_only(path)) as db:
            _check_schema(db)
            _check_unused(db, name)


def save_decision(
    path: Path, name: str, result: Comparison, *, stock: Stock | None = None
) -> None:
    """Check the reviewed stock and persist the recommendation in one transaction."""
    _validate_name(name)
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

    code = rows[0].stock_code
    if stock is not None and (stock.stock_code != code or stock.available != available):
        raise ValueError("reviewed stock does not match the plan")
    with _write(path) as db:
        _check_unused(db, name)
        current = _stock(db, code)
        if current != stock:
            if current is None:
                raise ValueError("simulated stock is missing. Check the decision database")
            raise StockChanged(current)
        # No other writer can change the verified count before this transaction commits.
        db.execute(
            """INSERT INTO decisions
               (name, approved_utc, stock_code, available, remaining, order_count, stock_revision)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (name, datetime.now(timezone.utc).isoformat(), code,
             available, plan.remaining, len(rows), stock.revision if stock else None),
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


def _load_decision(db: sqlite3.Connection, name: str, version: int) -> Decision:
    revision_column = "stock_revision" if version >= 2 else "NULL"
    header = db.execute(f"""
        SELECT approved_utc, stock_code, available, remaining, order_count, {revision_column}
        FROM decisions WHERE name = ?
    """, (name,)).fetchone()
    if header is None:
        raise ValueError(f"unknown decision {name!r}")
    approved, code, available, remaining, count, revision = header
    items = db.execute("""
        SELECT invoice, issued, sets, promised, ship FROM allocations
        WHERE decision = ? ORDER BY issued, invoice
    """, (name,)).fetchall()

    if (not isinstance(approved, str) or not approved.endswith("+00:00")
            or (revision is not None and (type(revision) is not int or revision < 1))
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
    return Decision(name, datetime.fromisoformat(approved), tuple(rows), available, commitments,
                    plan, revision)


def _receipt(db: sqlite3.Connection, saved: Decision) -> Reservation | None:
    row = db.execute("""
        SELECT reserved_utc, sets, remaining, stock_revision
        FROM reservations WHERE decision = ?
    """, (saved.name,)).fetchone()
    if row is None:
        return None
    timestamp, sets, remaining, revision = row
    if (not isinstance(timestamp, str) or not timestamp.endswith("+00:00")
            or saved.stock_revision is None or revision != saved.stock_revision + 1
            or remaining != saved.plan.remaining or sets != saved.available - remaining):
        raise ValueError("reservation does not match the approved decision")
    return Reservation(saved.name, datetime.fromisoformat(timestamp), sets, remaining, revision)


def _check_reservable(db: sqlite3.Connection, saved: Decision, version: int) -> Stock:
    if saved.stock_revision is None:
        raise ReservationConflict("Manual count. Save a new plan using recorded local stock.")
    if not saved.plan.ship:
        raise ReservationConflict("No orders were selected for shipment.")
    code = saved.orders[0].stock_code
    current = _stock(db, code)
    if current is None:
        raise ReservationConflict(f"No local count for {code}. Check the simulation database.")
    if current != Stock(code, saved.available, saved.stock_revision):
        raise ReservationConflict(
            f"Stock changed for {code}. Reviewed {saved.available} sets at revision "
            f"{saved.stock_revision}, now {current.available} at revision {current.revision}. "
            "Review the outstanding orders and save a new plan."
        )
    if version >= 3:
        # A newer count can make stock available again, but an invoice already
        # covered by a reservation must not be allocated under a second name.
        conflict = db.execute("""
            SELECT requested.invoice, held.decision FROM allocations AS requested
            JOIN allocations AS held ON held.invoice = requested.invoice
            JOIN reservations ON reservations.decision = held.decision
            JOIN decisions ON decisions.name = held.decision
            WHERE requested.decision = ? AND requested.ship = 1 AND held.ship = 1
              AND decisions.stock_code = ?
            ORDER BY requested.invoice LIMIT 1
        """, (saved.name, code)).fetchone()
        if conflict:
            raise ReservationConflict(
                f"Invoice {conflict[0]} already reserved by {conflict[1]!r}. "
                "Plan only the outstanding orders."
            )
    return current


def decision_record(
    path: Path, name: str, *, for_reservation: bool = False
) -> tuple[Decision, Reservation | None]:
    """Read the snapshot and any receipt together. Never hold a lock across a prompt."""
    _validate_name(name)
    with closing(_read_only(path)) as db:
        db.execute("BEGIN")
        version = _check_schema(db)
        saved = _load_decision(db, name, version)
        receipt = _receipt(db, saved) if version >= 3 else None
        if for_reservation and receipt is None:
            _check_reservable(db, saved, version)
        return saved, receipt


def open_decision(path: Path, name: str) -> Decision:
    """Rebuild the approved allocation from its snapshot, without rerunning selection."""
    return decision_record(path, name)[0]


def reserve_stock(path: Path, reviewed: Decision) -> Reservation:
    """Reserve the confirmed allocation once, or return its original receipt on retry."""
    _validate_name(reviewed.name)
    if not path.is_file():
        raise ValueError(f"no decision database at {path}")
    with _write(path) as db:
        saved = _load_decision(db, reviewed.name, 3)
        if saved != reviewed:
            raise ReservationConflict("Decision changed during review. Reopen it before reserving.")
        # Another process may have succeeded since the review prompt opened.
        existing = _receipt(db, saved)
        if existing is not None:
            return existing
        current = _check_reservable(db, saved, 3)
        receipt = Reservation(saved.name, datetime.now(timezone.utc),
                              current.available - saved.plan.remaining, saved.plan.remaining,
                              current.revision + 1)
        updated = db.execute("""
            UPDATE stock SET available = ?, revision = ? WHERE stock_code = ?
        """, (receipt.remaining, receipt.stock_revision, current.stock_code))
        if updated.rowcount != 1:
            raise ValueError("could not update simulated stock")
        inserted = db.execute("""
            INSERT INTO reservations (decision, reserved_utc, sets, remaining, stock_revision)
            VALUES (?, ?, ?, ?, ?)
        """, (saved.name, receipt.reserved_utc.isoformat(), receipt.sets,
              receipt.remaining, receipt.stock_revision))
        if inserted.rowcount != 1:
            raise ValueError("could not record the reservation")
        return receipt
