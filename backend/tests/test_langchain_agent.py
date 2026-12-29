
import asyncio
from types import SimpleNamespace

from app.agent import langchain_agent


def test_run_langchain_agent_passes_message_and_returns_response(monkeypatch):
    received = {}
    expected_content = "Nearby spiritual places"

    class FakeAgent:
        async def ainvoke(self, payload):
            received.update(payload)
            return {
                "messages": [
                    SimpleNamespace(content=expected_content)
                ]
            }

    monkeypatch.setattr(
        langchain_agent,
        "get_agent",
        lambda: FakeAgent()
    )

    result = asyncio.run(
        langchain_agent.run_langchain_agent("Find nearby temples")
    )

    assert result == expected_content
    assert received["messages"][0]["content"] == "Find nearby temples"
