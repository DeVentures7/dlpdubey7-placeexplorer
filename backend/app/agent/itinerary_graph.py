
import asyncio
from collections.abc import Awaitable, Callable
from typing import TypedDict
from langgraph.types import interrupt, Command
from langchain_core.runnables import RunnableLambda
from langgraph.graph import END, START, StateGraph
from app.rag.rag_pipeline import retrieve_context
from app.services.itinerary_generator import (
    _gather_places_from_mcp,
)
from app.services.itinerary_generator import _build_stops
from app.services.itinerary_generator import _order_by_road_duration
from app.services.itinerary_generator import _build_food_recommendations
from app.services.itinerary_generator import _generate_title, _fallback_title
from app.services.itinerary_generator import (
    _resolve_destination_center,
    _gather_places_from_mcp,
    _validate_candidate_pool,
    _dedupe,
    _rank_by_distance_and_fame,
    _normalize_place,
)

from app.services.itinerary_generator import (
    _fetch_route_matrix,
    _trim_candidates_by_haversine,
    MAX_ROUTED_CANDIDATES,
)
from app.services import itinerary_generator
import uuid
import logging
from app.schemas.outing import (
    OutingRequest,
    StartLocation,
    Place,
    Itinerary,
)
from app.services.itinerary_generator import (
    InsufficientPlacesError,
    START_MINUTES,
    STOP_BUDGET,
    MAX_TOTAL_RECOMMENDATIONS,
)

logger = logging.getLogger(__name__)

class ItineraryState(TypedDict):
    """Shared state passed between PlaceExplorer graph nodes."""

    request: OutingRequest
    status: str
    rag_context: str
    destination_center: StartLocation | None
    places: list[Place]
    route_matrix: dict | None
    itinerary: Itinerary | None
    errors: list[str]
    food_places: list
    data_source: str
    stops: list
    food_recommendations: dict
    title: str
    rag_status: str
    destination_retry_count: int
    destination_error: str
    approval_status: str
    human_feedback: str
    revision_count: int
    max_revisions: int

def _adapt_async_node(
    node: Callable[[ItineraryState], Awaitable[dict]],
) -> RunnableLambda:
    """Allow async workflow nodes to run through both invoke APIs."""

    def run_sync(state: ItineraryState) -> dict:
        return asyncio.run(node(state))

    return RunnableLambda(run_sync, afunc=node, name=node.__name__)


def build_itinerary_stops(state: ItineraryState) -> dict:
    """Build timed itinerary stops using the ordered road matrix."""

    request = state["request"]

    stops = _build_stops(
        ordered=state["places"],
        request=request,
        max_stops=min(5,STOP_BUDGET[(request.duration, request.time_of_day)],),
        matrix=state["route_matrix"],
    )

    return {
        "stops": stops,
        "status": "itinerary_stops_built",
    }


def initialize_planning(state: ItineraryState) -> dict:
    """Initialize the itinerary planning workflow."""

    request = state["request"]
    logger.info(
        "Itinerary planning initialized: duration=%s time_of_day=%s interests=%d",
        request.duration.value,
        request.time_of_day.value,
        len(request.interests),
    )
    return {
        "status": "planning_started",
        "rag_context": "",
        "destination_center": None,
        "places": [],
        "route_matrix": None,
        "itinerary": None,
        "errors": [],
        "food_places": [],
        "data_source": "",
        "stops": [],
        "food_recommendations": {},
        "title": "",
        "rag_status": "pending",
        "destination_retry_count": 0,
        "destination_error": "",
        "revision_count": 0,
        "max_revisions": 2,
}


async def retrieve_knowledge(state: ItineraryState) -> dict:
    """Retrieve destination-specific knowledge from the vector database."""

    request = state["request"]

    query = (
        f"{request.destination} "
        f"{' '.join(i.value for i in request.interests)}"
    )

    try:
        context = await asyncio.to_thread(
            retrieve_context,
            query,
            top_k=3,
        )
        logger.info(
            "RAG retrieval completed: status=%s context_available=%s",
            "success" if context else "empty",
            bool(context),
)
        if context:
            return {
                "rag_context": context,
                "rag_status": "success",
            }

        return {
            "rag_context": "",
            "rag_status": "empty",
        }

    except Exception:
        logger.exception("RAG retrieval failed")

        return {
            "rag_context": "",
            "rag_status": "failed",
        }

