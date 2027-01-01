from app.main import _create_checkpoint_serializer
from app.schemas.outing import (
    FoodPreference,
    Interest,
    Itinerary,
    ItineraryStop,
    MealType,
    NearbyFoodRecommendation,
    OutingDuration,
    OutingRequest,
    Place,
    StartLocation,
    TimeOfDay,
    TravelLeg,
)

import asyncio

from langgraph.graph import END, START, StateGraph
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from app.agent.itinerary_graph import (
    ItineraryState,
    human_review,
    route_after_review,
)

def test_checkpoint_serializer_restores_nested_itinerary_models():
    request = OutingRequest(
        destination="Pune, Maharashtra",
        duration=OutingDuration.HALF_DAY,
        time_of_day=TimeOfDay.MORNING,
        interests=[Interest.TEMPLES],
        food_preference=FoodPreference.VEGETARIAN,
        start_location=StartLocation(),
    )
    place = Place(
        id="node/1",
        name="Temple",
        short_description="A temple",
        full_description="A temple in Pune",
        address="Pune, Maharashtra",
        latitude=18.52,
        longitude=73.85,
        interests=[Interest.TEMPLES],
        suggested_visit_minutes=30,
        opening_hours="06:00-20:00",
    )
    recommendation = NearbyFoodRecommendation(
        name="Breakfast place",
        cuisine="Indian",
        meal_type=MealType.BREAKFAST,
        is_vegetarian_friendly=True,
        distance_km=1.2,
        price_level=2,
    )
    itinerary = Itinerary(
        id="itinerary_test",
        title="Pune Morning",
        destination=request.destination,
        request=request,
        stops=[
            ItineraryStop(
                place=place,
                arrival_time_minutes=540,
                visit_duration_minutes=30,
                travel_to_next=TravelLeg(
                    distance_km=1.2,
                    duration_minutes=5,
                ),
            )
        ],
        total_duration_minutes=35,
        optional_attractions=[place],
        food_recommendations={"BREAKFAST": [recommendation]},
    )

    serializer = _create_checkpoint_serializer()
    serialized = serializer.dumps_typed(itinerary)
    restored = serializer.loads_typed(serialized)

    assert isinstance(restored, Itinerary)
    assert isinstance(restored.request, OutingRequest)
    assert restored.request.duration is OutingDuration.HALF_DAY
    assert isinstance(restored.stops[0], ItineraryStop)
    assert isinstance(restored.stops[0].place, Place)
    assert isinstance(restored.stops[0].travel_to_next, TravelLeg)
    restored_recommendation = restored.food_recommendations["BREAKFAST"][0]
    assert isinstance(restored_recommendation, NearbyFoodRecommendation)
    assert restored_recommendation.meal_type is MealType.BREAKFAST

def test_human_review_checkpoint_survives_graph_restart(tmp_path):
    from app.main import _create_checkpoint_serializer

    async def run_test():
        database = str(tmp_path / "review_checkpoints.sqlite")
        config = {
            "configurable": {
                "thread_id": "persistent-review-test"
            }
        }

        request = OutingRequest(destination="Pune, Maharashtra")

        itinerary = Itinerary(
            id="persistent-test",
            title="Pune Heritage Tour",
            destination="Pune, Maharashtra",
            request=request,
            stops=[],
            total_duration_minutes=0,
        )

        def build_review_graph(checkpointer):
            graph = StateGraph(ItineraryState)
            graph.add_node("human_review", human_review)
            graph.add_edge(START, "human_review")
            graph.add_conditional_edges(
                "human_review",
                route_after_review,
                {
                    "approved": END,
                    "rejected": END,
                    "revise": END,
                },
            )
            return graph.compile(checkpointer=checkpointer)

        # First graph instance: start and pause for review.
        async with AsyncSqliteSaver.from_conn_string(database) as saver:
            saver.serde = _create_checkpoint_serializer()
            await saver.setup()

            graph = build_review_graph(saver)

            paused = await graph.ainvoke(
                {
                    "request": request,
                    "itinerary": itinerary,
                    "revision_count": 0,
                    "max_revisions": 2,
                    "approval_status": "pending",
                    "human_feedback": "",
                },
                config,
            )

            assert paused["__interrupt__"]

        # Second graph instance: reopen the same database.
        async with AsyncSqliteSaver.from_conn_string(database) as saver:
            saver.serde = _create_checkpoint_serializer()
            await saver.setup()

            graph = build_review_graph(saver)

            result = await graph.ainvoke(
                Command(
                    resume={
                        "decision": "approve",
                        "feedback": "",
                    }
                ),
                config,
            )

            assert result["approval_status"] == "approve"
            assert result["status"] == "itinerary_approved"
            assert not result.get("__interrupt__")

    asyncio.run(run_test())


def test_checkpoint_keeps_review_threads_isolated(tmp_path):
    async def run_test():
        database = str(tmp_path / "thread_isolation.sqlite")

        def build_review_graph(checkpointer):
            graph = StateGraph(ItineraryState)
            graph.add_node("human_review", human_review)
            graph.add_edge(START, "human_review")
            graph.add_conditional_edges(
                "human_review",
                route_after_review,
                {
                    "approved": END,
                    "rejected": END,
                    "revise": END,
                },
            )
            return graph.compile(checkpointer=checkpointer)

        request = OutingRequest(destination="Pune, Maharashtra")

        itinerary = Itinerary(
            id="isolation-test",
            title="Pune Tour",
            destination="Pune, Maharashtra",
            request=request,
            stops=[],
            total_duration_minutes=0,
        )

        initial_state = {
            "request": request,
            "itinerary": itinerary,
            "revision_count": 0,
            "max_revisions": 2,
            "approval_status": "pending",
            "human_feedback": "",
        }

        config_a = {
            "configurable": {"thread_id": "user-session-A"}
        }
        config_b = {
            "configurable": {"thread_id": "user-session-B"}
        }

        async with AsyncSqliteSaver.from_conn_string(database) as saver:
            saver.serde = _create_checkpoint_serializer()
            await saver.setup()

            graph = build_review_graph(saver)

            # Start two independent review sessions.
            result_a = await graph.ainvoke(initial_state, config_a)
            result_b = await graph.ainvoke(initial_state, config_b)

            assert result_a["__interrupt__"]
            assert result_b["__interrupt__"]

            # Approve only session A.
            approved = await graph.ainvoke(
                Command(resume={"decision": "approve"}),
                config_a,
            )

            assert approved["approval_status"] == "approve"

            # Session B must still be independently pending.
            state_b = await graph.aget_state(config_b)
            assert state_b.values["approval_status"] == "pending"
            assert state_b.next == ("human_review",)

            # Reject session B independently.
            rejected = await graph.ainvoke(
                Command(resume={"decision": "reject"}),
                config_b,
            )

            assert rejected["approval_status"] == "reject"
            assert rejected["status"] == "itinerary_rejected"

            # Session A must remain approved.
            state_a = await graph.aget_state(config_a)
            assert state_a.values["approval_status"] == "approve"

    asyncio.run(run_test())
