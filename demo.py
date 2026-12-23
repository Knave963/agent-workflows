"""Run four synthetic cases. No external services or credentials required."""

import argparse
import sqlite3
from contextlib import closing

from expenses import Document, review
from knowledge import Assistant, Audience
from ledger import Entry, Ledger
from payments import Order, Orders


def demo(engine):
    bot = Assistant(lambda: Audience(staff=True, group=True))
    for question in ("如何预约展位？", "如何申请值班换班？"):
        result = bot.ask(question, engine)
        print(f"[问答] {question} → {result['answer']}")

    invoice = Document("invoice", "INV-A", 7500)
    documents = [invoice, invoice, Document("payment", "PAY-A", 10000),
                 Document("refund", "REF-A", 2500)]
    verdict = review(7500, documents)
    print(f"[报销] 净支出 {verdict.net_cents / 100:.2f} 元，{verdict.reason}")

    calls = []

    def timeout(order):
        calls.append(order.key)
        raise TimeoutError

    with closing(sqlite3.connect(":memory:")) as db:
        orders = Orders(db)
        order = Order("example-1", "模拟商户", 7500)
        first = orders.submit(order, order, timeout)
        repeated = orders.submit(order, order, timeout)
        queried = orders.query(order, lambda _: "paid")
        print(f"[付款] 首次 {first} → 重复提交 {repeated} → 查证 {queried}，模拟发送 {len(calls)} 次")

    ledger = Ledger(0)
    rows = [Entry(1, "A", 7500, 7500, "展商甲"), Entry(2, "B", 500, 8000, "同名展商")]
    added = ledger.merge(rows)
    again = ledger.merge(rows)
    _, pending = ledger.allocate({"展商甲": {"A01"}, "同名展商": {"C01", "C02"}})
    print(f"[对账] 新增 {added} 条，重跑新增 {again} 条，待核对 {pending}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--langgraph", action="store_true", help="Run retrieval with LangGraph")
    demo("langgraph" if parser.parse_args().langgraph else "python")
