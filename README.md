# Email Sending Agent

## Setup

1. Create and activate a virtual environment.
2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env`.
4. Add your Gmail address, Gmail App Password, and RFC Message-ID to `.env`.
5. Keep `.env` private and do not commit it.

## Run email ingestion and document extraction

```bash
python main.py
```

The pipeline:
- Fetches the email identified by `EMAIL_MESSAGE_ID`.
- Saves the raw email metadata/body and attachment paths to `email_data/`.
- Extracts supported attachments (PDF, DOCX, HTML, Markdown).
- Saves extracted text files to `extracted_documents/`.
- Extracts the inspection/vendor address from the email's `Vendor Location` section.
- Uses a Google Maps search URL in that section as a fallback address source.
- Geocodes the extracted address with the existing US Census Geocoder function.
- Saves document extraction and inspection-location results in the processed email JSON.

## Extractor architecture

All extractors inherit `BaseExtractor` and return an `ExtractedDocument`.
`ExtractorRegistry` selects an extractor by file extension or MIME type.

Supported formats:
- PDF: PyMuPDF
- DOCX: python-docx
- HTML/HTM: BeautifulSoup + html2text
- Markdown: direct text extraction + optional YAML frontmatter

OCR is disabled by default. To enable it, install `pytesseract` and `Pillow`,
install the Tesseract system application, then call `extract_documents(...,
enable_ocr=True)`.

## Runtime folders

The `attachments/`, `email_data/`, and `extracted_documents/` folders are
created as needed. The local `data/` folder can contain inspector records;
do not share it unless intended.


## Inspection location extraction and geocoding

`inspection_location.py`:
- Reads the `Vendor Location` section from the email body.
- Extracts vendor company, street address, city, state, ZIP code, and country.
- Decodes Google Maps `/maps/search/` URLs as a fallback if visible address text is incomplete.
- Calls the existing `geocode_address()` function in `geocode_inspectors.py`.
- Stores coordinates and the Census matched address under `inspection_location` in the processed JSON.

The inspection location deliberately does **not** fall back to a state-centre coordinate.
A state-centre coordinate is too imprecise for comparing inspector travel distances.
