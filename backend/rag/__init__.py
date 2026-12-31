"""
Paquete para toda la lógica de RAG (Retrieval-Augmented Generation).

Actualmente expone:
- perform_rag_chat: flujo completo de búsqueda + generación de respuesta.
"""
from .rag_service import perform_rag_chat

__all__ = ["perform_rag_chat"]