from dotenv import load_dotenv
import logging
import time
import uuid
from contextlib import asynccontextmanager
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from app.agent.itinerary_graph import build_itinerary_graph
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
from fastapi import FastAPI, Request
# Load environment variables before initializing application components.
load_dotenv()
logger = logging.getLogger("place_explorer.http")
from app.routers import agent, chat, geocoding, health, outing, places


def _create_checkpoint_serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(
        allowed_msgpack_modules=[
            OutingDuration,
            TimeOfDay,
            Interest,
            FoodPreference,
            OutingRequest,
            StartLocation,
            Place,
            MealType,
            TravelLeg,
            Itinerary,
            ItineraryStop,
            NearbyFoodRecommendation,
        ]
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage LangGraph and asynchronous SQLite resources."""

    async with AsyncSqliteSaver.from_conn_string(
        "place_explorer_checkpoints.sqlite"
    ) as checkpointer:

        checkpointer.serde = _create_checkpoint_serializer()

        await checkpointer.setup()

        app.state.itinerary_graph = build_itinerary_graph(
            checkpointer=checkpointer
        )

        logger.info(
            "LangGraph initialized with async SQLite checkpointing"
        )

        try:
            yield
        finally:
            logger.info("Shutting down LangGraph checkpointing")

app = FastAPI(
    title="PlaceExplorer AI Backend",
    description="AI-powered place discovery assistant",
    version="0.1.0",
    lifespan=lifespan,
)

@app.middleware("http")
async def request_context_middleware(
    request: Request,
    call_next,
):
    # Generate a unique ID for this request.
    request_id = str(uuid.uuid4())

    # Make the ID accessible to downstream endpoints.
    request.state.request_id = request_id

    # Start measuring request processing time.
    start_time = time.perf_counter()

    try:
        # Pass the request to the next layer.
        response = await call_next(request)

        # Calculate execution duration.
        duration_ms = (time.perf_counter() - start_time) * 1000

        # Attach request ID to the HTTP response.
        response.headers["X-Request-ID"] = request_id

        logger.info(
            "Request completed: method=%s path=%s status=%s "
            "duration_ms=%.2f request_id=%s",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            request_id,
        )

        return response

    except Exception:
        duration_ms = (time.perf_counter() - start_time) * 1000

        logger.exception(
            "Request failed: method=%s path=%s "
            "duration_ms=%.2f request_id=%s",
            request.method,
            request.url.path,
            duration_ms,
            request_id,
        )
        raise

app.include_router(health.router)
app.include_router(chat.router)
app.include_router(agent.router)
app.include_router(geocoding.router)
app.include_router(outing.router)
app.include_router(places.router)
