
import logging

from fastapi import APIRouter, HTTPException, Request
from langgraph.types import Command

from app.schemas.outing import (
    Itinerary,
    OutingRequest,
    ItineraryReviewRequest,
    ItineraryReviewResponse,
    ItineraryReviewResult,
)
from app.services.itinerary_generator import (
    DestinationNotFoundError,
    InsufficientPlacesError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Outing"])


def _check_generation_result(result: dict) -> Itinerary:
    if result.get("status") == "destination_resolution_failed":
        raise DestinationNotFoundError(
            result.get("destination_error")
            or "Destination could not be resolved."
        )

    itinerary = result.get("itinerary")

    if itinerary is None:
        raise InsufficientPlacesError(
            "Unable to generate a valid itinerary."
        )

    return itinerary


@router.post("/plan", response_model=Itinerary)
async def plan_outing(
    outing_request: OutingRequest,
    request: Request,
) -> Itinerary:
    """Generate an itinerary for the existing Android application.

    Automatically approves the generated itinerary to preserve
    the existing Android API response contract.
    """
    try:
        graph = request.app.state.itinerary_graph

        config = {
            "configurable": {
                "thread_id": f"outing-{request.state.request_id}"
            }
        }

        result = await graph.ainvoke(
            {"request": outing_request},
            config=config,
        )

        itinerary = _check_generation_result(result)

        # The graph pauses at human_review.
        if result.get("__interrupt__"):
            result = await graph.ainvoke(
                Command(
                    resume={
                        "decision": "approve",
                        "feedback": "Auto-approved for Android compatibility.",
                    }
                ),
                config=config,
            )

        return _check_generation_result(result)

    except DestinationNotFoundError as error:
        raise HTTPException(status_code=400, detail=str(error))

    except InsufficientPlacesError as error:
        logger.exception("Plan generation failed: %s", error)
        raise HTTPException(status_code=503, detail=str(error))

    except HTTPException:
        raise

    except Exception:
        logger.exception("Unexpected itinerary generation failure")
        raise HTTPException(
            status_code=502,
            detail="Unable to generate the itinerary",
        )


@router.post(
    "/plan/review",
    response_model=ItineraryReviewResponse,
)
async def create_reviewable_itinerary(
    outing_request: OutingRequest,
    request: Request,
) -> ItineraryReviewResponse:
    """Generate an itinerary and pause for human approval."""
    try:
        graph = request.app.state.itinerary_graph

        thread_id = f"outing-{request.state.request_id}"
        config = {"configurable": {"thread_id": thread_id}}

        result = await graph.ainvoke(
            {"request": outing_request},
            config=config,
        )

        itinerary = _check_generation_result(result)

        if not result.get("__interrupt__"):
            raise RuntimeError(
                "Graph did not pause for human review."
            )

        return ItineraryReviewResponse(
            thread_id=thread_id,
            status="pending_human_review",
            itinerary=itinerary,
        )

    except DestinationNotFoundError as error:
        raise HTTPException(status_code=400, detail=str(error))

    except InsufficientPlacesError as error:
        logger.exception("Review itinerary generation failed: %s", error)
        raise HTTPException(status_code=503, detail=str(error))

    except HTTPException:
        raise

    except Exception:
        logger.exception("Unable to create reviewable itinerary")
        raise HTTPException(
            status_code=502,
            detail="Unable to create a reviewable itinerary",
        )


@router.post(
    "/plan/{thread_id}/review",
    response_model=ItineraryReviewResult,
)
async def submit_itinerary_review(
    thread_id: str,
    review: ItineraryReviewRequest,
    request: Request,
) -> ItineraryReviewResult:
    """Resume a paused graph with the human approval decision."""
    try:
        graph = request.app.state.itinerary_graph

        config = {
            "configurable": {
                "thread_id": thread_id
            }
        }

        result = await graph.ainvoke(
            Command(
                resume={
                    "decision": review.decision,
                    "feedback": review.feedback,
                }
            ),
            config=config,
        )

        itinerary = _check_generation_result(result)

        if result.get("__interrupt__"):
            return ItineraryReviewResult(
                thread_id=thread_id,
                status="pending_human_review",
                approval_status="pending",
                human_feedback=review.feedback,
                itinerary=itinerary,
            )

        return ItineraryReviewResult(
            thread_id=thread_id,
            status=result.get("status", "unknown"),
            approval_status=result.get("approval_status", "unknown"),
            human_feedback=result.get("human_feedback", ""),
            itinerary=itinerary,
        )

    except DestinationNotFoundError as error:
        raise HTTPException(status_code=400, detail=str(error))

    except InsufficientPlacesError as error:
        raise HTTPException(status_code=503, detail=str(error))

    except HTTPException:
        raise

    except Exception:
        logger.exception("Unable to process itinerary review")
        raise HTTPException(
            status_code=502,
            detail="Unable to process itinerary review",
        )
