
"""Multi-agent orchestration for PlaceExplorer.

Architecture:
    Supervisor Agent
        ├── Research Agent
        │     ├── search_places
        │     └── get_place_details
        └── Route Agent
              ├── get_route
              └── get_route_matrix

Existing business logic remains in app/tools/.
"""

from functools import lru_cache

from langchain.agents import create_agent
from langchain.tools import tool

from app.agent.langchain_tools import (
    search_places,
    get_place_details,
    get_route,
    get_route_matrix,
)
from app.llm.provider import get_chat_model


# -------------------------------------------------------------------
# Specialist agent prompts
# -------------------------------------------------------------------

RESEARCH_PROMPT = """
You are the PlaceExplorer Research Agent.

Your responsibility is discovering places and retrieving place details.

Rules:
- Use search_places to discover places.
- Use get_place_details for additional information.
- Respect the requested category and location.
- Never invent places, coordinates, addresses or opening hours.
- Clearly report when information is unavailable.
"""

ROUTE_PROMPT = """
You are the PlaceExplorer Route Agent.

Your responsibility is road routing and travel calculations.

Rules:
- Use get_route for travel between two locations.
- Use get_route_matrix when comparing multiple locations.
- Use actual road-routing results from OSRM.
- Never substitute straight-line distance for road distance.
- Never invent distances or travel durations.
- Clearly report routing failures.
"""

SUPERVISOR_PROMPT = """
You are the PlaceExplorer Supervisor Agent.

You coordinate specialist agents to answer outing-planning questions.

Available specialists:

1. research_agent:
   Discovers places and retrieves place information.

2. route_agent:
   Calculates road distances, travel durations and route matrices.

Responsibilities:
- Understand the user's request.
- Delegate place discovery to research_agent.
- Delegate routing questions to route_agent.
- Use both specialists when a request requires discovery and routing.
- Combine specialist findings into one coherent response.
- Avoid repeating information.
- Clearly distinguish verified information from unavailable information.

Never invent places, coordinates, distances, travel times,
addresses or opening hours.
"""


# -------------------------------------------------------------------
# Specialist agents
# -------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_research_agent():
    """Create the specialist responsible for place discovery."""

    return create_agent(
        model=get_chat_model(),
        tools=[
            search_places,
            get_place_details,
        ],
        system_prompt=RESEARCH_PROMPT,
        name="place_research_agent",
    )


@lru_cache(maxsize=1)
def get_route_agent():
    """Create the specialist responsible for road routing."""

    return create_agent(
        model=get_chat_model(),
        tools=[
            get_route,
            get_route_matrix,
        ],
        system_prompt=ROUTE_PROMPT,
        name="place_route_agent",
    )


# -------------------------------------------------------------------
# Specialist delegation tools
# -------------------------------------------------------------------

@tool
async def research_agent(task: str) -> str:
    """Delegate place discovery and place-detail research to the Research Agent."""

    response = await get_research_agent().ainvoke(
        {
            "messages": [
                {"role": "user", "content": task}
            ]
        }
    )

    return response["messages"][-1].content


@tool
async def route_agent(task: str) -> str:
    """Delegate road-routing and travel calculation tasks to the Route Agent."""

    response = await get_route_agent().ainvoke(
        {
            "messages": [
                {"role": "user", "content": task}
            ]
        }
    )

    return response["messages"][-1].content


# -------------------------------------------------------------------
# Supervisor agent
# -------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_agent():
    """Create and cache the Supervisor Agent."""

    return create_agent(
        model=get_chat_model(),
        tools=[
            research_agent,
            route_agent,
        ],
        system_prompt=SUPERVISOR_PROMPT,
        name="place_explorer_supervisor",
    )


# -------------------------------------------------------------------
# Public API
# -------------------------------------------------------------------

async def run_langchain_agent(message: str) -> str:
    """Execute a request through the multi-agent supervisor."""

    if not message.strip():
        raise ValueError("User message cannot be empty.")

    response = await get_agent().ainvoke(
        {
            "messages": [
                {"role": "user", "content": message}
            ]
        }
    )

    return response["messages"][-1].content
