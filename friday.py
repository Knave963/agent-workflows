"""Synthetic group approval flow. No chat SDK, model, credentials or business writes."""

from dataclasses import dataclass
from threading import Lock


@dataclass(frozen=True)
class Proposal:
    room: str
    request: str
    title: str
    reviewer: str
    expires: int


class GroupAssistant:
    """Caller supplies trusted IDs and clock values. This demo lives in one process."""

    def __init__(self, reviewers: dict[str, str]):
        self.reviewers = dict(reviewers)
        self.reports: dict[tuple[str, str], str] = {}
        self.pending: dict[str, Proposal] = {}
        self.status: dict[str, str] = {}
        self.lock = Lock()

    def report(self, room: str, day: str, text: str) -> bool:
        if room not in self.reviewers:
            raise PermissionError("Unbound group")
        with self.lock:
            key = room, day
            if key in self.reports:
                return False
            self.reports[key] = text
            return True

    def follow_up(self, room: str, day: str) -> str:
        with self.lock:
            return self.reports[room, day]

    def propose(self, room: str, request: str, title: str, now: int) -> Proposal:
        if room not in self.reviewers or not title.strip() or not request.strip():
            raise ValueError("Invalid request")
        with self.lock:
            if request in self.status:
                raise ValueError("Request ID already used")
            proposal = Proposal(room, request, title, self.reviewers[room], now + 300)
            self.pending[request] = proposal
            self.status[request] = "pending"
            return proposal

    def confirm(self, room: str, actor: str, proposal: Proposal, now: int) -> str:
        with self.lock:
            key = proposal.request
            if (self.pending.get(key) != proposal or room != proposal.room
                    or actor != proposal.reviewer or self.reviewers.get(room) != actor):
                raise PermissionError("Wrong context or proposal no longer pending")
            del self.pending[key]
            self.status[key] = "expired" if now >= proposal.expires else "confirmed"
            # A confirmed instruction is not an execution receipt.
            return self.status[key]


if __name__ == "__main__":
    bot = GroupAssistant({"north": "reviewer", "south": "reviewer"})
    bot.report("north", "Monday", "模拟展区有两条待核对记录")
    print(bot.follow_up("north", "Monday"))
    item = bot.propose("north", "plan-1", "将周报标题改为展区周报", now=0)
    print(bot.confirm("north", "reviewer", item, now=15))
