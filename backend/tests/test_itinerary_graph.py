import asyncio

from langgraph.graph import END, START, StateGraph

import app.agent.itinerary_graph as itinerary_graph
from app.agent.itinerary_graph import (
    ItineraryState,
    _adapt_async_node,
    build_itinerary_graph,
)
from app.schemas.outing import Itinerary, OutingRequest, StartLocation


def test_build_itinerary_graph_compiles():
    assert build_itinerary_graph() is not None


def test_async_nodes_support_sync_and_async_invocation():
    async def fake_node(state: ItineraryState) -> dict:
        return {"status": state["status"]}

    node = _adapt_async_node(fake_node)
    state = {"status": "ready"}

    assert node.invoke(state) == {"status": "ready"}
    assert asyncio.run(node.ainvoke(state)) == {"status": "ready"}


def test_graph_invoke_runs_async_nodes(monkeypatch):
    def sync_node(state):
        return {"status": "ran"}

    def approved_node(state):
        return {"approval_status": "approve", "status": "itinerary_approved"}

    async def async_node(state):
        return {"status": "ran"}

    async def async_rag_node(state):
        return {"rag_context": "context"}

    async def async_resolve_node(state):
        return {
            "destination_center": StartLocation(name="Pune"),
            "status": "destination_resolved",
        }

    for name in (
        "initialize_planning",
        "prepare_candidates",
        "order_places_by_route",
        "build_itinerary_stops",
        "build_food_recommendations",
        "assemble_itinerary",
    ):
        monkeypatch.setattr(itinerary_graph, name, sync_node)
    monkeypatch.setattr(itinerary_graph, "human_review", approved_node)

    for name in (
        "discover_places",
        "calculate_route_matrix",
        "generate_itinerary_title",
    ):
        monkeypatch.setattr(itinerary_graph, name, async_node)
    monkeypatch.setattr(itinerary_graph, "retrieve_knowledge", async_rag_node)
    monkeypatch.setattr(
        itinerary_graph,
        "resolve_destination",
        async_resolve_node,
    )

    result = itinerary_graph.build_itinerary_graph().invoke(
        {"request": object()}
    )

    assert result["status"] == "itinerary_approved"


def test_parallel_initial_nodes_do_not_conflict_on_status(monkeypatch):
    monkeypatch.setattr(
        itinerary_graph,
        "retrieve_context",
        lambda query, top_k: "Pune travel context",
    )
    monkeypatch.setattr(
        itinerary_graph.itinerary_generator,
        "_resolve_destination_center",
        lambda destination: StartLocation(
            name=destination,
            latitude=18.5204,
            longitude=73.8567,
        ),
    )

    graph = StateGraph(ItineraryState)
    graph.add_node(
        "retrieve_knowledge",
        _adapt_async_node(itinerary_graph.retrieve_knowledge),
    )
    graph.add_node(
        "resolve_destination",
        _adapt_async_node(itinerary_graph.resolve_destination),
    )
    graph.add_edge(START, "retrieve_knowledge")
    graph.add_edge(START, "resolve_destination")
    graph.add_edge("retrieve_knowledge", END)
    graph.add_edge("resolve_destination", END)

    result = graph.compile().invoke({
        "request": OutingRequest(destination="Pune, Maharashtra"),
        "destination_retry_count": 0,
    })

    assert result["rag_context"] == "Pune travel context"
    assert result["destination_center"].name == "Pune, Maharashtra"
    assert result["status"] == "destination_resolved"

