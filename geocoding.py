"""Reusable Geocodio geocoding helpers for the inspector database."""

import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd
import requests
from dotenv import load_dotenv

load_dotenv()

API_BASE = "https://api.geocod.io/v2.2"
GEOCODE_URL = f"{API_BASE}/geocode"
REQUEST_TIMEOUT = 20

# Approximate geographic centers for US states and Washington, DC.
# Coordinates are (latitude, longitude).
STATE_CENTERS = {
    "Alabama": (32.806671, -86.791130),
    "Alaska": (61.370716, -152.404419),
    "Arizona": (33.729759, -111.431221),
    "Arkansas": (34.969704, -92.373123),
    "California": (36.116203, -119.681564),
    "Colorado": (39.059811, -105.311104),
    "Connecticut": (41.597782, -72.755371),
    "Delaware": (39.318523, -75.507141),
    "Florida": (27.766279, -81.686783),
    "Georgia": (33.040619, -83.643074),
    "Hawaii": (21.094318, -157.498337),
    "Idaho": (44.240459, -114.478828),
    "Illinois": (40.349457, -88.986137),
    "Indiana": (39.849426, -86.258278),
    "Iowa": (42.011539, -93.210526),
    "Kansas": (38.526600, -96.726486),
    "Kentucky": (37.668140, -84.670067),
    "Louisiana": (31.169546, -91.867805),
    "Maine": (44.693947, -69.381927),
    "Maryland": (39.063946, -76.802101),
    "Massachusetts": (42.230171, -71.530106),
    "Michigan": (43.326618, -84.536095),
    "Minnesota": (45.694454, -93.900192),
    "Mississippi": (32.741646, -89.678696),
    "Missouri": (38.456085, -92.288368),
    "Montana": (46.921925, -110.454353),
    "Nebraska": (41.125370, -98.268082),
    "Nevada": (38.313515, -117.055374),
    "New Hampshire": (43.452492, -71.563896),
    "New Jersey": (40.298904, -74.521011),
    "New Mexico": (34.840515, -106.248482),
    "New York": (42.165726, -74.948051),
    "North Carolina": (35.630066, -79.806419),
    "North Dakota": (47.528912, -99.784012),
    "Ohio": (40.388783, -82.764915),
    "Oklahoma": (35.565342, -96.928917),
    "Oregon": (44.572021, -122.070938),
    "Pennsylvania": (40.590752, -77.209755),
    "Rhode Island": (41.680893, -71.511780),
    "South Carolina": (33.856892, -80.945007),
    "South Dakota": (44.299782, -99.438828),
    "Tennessee": (35.747845, -86.692345),
    "Texas": (31.054487, -97.563461),
    "Utah": (40.150032, -111.862434),
    "Vermont": (44.045876, -72.710686),
    "Virginia": (37.769337, -78.169968),
    "Washington": (47.400902, -121.490494),
    "West Virginia": (38.491226, -80.954453),
    "Wisconsin": (44.268543, -89.616508),
    "Wyoming": (42.755966, -107.302490),
    "District of Columbia": (38.9072, -77.0369),
}

STATE_ABBREVIATIONS = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}

COUNTRY_CODES = {
    "US": "US", "USA": "US", "UNITED STATES": "US", "UNITED STATES OF AMERICA": "US",
    "CA": "CA", "CANADA": "CA", "CAN": "CA",
    "UK": "GB", "GB": "GB", "UNITED KINGDOM": "GB",
    "MX": "MX", "MEXICO": "MX",
    "AU": "AU", "AUSTRALIA": "AU",
    "NZ": "NZ", "NEW ZEALAND": "NZ",
}


def _clean(value: Any) -> str:
    """Convert a cell value to a clean string; treat blanks and '-' as empty."""
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip()
    if text.lower() in {"", "-", "nan", "none", "null"}:
        return ""
    return re.sub(r"\s+", " ", text)


def _clean_postal_code(value: Any) -> str:
    text = _clean(value)
    # CSV/Excel may turn a ZIP such as 77040 into the string '77040.0'.
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    return text


def _normalize_country(country: Optional[str]) -> Optional[str]:
    value = _clean(country)
    if not value:
        return "US"
    upper = value.upper()
    if "USA" in upper or "UNITED STATES" in upper:
        return "US"
    # Geocodio currently supports US, Canada, Mexico, UK, Australia, and NZ.
    return COUNTRY_CODES.get(upper)


def get_state_center(state: Optional[str]):
    """Return (latitude, longitude) for a US state name or abbreviation."""
    value = _clean(state)
    if not value:
        return None
    value = STATE_ABBREVIATIONS.get(value.upper(), value.title())
    # Correct a common spelling variation found in source inspector records.
    if value.lower() == "tennesse":
        value = "Tennessee"
    return STATE_CENTERS.get(value)


