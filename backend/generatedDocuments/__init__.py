"""
Módulo de generación de documentos.
Convierte textos en formato Markdown a Word (.docx) y PDF.
"""

from .markdown_converter import MarkdownConverter
from .document_service import (
    generate_document,
    get_supported_formats,
    generate_summary_document,
    generate_transcription_document,
)

__all__ = [
    "MarkdownConverter",
    "generate_document",
    "get_supported_formats",
    "generate_summary_document",
    "generate_transcription_document",
]


