
import re
import time
import requests
import pandas as pd

from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent

INPUT_FILE = BASE_DIR / "data" / "inspectors_updated.xlsx"
OUTPUT_FILE = BASE_DIR / "data" / "inspectors_geocoded.xlsx"

CENSUS_API = (
    "https://geocoding.geo.census.gov/geocoder/"
    "locations/onelineaddress"
)

BENCHMARK = "Public_AR_Current"

session = requests.Session()

# Cache successful and unsuccessful lookups during this run.
geocode_cache = {}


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
    "District of Columbia": (38.9072, -77.0369)
}


def get_state_center(state):

    if not state:
        return None

    state = state.strip().title()

    return STATE_CENTERS.get(state)


def get_value(row, column):
    value = row.get(column)

    if pd.isna(value):
        return ""

    value = str(value).strip()

    if value.lower() in {"", "-", "none", "nan"}:
        return ""

    return value


def geocode_address(query):

    if query in geocode_cache:
        return geocode_cache[query]

    params = {
        "address": query,
        "benchmark": BENCHMARK,
        "format": "json"
    }

    try:
        response = session.get(
            CENSUS_API,
            params=params,
            timeout=20
        )

        response.raise_for_status()

        data = response.json()

        matches = (
            data.get("result", {})
                .get("addressMatches", [])
        )

        if matches:
            match = matches[0]
            coordinates = match["coordinates"]

            result = {
                "Latitude": coordinates["y"],
                "Longitude": coordinates["x"],
                "Matched Address": match.get(
                    "matchedAddress", ""
                )
            }

            geocode_cache[query] = result
            return result

    except requests.RequestException as error:
        print(f"API request error: {error}")

    except (ValueError, KeyError, TypeError) as error:
        print(f"Response processing error: {error}")

    geocode_cache[query] = None

    return None



def get_coordinates(row):

    address = get_value(row, "Address")
    city_state = get_value(row, "City, State")
    state = get_value(row, "State")
    pincode = get_value(row, "Pincode")

    # Try address-level geocoding when an address is available.
    if address:

        queries = [
            (
                ", ".join(
                    part for part in [
                        address, city_state, pincode, "USA"
                    ] if part
                ),
                "Address + City, State + Pincode"
            ),
            (
                ", ".join(
                    part for part in [
                        address, city_state, "USA"
                    ] if part
                ),
                "Address + City, State"
            ),
            (
                ", ".join(
                    part for part in [
                        address, state, pincode, "USA"
                    ] if part
                ),
                "Address + State + Pincode"
            ),
            (
                ", ".join(
                    part for part in [
                        address, state, "USA"
                    ] if part
                ),
                "Address + State"
            )
        ]

        attempted = set()

        for query, method in queries:

            if query in attempted:
                continue

            attempted.add(query)

            result = geocode_address(query)

            if result:
                return pd.Series({
                    "Latitude": result["Latitude"],
                    "Longitude": result["Longitude"],
                    "Geocoding Method": method,
                    "Matched Address": result["Matched Address"]
                })

            time.sleep(0.5)

    # Fallback: use the geographic center of the state.
    coordinates = get_state_center(state)

    if coordinates:
        return pd.Series({
            "Latitude": coordinates[0],
            "Longitude": coordinates[1],
            "Geocoding Method": "State Center",
            "Matched Address": state
        })

    return pd.Series({
        "Latitude": None,
        "Longitude": None,
        "Geocoding Method": "Not Found",
        "Matched Address": ""
    })


def main():

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Input file not found: {INPUT_FILE}"
        )

    sheets = pd.read_excel(
        INPUT_FILE,
        sheet_name=None,
        dtype={"Pincode": str}
    )

    processed_sheets = {}

    for sheet_name, df in sheets.items():

        print(f"\nProcessing worksheet: {sheet_name}")

        required_columns = [
            "Pincode",
            "City, State",
            "State",
            "Address"
        ]

        for column in required_columns:
            if column not in df.columns:
                df[column] = None

        results = df.apply(
            get_coordinates,
            axis=1
        )

        output_columns = [
            "Latitude",
            "Longitude",
            "Geocoding Method",
            "Matched Address"
        ]

        df[output_columns] = results[output_columns]

        processed_sheets[sheet_name] = df

        successful = df["Latitude"].notna().sum()
        failed = len(df) - successful

        print(f"Total records: {len(df)}")
        print(f"Successfully geocoded: {successful}")
        print(f"Not found: {failed}")

    with pd.ExcelWriter(
        OUTPUT_FILE,
        engine="openpyxl"
    ) as writer:

        for sheet_name, df in processed_sheets.items():

            df.to_excel(
                writer,
                sheet_name=sheet_name,
                index=False
            )

    print("\nGeocoding completed!")
    print(f"Output: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
