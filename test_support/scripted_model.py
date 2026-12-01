"""Scripted provider responses shared by the agent and database integration tests."""

from types import SimpleNamespace


def tool_use(name, **tool_input):
    return SimpleNamespace(
        type="tool_use", id=f"toolu_{name}", name=name, input=tool_input
    )


def turn(*blocks, stop_reason="tool_use"):
    return SimpleNamespace(content=list(blocks), stop_reason=stop_reason)


class FakeClient:
    """Stands in for the Anthropic client: replays scripted turns and records each request."""

    def __init__(self, *turns):
        self.turns = list(turns)
        self.requests = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **request):
        # The loop keeps appending to its message list, so keep a copy as it was at this request.
        self.requests.append({**request, "messages": list(request["messages"])})
        next_turn = self.turns.pop(0)
        if isinstance(next_turn, Exception):
            raise next_turn
        return next_turn

    def tool_results(self, request_index):
        return self.requests[request_index]["messages"][-1]["content"]
