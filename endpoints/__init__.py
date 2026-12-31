"""Paquete para módulos de endpoints especializados."""

from .db_endpoints import db_blueprint
from .media_endpoints import media_blueprint
from .search_endpoints import search_blueprint

__all__ = ["db_blueprint", "media_blueprint", "search_blueprint"]
