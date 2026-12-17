import hashlib
import json
from pathlib import Path

from src.extractors.base import ExtractorRegistry
from src.extractors.pdf_extractor import PDFExtractor
from src.extractors.docx_extractor import DocxExtractor
from src.extractors.html_extractor import HTMLExtractor, MarkdownExtractor


def create_extractor_registry(enable_ocr: bool = False) -> ExtractorRegistry:
    """Create and populate the registry of supported document extractors."""
    registry = ExtractorRegistry()
    registry.register(PDFExtractor(enable_ocr=enable_ocr))
    registry.register(DocxExtractor())
    registry.register(HTMLExtractor())
    registry.register(MarkdownExtractor())
    return registry


def save_extracted_text(file_path, content, output_dir="extracted_documents"):
    """Save extracted text using a stable hash to avoid filename collisions."""
    file_path = Path(file_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    identity = str(file_path.resolve())
    file_hash = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:10]
    output_path = output_dir / f"{file_path.stem}_{file_hash}.txt"
    output_path.write_text(content, encoding="utf-8")
    return str(output_path.resolve())


def extract_single_document(file_path, registry, output_dir):
    """Extract one document and return a serializable result dictionary."""
    file_path = Path(file_path)

    result = {
        "file_name": file_path.name,
        "original_path": str(file_path.resolve()),
        "file_type": None,
        "extraction_method": None,
        "status": "FAILED",
        "metadata": {},
        "page_count": None,
        "word_count": None,
        "extracted_text": "",
        "extracted_text_path": None,
        "error": None,
        "validation_status": "NOT_CHECKED",
        "validation_warnings": [],
    }

    try:
        if not file_path.is_file():
            raise FileNotFoundError(f"Document not found: {file_path}")

        extractor = registry.get_extractor(file_path)
        if extractor is None:
            raise ValueError(
                f"No extractor registered for extension "
                f"'{file_path.suffix.lower()}'"
            )

        document = extractor.extract(file_path)

        # Content validation
        validation_warnings = []

        # Check page count consistency
        metadata_page_count = document.metadata.get("page_count")

        if metadata_page_count is not None:

            if document.page_count != metadata_page_count:

                validation_warnings.append(
                    f"Page count mismatch: extracted={document.page_count}, "
                    f"metadata={metadata_page_count}"
                )

        # Check minimum word count
        actual_word_count = len(document.content.split())

        if actual_word_count <= 100:

            validation_warnings.append(
                f"Low extracted content: only {actual_word_count} words."
            )

        # Record validation results
        result["validation_warnings"] = validation_warnings

        result["validation_status"] = (
            "REVIEW" if validation_warnings else "PASS"
        )

        

        result.update({
            "file_type": document.file_type,
            "extraction_method": document.extraction_method,
            "metadata": document.metadata,
            "page_count": document.page_count,
            "word_count": document.word_count,
            "extracted_text": document.content,
        })

        if not document.content or not document.content.strip():
            result["status"] = "EMPTY"
            result["error"] = (
                "No text extracted. The file may be scanned, image-only, "
                "or contain no extractable text."
            )
            return result

        result["extracted_text_path"] = save_extracted_text(
            file_path, document.content, output_dir
        )
        result["status"] = "SUCCESS"

    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"

    return result


def extract_documents(
    attachment_paths,
    output_dir="extracted_documents",
    enable_ocr=False,
):
    """Extract all supported attachments; one failure won't stop the batch."""
    registry = create_extractor_registry(enable_ocr=enable_ocr)
    results = []

    for file_path in attachment_paths:
        result = extract_single_document(file_path, registry, output_dir)
        results.append(result)
        print(f"{result['file_name']}: {result['status']}")
        if result["error"]:
            print(f"  Error: {result['error']}")

    return results


def save_extraction_results(results, output_path):
    """Save extraction result dictionaries as JSON."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(results, indent=4, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Extraction results saved: {output_path.resolve()}")
    return str(output_path.resolve())
