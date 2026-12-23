"""A local state machine. There is deliberately no network or payment API."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Order:
    key: str
    payee: str
    cents: int

    def __post_init__(self):
        if not self.key.strip() or not self.payee.strip():
            raise ValueError("Missing order or payee")
        if type(self.cents) is not int or self.cents <= 0:
            raise ValueError("Amount must be positive integer cents")


class Orders:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.executescript("""
            CREATE TABLE IF NOT EXISTS orders (
              id TEXT PRIMARY KEY, payee TEXT NOT NULL, cents INTEGER NOT NULL,
              status TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS events (
              id INTEGER PRIMARY KEY, order_id TEXT NOT NULL, status TEXT NOT NULL
            );
        """)

    def status(self, order: Order) -> str:
        row = self.db.execute(
            "SELECT payee, cents, status FROM orders WHERE id = ?", (order.key,)
        ).fetchone()
        if row is None:
            raise KeyError(order.key)
        if row[:2] != (order.payee, order.cents):
            raise ValueError("Order ID reused with different parameters")
        return row[2]

    def _log(self, order: Order, status: str):
        self.db.execute(
            "INSERT INTO events(order_id, status) VALUES (?, ?)", (order.key, status)
        )

    def submit(self, order: Order, approval: Order | None, send: Callable[[Order], str]) -> str:
        # Approval is a trusted snapshot supplied by the simulated review step.
        if approval != order:
            raise PermissionError("Approval missing or parameters changed")
        with self.db:
            inserted = self.db.execute(
                "INSERT INTO orders VALUES (?, ?, ?, 'unknown') ON CONFLICT(id) DO NOTHING",
                (order.key, order.payee, order.cents),
            ).rowcount
            if not inserted:
                return self.status(order)
            self._log(order, "reserved")
        # Commit before dispatch. A crash here leaves an order for manual reconciliation.
        try:
            outcome = send(order)
        except (TimeoutError, ConnectionError):
            outcome = "unknown"
        return self._record(order, outcome)

    def query(self, order: Order, lookup: Callable[[Order], str]) -> str:
        previous = self.status(order)
        if previous != "unknown":
            return previous
        return self._record(order, lookup(order))

    def _record(self, order: Order, outcome: str) -> str:
        status = outcome if outcome in ("paid", "rejected") else "unknown"
        with self.db:
            updated = self.db.execute(
                "UPDATE orders SET status = ? WHERE id = ? AND status = 'unknown'",
                (status, order.key),
            ).rowcount
            if updated:
                self._log(order, status)
            return self.status(order)
