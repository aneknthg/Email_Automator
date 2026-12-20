import json
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

from email_ingestion import fetch_email_by_message_id
from document_extraction import extract_documents
from inspection_location import process_inspection_location
from shortlist_test import create_inspector_shortlist
from email_generation import generate_email


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

EXTRACTION_OUTPUT_DIR = BASE_DIR / "extracted_documents"

INSPECTORS_CSV = BASE_DIR / "data" / "inspectors_geocoded.csv"

PROCESSED_OUTPUT_DIR = BASE_DIR / "processed_emails"
SHORTLIST_OUTPUT_DIR = BASE_DIR / "shortlisted_inspectors"
GENERATED_EMAIL_OUTPUT_DIR = BASE_DIR / "generated_emails"

MAX_DISTANCE_MILES = 200
MAX_TRAVEL_HOURS = 4


# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------

def save_json(data, output_path):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    output_path.write_text(
        json.dumps(data, indent=4, ensure_ascii=False),
        encoding="utf-8",
    )

    return output_path


def get_safe_filename(value):
    return re.sub(r"[^a-zA-Z0-9_-]", "_", value)


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def main():

    # Stage 1: Get Email Message ID
    message_id = input("Enter Email Message ID: ").strip()

    if not message_id:
        raise ValueError("Email Message ID cannot be empty.")

    safe_id = get_safe_filename(message_id)

    processed_json_path = (
        PROCESSED_OUTPUT_DIR / f"{safe_id}_processed.json"
    )

    shortlisted_csv_path = (
        SHORTLIST_OUTPUT_DIR / f"{safe_id}_shortlisted_inspectors.csv"
    )

    generated_email_path = (
        GENERATED_EMAIL_OUTPUT_DIR / f"{safe_id}_generated.json"
    )

    print("\nStarting email automation pipeline...\n")

    # -----------------------------------------------------------------------
    # Stage 2: Fetch email
    # -----------------------------------------------------------------------

    print("Stage 1/6: Fetching email...")

    email_data = fetch_email_by_message_id(message_id)

    print("Email successfully fetched.")

    # -----------------------------------------------------------------------
    # Stage 3: Extract attachments
    # -----------------------------------------------------------------------

    print("\nStage 2/6: Extracting attached documents...")

    document_results = extract_documents(
        attachment_paths=email_data.get("attachments", []),
        output_dir=EXTRACTION_OUTPUT_DIR,
        enable_ocr=True,
    )

    email_data["extracted_documents"] = document_results

    successful = sum(
        item.get("status") == "SUCCESS"
        for item in document_results
    )

    failed = sum(
        item.get("status") == "FAILED"
        for item in document_results
    )

    empty = sum(
        item.get("status") == "EMPTY"
        for item in document_results
    )

    print(
        f"Documents: {len(document_results)}, "
        f"successful: {successful}, "
        f"empty: {empty}, "
        f"failed: {failed}"
    )

    # -----------------------------------------------------------------------
    # Stage 4: Extract and geocode inspection location
    # -----------------------------------------------------------------------

    print("\nStage 3/6: Extracting inspection location...")

    inspection_location = process_inspection_location(
        email_body=email_data.get("body", ""),
        perform_geocoding=True,
    )

    email_data["inspection_location"] = inspection_location

    print(
        "Inspection location: "
        f"{inspection_location.get('full_address') or 'Not extracted'}"
    )

    print(
        "Geocoding status: "
        f"{inspection_location.get('geocoding_status')}"
    )

    if inspection_location.get("latitude") is not None:
        print(
            "Coordinates: "
            f"{inspection_location['latitude']}, "
            f"{inspection_location['longitude']}"
        )

    # -----------------------------------------------------------------------
    # Stage 5: Create inspector shortlist
    # -----------------------------------------------------------------------

    print("\nStage 4/6: Finding nearby inspectors...")

    shortlisted_df = create_inspector_shortlist(
        email_body=email_data.get("body", ""),
        inspectors_csv=str(INSPECTORS_CSV),
        output_csv=str(shortlisted_csv_path),
        max_distance_miles=MAX_DISTANCE_MILES,
        max_travel_hours=MAX_TRAVEL_HOURS,
    )

    print(f"Shortlisted inspectors: {len(shortlisted_df)}")

    # -----------------------------------------------------------------------
    # Stage 6: Save processed email JSON
    # -----------------------------------------------------------------------

    print("\nStage 5/6: Saving processed email data...")

    save_json(
        email_data,
        processed_json_path,
    )

    # -----------------------------------------------------------------------
    # Stage 7: Generate inspector inquiry email using Ollama
    # -----------------------------------------------------------------------

    print("\nStage 6/6: Generating inspector inquiry email...")

    generated_email = generate_email(
        processed_json_path=processed_json_path,
        output_path=generated_email_path,
    )

    print(f"Generated subject: {generated_email['subject']}")
    print("Generated email body successfully.")

    # -----------------------------------------------------------------------
    # Final summary
    # -----------------------------------------------------------------------

    print("\n" + "=" * 60)
    print("PIPELINE COMPLETED SUCCESSFULLY")
    print("=" * 60)

    print(f"\nEmail Message ID: {message_id}")
    print(f"Documents extracted: {len(document_results)}")
    print(f"Documents successful: {successful}")
    print(f"Documents empty: {empty}")
    print(f"Documents failed: {failed}")

    print(
        "\nInspection location: "
        f"{inspection_location.get('full_address') or 'Not extracted'}"
    )
    print(
        "Geocoding status: "
        f"{inspection_location.get('geocoding_status')}"
    )

    print(f"\nShortlisted inspectors: {len(shortlisted_df)}")

    print("\nOutput files:")
    print(f"Processed JSON: {processed_json_path}")
    print(f"Shortlisted CSV: {shortlisted_csv_path}")
    print(f"Generated email JSON: {generated_email_path}")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    try:
        main()

    except KeyboardInterrupt:
        print("\nPipeline interrupted by user.")
        sys.exit(1)

    except Exception as exc:
        print(
            f"\nPipeline failed: "
            f"{type(exc).__name__}: {exc}"
        )
        sys.exit(1)
