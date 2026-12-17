# src/extractors/docx_extractor.py
"""
Microsoft Word document extractor.
Extracts text while preserving document structure.
"""

from pathlib import Path
from typing import Dict, Any, List
import zipfile
import xml.etree.ElementTree as ET

from docx import Document
from docx.opc.exceptions import PackageNotFoundError

from .base import BaseExtractor, ExtractedDocument


class DocxExtractor(BaseExtractor):
    """
    Extracts text from Microsoft Word (.docx) documents.
    Preserves paragraph structure and extracts document properties.
    """
    supported_extensions = [".docx"]
    supported_mime_types = [
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    ]
    supported_mimetypes = supported_mime_types

    def can_handle(self, mimetype: str) -> bool:
        """Check if this extractor handles the given MIME type."""
        return mimetype in self.supported_mimetypes

    def extract(self, file_path: Path) -> ExtractedDocument:
        """
        Extract text and metadata from a Word document.

        Args:
            file_path: Path to the .docx file

        Returns:
            ExtractedDocument with content and metadata
        """
        try:
            doc = Document(file_path)
        except PackageNotFoundError:
            raise ValueError(f"Invalid or corrupted Word document: {file_path}")

        # Extract document properties
        metadata = self._extract_metadata(doc)

        # Extract text from paragraphs
        paragraphs = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if text:
                # Preserve heading structure
                if para.style.name.startswith('Heading'):
                    level = self._get_heading_level(para.style.name)
                    text = f"{'#' * level} {text}"
                paragraphs.append(text)

        # Extract text from tables
        for table in doc.tables:
            table_text = self._extract_table(table)
            if table_text:
                paragraphs.append(table_text)

        content = "\n\n".join(paragraphs)

        return ExtractedDocument(
            content=content,
            metadata=metadata,
            source_path=str(Path(file_path).resolve()),
            file_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            extraction_method='python-docx',
            word_count=len(content.split())
        )

    def _extract_metadata(self, doc: Document) -> Dict[str, Any]:
        """
        Extract document properties from Word file.

        Args:
            doc: python-docx Document object

        Returns:
            Dictionary of metadata
        """
        props = doc.core_properties

        return {
            'title': props.title or '',
            'author': props.author or '',
            'subject': props.subject or '',
            'keywords': props.keywords or '',
            'created': str(props.created) if props.created else '',
            'modified': str(props.modified) if props.modified else '',
            'last_modified_by': props.last_modified_by or '',
            'category': props.category or '',
        }

    def _get_heading_level(self, style_name: str) -> int:
        """
        Get the heading level from a style name.

        Args:
            style_name: Word style name (e.g., 'Heading 1')

        Returns:
            Heading level (1-6)
        """
        try:
            # Extract number from style name
            level = int(style_name.split()[-1])
            return min(level, 6)  # Cap at 6 for Markdown compatibility
        except (ValueError, IndexError):
            return 1

    def _extract_table(self, table) -> str:
        """
        Extract text from a Word table in Markdown format.

        Args:
            table: python-docx Table object

        Returns:
            Table text in Markdown format
        """
        rows = []
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            rows.append("| " + " | ".join(cells) + " |")

        if rows:
            # Add header separator after first row
            col_count = len(table.rows[0].cells)
            separator = "| " + " | ".join(["---"] * col_count) + " |"
            rows.insert(1, separator)

        return "\n".join(rows)