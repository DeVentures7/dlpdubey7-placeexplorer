from fastapi import APIRouter, HTTPException, Query

from app.schemas.geocoding import GeoReverseResponse, GeoSearchResponse
from app.tools.geocode_tools import search_location, reverse_geocode

router = APIRouter(prefix="/api", tags=["Geocoding"])


@router.get("/geocode", response_model=GeoSearchResponse)
def geocode(
    q: str = Query(..., description="Free-text place search query"),
    limit: int = Query(
        5,
        ge=1,
        le=10,
        description="Maximum results (1-10)",
    ),
) -> GeoSearchResponse:
    result = search_location(q, limit=limit)

    if "error" in result:
        status_code = (
            400
            if "must not be empty" in result["error"]
            or "limit must" in result["error"]
            else 502
        )
        raise HTTPException(
            status_code=status_code,
            detail=result["error"],
        )

    return result


@router.get("/geocode/reverse", response_model=GeoReverseResponse)
def geocode_reverse(
    latitude: float = Query(..., description="Device latitude"),
    longitude: float = Query(..., description="Device longitude"),
) -> GeoReverseResponse:
    result = reverse_geocode(latitude, longitude)

    if "error" in result:
        status_code = (
            400 if "must be between" in result["error"] else 502
        )
        raise HTTPException(
            status_code=status_code,
            detail=result["error"],
        )

    return result