def test_reject_then_approve_completes_review_workflow():
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.types import Command
    from app.schemas.outing import (
        Interest,
        Itinerary,
        ItineraryStop,
        Place,
    )

    request = OutingRequest(destination="Pune, Maharashtra")

    place = Place(
        id="place-1",
        name="Shaniwar Wada",
        short_description="Historic fort",
        full_description="A heritage attraction in Pune.",
        address="Pune, Maharashtra",
        latitude=18.5195,
        longitude=73.8553,
        interests=[Interest.HERITAGE],
        suggested_visit_minutes=60,
        opening_hours="09:00-17:00",
    )

    itinerary = Itinerary(
        id="test-itinerary",
        title="Pune Heritage Tour",
        destination="Pune, Maharashtra",
        request=request,
        stops=[
            ItineraryStop(
                place=place,
                arrival_time_minutes=540,
                visit_duration_minutes=60,
            )
        ],
        total_duration_minutes=60,
    )

    def fake_revision(state):
        return {
            "revision_count": state["revision_count"] + 1,
            "status": "itinerary_revised",
        }

    def fake_assembly(state):
        return {"status": "itinerary_completed"}

    graph = StateGraph(ItineraryState)
    graph.add_node("human_review", itinerary_graph.human_review)
    graph.add_node("revise_itinerary", fake_revision)
    graph.add_node("assemble_itinerary", fake_assembly)

    graph.add_edge(START, "human_review")

    graph.add_conditional_edges(
        "human_review",
        itinerary_graph.route_after_review,
        {
            "approved": END,
            "rejected": END,
            "revise": "revise_itinerary",
        },
    )

    graph.add_edge("revise_itinerary", "assemble_itinerary")
    graph.add_edge("assemble_itinerary", "human_review")

    compiled = graph.compile(checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": "review-test-1"}}

    initial_state = {
        "request": request,
        "itinerary": itinerary,
        "revision_count": 0,
        "max_revisions": 2,
        "approval_status": "pending",
        "human_feedback": "",
    }

    # Initial review should pause.
    first = compiled.invoke(initial_state, config)
    assert first["__interrupt__"]

    # Reject the initial itinerary.
    second = compiled.invoke(
        Command(resume={
            "decision": "reject",
            "feedback": "More nature attractions",
        }),
        config,
    )

    # Revision should increment the counter and pause again.
    assert second["revision_count"] == 1
    assert second["__interrupt__"]

    # Approve the revised itinerary.
    final = compiled.invoke(
        Command(resume={"decision": "approve", "feedback": ""}),
        config,
    )

    assert final["approval_status"] == "approve"
    assert final["revision_count"] == 1
    assert final["status"] == "itinerary_approved"
    assert not final.get("__interrupt__")

def test_review_stops_after_maximum_revisions():
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.types import Command

    def fake_revision(state):
        return {
            "revision_count": state["revision_count"] + 1,
            "status": "itinerary_revised",
        }

    def fake_assembly(state):
        return {"status": "itinerary_completed"}

    graph = StateGraph(ItineraryState)
    graph.add_node("human_review", itinerary_graph.human_review)
    graph.add_node("revise_itinerary", fake_revision)
    graph.add_node("assemble_itinerary", fake_assembly)

    graph.add_edge(START, "human_review")
    graph.add_conditional_edges(
        "human_review",
        itinerary_graph.route_after_review,
        {
            "approved": END,
            "rejected": END,
            "revise": "revise_itinerary",
        },
    )
    graph.add_edge("revise_itinerary", "assemble_itinerary")
    graph.add_edge("assemble_itinerary", "human_review")

    compiled = graph.compile(checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": "revision-limit-test"}}

    # Reuse the valid itinerary from the previous test.
    initial_state = {
        "request": OutingRequest(),
        "itinerary": Itinerary(
            id="limit-test",
            title="Pune Tour",
            destination="Pune, Maharashtra",
            request=OutingRequest(),
            stops=[],
            total_duration_minutes=0,
        ),
        "revision_count": 0,
        "max_revisions": 2,
        "approval_status": "pending",
        "human_feedback": "",
    }

    result = compiled.invoke(initial_state, config)
    assert result["__interrupt__"]

    # First rejection -> revision 1.
    result = compiled.invoke(
        Command(resume={"decision": "reject", "feedback": "Change"}),
        config,
    )
    assert result["revision_count"] == 1
    assert result["__interrupt__"]

    # Second rejection -> revision 2, which is presented for review.
    result = compiled.invoke(
        Command(resume={"decision": "reject", "feedback": "Change again"}),
        config,
    )

    assert result["revision_count"] == 2
    assert result["__interrupt__"]

    # Rejecting the final allowed revision stops the workflow.
    result = compiled.invoke(
        Command(resume={"decision": "reject", "feedback": "Still not right"}),
        config,
    )

    assert result["revision_count"] == 2
    assert result["approval_status"] == "reject"
    assert result["status"] == "itinerary_rejected"
    assert not result.get("__interrupt__")