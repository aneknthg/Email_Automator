"""Extract and geocode an inspection location from an email body."""

import re
from urllib.parse import unquote_plus, urlparse

import pandas as pd

from geocoding import geocode_location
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

# Explicit country names/abbreviations used to prevent non-US locations
# from being sent to the US-only Geocodio workflow.
NON_US_COUNTRY_PATTERNS = (
    (r"\b(?:UK|U\.K\.|GB|GBR|UNITED KINGDOM|GREAT BRITAIN)\b", "UK"),
    (r"\b(?:CANADA|CAN)\b", "Canada"),
    (r"\b(?:MEXICO|MEX)\b", "Mexico"),
    (r"\b(?:AUSTRALIA|AUS)\b", "Australia"),
    (r"\b(?:NEW ZEALAND|NZL)\b", "New Zealand"),
)


def _clean(value):
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip(" ,:;\t")


def _detect_country(text):
    """Return a recognized non-US country, or USA when none is specified."""
    text = unquote_plus(text or "")

    for pattern, country in NON_US_COUNTRY_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return country

    return "USA"


# ---------------------------------------------------------------------------
# Extract the Vendor Location section from the email body
# ---------------------------------------------------------------------------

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
        # Remove common trailing punctuation from plain-text email URLs.
        url = url.rstrip(").,;]")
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
    """Parse visible vendor/company and street/city/state address text."""
    text = MAPS_URL_RE.sub("", text or "")
    # Remove simple Markdown link wrappers while retaining their visible text.
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)

    lines = [_clean(line) for line in text.splitlines()]
    lines = [line for line in lines if line and line not in {":", "-", "|"}]

    fields = {
        "vendor_company": "",
        "street_address": "",
        "city": "",
        "state_abbreviation": "",
        "state": "",
        "pincode": "",
        "country": _detect_country(text),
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

    # Support a street-only line when company/street comma format is absent.
    if not fields["street_address"]:
        for line in lines:
            if re.search(r"\d", line) and not location_pattern.match(line):
                fields["street_address"] = line
                break

    return fields


# ---------------------------------------------------------------------------
# Build fields accepted by the reusable Geocodio geocoding function
# ---------------------------------------------------------------------------

def _build_geocoding_record(location):
    """Build the arguments for geocoding.geocode_location()."""
    full_address = location.get("full_address", "")
    street_address = location.get("street_address", "")
    state_abbreviation = _clean(
        location.get("state_abbreviation", "")
    ).upper()

    # Prefer the city parsed from the explicit City, State address line.
    city = _clean(location.get("city", "")) or extract_city(full_address)

    pincode = (
        _clean(location.get("pincode", ""))
        or extract_pincode(full_address)
    )

    state = _clean(location.get("state", ""))
    if not state and state_abbreviation:
        state = STATE_ABBREVIATIONS.get(state_abbreviation, "")
    state = clean_state(state) if state else ""

    country = _clean(location.get("country", "")) or "USA"

    return {
        "address": street_address or None,
        "city": city or None,
        "state": state or None,
        "pincode": pincode or None,
        "country": country,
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

            # Keep explicitly parsed visible fields; fill only missing values.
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
        "SUCCESS"
        if fields["street_address"] and fields["city"]
        and fields["state_abbreviation"]
        else "INCOMPLETE"
    )

    fields["geocoding_input"] = _build_geocoding_record(fields)
    return fields


def geocode_inspection_location(location, api_key=None):
    """Geocode an extracted inspection location through Geocodio.

    Non-US countries are skipped by geocoding.geocode_location().
    If no street/locality match is found, that function falls back to the
    approximate center of the supplied US state.
    """
    geocoding_record = (
        location.get("geocoding_input")
        or _build_geocoding_record(location)
    )

    result = geocode_location(
        address=geocoding_record.get("address"),
        city=geocoding_record.get("city"),
        state=geocoding_record.get("state"),
        pincode=geocoding_record.get("pincode"),
        country=geocoding_record.get("country") or "USA",
        api_key=api_key,
    )

    latitude = result.get("latitude")
    longitude = result.get("longitude")
    method = result.get("geocoding_method", "Not Found")
    matched_address = result.get("formatted_address", "")

    has_coordinates = (
        latitude is not None
        and longitude is not None
        and pd.notna(latitude)
        and pd.notna(longitude)
    )

    if method.startswith("Skipped - Non-US Country"):
        status = "SKIPPED_NON_US"
    else:
        status = "SUCCESS" if has_coordinates else "NOT_FOUND"

    return {
        "latitude": latitude,
        "longitude": longitude,
        "geocoding_method": method,
        "matched_address": matched_address,
        "geocoding_accuracy_score": result.get("accuracy_score"),
        "geocoding_accuracy_type": result.get("accuracy_type"),
        "geocoding_source": result.get("source", ""),
        "geocoding_query": result.get("matched_query", ""),
        "geocoding_error": result.get("error_message", ""),
        "geocoding_status": status,
    }


def process_inspection_location(email_body, perform_geocoding=True, api_key=None):
    """Extract an inspection location and optionally geocode it."""
    location = extract_inspection_location(email_body)

    if perform_geocoding:
        location.update(
            geocode_inspection_location(location, api_key=api_key)
        )
    else:
        location.update({
            "latitude": None,
            "longitude": None,
            "geocoding_method": "NOT_RUN",
            "matched_address": "",
            "geocoding_accuracy_score": None,
            "geocoding_accuracy_type": "",
            "geocoding_source": "",
            "geocoding_query": "",
            "geocoding_error": "",
            "geocoding_status": "NOT_RUN",
        })

    return location