async def resolve_destination(state: ItineraryState) -> dict:
    """Resolve destination with bounded retry tracking."""

    request = state["request"]
    retry_count = state["destination_retry_count"]

    try:
        destination_center = await asyncio.to_thread(
            itinerary_generator._resolve_destination_center,
            request.destination,
        )

        if destination_center is None:
            raise ValueError(
                f"Could not resolve destination: {request.destination}"
            )

        logger.info(
            "Destination resolved: destination=%s",
            request.destination,
        )
        return {
            "destination_center": destination_center,
            "destination_error": "",
            "status": "destination_resolved",
        }


    except Exception as error:
        logger.exception("Destination resolution failed")
        return {
            "destination_center": None,
            "destination_retry_count": retry_count + 1,
            "destination_error": str(error),
            "status": "destination_resolution_failed",
        }

def route_destination(state: ItineraryState) -> str:
    """Decide whether destination resolution should retry or continue."""

    if state["destination_center"] is not None:
        return "success"

    if state["destination_retry_count"] <= 2:
        logger.warning(
            "Retrying destination resolution: attempt=%d",
            state["destination_retry_count"] + 1,
        )
        return "retry"

    logger.error("Destination resolution exhausted all retries")
    return "failed"

async def discover_places(state: ItineraryState) -> dict:
    """Discover real attractions and food places through MCP."""

    request = state["request"]
    destination_center = state["destination_center"]

    candidates, foods, data_source = await _gather_places_from_mcp(
        request.interests,
        destination_center,
    )

    logger.info(
        "Place discovery completed: attractions=%d food_places=%d data_source=%s",
        len(candidates),
        len(foods),
        data_source,
    )

    return {
        "places": candidates,
        "food_places": foods,
        "data_source": data_source,
        "status": "places_discovered",
    }

async def calculate_route_matrix(state: ItineraryState) -> dict:
    """Calculate actual road distances and durations using OSRM."""

    request = state["request"]

    if (
        request.start_location.latitude == 0.0
        and request.start_location.longitude == 0.0
    ):
        center = state["destination_center"]
        start = (center.latitude, center.longitude)
    else:
        start = (
            request.start_location.latitude,
            request.start_location.longitude,
        )

    # Limit candidates to the OSRM Table API coordinate capacity.
    routable = _trim_candidates_by_haversine(
        state["places"],
        start,
        MAX_ROUTED_CANDIDATES,
    )

    # OSRM is a synchronous HTTP operation, so run it in a worker thread.
    matrix = await asyncio.to_thread(
        _fetch_route_matrix,
        start,
        routable,
    )

    logger.info(
        "Route matrix calculated: routable_places=%d",
        len(routable),
    )
    return {
        "places": routable,
        "route_matrix": matrix,
        "status": "route_matrix_calculated",
    }

def order_places_by_route(state: ItineraryState) -> dict:
    """Order places using actual OSRM road travel durations."""

    ordered_places, remapped_matrix = _order_by_road_duration(
        state["places"],
        state["route_matrix"],
    )
    logger.info(
        "Places ordered by road travel duration: count=%d",
        len(ordered_places),
    )
    return {
        "places": ordered_places,
        "route_matrix": remapped_matrix,
        "status": "places_ordered",
    }

def build_food_recommendations(state: ItineraryState) -> dict:
    """Prepare food recommendations from discovered food places."""

    food_recommendations = _build_food_recommendations(
        state["food_places"],
        state["data_source"],
        state["request"],
    )
    logger.info("Food recommendations prepared")
    return {
        "food_recommendations": food_recommendations,
        "status": "food_recommendations_built",
    }

async def generate_itinerary_title(state: ItineraryState) -> dict:
    """Generate a contextual title for the outing."""

    request = state["request"]

    title = await _generate_title(
        request,
        state["places"],
        state["rag_context"],
    )

    if not title:
        title = _fallback_title(request)
    logger.info("Itinerary title generated")
    return {
        "title": title,
        "status": "itinerary_title_generated",
    }

