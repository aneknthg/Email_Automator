
import pandas as pd
import re
import logging

from pathlib import Path

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

INPUT_FILE = BASE_DIR / "data" / "inspectors.xlsx"
OUTPUT_FILE = BASE_DIR / "data" / "inspectors_updated.xlsx"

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

    # Search from right to left
    for match in reversed(matches):

        # Ignore if it is the final term
        if not address[match.end():].strip():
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
# 4. PROCESS ALL WORKSHEETS
# --------------------------------------------------

def process_inspectors():

    try:

        if not INPUT_FILE.exists():
            raise FileNotFoundError(INPUT_FILE)

        sheets = pd.read_excel(
            INPUT_FILE,
            sheet_name=None,
            dtype={"Address": str}
        )

        processed_sheets = {}

        for sheet_name, df in sheets.items():

            logging.info(
                f"Processing worksheet: {sheet_name}"
            )

            # --------------------------------------
            # CLEAN STATE FIRST
            # --------------------------------------

            if "State" in df.columns:

                df["State"] = df["State"].apply(
                    clean_state
                )

            else:

                logging.warning(
                    f"State column missing in {sheet_name}"
                )

                df["State"] = None

            # --------------------------------------
            # EXTRACT PIN CODE
            # --------------------------------------

            if "Address" in df.columns:

                df["pincode"] = df["Address"].apply(
                    extract_pincode
                )

                # ----------------------------------
                # EXTRACT CITY AND COMBINE WITH STATE
                # ----------------------------------

                df["City, State"] = df.apply(
                    lambda row: (
                        f"{city}, {row['State']}"
                        if (city := extract_city(row["Address"]))
                        and pd.notna(row["State"])
                        else city if city else None
                    ),
                    axis=1
                )

            else:

                logging.warning(
                    f"Address column missing in {sheet_name}"
                )

                df["pincode"] = None
                df["City, State"] = None

            # --------------------------------------
            # SUMMARY
            # --------------------------------------

            logging.info(
                f"{sheet_name} - Total rows: {len(df)}"
            )

            logging.info(
                f"{sheet_name} - Missing PIN Codes: "
                f"{df['pincode'].isna().sum()}"
            )

            logging.info(
                f"{sheet_name} - Missing City, State: "
                f"{df['City, State'].isna().sum()}"
            )

            logging.info(
                f"Completed worksheet: {sheet_name}"
            )

            processed_sheets[sheet_name] = df

        # ------------------------------------------
        # SAVE WORKBOOK
        # ------------------------------------------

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

        logging.info("=" * 50)

        logging.info(
            "INSPECTOR WORKBOOK UPDATED SUCCESSFULLY!"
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
            "Error processing inspector workbook"
        )


# --------------------------------------------------
# MAIN
# --------------------------------------------------

if __name__ == "__main__":
    process_inspectors()
