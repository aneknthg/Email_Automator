"""Extract and geocode an inspection location from an email body."""

import re
from urllib.parse import unquote_plus, urlparse

import pandas as pd

from geocode_inspectors import get_coordinates
from reformat_inspectors import (
    STATE_ABBREVIATIONS,
    clean_state,
    extract_city,
    extract_pincode,
)


MAPS_URL_RE = re.compile(
    r"https?://(?:www\.)?google\.[^/\s<>]+/maps/search/[^\s<>]+",
    re.IGNORECASE,
)

STOP_LABELS = (
    "Contacts",
    "Date & Time",
    "Number of Days",
    "Inspection Activity",
    "RFI Number",
    "With regards",
)


# ---------------------------------------------------------------------------
# Extract the Vendor Location section from the email body
# ---------------------------------------------------------------------------

def _clean(value):
    return re.sub(r"\s+", " ", value or "").strip(" ,:;\t")


def _extract_vendor_location_section(body):
    lines = (body or "").replace("\r", "").split("\n")
    start = None

    for index, line in enumerate(lines):
        if re.match(r"^\s*Vendor\s+Location\s*:?\s*$", line, re.IGNORECASE):
            start = index + 1
            break

        inline = re.match(
            r"^\s*Vendor\s+Location\s*:\s*(.+)$", line, re.IGNORECASE
        )
        if inline:
            start = index
            lines[index] = inline.group(1)
            break

    if start is None:
        return ""

    section_lines = []
    for line in lines[start:]:
        cleaned = _clean(line)
        if any(
            re.match(rf"^{re.escape(label)}\s*:?\s*$", cleaned, re.IGNORECASE)
            for label in STOP_LABELS
        ):
            break
        section_lines.append(line)

    return "\n".join(section_lines)


def _decode_maps_urls(text):
    """Return decoded address queries from Google Maps search URLs."""
    decoded_addresses = []

    for url in MAPS_URL_RE.findall(text or ""):
        path = urlparse(url).path
        marker = "/maps/search/"
        if marker not in path:
            continue

        encoded_query = path.split(marker, 1)[1].split("/", 1)[0]
        decoded_query = unquote_plus(encoded_query)
        decoded_query = decoded_query.replace("\r", ", ").replace("\n", ", ")
        decoded_query = re.sub(r"\s*,\s*", ", ", decoded_query)
        decoded_query = re.sub(r"(?:,\s*){2,}", ", ", decoded_query)
        decoded_query = _clean(decoded_query)

        if decoded_query:
            decoded_addresses.append(decoded_query)

    return decoded_addresses


def _parse_address_text(text):
    """Parse the visible vendor/company and street/city/state address text."""
    text = MAPS_URL_RE.sub("", text or "")
    lines = [_clean(line) for line in text.splitlines()]
    lines = [line for line in lines if line and line not in {":", "-", "|"}]

    fields = {
        "vendor_company": "",
        "street_address": "",
        "city": "",
        "state_abbreviation": "",
        "state": "",
        "pincode": "",
        "country": "",
    }

    # Gmail commonly renders: "Company, Street Address".
    for line in lines:
        if "," not in line:
            continue
        left, right = [part.strip() for part in line.split(",", 1)]
        if right and not re.match(r"^[A-Z]{2}\s+\d{5}", right):
            fields["vendor_company"] = left
            fields["street_address"] = right
            break

    location_pattern = re.compile(
        r"^(?P<city>.+?),\s*(?P<state>[A-Z]{2})\s+"
        r"(?P<zip>\d{5}(?:-\d{4})?)"
        r"(?:,\s*(?P<country>.+))?$"
    )

    for line in lines:
        match = location_pattern.match(line)
        if match:
            abbreviation = match.group("state").upper()
            fields.update({
                "city": _clean(match.group("city")),
                "state_abbreviation": abbreviation,
                "state": STATE_ABBREVIATIONS.get(abbreviation, ""),
                "pincode": match.group("zip"),
                "country": _clean(match.group("country") or "USA"),
            })
            break

    # Support a street-only line when the company/street comma format is absent.
    if not fields["street_address"]:
        for line in lines:
            if re.search(r"\d", line) and not location_pattern.match(line):
                fields["street_address"] = line
                break

    return fields


