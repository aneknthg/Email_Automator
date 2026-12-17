"""
Filter pre-geocoded inspectors by distance from an inspection location.

Uses the coordinates already present in data/inspectors_geocoded.xlsx.
This module does not make geocoding/API requests.
"""

import math
import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_INSPECTORS_FILE = BASE_DIR / "data" / "inspectors_geocoded.xlsx"

# Load the project's .env file. An environment variable already set by the
# calling process takes precedence over values in .env.
load_dotenv()

EARTH_RADIUS_MILES = 3958.7613
DEFAULT_RADIUS_MILES = 200.0


def get_radius_miles(radius_miles=None):
    """Return the explicit radius or INSPECTOR_RADIUS_MILES from .env."""
    if radius_miles is not None:
        radius = float(radius_miles)
    else:
        radius = float(os.getenv("INSPECTOR_RADIUS_MILES", DEFAULT_RADIUS_MILES))

    if radius <= 0:
        raise ValueError("Inspector radius must be greater than zero.")

    return radius


def haversine_distance_miles(lat1, lon1, lat2, lon2):
    """Calculate great-circle distance between two coordinate pairs in miles."""
    lat1, lon1, lat2, lon2 = map(
        math.radians,
        (float(lat1), float(lon1), float(lat2), float(lon2)),
    )

    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1

    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    )
    # Guard against tiny floating-point errors outside [0, 1].
    a = min(1.0, max(0.0, a))

    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


def _valid_coordinate(value):
    """Check that a coordinate is numeric and within its valid range."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False

    return math.isfinite(number)


def _load_inspectors(inspectors_file):
    """Load one CSV or all worksheets from an Excel workbook."""
    path = Path(inspectors_file)

    if not path.exists():
        raise FileNotFoundError(f"Pre-geocoded inspectors file not found: {path}")

    suffix = path.suffix.lower()

    if suffix == ".csv":
        df = pd.read_csv(path, dtype={"Pincode": str, "pincode": str})
        df["Source Sheet"] = path.stem
        return df

    if suffix in {".xlsx", ".xls"}:
        sheets = pd.read_excel(
            path,
            sheet_name=None,
            dtype={"Pincode": str, "pincode": str},
        )

        frames = []
        for sheet_name, sheet_df in sheets.items():
            sheet_df = sheet_df.copy()
            sheet_df["Source Sheet"] = sheet_name
            frames.append(sheet_df)

        if not frames:
            return pd.DataFrame()

        return pd.concat(frames, ignore_index=True)

    raise ValueError(
        "Unsupported inspector file. Provide a .xlsx, .xls, or .csv file."
    )


def filter_inspectors(
    inspection_location,
    inspectors_file=DEFAULT_INSPECTORS_FILE,
    radius_miles=None,
):
    """
    Return inspectors within the configured radius, nearest first.

    Parameters
    ----------
    inspection_location : dict
        Must contain numeric 'latitude' and 'longitude' values, as returned
        by process_inspection_location().
    inspectors_file : str or Path
        Pre-geocoded inspector CSV or Excel workbook. Excel worksheets are
        combined before filtering.
    radius_miles : float, optional
        Overrides INSPECTOR_RADIUS_MILES from .env. Defaults to 200 miles.

    Returns
    -------
    pandas.DataFrame
        Shortlisted inspectors with a 'Distance (Miles)' column and
        'Distance Accuracy' indicator. State-centre geocodes are retained
        but explicitly marked approximate.
    """
    if not isinstance(inspection_location, dict):
        raise TypeError("inspection_location must be a dictionary.")

    try:
        inspection_latitude = float(inspection_location["latitude"])
        inspection_longitude = float(inspection_location["longitude"])
    except (KeyError, TypeError, ValueError):
        raise ValueError(
            "Inspection location must contain valid 'latitude' and "
            "'longitude' values."
        )

    if not (
        math.isfinite(inspection_latitude)
        and -90 <= inspection_latitude <= 90
        and math.isfinite(inspection_longitude)
        and -180 <= inspection_longitude <= 180
    ):
        raise ValueError("Inspection coordinates are outside valid ranges.")

    radius = get_radius_miles(radius_miles)
    inspectors = _load_inspectors(inspectors_file)

    required_columns = {"Latitude", "Longitude"}
    missing_columns = required_columns - set(inspectors.columns)
    if missing_columns:
        raise ValueError(
            "Pre-geocoded inspector file is missing required columns: "
            + ", ".join(sorted(missing_columns))
        )

    # Ignore records without usable coordinates. Do not geocode them again.
    inspectors["Latitude"] = pd.to_numeric(
        inspectors["Latitude"], errors="coerce"
    )
    inspectors["Longitude"] = pd.to_numeric(
        inspectors["Longitude"], errors="coerce"
    )
    inspectors = inspectors.dropna(subset=["Latitude", "Longitude"]).copy()

    inspectors = inspectors[
        inspectors["Latitude"].between(-90, 90)
        & inspectors["Longitude"].between(-180, 180)
    ].copy()

    if inspectors.empty:
        inspectors["Distance (Miles)"] = pd.Series(dtype=float)
        inspectors["Distance Accuracy"] = pd.Series(dtype=str)
        return inspectors

    inspectors["Distance (Miles)"] = inspectors.apply(
        lambda row: haversine_distance_miles(
            inspection_latitude,
            inspection_longitude,
            row["Latitude"],
            row["Longitude"],
        ),
        axis=1,
    )

    inspectors = inspectors[
        inspectors["Distance (Miles)"] <= radius
    ].copy()

    if "Geocoding Method" in inspectors.columns:
        method = inspectors["Geocoding Method"].fillna("").astype(str)
        inspectors["Distance Accuracy"] = method.apply(
            lambda value: (
                "Approximate - State Center"
                if "state center" in value.lower()
                else "Based on geocoded coordinates"
            )
        )
    else:
        inspectors["Distance Accuracy"] = "Based on geocoded coordinates"

    inspectors["Distance (Miles)"] = inspectors["Distance (Miles)"].round(2)
    inspectors = inspectors.sort_values(
        "Distance (Miles)", ascending=True
    ).reset_index(drop=True)

    return inspectors


if __name__ == "__main__":
    print(
        "Import filter_inspectors() and pass the inspection_location "
        "dictionary from process_inspection_location()."
    )
    print(
        f"Configured radius: "
        f"{get_radius_miles():g} miles "
        f"(INSPECTOR_RADIUS_MILES)"
    )
