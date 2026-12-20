"""Create a nearby-inspector shortlist using Geocodio geocoding and Distance APIs.

Workflow:
1. Extract the inspection location from the email body.
2. Geocode the inspection location with the reusable Geocodio function.
3. Load the already-geocoded inspector CSV.
4. Ask Geocodio Distance API for driving distance and estimated travel time.
5. Keep inspectors within 200 driving miles OR 4 driving hours.
6. Save the matching inspectors and route metrics to a shortlist CSV.

This file defines reusable functions and includes a small example entry point.
It does not run automatically when imported.
"""

from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd

from distance import calculate_distances
from inspection_location import process_inspection_location


BASE_DIR = Path(__file__).resolve().parent

DEFAULT_INSPECTORS_CSV = BASE_DIR / "data" / "inspectors_geocoded.csv"
DEFAULT_OUTPUT_CSV = BASE_DIR / "data" / "shortlisted_inspectors.csv"

# Shortlist criteria: either condition is sufficient.
MAX_DISTANCE_MILES = 200.0
MAX_TRAVEL_HOURS = 4.0

LATITUDE_COLUMN = "Geocodio Latitude"
LONGITUDE_COLUMN = "Geocodio Longitude"


def _is_us_country(value: Any) -> bool:
    """Treat blank country values as US, matching geocoding.py."""
    if value is None or pd.isna(value):
        return True

    country = str(value).strip().upper()
    return country in {
        "", "-", "US", "USA", "UNITED STATES",
        "UNITED STATES OF AMERICA",
    }


def _valid_coordinate_pair(latitude: Any, longitude: Any) -> bool:
    """Return False for blanks, invalid numbers, and the common (0, 0) sentinel."""
    try:
        lat = float(latitude)
        lng = float(longitude)
    except (TypeError, ValueError):
        return False

    if pd.isna(lat) or pd.isna(lng):
        return False

    if lat == 0 and lng == 0:
        return False

    return -90 <= lat <= 90 and -180 <= lng <= 180


def _load_inspectors(inspectors_csv: str) -> pd.DataFrame:
    """Load inspector data and retain only US rows with usable coordinates."""
    path = Path(inspectors_csv)
    if not path.exists():
        raise FileNotFoundError(f"Inspector CSV not found: {path}")

    df = pd.read_csv(path, dtype=str, keep_default_na=False)

    required = {LATITUDE_COLUMN, LONGITUDE_COLUMN}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(
            "Inspector CSV is missing coordinate columns: "
            + ", ".join(sorted(missing))
        )

    if "Country" in df.columns:
        us_mask = df["Country"].apply(_is_us_country)
    else:
        # The supplied inspector database is US-focused; if Country is absent,
        # use the existing geocoded coordinates and state fields.
        us_mask = pd.Series(True, index=df.index)

    coordinate_mask = df.apply(
        lambda row: _valid_coordinate_pair(
            row[LATITUDE_COLUMN], row[LONGITUDE_COLUMN]
        ),
        axis=1,
    )

    usable = df.loc[us_mask & coordinate_mask].copy()

    # Preserve the original CSV row index for matching distance results.
    usable["_source_row_index"] = usable.index.astype(str)
    usable["_latitude_numeric"] = usable[LATITUDE_COLUMN].astype(float)
    usable["_longitude_numeric"] = usable[LONGITUDE_COLUMN].astype(float)

    return usable


def _build_destinations(inspectors: pd.DataFrame):
    """Build Geocodio Distance API destination objects with stable IDs."""
    destinations = []

    for _, row in inspectors.iterrows():
        destinations.append({
            "lat": row["_latitude_numeric"],
            "lng": row["_longitude_numeric"],
            "id": row["_source_row_index"],
        })

    return destinations


def _distance_results_by_id(results):
    """Index API results by their returned destination ID."""
    indexed = {}

    for result in results:
        result_id = result.get("id")
        if result_id is not None:
            indexed[str(result_id)] = result

    return indexed


