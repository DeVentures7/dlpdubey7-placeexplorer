from app.agent import langchain_agent


def test_specialist_agents_have_correct_tools(monkeypatch):
    created_agents = []

    monkeypatch.setattr(
        langchain_agent,
        "get_chat_model",
        lambda: object(),
    )

    def fake_create_agent(**kwargs):
        created_agents.append(kwargs)
        return object()

    monkeypatch.setattr(
        langchain_agent,
        "create_agent",
        fake_create_agent,
    )

    langchain_agent.get_research_agent.cache_clear()
    langchain_agent.get_route_agent.cache_clear()

    try:
        langchain_agent.get_research_agent()
        langchain_agent.get_route_agent()
    finally:
        langchain_agent.get_research_agent.cache_clear()
        langchain_agent.get_route_agent.cache_clear()

    research_tools = {
        tool.name for tool in created_agents[0]["tools"]
    }
    route_tools = {
        tool.name for tool in created_agents[1]["tools"]
    }

    assert research_tools == {
        "search_places",
        "get_place_details",
    }

    assert route_tools == {
        "get_route",
        "get_route_matrix",
    }