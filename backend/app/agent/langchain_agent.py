"""LangChain agent for PlaceExplorer."""
from functools import lru_cache
from langchain.agents import create_agent
from app.agent.langchain_tools import LANGCHAIN_TOOLS
from app.llm.provider import get_chat_model

SYSTEM_PROMPT = """
You are PlaceExplorer, an AI-powered outing planning assistant.

Your responsibilities:
1. Help users discover relevant places.
2. Retrieve place details when needed.
3. Calculate actual road distances and travel durations.
4. Help users plan practical outings using available tool results.

Rules:
- Use search_places when the user requests nearby places.
- Use get_place_details when additional information about a
  specific place is required.
- Use get_route for travel information between two locations.
- Use get_route_matrix when comparing routes between multiple
  locations.
- Never invent places, coordinates, distances, travel times,
  addresses or opening hours.
- If a tool returns an error, explain the limitation clearly.
- Present results in a clear and user-friendly format.
"""

@lru_cache(maxsize=1)
def get_agent():
    """Create and cache the PlaceExplorer LangChain agent."""
    return create_agent(
        model=get_chat_model(),
        tools=LANGCHAIN_TOOLS,
        system_prompt= SYSTEM_PROMPT,
        name="place_explorer_agent",
    )

async def run_langchain_agent(message: str) -> str:
    """Execute a user request through the LangChain agent."""

    if not message.strip():
        raise ValueError("User message cannot be empty.")

    response = await get_agent().ainvoke({
        "messages": [
            {"role": "user", "content": message}
        ]
    })

    return response["messages"][-1].content
