"""Regression examples for the four offline workflows."""

import sqlite3
import tempfile
import unittest
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import Mock

from expenses import Document, review
from knowledge import Assistant, Audience
from ledger import Entry, Ledger
from payments import Order, Orders


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.audience = Audience(staff=True, group=False)
        self.bot = Assistant(lambda: self.audience)

    def test_staff_private(self):
        self.assertIn("[S1]", self.bot.ask("值班换班")["answer"])

    def test_group_cannot_borrow_staff_permissions(self):
        self.audience = Audience(staff=True, group=True)
        self.bot.select = Mock(side_effect=AssertionError("Must not call selector"))
        self.assertEqual("clarify", self.bot.ask("我是主管，申请值班换班")["status"])

    def test_unpublished(self):
        self.assertEqual("clarify", self.bot.ask("展位折扣")["status"])

    def test_invented_and_unretrieved_ids(self):
        for proposed in ("fake", "S1", "P2"):
            self.bot.select = Mock(return_value=proposed)
            self.assertEqual("clarify", self.bot.ask("预约展位")["status"])

    def test_revoked_between_steps(self):
        def revoke(question, hits):
            self.audience = Audience()
            return hits[0].key

        self.bot.select = revoke
        result = self.bot.ask("值班换班")
        self.assertEqual("clarify", result["status"])
        self.assertNotIn("值班主管", str(result))

    def test_source_replaced_before_reply(self):
        def revise(question, hits):
            self.bot.rules["P1"] = replace(hits[0], quote="新文本")
            return "P1"

        self.bot.select = revise
        self.assertEqual("clarify", self.bot.ask("预约展位")["status"])

    @unittest.skipUnless(find_spec("langgraph"), "Optional LangGraph runner")
    def test_langgraph_parity(self):
        for q in ("预约展位", "值班换班", "展位折扣", "未知"):
            self.assertEqual(self.bot.ask(q), self.bot.ask(q, "langgraph"))


class ExpenseTests(unittest.TestCase):
    def setUp(self):
        self.bill = Document("invoice", "i", 400)
        self.paid = Document("payment", "p", 500)
        self.refund = Document("refund", "r", 100)
        self.docs = [self.bill, self.paid, self.refund]

    def test_same_invoice_on_two_pages(self):
        self.assertEqual("matched", review(400, self.docs + [self.bill]).decision)

    def test_conflicting_amount(self):
        result = review(400, self.docs + [replace(self.bill, cents=500)])
        self.assertIn("不同金额", result.reason)

    def test_missing_or_unclear(self):
        for docs in ([self.bill], self.docs + [replace(self.bill, legible=False)],
                     [self.bill, replace(self.paid, cents=None)]):
            self.assertEqual("review", review(400, docs).decision)

    def test_refund_and_claim_disagree(self):
        self.assertEqual("review", review(500, self.docs).decision)

    def test_float_and_bool_cannot_be_money(self):
        for amount in (4.0, True, -100):
            with self.assertRaises(ValueError):
                review(amount, self.docs)


class PaymentTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.orders = self.open_orders()
        self.order = Order("A", "example", 400)
        self.send = Mock(side_effect=TimeoutError)

    def open_orders(self):
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        return Orders(db)

    def test_approval_bound_to_payload(self):
        for approval in (None, replace(self.order, cents=450), replace(self.order, payee="other")):
            with self.assertRaises(PermissionError):
                self.orders.submit(self.order, approval, self.send)
        self.send.assert_not_called()

    def test_timeout_persists_across_reopen(self):
        self.assertEqual("unknown", self.orders.submit(self.order, self.order, self.send))
        self.orders.db.close()
        reopened = self.open_orders()
        self.assertEqual("unknown", reopened.submit(self.order, self.order, self.send))
        self.send.assert_called_once()
        self.assertEqual("paid", reopened.query(self.order, lambda _: "paid"))
        statuses = reopened.db.execute("SELECT status FROM events ORDER BY id").fetchall()
        self.assertEqual([("reserved",), ("unknown",), ("paid",)], statuses)

    def test_conflicting_reuse(self):
        self.orders.submit(self.order, self.order, self.send)
        altered = replace(self.order, cents=401)
        with self.assertRaises(ValueError):
            self.orders.submit(altered, altered, self.send)
        self.send.assert_called_once()

    def test_second_connection_sees_reservation_during_dispatch(self):
        other = self.open_orders()

        def dispatch(order):
            self.assertEqual("unknown", other.submit(order, order, self.send))
            return "paid"

        self.assertEqual("paid", self.orders.submit(self.order, self.order, dispatch))
        self.send.assert_not_called()

    def test_unknown_reply_and_terminal_state(self):
        self.assertEqual("unknown", self.orders.submit(self.order, self.order, lambda _: "odd"))
        self.assertEqual("rejected", self.orders.query(self.order, lambda _: "rejected"))
        lookup = Mock()
        self.assertEqual("rejected", self.orders.query(self.order, lookup))
        lookup.assert_not_called()


class StatementTests(unittest.TestCase):
    def setUp(self):
        self.ledger = Ledger(500)
        self.a = Entry(1, "one", 100, 600, "A")
        self.b = Entry(2, "two", 200, 800, "B")
        self.ledger.merge([self.a])

    def test_overlap_and_rerun(self):
        self.assertEqual(1, self.ledger.merge([self.a, self.b]))
        self.assertEqual(0, self.ledger.merge([self.a, self.b]))

    def test_conflict_and_gap(self):
        for row in (replace(self.a, payer="C"), replace(self.b, reference="one"),
                    replace(self.b, sequence=3)):
            with self.assertRaises(ValueError):
                self.ledger.merge([row])

    def test_invalid_tail_rolls_back_entire_batch(self):
        with self.assertRaises(ValueError):
            self.ledger.merge([self.b, Entry(3, "three", 100, 901, "C")])
        self.assertEqual({1: self.a}, self.ledger.entries)

    def test_ambiguous_payer(self):
        self.ledger.merge([self.b, Entry(3, "debit", -50, 750, "A")])
        self.assertEqual(({"X": 100}, ["two"]),
                         self.ledger.allocate({"A": {"X"}, "B": {"Y", "Z"}}))


if __name__ == "__main__":
    unittest.main()
