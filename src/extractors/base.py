from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
import mimetypes


@dataclass
class ExtractedDocument:
    """Normalized result returned by every document extractor."""

    content: str
    file_type: str
    extraction_method: str
    source_path: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    page_count: Optional[int] = None
    word_count: int = 0


class BaseExtractor(ABC):
    """Common interface for document extractors."""

    supported_extensions: list[str] = []
    supported_mime_types: list[str] = []

    # Backward-compatible spelling used by the supplied extractors.
    supported_mimetypes: list[str] = []

    @abstractmethod
    def extract(self, file_path: Path) -> ExtractedDocument:
        raise NotImplementedError

    def supports(self, file_path: Path) -> bool:
        path = Path(file_path)
        extension = path.suffix.lower()

        supported_extensions = {
            ext.lower() if ext.startswith(".") else f".{ext.lower()}"
            for ext in self.supported_extensions
        }
        if extension in supported_extensions:
            return True

        mime_type, _ = mimetypes.guess_type(str(path))
        supported_mimes = set(self.supported_mime_types)
        supported_mimes.update(self.supported_mimetypes)

        return bool(mime_type and mime_type in supported_mimes)


class ExtractorRegistry:
    """Registers extractors and selects one based on a file's extension/MIME."""

    def __init__(self):
        self.extractors: list[BaseExtractor] = []

    def register(self, extractor: BaseExtractor) -> None:
        if not isinstance(extractor, BaseExtractor):
            raise TypeError("Registered extractors must inherit BaseExtractor.")
        self.extractors.append(extractor)

    def get_extractor(self, file_path: Path) -> Optional[BaseExtractor]:
        path = Path(file_path)
        for extractor in self.extractors:
            if extractor.supports(path):
                return extractor
        return None
