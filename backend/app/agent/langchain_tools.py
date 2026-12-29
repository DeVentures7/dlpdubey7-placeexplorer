"""
LangChain tool definitions for PlaceExplorer.

These tools wrap existing place discovery and routing services.
Business logic remains in app/tools/.
"""

from pydantic import BaseModel, Field
from langchain.tools import tool

from app.tools.place_tools import (
    search_places as search_places_service,
    get_place_details as get_place_details_service,
)

from app.tools.route_tools import (
    get_route as get_route_service,
    get_route_matrix as get_route_matrix_service,
)


# ---------------------------------------------------------------------------
# Input schema
# ---------------------------------------------------------------------------

class Coordinate(BaseModel):
    """Geographic coordinate representing a location."""

    latitude: float = Field(
        description="Latitude of the location, between -90 and 90."
    )

    longitude: float = Field(
        description="Longitude of the location, between -180 and 180."
    )


# ---------------------------------------------------------------------------
# Place discovery tools
# ---------------------------------------------------------------------------

@tool
def search_places(
    latitude: float,
    longitude: float,
    radius_km: float = 5.0,
    category: str = "tourist_attractions_and_heritage",
) -> dict:
    """
    Search for nearby places using OpenStreetMap.

    Categories include temples_and_spiritual,
    tourist_attractions_and_heritage, parks_and_nature,
    restaurants_and_cafes, and shopping_and_entertainment.

    Returns matching places with names, coordinates,
    addresses and available details.
    """

    return search_places_service(
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        category=category,
    )


@tool
def get_place_details(place_id: str) -> dict:
    """
    Retrieve detailed information about a place using its
    OpenStreetMap ID.

    The place_id must use the format returned by search_places,
    for example node/123456789.
    """

    return get_place_details_service(
        place_id=place_id
    )


# ---------------------------------------------------------------------------
# Routing tools
# ---------------------------------------------------------------------------

@tool
def get_route(
    start_latitude: float,
    start_longitude: float,
    end_latitude: float,
    end_longitude: float,
) -> dict:
    """
    Calculate the actual road distance and travel duration
    between two geographic coordinates using OSRM.

    Returns distance in kilometers and duration in minutes.
    This uses road routing, not straight-line distance.
    """

    return get_route_service(
        start_latitude=start_latitude,
        start_longitude=start_longitude,
        end_latitude=end_latitude,
        end_longitude=end_longitude,
    )


@tool
def get_route_matrix(
    coordinates: list[Coordinate],
) -> dict:
    """
    Calculate travel duration and road distance matrices
    between multiple geographic coordinates using OSRM.

    Each coordinate must contain latitude and longitude.

    Useful for comparing multiple destinations and
    optimizing the order of itinerary stops.

    Maximum supported coordinates: 25.
    """

    coordinate_pairs = [
        (coordinate.latitude, coordinate.longitude)
        for coordinate in coordinates
    ]

    return get_route_matrix_service(
        coordinates=coordinate_pairs
    )


# ---------------------------------------------------------------------------
# Export all PlaceExplorer LangChain tools
# ---------------------------------------------------------------------------

LANGCHAIN_TOOLS = [
    search_places,
    get_place_details,
    get_route,
    get_route_matrix,
]