def assemble_itinerary(state: ItineraryState) -> dict:
    """Assemble the final structured itinerary response."""

    request = state["request"]
    stops = state["stops"]

    if not stops:
        raise InsufficientPlacesError(
            "The available places do not fit within the selected outing "
            "duration and time window.",
            data_source=state["data_source"],
        )

    total_duration = (
        stops[-1].arrival_time_minutes
        + stops[-1].visit_duration_minutes
        - START_MINUTES[request.time_of_day]
    )

    stop_ids = {stop.place.id for stop in stops}

    optional_budget = max(
        0,
        MAX_TOTAL_RECOMMENDATIONS - len(stops),
    )

    optional_attractions = [
        place
        for place in state["places"]
        if place.id not in stop_ids
    ][:optional_budget]

    itinerary = Itinerary(
        id=f"itinerary_{uuid.uuid4().hex[:12]}",
        title=state["title"],
        destination=request.destination,
        request=request,
        stops=stops,
        total_duration_minutes=total_duration,
        optional_attractions=optional_attractions,
        food_recommendations=state["food_recommendations"],
    )
    logger.info(
        "Itinerary assembled: stops=%d optional_attractions=%d duration_minutes=%d",
        len(stops),
        len(optional_attractions),
        total_duration,
    )
    return {
        "itinerary": itinerary,
        "status": "itinerary_completed",
    }

def human_review(state: ItineraryState) -> dict:
    """Pause execution and request human approval of the itinerary."""

    decision = interrupt({
        "message": "Please review the generated itinerary.",
        "itinerary": Itinerary.model_validate(
            state["itinerary"]
        ).model_dump(mode="json"),
        "approval_options": ["approve", "reject"],
    })

    if isinstance(decision, dict):
        approval_status = decision.get("decision", "").lower()
        human_feedback = decision.get("feedback", "")
    else:
        approval_status = str(decision).lower()
        human_feedback = ""

    if approval_status not in {"approve", "reject"}:
        raise ValueError(
            "Invalid approval decision. Expected 'approve' or 'reject'."
        )
    logger.info(
        "Human review completed: decision=%s revision_count=%d",
        approval_status,
        state["revision_count"],
    )
    return {
        "approval_status": approval_status,
        "human_feedback": human_feedback,
        "status": (
            "itinerary_approved"
            if approval_status == "approve"
            else "itinerary_rejected"
        ),
    }


def revise_itinerary(state: ItineraryState) -> dict:
    """Replace one selected attraction using human review feedback."""

    current_stops = state["stops"]
    places = state["places"]
    matrix = state["route_matrix"]
    feedback = state["human_feedback"].lower()

    if not current_stops or not matrix:
        return {
            "status": "revision_unavailable",
        }

    selected_ids = {
        stop.place.id for stop in current_stops
    }

    alternatives = [
        place for place in places
        if place.id not in selected_ids
    ]

    if not alternatives:
        return {
            "status": "revision_unavailable",
        }

    # Prioritize alternatives whose names or descriptions
    # match meaningful words in the review feedback.
    ignored_words = {
        "the", "and", "for", "with", "this", "that",
        "needs", "better", "more", "less", "please",
        "itinerary", "attraction", "selection",
    }

    keywords = {
        word.strip(".,!?;:")
        for word in feedback.split()
        if len(word) > 3 and word not in ignored_words
    }

    def relevance(place: Place) -> int:
        searchable = (
            f"{place.name} {place.short_description} "
            f"{place.full_description}"
        ).lower()

        return sum(
            1 for keyword in keywords
            if keyword in searchable
        )

    alternatives.sort(
        key=relevance,
        reverse=True,
    )

    # Replace the last selected attraction.
    replacement = alternatives[0]
    revised_places = [
        stop.place for stop in current_stops[:-1]
    ] + [replacement]

    # Extract the matching submatrix.
    original_indices = {
        place.id: index + 1
        for index, place in enumerate(places)
    }

    indices = [0] + [
        original_indices[place.id]
        for place in revised_places
    ]

    revised_matrix = {
        key: [
            [matrix[key][i][j] for j in indices]
            for i in indices
        ]
        for key in ("durations", "distances")
    }

    # Reorder using actual road travel durations.
    ordered, remapped_matrix = _order_by_road_duration(
        revised_places,
        revised_matrix,
    )

    revised_stops = _build_stops(
        ordered=ordered,
        request=state["request"],
        max_stops=min(
            5,
            STOP_BUDGET[
                (
                    state["request"].duration,
                    state["request"].time_of_day,
                )
            ],
        ),
        matrix=remapped_matrix,
    )

    if not revised_stops:
        return {
            "status": "revision_unavailable",
        }

    return {
        "stops": revised_stops,
        "revision_count": state["revision_count"] + 1,
        "status": "itinerary_revised",
    }

