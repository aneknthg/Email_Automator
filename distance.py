"""Reusable Geocodio distance and driving-time helper functions."""

import os
from typing import Any, Dict, Iterable, List, Optional, Sequence, Union

import requests
from dotenv import load_dotenv

load_dotenv()

DISTANCE_URL = "https://api.geocod.io/v2.2/distance"
REQUEST_TIMEOUT = 30
MAX_DESTINATIONS_PER_REQUEST = 100

Location = Union[str, Sequence[float], Dict[str, Any]]


def _get_api_key(api_key: Optional[str] = None) -> str:
    key = api_key or os.getenv("GEOCODIO_API_KEY")
    if not key:
        raise ValueError("GEOCODIO_API_KEY is missing. Add it to your .env file.")
    return key


def _format_location(location: Location) -> str:
    """Convert a coordinate tuple/dict or address into an API location string.

    Examples:
        (29.76, -95.37) -> '29.76,-95.37'
        {'lat': 29.76, 'lng': -95.37, 'id': 'Inspector_1'}
            -> '29.76,-95.37,Inspector_1'
        'Houston, TX' -> passed through as an address string
    """
    if isinstance(location, str):
        value = location.strip()
        if not value:
            raise ValueError("Location cannot be blank.")
        return value

    if isinstance(location, dict):
        lat = location.get("lat", location.get("latitude"))
        lng = location.get("lng", location.get("longitude"))
        identifier = location.get("id")
    else:
        if len(location) < 2:
            raise ValueError("Coordinate sequence must contain latitude and longitude.")
        lat, lng = location[0], location[1]
        identifier = location[2] if len(location) > 2 else None

    if lat is None or lng is None:
        raise ValueError("Coordinate location requires both latitude and longitude.")

    coordinate = f"{float(lat)},{float(lng)}"
    return f"{coordinate},{identifier}" if identifier is not None else coordinate


def calculate_distances(
    origin: Location,
    destinations: Iterable[Location],
    mode: str = "driving",
    units: str = "miles",
    api_key: Optional[str] = None,
    session: Optional[requests.Session] = None,
) -> List[Dict[str, Any]]:
    """Calculate distance from one origin to one or more destinations.

    Args:
        origin: Address, 'lat,lng' string, (lat, lng), or coordinate dictionary.
        destinations: Iterable of addresses or coordinate locations. Coordinate
            inputs are recommended when already geocoded to avoid extra geocoding.
        mode: 'driving' returns road distance and estimated duration; 'straightline'
            returns great-circle distance only.
        units: 'miles' or 'km'.
        api_key: Optional override; otherwise GEOCODIO_API_KEY from .env is used.

    Returns:
        A list of destination result dictionaries. Driving results include
        duration_seconds, duration_minutes, and duration_hours.

    The endpoint accepts at most 100 destinations per request; larger lists are
    automatically split into chunks and combined in the returned list.
    """
    if mode not in {"driving", "straightline"}:
        raise ValueError("mode must be 'driving' or 'straightline'.")
    if units not in {"miles", "km"}:
        raise ValueError("units must be 'miles' or 'km'.")

    key = _get_api_key(api_key)
    origin_value = _format_location(origin)
    destination_values = [_format_location(item) for item in destinations]
    if not destination_values:
        return []

    client = session or requests.Session()
    combined_results: List[Dict[str, Any]] = []

    for start in range(0, len(destination_values), MAX_DESTINATIONS_PER_REQUEST):
        chunk = destination_values[start:start + MAX_DESTINATIONS_PER_REQUEST]

        # Use a list of tuples so requests encodes repeated destinations[] params.
        params = [("origin", origin_value)]
        params.extend(("destinations[]", destination) for destination in chunk)
        params.extend([
            ("mode", mode),
            ("units", units),
            ("api_key", key),
        ])

        response = client.get(
            DISTANCE_URL,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()

        for item in payload.get("destinations", []):
            result = {
                "query": item.get("query"),
                "id": item.get("id"),
                "latitude": item.get("location", [None, None])[0],
                "longitude": item.get("location", [None, None])[1],
                "distance_miles": item.get("distance_miles"),
                "distance_km": item.get("distance_km"),
            }

            duration_seconds = item.get("duration_seconds")
            if duration_seconds is not None:
                result["duration_seconds"] = duration_seconds
                result["duration_minutes"] = round(duration_seconds / 60, 1)
                result["duration_hours"] = round(duration_seconds / 3600, 2)

            if "geocode" in item:
                result["geocode"] = item["geocode"]

            combined_results.append(result)

    return combined_results
