import pandas as pd
import re
import logging

from pathlib import Path

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

INPUT_FILE = BASE_DIR / "data" / "inspectors_merged.csv"
OUTPUT_FILE = BASE_DIR / "data" / "inspectors_reformatted.csv"


# --------------------------------------------------
# LOGGING
# --------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)


# --------------------------------------------------
# US STATE ABBREVIATIONS
# --------------------------------------------------

STATE_ABBREVIATIONS = {
    "AL": "Alabama", "AK": "Alaska",
    "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana",
    "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee",
    "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
    "DC": "District of Columbia"
}

STATE_NAMES = {
    name.upper()
    for name in STATE_ABBREVIATIONS.values()
}

IGNORED_WORDS = {
    "USA",
    "US",
    "UNITED",
    "STATES",
    "AMERICA",
    "CANADA"
}


# --------------------------------------------------
# 1. CLEAN STATE COLUMN
# --------------------------------------------------

def clean_state(state):

    if pd.isna(state):
        return None

    state = str(state).strip()

    if not state or state == "-":
        return None

    # Expected format: TX - Texas
    if " - " in state:

        parts = state.split(" - ", 1)
        state = parts[1].strip()

    return state.title()


# --------------------------------------------------
# 2. EXTRACT PIN CODE
# --------------------------------------------------


def extract_pincode(address):

    if pd.isna(address):
        return None

    address = str(address).strip()

    if not address or address == "-":
        return None

    # Find standalone five-digit sequences
    matches = list(
        re.finditer(
            r"(?<!\d)\d{5}(?!\d)",
            address
        )
    )

    for match in reversed(matches):

        # Ignore numbers appearing at the beginning
        if not address[:match.start()].strip():
            continue

        return match.group()

    return None


# --------------------------------------------------
# 3. EXTRACT CITY
# --------------------------------------------------

def extract_city(address):

    if pd.isna(address):
        return None

    address = str(address).strip()

    if not address or address == "-":
        return None

    # Normalize separators
    address = address.replace(",", " ")
    address = re.sub(r"\s+", " ", address)

    words = address.split()

    # Words that require the preceding word
    TWO_WORD_CITY_SUFFIXES = {
        "COUNTY",
        "BEACH",
        "COUNTRY",
        "STREET",
        "ENCLAVE",
        "COLONY",
        "SECTOR",
        "AREA",
        "CENTER",
        "CENTRE"
    }

    # Search from right to left
    for i in range(len(words) - 1, -1, -1):

        word = words[i].strip(".,;:")

        if not word:
            continue

        normalized = word.upper()

        # Skip numbers
        if not re.search(r"[A-Za-z]", word):
            continue

        # Skip state abbreviations
        if normalized in STATE_ABBREVIATIONS:
            continue

        # Skip state names
        if normalized in STATE_NAMES:
            continue

        # Skip country names
        if normalized in IGNORED_WORDS:
            continue

        # Include preceding word for specified suffixes
        if normalized in TWO_WORD_CITY_SUFFIXES and i > 0:

            previous_word = words[i - 1].strip(".,;:")

            return f"{previous_word.title()} {word.title()}"

        return word.title()

    return None


# --------------------------------------------------
# 4. PROCESS CSV
# --------------------------------------------------

def process_inspectors():

    try:

        if not INPUT_FILE.exists():
            raise FileNotFoundError(INPUT_FILE)

        # Read CSV
        df = pd.read_csv(
            INPUT_FILE,
            dtype=str
        )

        logging.info(
            f"Processing inspector CSV: {INPUT_FILE}"
        )

        # ------------------------------------------
        # CLEAN STATE
        # ------------------------------------------

        if "State" in df.columns:

            df["State"] = df["State"].apply(
                clean_state
            )

        else:

            logging.warning("State column missing")

            df["State"] = None

        # ------------------------------------------
        # EXTRACT PIN CODE AND CITY
        # ------------------------------------------

        if "Address" in df.columns:

            df["pincode"] = df["Address"].apply(
                extract_pincode
            )

            df["City"] = df["Address"].apply(
                extract_city
            )

        else:

            logging.warning("Address column missing")

            df["pincode"] = None
            df["City"] = None

        # ------------------------------------------
        # SUMMARY
        # ------------------------------------------

        logging.info(
            f"Total rows: {len(df)}"
        )

        logging.info(
            f"Missing PIN Codes: "
            f"{df['pincode'].isna().sum()}"
        )

        logging.info(
            f"Missing Cities: "
            f"{df['City'].isna().sum()}"
        )

        logging.info(
            f"Missing States: "
            f"{df['State'].isna().sum()}"
        )

        # ------------------------------------------
        # SAVE CSV
        # ------------------------------------------

        df.to_csv(
            OUTPUT_FILE,
            index=False
        )

        logging.info("=" * 50)

        logging.info(
            "INSPECTOR CSV UPDATED SUCCESSFULLY!"
        )

        logging.info(
            f"Output file: {OUTPUT_FILE}"
        )

        logging.info("=" * 50)

    except FileNotFoundError:

        logging.exception(
            f"Input file not found: {INPUT_FILE}"
        )

    except Exception:

        logging.exception(
            "Error processing inspector CSV"
        )


# --------------------------------------------------
# MAIN
# --------------------------------------------------

if __name__ == "__main__":
    process_inspectors()
