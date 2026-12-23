"""Review extracted fields, with exact integer cents and explicit abstention."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Document:
    kind: Literal["invoice", "payment", "refund"]
    reference: str
    cents: int | None
    legible: bool = True


@dataclass(frozen=True)
class Review:
    decision: str
    net_cents: int | None
    reason: str


def review(claim: int, docs: list[Document]) -> Review:
    """One expense per claim. A receipt and an invoice substantiate the same cost."""
    if type(claim) is not int or claim <= 0:
        raise ValueError("A claim needs a positive number of cents")
    totals = {"invoice": 0, "payment": 0, "refund": 0}
    seen = {}
    for doc in docs:
        if (doc.kind not in totals or not doc.legible or not doc.reference.strip()
                or type(doc.cents) is not int or doc.cents <= 0):
            return Review("review", None, "凭证不完整或金额不清")
        key = doc.kind, doc.reference.strip()
        if key in seen:
            if seen[key] != doc.cents:
                return Review("review", None, "同一凭证出现不同金额")
            continue
        seen[key] = doc.cents
        totals[doc.kind] += doc.cents

    if not totals["payment"] or not totals["invoice"]:
        return Review("review", None, "缺少付款凭证或发票")
    net = totals["payment"] - totals["refund"]
    if net <= 0 or net != totals["invoice"] or net != claim:
        return Review("review", net, "净支出、发票和申请金额未能相互印证")
    return Review("matched", net, "金额一致，等待审批")
