"""Import an overlapping, consecutive slice of a single synthetic statement."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Entry:
    sequence: int
    reference: str
    delta: int
    balance: int
    payer: str


class Ledger:
    def __init__(self, opening_cents: int):
        self.opening = opening_cents
        self.entries: dict[int, Entry] = {}

    def merge(self, rows: list[Entry]) -> int:
        staged = self.entries.copy()
        references = {row.reference for row in staged.values()}
        balance = staged[len(staged)].balance if staged else self.opening
        for row in rows:
            if not row.reference.strip() or any(
                type(v) is not int for v in (row.sequence, row.delta, row.balance)
            ):
                raise ValueError("Malformed statement row")
            if row.sequence in staged:
                if staged[row.sequence] != row:
                    raise ValueError("History changed")
                continue
            if row.sequence != len(staged) + 1 or row.reference in references:
                raise ValueError("Sequence gap or duplicate reference")
            if balance + row.delta != row.balance:
                raise ValueError("Inconsistent running balance")
            staged[row.sequence] = row
            references.add(row.reference)
            balance = row.balance
        count = len(staged) - len(self.entries)
        self.entries = staged
        return count

    def allocate(self, owners: dict[str, set[str]]) -> tuple[dict[str, int], list[str]]:
        """Only unambiguous incoming credits belong to a customer."""
        totals: dict[str, int] = {}
        pending = []
        for entry in self.entries.values():
            if entry.delta <= 0:
                continue
            candidates = owners.get(entry.payer, set())
            if len(candidates) != 1:
                pending.append(entry.reference)
                continue
            owner = next(iter(candidates))
            totals[owner] = totals.get(owner, 0) + entry.delta
        return totals, pending
