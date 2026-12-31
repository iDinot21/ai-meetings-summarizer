"""
Endpoints de búsqueda semántica sobre Pinecone.
"""

from flask import Blueprint, jsonify, request
from typing import List, Any
import logging

from auth_service import get_user_by_id
from permission_service import is_admin, is_supervisor
from team_service import get_user_team_ids, get_team_ids_by_supervisor
from vectorstore import buscar_similares

search_blueprint = Blueprint("search_endpoints", __name__)
logger = logging.getLogger(__name__)


def _resolve_user(user_id):
    try:
        return get_user_by_id(int(user_id))
    except (TypeError, ValueError):
        return None


def _normalize_team_ids(team_ids: Any) -> List[str]:
    """
    Normaliza team_ids a una lista de strings.
    Maneja diferentes formatos de entrada (int, str, list, None).
    
    Args:
        team_ids: IDs de equipos en cualquier formato
        
    Returns:
        Lista de strings con los IDs normalizados
    """
    if not team_ids:
        return []
    
    # Si es un solo valor, convertir a lista
    if not isinstance(team_ids, (list, tuple, set)):
        team_ids = [team_ids]
    
    # Convertir todos a string y filtrar valores inválidos
    normalized = []
    for tid in team_ids:
        if tid is None or tid == '' or tid == 'None':
            continue
        try:
            normalized.append(str(int(tid)))  # Asegurar que sea un número válido
        except (ValueError, TypeError):
            logger.warning(f"team_id inválido ignorado: {tid}")
            continue
    
    return normalized


@search_blueprint.route("/api/search", methods=["POST"])
def semantic_search():
    try:
        data = request.get_json() or {}
        query = data.get("query")
        user_id = data.get("user_id")
        top_k = data.get("top_k", 5)

        if not query:
            return jsonify({"error": "query is required"}), 400

        if not user_id:
            return jsonify({"error": "user_id is required"}), 400

        user = _resolve_user(user_id)
        if not user:
            return jsonify({"error": "user not found"}), 404

        filters = None
        if not is_admin(user["role"]):
            # IMPORTANTE: Pinecone requiere operadores explicitos ($eq, $in)
            or_filters = [{"user_id": {"$eq": user["id"]}}]
            team_ids = get_user_team_ids(user["id"])
            if team_ids:
                # Normalizar team_ids para coincidir con metadata de Pinecone
                team_ids_str = _normalize_team_ids(team_ids)
                if team_ids_str:
                    or_filters.append({"team_ids": {"$in": team_ids_str}})
            if is_supervisor(user["role"]):
                managed_ids = get_team_ids_by_supervisor(user["id"])
                if managed_ids:
                    # Normalizar team_ids para coincidir con metadata de Pinecone
                    managed_ids_str = _normalize_team_ids(managed_ids)
                    if managed_ids_str:
                        or_filters.append({"team_ids": {"$in": managed_ids_str}})
            filters = {"$or": or_filters} if len(or_filters) > 0 else None

        results = buscar_similares(
            query=query,
            top_k=min(int(top_k), 25),
            filtros=filters,
        )

        return jsonify(
            {
                "success": True,
                "results": results,
            }
        )
    except ValueError as ve:
        return jsonify({"success": False, "error": f"Invalid input: {str(ve)}"}), 400
    except Exception as e:
        logger.error(f"Error in semantic search: {e}", exc_info=True)
        return jsonify({"success": False, "error": "An error occurred during search"}), 500
