from fastapi import APIRouter, HTTPException, Query

from app.schemas.outing import PlaceDetailsResponse
from app.services.place_details_service import (
    PlaceNotFoundError,
    build_place_details,
    search_places_for_query,
)

router = APIRouter(prefix="/api/places", tags=["Places"])


@router.get("/search")
async def places_search(
    q: str = Query(..., description="Free-text place search query"),
    latitude: float | None = Query(
        None,
        description="Optional search center latitude",
    ),
    longitude: float | None = Query(
        None,
        description="Optional search center longitude",
    ),
    radius_km: float = Query(
        15.0,
        gt=0,
        le=80,
        description="Search radius in km",
    ),
    category: str | None = Query(
        None,
        description="Optional canonical category filter",
    ),
) -> dict:
    try:
        places, error = await search_places_for_query(
            query=q,
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            category=category,
        )
    except Exception as error:
        print(f"Place search error: {error}")
        raise HTTPException(
            status_code=502,
            detail="Unable to search places",
        )

    if error is not None:
        raise HTTPException(
            status_code=400,
            detail=error,
        )

    return {
        "query": q,
        "total_results": len(places),
        "places": places,
    }


@router.get("/{place_id:path}", response_model=PlaceDetailsResponse)
async def place_details(
    place_id: str,
    food_preference: str | None = Query(
        None,
        alias="foodPreference",
        description=(
            "VEGETARIAN / NON_VEGETARIAN / BOTH - filters nearby food"
        ),
    ),
) -> PlaceDetailsResponse:
    if not place_id.strip():
        raise HTTPException(
            status_code=400,
            detail="place_id must not be empty",
        )

    try:
        return await build_place_details(
            place_id,
            food_preference=food_preference,
        )
    except PlaceNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        )
    except Exception as error:
        print(f"Place details error: {error}")
        raise HTTPException(
            status_code=502,
            detail="Unable to load place details",
        )
