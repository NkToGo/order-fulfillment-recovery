"""Compare whole-order allocations without making reservations."""

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable


@dataclass(frozen=True)
class Order:
    invoice: str
    issued: datetime
    stock_code: str
    sets: int


@dataclass(frozen=True)
class Wait:
    order: Order
    short_by: int


@dataclass(frozen=True)
class Plan:
    ship: tuple[Order, ...]
    waiting: tuple[Wait, ...]
    remaining: int
    missed_promises: tuple[str, ...]


@dataclass(frozen=True)
class Comparison:
    oldest_first: Plan
    most_orders: Plan
    protected: Plan | None
    commitments: tuple[Order, ...]
    shortfall: int


def is_identifier(value: str) -> bool:
    return isinstance(value, str) and value.isprintable() and value != "" and value == value.strip()


def _oldest_first(orders: list[Order], available: int) -> set[str]:
    selected = set()
    for order in orders:
        if order.sets <= available:
            selected.add(order.invoice)
            available -= order.sets
    return selected


def _most_orders(orders: list[Order], available: int) -> set[str]:
    """Maximize count, then prefer the earliest differing invoice in time order."""
    # The k smallest demands minimize the stock needed to ship k orders.
    # Keep their indices in increasing size order for the tie-breaking pass.
    cheapest = []
    for index in sorted(range(len(orders)), key=lambda i: orders[i].sets):
        size = orders[index].sets
        if size > available:
            break
        cheapest.append(index)
        available -= size

    selected = set(cheapest)
    for index, order in enumerate(orders):
        if index in selected:
            continue
        # Earlier choices are fixed. The remaining selected orders are the
        # cheapest possible completion. Dropping the largest of them frees
        # the most stock we can offer this order without losing a shipment.
        while cheapest and cheapest[-1] < index:
            cheapest.pop()
        if not cheapest:
            break
        largest = cheapest[-1]
        extra = order.sets - orders[largest].sets
        if extra <= available:
            selected.remove(cheapest.pop())
            selected.add(index)
            available -= extra
    return {orders[i].invoice for i in selected}


def validate_orders(rows: list[Order], promised: Iterable[str]) -> set[str]:
    """Check that the batch and all promises identify unambiguous whole orders."""
    if not rows:
        raise ValueError("provide at least one order")
    invoices = set()
    for row in rows:
        if not isinstance(row, Order):
            raise ValueError("expected an Order for each invoice")
        if not is_identifier(row.invoice) or not is_identifier(row.stock_code):
            raise ValueError("invoice and stock code must be nonempty, unpadded identifiers")
        if row.invoice in invoices:
            raise ValueError(f"duplicate invoice {row.invoice}")
        invoices.add(row.invoice)
        if row.stock_code != rows[0].stock_code:
            raise ValueError("all orders must have the same stock code")
        if not isinstance(row.issued, datetime) or row.issued.tzinfo is not None:
            raise ValueError(f"expected a local invoice time for {row.invoice}")
        if type(row.sets) is not int or row.sets < 1:
            raise ValueError(f"sets must be a positive integer for {row.invoice}")

    if isinstance(promised, str):
        raise ValueError("pass promised invoices as a collection of identifiers")
    required = set()
    for invoice in promised:
        if not is_identifier(invoice) or invoice not in invoices:
            raise ValueError(f"unknown promised invoice {invoice!r}")
        if invoice in required:
            raise ValueError(f"duplicate promise for {invoice}")
        required.add(invoice)
    return required


def describe_plan(
    rows: list[Order], available: int, required: set[str], selected: set[str]
) -> Plan:
    """Describe an existing selection in invoice order without optimizing it."""
    ship = tuple(row for row in rows if row.invoice in selected)
    remaining = available - sum(row.sets for row in ship)
    waiting = tuple(
        Wait(row, row.sets - remaining) for row in rows if row.invoice not in selected
    )
    missed = tuple(wait.order.invoice for wait in waiting if wait.order.invoice in required)
    return Plan(ship, waiting, remaining, missed)


def compare(
    orders: Iterable[Order], available: int, promised: Iterable[str] = ()
) -> Comparison:
    """Plan one product for one dispatch day. All issued times are warehouse local.

    A missing protected plan means the promises conflict. The two comparisons
    remain available for inspection and never override a promise.
    """
    if type(available) is not int or available < 0:
        raise ValueError("available stock must be a nonnegative integer")
    rows = list(orders)
    required = validate_orders(rows, promised)
    rows.sort(key=lambda row: (row.issued, row.invoice))
    commitments = tuple(row for row in rows if row.invoice in required)
    spare = available - sum(row.sets for row in commitments)

    oldest = describe_plan(rows, available, required, _oldest_first(rows, available))
    most = describe_plan(rows, available, required, _most_orders(rows, available))
    protected = most
    if spare < 0:
        protected = None
    elif required:
        optional = [row for row in rows if row.invoice not in required]
        protected = describe_plan(rows, available, required, required | _most_orders(optional, spare))
    return Comparison(oldest, most, protected, commitments, max(0, -spare))
