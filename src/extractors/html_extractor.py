# src/extractors/html_extractor.py
"""
HTML document extractor with tag-aware text extraction.
Removes boilerplate while preserving content structure.
"""

from pathlib import Path
from typing import Dict, Any, List, Set
import re

from bs4 import BeautifulSoup, Comment, NavigableString
try:
    import html2text
except ImportError:
    html2text = None

from .base import BaseExtractor, ExtractedDocument


class HTMLExtractor(BaseExtractor):
    """
    Extracts text from HTML documents.
    Removes scripts, styles, and boilerplate content.
    """
    supported_extensions = [".html", ".htm"]
    supported_mime_types = ["text/html"]
    supported_mimetypes = supported_mime_types

    # Tags that typically contain main content
    CONTENT_TAGS = {'article', 'main', 'section', 'div'}

    # Tags to completely remove
    REMOVE_TAGS = {'script', 'style', 'nav', 'footer', 'header', 'aside', 'form'}

    def __init__(self, extract_links: bool = False, body_width: int = 0):
        """
        Initialize the HTML extractor.

        Args:
            extract_links: Whether to preserve hyperlinks in output
            body_width: Line width for text wrapping (0 = no wrapping)
        """
        self.h2t = None
        if html2text is not None:
            self.h2t = html2text.HTML2Text()
            self.h2t.ignore_links = not extract_links
            self.h2t.ignore_images = True
            self.h2t.body_width = body_width
            self.h2t.ignore_emphasis = False

    def can_handle(self, mimetype: str) -> bool:
        """Check if this extractor handles the given MIME type."""
        return mimetype in self.supported_mimetypes

    def extract(self, file_path: Path) -> ExtractedDocument:
        """
        Extract text from an HTML file.

        Args:
            file_path: Path to the HTML file

        Returns:
            ExtractedDocument with cleaned content
        """
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            html_content = f.read()

        # Parse HTML
        soup = BeautifulSoup(html_content, 'html.parser')

        # Extract metadata from head
        metadata = self._extract_metadata(soup)

        # Remove unwanted elements
        self._remove_boilerplate(soup)

        # Convert to clean text. Fall back to BeautifulSoup if html2text
        # is unavailable, so the extractor remains importable.
        if self.h2t is not None:
            content = self.h2t.handle(str(soup))
        else:
            content = soup.get_text(separator="\\n")

        # Additional cleaning
        content = self._clean_text(content)

        return ExtractedDocument(
            content=content,
            metadata=metadata,
            source_path=str(Path(file_path).resolve()),
            file_type='text/html',
            extraction_method='beautifulsoup+html2text',
            word_count=len(content.split())
        )

    def _extract_metadata(self, soup: BeautifulSoup) -> Dict[str, Any]:
        """
        Extract metadata from HTML head section.

        Args:
            soup: BeautifulSoup object

        Returns:
            Dictionary of metadata
        """
        metadata = {}

        # Title
        title_tag = soup.find('title')
        metadata['title'] = title_tag.text.strip() if title_tag else ''

        # Meta tags
        for meta in soup.find_all('meta'):
            name = meta.get('name', meta.get('property', ''))
            content = meta.get('content', '')

            if name and content:
                # Handle common meta tags
                if name in ('description', 'og:description'):
                    metadata['description'] = content
                elif name in ('author', 'og:author'):
                    metadata['author'] = content
                elif name == 'keywords':
                    metadata['keywords'] = content
                elif name in ('og:title', 'twitter:title'):
                    if not metadata.get('title'):
                        metadata['title'] = content

        return metadata

    def _remove_boilerplate(self, soup: BeautifulSoup) -> None:
        """
        Remove non-content elements from HTML.

        Args:
            soup: BeautifulSoup object (modified in place)
        """
        # Remove comments
        for comment in soup.find_all(string=lambda x: isinstance(x, Comment)):
            comment.extract()

        # Remove unwanted tags
        for tag in self.REMOVE_TAGS:
            for element in soup.find_all(tag):
                element.decompose()

        # Remove hidden elements
        for element in soup.find_all(style=re.compile(r'display:\s*none')):
            element.decompose()

    def _clean_text(self, text: str) -> str:
        """
        Clean up converted text.

        Args:
            text: Raw converted text

        Returns:
            Cleaned text
        """
        # Remove excessive blank lines
        text = re.sub(r'\n{3,}', '\n\n', text)

        # Remove leading/trailing whitespace from lines
        lines = [line.strip() for line in text.split('\n')]
        text = '\n'.join(lines)

        return text.strip()


class MarkdownExtractor(BaseExtractor):
    """
    Extracts content from Markdown files.
    Preserves structure while extracting metadata from frontmatter.
    """

    supported_extensions = [".md", ".markdown"]
    supported_mime_types = ["text/markdown", "text/x-markdown"]
    supported_mimetypes = supported_mime_types

    def can_handle(self, mimetype: str) -> bool:
        """Check if this extractor handles the given MIME type."""
        return mimetype in self.supported_mimetypes

    def extract(self, file_path: Path) -> ExtractedDocument:
        """
        Extract content from a Markdown file.

        Args:
            file_path: Path to the Markdown file

        Returns:
            ExtractedDocument with content and frontmatter metadata
        """
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()

        # Extract YAML frontmatter if present
        metadata, content = self._extract_frontmatter(content)

        # Extract title from first heading if not in frontmatter
        if not metadata.get('title'):
            metadata['title'] = self._extract_title(content)

        return ExtractedDocument(
            content=content.strip(),
            metadata=metadata,
            source_path=str(Path(file_path).resolve()),
            file_type='text/markdown',
            extraction_method='direct',
            word_count=len(content.split())
        )

    def _extract_frontmatter(self, content: str) -> tuple[Dict[str, Any], str]:
        """
        Extract YAML frontmatter from Markdown content.

        Args:
            content: Full Markdown content

        Returns:
            Tuple of (metadata dict, content without frontmatter)
        """
        import yaml

        # Check for YAML frontmatter
        if content.startswith('---'):
            parts = content.split('---', 2)
            if len(parts) >= 3:
                try:
                    metadata = yaml.safe_load(parts[1])
                    return metadata or {}, parts[2]
                except yaml.YAMLError:
                    pass

        return {}, content

    def _extract_title(self, content: str) -> str:
        """
        Extract title from first Markdown heading.

        Args:
            content: Markdown content

        Returns:
            Title string or empty string
        """
        lines = content.split('\n')
        for index, line in enumerate(lines):
            # Check for ATX-style heading
            if line.startswith('# '):
                return line[2:].strip()
            # Check for Setext-style heading
            if index < len(lines) - 1:
                next_line = lines[index + 1].strip()
                if next_line.startswith('==='):
                    return line.strip()
        return ''