def create_inspector_shortlist(
    email_body: str,
    inspectors_csv: str = str(DEFAULT_INSPECTORS_CSV),
    output_csv: Optional[str] = str(DEFAULT_OUTPUT_CSV),
    max_distance_miles: float = MAX_DISTANCE_MILES,
    max_travel_hours: float = MAX_TRAVEL_HOURS,
    api_key: Optional[str] = None,
) -> pd.DataFrame:
    """Create a shortlist of inspectors near the inspection location.

    Inclusion rule:
        driving distance <= max_distance_miles
        OR
        estimated driving time <= max_travel_hours

    The Geocodio Distance API's driving mode supplies both route distance and
    estimated duration. If a result has no duration, the distance condition
    can still qualify that inspector.

    Args:
        email_body: Full email body containing the Vendor Location section.
        inspectors_csv: Previously geocoded inspector database CSV.
        output_csv: Destination CSV path. Pass None to skip saving.
        max_distance_miles: Maximum driving distance for inclusion.
        max_travel_hours: Maximum estimated driving time for inclusion.
        api_key: Optional Geocodio API-key override. Normally loaded from .env.

    Returns:
        DataFrame containing only shortlisted inspectors, with route metrics.
    """
    if max_distance_miles <= 0 or max_travel_hours <= 0:
        raise ValueError("Distance and travel-time limits must be positive.")

    # Geocode the inspection destination using the same shared workflow.
    inspection = process_inspection_location(
        email_body,
        perform_geocoding=True,
        api_key=api_key,
    )

    if inspection.get("geocoding_status") != "SUCCESS":
        raise RuntimeError(
            "Could not geocode the inspection location. "
            f"Status: {inspection.get('geocoding_status')}; "
            f"method: {inspection.get('geocoding_method')}; "
            f"error: {inspection.get('geocoding_error', '')}"
        )

    origin = (
        float(inspection["latitude"]),
        float(inspection["longitude"]),
    )

    inspectors = _load_inspectors(inspectors_csv)

    if inspectors.empty:
        shortlist = inspectors.drop(
            columns=["_source_row_index", "_latitude_numeric", "_longitude_numeric"],
            errors="ignore",
        )
        if output_csv:
            Path(output_csv).parent.mkdir(parents=True, exist_ok=True)
            shortlist.to_csv(output_csv, index=False)
        return shortlist

    destinations = _build_destinations(inspectors)

    # Driving mode returns road distance and estimated travel duration.
    # distance.py automatically splits requests into batches of 100 destinations.
    distance_results = calculate_distances(
        origin=origin,
        destinations=destinations,
        mode="driving",
        units="miles",
        api_key=api_key,
    )

    results_by_id = _distance_results_by_id(distance_results)

    # Attach route data to the original inspector rows.
    route_records = []
    for _, inspector in inspectors.iterrows():
        source_id = str(inspector["_source_row_index"])
        route = results_by_id.get(source_id)

        if route is None:
            route_records.append({
                "_source_row_index": source_id,
                "Driving Distance (miles)": None,
                "Driving Distance (km)": None,
                "Estimated Travel Time (minutes)": None,
                "Estimated Travel Time (hours)": None,
                "Within Distance Limit": False,
                "Within Travel Time Limit": False,
                "Shortlist Reason": "No route returned",
            })
            continue

        distance_miles = route.get("distance_miles")
        distance_km = route.get("distance_km")
        duration_minutes = route.get("duration_minutes")
        duration_hours = route.get("duration_hours")

        try:
            distance_miles = (
                float(distance_miles) if distance_miles is not None else None
            )
        except (TypeError, ValueError):
            distance_miles = None

        try:
            distance_km = (
                float(distance_km) if distance_km is not None else None
            )
        except (TypeError, ValueError):
            distance_km = None

        try:
            duration_minutes = (
                float(duration_minutes)
                if duration_minutes is not None else None
            )
        except (TypeError, ValueError):
            duration_minutes = None

        try:
            duration_hours = (
                float(duration_hours)
                if duration_hours is not None else None
            )
        except (TypeError, ValueError):
            duration_hours = None

        within_distance = (
            distance_miles is not None
            and distance_miles <= max_distance_miles
        )
        within_time = (
            duration_hours is not None
            and duration_hours <= max_travel_hours
        )

        reasons = []
        if within_distance:
            reasons.append(f"Within {max_distance_miles:g} miles")
        if within_time:
            reasons.append(f"Within {max_travel_hours:g} hours")

        route_records.append({
            "_source_row_index": source_id,
            "Driving Distance (miles)": distance_miles,
            "Driving Distance (km)": distance_km,
            "Estimated Travel Time (minutes)": duration_minutes,
            "Estimated Travel Time (hours)": duration_hours,
            "Within Distance Limit": within_distance,
            "Within Travel Time Limit": within_time,
            "Shortlist Reason": " OR ".join(reasons),
        })

    route_df = pd.DataFrame(route_records)
    combined = inspectors.merge(
        route_df,
        on="_source_row_index",
        how="left",
    )

    # OR is intentional: meeting either threshold is sufficient.
    shortlist = combined.loc[
        combined["Within Distance Limit"].fillna(False)
        | combined["Within Travel Time Limit"].fillna(False)
    ].copy()

    # Remove helper columns, retaining the inspector's original coordinates.
    shortlist.drop(
        columns=[
            "_source_row_index",
            "_latitude_numeric",
            "_longitude_numeric",
        ],
        inplace=True,
        errors="ignore",
    )

    # Put the nearest/fastest candidates first.
    shortlist.sort_values(
        by=[
            "Estimated Travel Time (hours)",
            "Driving Distance (miles)",
        ],
        ascending=True,
        na_position="last",
        inplace=True,
    )

    # Add inspection-origin context for traceability.
    shortlist["Inspection Location"] = inspection.get("full_address", "")
    shortlist["Inspection Latitude"] = inspection["latitude"]
    shortlist["Inspection Longitude"] = inspection["longitude"]
    shortlist["Inspection Geocoding Method"] = inspection.get(
        "geocoding_method", ""
    )

    if output_csv:
        output_path = Path(output_csv)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        shortlist.to_csv(output_path, index=False)

    print(f"Inspection location: {inspection.get('full_address', '')}")
    print(f"Usable US inspectors with coordinates: {len(inspectors)}")
    print(f"Shortlisted inspectors: {len(shortlist)}")
    print(
        "Criteria: "
        f"distance <= {max_distance_miles:g} miles OR "
        f"travel time <= {max_travel_hours:g} hours"
    )
    if output_csv:
        print(f"Shortlist saved to: {output_csv}")

    return shortlist


if __name__ == "__main__":
    # TEST ONLY: replace this sample with the actual email body when testing.
    # The script is intentionally not run during file creation.
    TEST_EMAIL_BODY = """
    Vendor Location

    12345 Alameda Trace Cir, Austin, TX 78727, USA

    Contacts
    """

    create_inspector_shortlist(
        email_body=TEST_EMAIL_BODY,
        inspectors_csv=str(DEFAULT_INSPECTORS_CSV),
        output_csv=str(DEFAULT_OUTPUT_CSV),
        max_distance_miles=200,
        max_travel_hours=4,
    )