def route_after_review(state: ItineraryState) -> str:
    """Route approved, rejected, and exhausted revision decisions."""

    if state["approval_status"] == "approve":
        return "approved"

    if state["revision_count"] >= state["max_revisions"]:
        return "rejected"

    return "revise"

def destination_ready(state: ItineraryState) -> dict:
    """Mark destination resolution as ready for place discovery."""
    return {
        "status": "destination_resolved",
    }


def destination_failed(state: ItineraryState) -> dict:
    """Stop planning when destination resolution retries are exhausted."""

    error = state["destination_error"]

    return {
        "status": "destination_resolution_failed",
        "errors": state["errors"] + [error],
    } 

def prepare_candidates(state: ItineraryState) -> dict:
    """Validate, deduplicate, rank and normalize discovered places."""

    request = state["request"]
    candidates = state["places"]
    data_source = state["data_source"]

    # Reject candidates without usable coordinates.
    complete = _validate_candidate_pool(
        candidates,
        data_source,
    )

    # Remove duplicate places.
    unique = _dedupe(complete)

    # Rank by distance and fame.
    ranked = _rank_by_distance_and_fame(unique)

    # Normalize raw MCP dictionaries into Place models.
    places = [
        _normalize_place(
            raw,
            index,
            data_source,
            request.interests,
        )
        for index, raw in enumerate(ranked[:20])
    ]

    return {
        "places": places,
        "status": "candidates_prepared",
    }


def build_itinerary_graph(checkpointer=None):
    """Build and compile the PlaceExplorer itinerary graph."""

    graph = StateGraph(ItineraryState)

    graph.add_node("initialize_planning", initialize_planning)
    graph.add_node("retrieve_knowledge", _adapt_async_node(retrieve_knowledge))
    graph.add_node("resolve_destination", _adapt_async_node(resolve_destination))
    graph.add_node("discover_places", _adapt_async_node(discover_places))
    graph.add_node("prepare_candidates", prepare_candidates)
    graph.add_node(
        "calculate_route_matrix",
        _adapt_async_node(calculate_route_matrix),
    )
    graph.add_node("order_places_by_route", order_places_by_route)
    graph.add_node("build_itinerary_stops", build_itinerary_stops)
    graph.add_node("build_food_recommendations", build_food_recommendations)
    graph.add_node(
        "generate_itinerary_title",
        _adapt_async_node(generate_itinerary_title),
    )
    graph.add_node("assemble_itinerary", assemble_itinerary)
    graph.add_node("human_review", human_review)
    graph.add_node("revise_itinerary", revise_itinerary)
    graph.add_node("destination_ready", destination_ready)
    graph.add_node("destination_failed", destination_failed)
    
    graph.add_edge(START, "initialize_planning")

    # Parallel execution: RAG and destination resolution.
    graph.add_edge("initialize_planning", "retrieve_knowledge")
    graph.add_edge("initialize_planning", "resolve_destination")

    # Conditional routing for destination resolution.
    graph.add_conditional_edges(
        "resolve_destination",
        route_destination,
        {
            "success": "destination_ready",
            "retry": "resolve_destination",
            "failed": "destination_failed",
        },
    )

    # Fan-in: wait for RAG and successful destination resolution.
    graph.add_edge(
        ["retrieve_knowledge", "destination_ready"],
        "discover_places",
    )

    # Continue itinerary generation.
    graph.add_edge("discover_places", "prepare_candidates")
    graph.add_edge("prepare_candidates", "calculate_route_matrix")
    graph.add_edge("calculate_route_matrix", "order_places_by_route")
    graph.add_edge("order_places_by_route", "build_itinerary_stops")
    graph.add_edge("build_itinerary_stops", "build_food_recommendations")
    graph.add_edge("build_food_recommendations", "generate_itinerary_title")
    graph.add_edge("generate_itinerary_title", "assemble_itinerary")

    # End successfully or after destination failure.
    graph.add_conditional_edges(
        "human_review",
        route_after_review,
        {
            "approved": END,
            "rejected": END,
            "revise": "revise_itinerary",
        },
    )

    graph.add_edge("revise_itinerary", "assemble_itinerary")
    graph.add_edge("assemble_itinerary", "human_review")
    graph.add_edge("destination_failed", END)
    return graph.compile(checkpointer=checkpointer)