# ---------------------------------------------------------------------------
# Build the same fields used by reformat_inspectors.py and geocode_inspectors.py
# ---------------------------------------------------------------------------

def _build_geocoding_record(location):
    """Use the existing inspector reformatting helpers for inspection data."""
    full_address = location.get("full_address", "")
    street_address = location.get("street_address", "")
    state_abbreviation = location.get("state_abbreviation", "").upper()

    # Reuse the same extraction functions used to prepare inspector records.
    pincode = extract_pincode(full_address)
    city = extract_city(full_address)

    # Prefer the city/state parsed from the Vendor Location section, while
    # retaining the shared extract_city() result as a fallback.
    city = city or location.get("city", "")

    state = location.get("state", "")
    if not state and state_abbreviation:
        state = STATE_ABBREVIATIONS.get(state_abbreviation, "")
    state = clean_state(state) if state else None

    # The inspector reformatter stores a full state name in this field.
    city_state = f"{city}, {state}" if city and state else (city or None)

    return {
        "Address": street_address or None,
        "City, State": city_state,
        "State": state,
        "Pincode": pincode or location.get("pincode") or None,
    }


# ---------------------------------------------------------------------------
# Public functions used by the main pipeline
# ---------------------------------------------------------------------------

def extract_inspection_location(email_body):
    """Extract the Vendor Location section, using its Maps URL as fallback."""
    section = _extract_vendor_location_section(email_body)
    maps_urls = MAPS_URL_RE.findall(section)
    fields = _parse_address_text(section)

    is_complete = all(fields.get(key) for key in (
        "street_address", "city", "state_abbreviation"
    ))

    if not is_complete:
        for decoded_address in _decode_maps_urls(section):
            fallback = _parse_address_text(decoded_address)
            for key, value in fallback.items():
                if not fields.get(key) and value:
                    fields[key] = value

            if all(fields.get(key) for key in (
                "street_address", "city", "state_abbreviation"
            )):
                break

    address_parts = [
        fields["street_address"],
        fields["city"],
        " ".join(part for part in (
            fields["state_abbreviation"], fields["pincode"]
        ) if part),
        fields["country"],
    ]
    full_address = ", ".join(part for part in address_parts if part)

    fields.update({
        "full_address": full_address,
        "maps_url": maps_urls[0] if maps_urls else "",
        "location_section_found": bool(section.strip()),
    })
    fields["extraction_status"] = (
        "SUCCESS" if fields["street_address"] and fields["city"]
        and fields["state_abbreviation"] else "INCOMPLETE"
    )

    fields["geocoding_input"] = _build_geocoding_record(fields)
    return fields


def geocode_inspection_location(location):
    """Geocode using the existing get_coordinates() inspector workflow."""
    geocoding_record = location.get("geocoding_input") or _build_geocoding_record(location)
    coordinates = get_coordinates(geocoding_record)

    latitude = coordinates.get("Latitude")
    longitude = coordinates.get("Longitude")
    method = coordinates.get("Geocoding Method", "Not Found")
    matched_address = coordinates.get("Matched Address", "")

    has_coordinates = pd.notna(latitude) and pd.notna(longitude)

    return {
        "latitude": None if pd.isna(latitude) else latitude,
        "longitude": None if pd.isna(longitude) else longitude,
        "geocoding_method": method,
        "matched_address": matched_address,
        "geocoding_status": "SUCCESS" if has_coordinates else "NOT_FOUND",
    }


def process_inspection_location(email_body, perform_geocoding=True):
    """Extract an inspection location and optionally geocode it."""
    location = extract_inspection_location(email_body)

    if perform_geocoding:
        location.update(geocode_inspection_location(location))
    else:
        location.update({
            "latitude": None,
            "longitude": None,
            "geocoding_method": "NOT_RUN",
            "matched_address": "",
            "geocoding_status": "NOT_RUN",
        })

    return location