class GeocodioAPIError(RuntimeError):
    """Geocodio API error with its HTTP status and machine-readable code."""

    def __init__(self, message: str, status_code: Optional[int] = None,
                 code: Optional[str] = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def _request_geocodio(query: str, api_key: str, country: str,
                      session: requests.Session) -> Optional[Dict[str, Any]]:
    # Use the Authorization header rather than putting the API key in the URL.
    # This prevents the key from appearing in tracebacks, proxy logs, and URLs.
    response = session.get(
        GEOCODE_URL,
        params={"q": query, "country": country},
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=REQUEST_TIMEOUT,
    )

    try:
        payload = response.json()
    except ValueError:
        payload = {}

    if not response.ok:
        error_message = payload.get("error", response.text or response.reason)
        error_code = payload.get("code")
        raise GeocodioAPIError(
            f"Geocodio returned HTTP {response.status_code} "
            f"({error_code or 'unknown_error'}): {error_message}",
            status_code=response.status_code,
            code=error_code,
        )

    results = payload.get("results", [])
    if not results:
        return None

    # Geocodio orders results from most accurate to least accurate.
    result = results[0]
    location = result.get("location", {})
    lat = location.get("lat")
    lng = location.get("lng")
    if lat is None or lng is None:
        return None

    return {
        "latitude": float(lat),
        "longitude": float(lng),
        "accuracy_score": result.get("accuracy"),
        "accuracy_type": result.get("accuracy_type"),
        "formatted_address": result.get("formatted_address", ""),
        "source": result.get("source", ""),
    }


def geocode_location(
    address: Optional[str] = None,
    city: Optional[str] = None,
    state: Optional[str] = None,
    pincode: Optional[str] = None,
    country: Optional[str] = "US",
    api_key: Optional[str] = None,
    session: Optional[requests.Session] = None,
) -> Dict[str, Any]:
    """Geocode a location using this fallback order:

    1. Address as supplied.
    2. Address supplemented with city/state/ZIP (if available).
    3. City + State.
    4. ZIP + State, then ZIP alone.
    5. Approximate center of a recognized US state.

    Returns a dictionary with latitude, longitude, geocoding_method, and
    Geocodio match metadata. State-center results have accuracy_type='state_center'.
    """
    key = api_key or os.getenv("GEOCODIO_API_KEY")

    address = _clean(address)
    if address.upper() in {"US", "USA", "UNITED STATES", "N/A", "NA"}:
        address = ""
    city = _clean(city)
    state = _clean(state)
    pincode = _clean_postal_code(pincode)
    country_code = _normalize_country(country)
    client = session or requests.Session()

    # Safety guard: this inspector geocoding workflow is US-only.
    # _normalize_country treats a blank country as US, preserving the
    # existing behavior for records whose Country field is empty.
    if country_code != "US":
        return {
            "latitude": None,
            "longitude": None,
            "accuracy_score": None,
            "accuracy_type": None,
            "formatted_address": "",
            "source": "",
            "geocoding_method": "Skipped - Non-US Country",
            "matched_query": "",
            "error_message": (
                f"Skipped because country '{_clean(country)}' is not USA."
            ),
        }

    queries = []
    if address:
        queries.append((address, "Address"))
        # A street-only Address field often needs locality context to resolve.
        supplemented = ", ".join(part for part in [address, city, state, pincode] if part)
        if supplemented and supplemented != address:
            queries.append((supplemented, "Address + City/State/Pincode"))

    if city and state:
        queries.append((f"{city}, {state}", "City + State"))

    if pincode and state:
        queries.append((f"{pincode}, {state}", "Pincode + State"))
    if pincode:
        queries.append((pincode, "Pincode"))

    if queries and not key:
        raise ValueError("GEOCODIO_API_KEY is missing. Add it to your .env file.")

    attempted = set()
    for query, method in queries:
        if query in attempted:
            continue
        attempted.add(query)
        try:
            match = _request_geocodio(query, key, country_code, client)
        except GeocodioAPIError as exc:
            # A valid address can still be rejected if the account does not
            # have access to that country's data (notably UK access).
            if exc.code in {
                "feature_not_enabled",
                "terms_not_accepted",
                "country_allowance_exhausted",
            }:
                return {
                    "latitude": None,
                    "longitude": None,
                    "accuracy_score": None,
                    "accuracy_type": None,
                    "formatted_address": "",
                    "source": "",
                    "geocoding_method": f"Geocodio Access Error: {exc.code}",
                    "matched_query": query,
                    "error_message": str(exc),
                }

            # Bad/unmatched individual queries should not terminate the whole
            # row. Try the next fallback query. Other API errors remain fatal.
            if exc.code in {"unable_to_geocode", "outside_coverage", "invalid_parameter"}:
                match = None
            else:
                raise
        except requests.RequestException as exc:
            raise RuntimeError(
                f"Geocodio network request failed for query '{query}': {exc}"
            ) from exc

        if match:
            match["geocoding_method"] = method
            match["matched_query"] = query
            return match

    # Final fallback is deliberately limited to recognized US states.
    center = get_state_center(state) if country_code == "US" else None
    if center:
        return {
            "latitude": center[0],
            "longitude": center[1],
            "accuracy_score": 0,
            "accuracy_type": "state_center",
            "formatted_address": state,
            "source": "Built-in approximate state center",
            "geocoding_method": "State Center",
            "matched_query": state,
            "error_message": "",
        }

    return {
        "latitude": None,
        "longitude": None,
        "accuracy_score": None,
        "accuracy_type": None,
        "formatted_address": "",
        "source": "",
        "geocoding_method": "Not Found",
        "matched_query": "",
        "error_message": "No Geocodio match and no state-center fallback available.",
    }


def _has_valid_coordinates(latitude: Any, longitude: Any) -> bool:
    """Treat blanks and the common failed-geocode sentinel (0, 0) as invalid."""
    try:
        lat = float(latitude)
        lng = float(longitude)
    except (TypeError, ValueError):
        return False
    return not (pd.isna(lat) or pd.isna(lng) or (lat == 0 and lng == 0))


def geocode_missing_inspectors(
    input_csv: str,
    output_csv: str,
    api_key: Optional[str] = None,
    force: bool = False,
) -> pd.DataFrame:
    """Fill only missing/failed inspector coordinates in a CSV and save a copy.

    Existing non-zero coordinate pairs are preserved unless force=True.
    Expected source columns: Address, City, State, pincode (or Pincode), Country.
    Existing Geocodio output columns are updated when present/created.
    """
    df = pd.read_csv(input_csv, dtype=str, keep_default_na=False)

    latitude_column = "Geocodio Latitude"
    longitude_column = "Geocodio Longitude"
    output_columns = [
        latitude_column,
        longitude_column,
        "Geocodio Accuracy Score",
        "Geocodio Accuracy Type",
        "Geocodio Address Line 3",
        "Geocodio Source",
        "Geocoding Method",
        "Geocoding Error",
    ]
    for column in output_columns:
        if column not in df.columns:
            df[column] = ""

    # The CSV is loaded with dtype=str, so pandas may create string-typed
    # columns. Convert output columns to object dtype before assigning numeric
    # latitude/longitude/accuracy values returned by Geocodio or state fallback.
    # This also allows blank strings for rows that cannot be geocoded.
    for column in output_columns:
        df[column] = df[column].astype(object)

    for index, row in df.iterrows():
        old_lat = row.get(latitude_column, "")
        old_lng = row.get(longitude_column, "")
        if not force and _has_valid_coordinates(old_lat, old_lng):
            continue

        country = _clean(row.get("Country", "")) or "US"

        # Skip non-US records before making any API request. Existing
        # coordinates are left untouched; rows needing geocoding are marked.
        if _normalize_country(country) != "US":
            df.at[index, "Geocoding Method"] = "Skipped - Non-US Country"
            df.at[index, "Geocoding Error"] = (
                f"Skipped because country '{country}' is not USA."
            )
            continue

        result = geocode_location(
            address=row.get("Address"),
            city=row.get("City"),
            state=row.get("State"),
            pincode=row.get("pincode") or row.get("Pincode"),
            country=country,
            api_key=api_key,
        )

        df.at[index, latitude_column] = result["latitude"] if result["latitude"] is not None else ""
        df.at[index, longitude_column] = result["longitude"] if result["longitude"] is not None else ""
        df.at[index, "Geocodio Accuracy Score"] = result["accuracy_score"] if result["accuracy_score"] is not None else ""
        df.at[index, "Geocodio Accuracy Type"] = result["accuracy_type"] or ""
        df.at[index, "Geocodio Address Line 3"] = result["formatted_address"] or ""
        df.at[index, "Geocodio Source"] = result["source"] or ""
        df.at[index, "Geocoding Method"] = result["geocoding_method"]
        df.at[index, "Geocoding Error"] = result.get("error_message", "")

    output_path = Path(output_csv)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False)
    return df


if __name__ == "__main__":
    # Adjust these paths to your project layout before running.
    project_dir = Path(__file__).resolve().parent
    input_file = project_dir / "data" / "inspectors_semi_geocoded.csv"
    output_file = project_dir / "data" / "inspectors_geocoded.csv"

    result_df = geocode_missing_inspectors(input_file, output_file)
    print(f"Saved: {output_file}")
    print(f"Rows: {len(result_df)}")
