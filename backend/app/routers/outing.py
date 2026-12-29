from fastapi import APIRouter, HTTPException

from app.schemas.outing import Itinerary, OutingRequest
from app.services.itinerary_generator import (
    DestinationNotFoundError,
    InsufficientPlacesError,
    generate_itinerary,
)

router = APIRouter(prefix="/api", tags=["Outing"])


@router.post("/plan", response_model=Itinerary)
async def plan_outing(outing_request: OutingRequest) -> Itinerary:
    try:
        itinerary = await generate_itinerary(
            request=outing_request,
        )
        return itinerary

    except DestinationNotFoundError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        )

    except InsufficientPlacesError as error:
        print(f"Plan error: {error}")
        raise HTTPException(
            status_code=503,
            detail=str(error),
        )

    except HTTPException:
        raise

    except Exception as error:
        print(f"Plan error: {error}")
        raise HTTPException(
            status_code=502,
            detail="Unable to generate the itinerary",
        )
