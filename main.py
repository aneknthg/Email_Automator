import json
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

from email_ingestion import fetch_email_by_message_id
from document_extraction import extract_documents
from inspection_location import process_inspection_location


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def save_json(data, output_path):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(data, indent=4, ensure_ascii=False),
        encoding="utf-8",
    )
    return output_path


def main():
    message_id = os.getenv("EMAIL_MESSAGE_ID", "").strip()
    if not message_id:
        raise ValueError("EMAIL_MESSAGE_ID is missing from .env")

    email_output_dir = BASE_DIR / "email_data"
    extraction_output_dir = BASE_DIR / "extracted_documents"
    email_output_dir.mkdir(parents=True, exist_ok=True)

    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", message_id)
    raw_json_path = email_output_dir / f"{safe_id}_raw.json"
    processed_json_path = email_output_dir / f"{safe_id}_processed.json"

    # Stage 1: Fetch and save the email. If this fails, stop here.
    email_data = fetch_email_by_message_id(message_id)
    save_json(email_data, raw_json_path)
    print(f"Email data saved: {raw_json_path}")

    # Stage 2: Extract attachment contents.
    document_results = extract_documents(
        attachment_paths=email_data.get("attachments", []),
        output_dir=extraction_output_dir,
        enable_ocr=True,
    )

    # Stage 3: Extract and geocode the inspection/vendor location.
    # The parser reads the Vendor Location section and uses a decoded
    # Google Maps search URL as a fallback if visible address text is incomplete.
    inspection_location = process_inspection_location(
        email_body=email_data.get("body", ""),
        perform_geocoding=True,
    )

    # Keep both outputs in the consolidated processed email JSON.
    email_data["extracted_documents"] = document_results
    email_data["inspection_location"] = inspection_location

    save_json(email_data, processed_json_path)

    successful = sum(item["status"] == "SUCCESS" for item in document_results)
    failed = sum(item["status"] == "FAILED" for item in document_results)
    empty = sum(item["status"] == "EMPTY" for item in document_results)

    print(
        f"\nPipeline complete. Documents: {len(document_results)}, "
        f"successful: {successful}, empty: {empty}, failed: {failed}."
    )
    print(
        "Inspection location: "
        f"{inspection_location.get('full_address') or 'Not extracted'}"
    )
    print(f"Geocoding status: {inspection_location.get('geocoding_status')}")
    if inspection_location.get("latitude") is not None:
        print(
            "Coordinates: "
            f"{inspection_location['latitude']}, {inspection_location['longitude']}"
        )
    print(f"Processed email JSON: {processed_json_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Pipeline failed: {type(exc).__name__}: {exc}")
        sys.exit(1)
