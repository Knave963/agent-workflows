"""Offline evidence selection. A proposed reference is always untrusted."""

from dataclasses import dataclass
from typing import Callable, Literal, TypedDict


@dataclass(frozen=True)
class Rule:
    key: str
    terms: tuple[str, ...]
    quote: str
    internal: bool = False
    published: bool = True


RULES = {
    rule.key: rule
    for rule in (
        Rule("P1", ("展位", "预约"), "展位可提前七天预约。"),
        Rule("P2", ("展位", "取消"), "取消展位预约需提供预约号。"),
        Rule("S1", ("值班", "换班"), "换班申请由当日值班主管复核。", internal=True),
        Rule("D1", ("展位", "折扣"), "新展区试行折扣。", published=False),
    )
}


@dataclass(frozen=True)
class Audience:
    # Caller supplies trusted session metadata, never infer it from the question.
    staff: bool = False
    group: bool = True

    def allows(self, rule: Rule) -> bool:
        return rule.published and (not rule.internal or (self.staff and not self.group))


class State(TypedDict, total=False):
    question: str
    hits: list[Rule]
    selected: str | None
    answer: str
    status: str
    trace: tuple[str, ...]


Selector = Callable[[str, tuple[Rule, ...]], str | None]


def first_hit(question: str, hits: tuple[Rule, ...]) -> str | None:
    """A deterministic stand-in for a model choosing a reference."""
    return hits[0].key if hits else None


class Assistant:
    def __init__(self, audience: Callable[[], Audience], select: Selector = first_hit):
        self.audience = audience
        self.select = select
        self.rules = RULES.copy()

    def retrieve(self, state: State) -> State:
        audience = self.audience()
        hits = [
            rule for rule in self.rules.values()
            if audience.allows(rule) and all(t in state["question"] for t in rule.terms)
        ]
        return {"hits": hits, "trace": ("retrieve",)}

    def propose(self, state: State) -> State:
        hits = tuple(state["hits"])
        key = self.select(state["question"], hits) if hits else None
        return {"selected": key, "trace": (*state["trace"], "propose")}

    def verify(self, state: State) -> State:
        key = state["selected"]
        live = self.rules.get(key) if isinstance(key, str) else None
        if live and live in state["hits"] and self.audience().allows(live):
            return {"answer": f"{live.quote} [{live.key}]", "status": "cited",
                    "trace": (*state["trace"], "verify")}
        return {"answer": "暂无可核实的依据，请补充具体业务场景。", "status": "clarify",
                "trace": (*state["trace"], "verify")}

    def ask(self, question: str, engine: Literal["python", "langgraph"] = "python") -> State:
        # Only a question enters the graph. Return no retrieved text or draft selections.
        initial: State = {"question": question}
        if engine == "langgraph":
            result = self._graph().invoke(initial)
        elif engine == "python":
            result = initial.copy()
            for step in (self.retrieve, self.propose, self.verify):
                result.update(step(result))
        else:
            raise ValueError("Unknown runner")
        return {key: result[key] for key in ("answer", "status", "trace")}

    def _graph(self):
        from langgraph.graph import END, START, StateGraph

        graph = StateGraph(State)
        graph.add_node("retrieve", self.retrieve)
        graph.add_node("propose", self.propose)
        graph.add_node("verify", self.verify)
        graph.add_edge(START, "retrieve")
        graph.add_edge("retrieve", "propose")
        graph.add_edge("propose", "verify")
        graph.add_edge("verify", END)
        return graph.compile()
