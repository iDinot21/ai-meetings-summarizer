"""
Servicio centralizado para RAG (Retrieval Augmented Generation)
Maneja la logica de busqueda semantica con permisos y generacion de respuestas con LLM.
Soporta metadata enriquecida TOON para contexto completo.
Incluye deteccion de nombres de grabaciones para busquedas especificas.
Incluye deteccion de consultas sobre metadata (usuarios, equipos, fechas).

Usa configuracion centralizada desde config.py
Prompts cargados desde SystemPrompt.xml
"""

import json
import logging
import os
import sys
import re
import unicodedata
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher
from typing import Dict, Any, Optional, List, Tuple
from datetime import datetime, timedelta

# Agregar path para importar config desde raiz
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from config import config

from backend.vectorstore.pinecone_service import buscar_similares
from backend.vectorstore.config import (
    DEFAULT_NAMESPACE,
    NAMESPACES,
    ENABLE_QUERY_EXPANSION,
    QUERY_EXPANSION_VARIATIONS,
    QUERY_EXPANSION_CONTEXT_HINTS,
    QUERY_ORIGINAL_WEIGHT,
)

# Configuracion de RAG
RAG_MAX_CONTEXT_CHUNKS = 14  # Limite de chunks a enviar al LLM (ampliado)
RAG_MIN_SCORE_THRESHOLD = 0.35  # Score minimo para considerar un match relevante
RAG_SEARCH_SUMMARIES = True  # Buscar tambien en namespace de resumenes
from backend.vectorstore.advanced_chunking import expand_query_for_search
from backend.agents.openai_service import chat_messages_with_openai
from backend.permission_service import ROLE_ADMIN, ROLE_SUPERVISOR, ROLE_USER
from backend.team_service import get_user_team_ids, get_team_ids_by_supervisor
from backend.recording_service import get_recording_by_id, search_recordings_by_name
from backend.auth_service import get_user_by_id
from backend.database import execute_query

SYSTEM_PROMPT_PATH = os.path.join(os.path.dirname(__file__), "SystemPrompt.xml")
_SYSTEM_PROMPT_CACHE: Optional[str] = None
_DYNAMIC_INSTRUCTION_TEMPLATE: Optional[str] = None

logger = logging.getLogger(__name__)


def _normalize_text(text: str) -> str:
    """
    Normaliza texto removiendo acentos y caracteres especiales.
    'María' -> 'maria', 'José' -> 'jose', 'Pérez' -> 'perez'
    """
    if not text:
        return ""
    # Normalizar a forma NFD (descompone caracteres acentuados)
    normalized = unicodedata.normalize('NFD', text)
    # Remover marcas diacriticas (acentos, tildes, etc)
    without_accents = ''.join(
        char for char in normalized 
        if unicodedata.category(char) != 'Mn'
    )
    return without_accents.lower().strip()


def _generate_search_variants(name: str) -> List[str]:
    """
    Genera variantes de busqueda para un nombre.
    Incluye: original, sin acentos, cada palabra por separado.
    """
    variants = set()
    
    # Original
    variants.add(name.lower().strip())
    
    # Sin acentos
    normalized = _normalize_text(name)
    variants.add(normalized)
    
    # Cada palabra por separado
    words = name.split()
    for word in words:
        if len(word) >= 2:  # Ignorar palabras muy cortas
            variants.add(word.lower().strip())
            variants.add(_normalize_text(word))
    
    return list(variants)


def _fuzzy_rank_entities(
    candidates: List[Dict[str, Any]],
    target: str,
    name_fields: List[str],
    min_score: float = 0.55,
    top_n: int = 10,
) -> List[Dict[str, Any]]:
    """
    Ordena candidatos por similitud difusa contra el target.
    Usa normalizacion sin acentos y coincidencias parciales.
    """
    norm_target = _normalize_text(target)
    if not norm_target:
        return []
    
    ranked = []
    target_tokens = [t for t in norm_target.split() if t]
    
    for cand in candidates or []:
        text_parts = []
        for field in name_fields:
            val = cand.get(field)
            if val:
                text_parts.append(str(val))
        combined = " ".join(text_parts).strip()
        if not combined:
            continue
        
        norm_combined = _normalize_text(combined)
        if not norm_combined:
            continue
        
        base_ratio = SequenceMatcher(None, norm_target, norm_combined).ratio()
        contains_bonus = 0.95 if norm_target in norm_combined else 0.0
        
        token_hits = sum(1 for tok in target_tokens if tok in norm_combined)
        token_bonus = 0.05 * token_hits
        
        score = max(base_ratio, contains_bonus) + token_bonus
        
        if score >= min_score:
            ranked.append((score, cand))
    
    ranked.sort(key=lambda x: x[0], reverse=True)
    return [c for _, c in ranked[:top_n]]


def _deduplicate_and_score_matches(
    matches: List[Dict[str, Any]],
    min_score: float,
    summary_boost: float = 1.1,
    max_per_recording: int = 3,
) -> List[Dict[str, Any]]:
    """
    Deduplica por recording_id, aplica pequeños boosts y limita chunks por grabación.
    """
    if not matches:
        return []

    boosted: List[Dict[str, Any]] = []
    for m in matches:
        score = m.get("score", 0.0)
        meta = m.get("metadata", {}) or {}
        # Boost ligero a matches provenientes de resúmenes
        if meta.get("_source") == "summary":
            score *= summary_boost
        m["score"] = score
        boosted.append(m)

    # Ordenar por score descendente
    boosted.sort(key=lambda x: x.get("score", 0), reverse=True)

    # Agrupar por recording_id y limitar
    per_recording: Dict[Any, List[Dict[str, Any]]] = {}
    for m in boosted:
        meta = m.get("metadata", {}) or {}
        rec_id = meta.get("recording_id")
        if rec_id is None:
            rec_id = meta.get("id_audio") or meta.get("id_reunion")
        if rec_id is None:
            # Mantener aunque no tenga recording_id, pero no exceder un pequeño número
            rec_id = f"_no_rec_{len(per_recording)}"
        per_recording.setdefault(rec_id, [])
        if len(per_recording[rec_id]) < max_per_recording:
            per_recording[rec_id].append(m)

    # Aplanar respetando el orden global
    deduped: List[Dict[str, Any]] = []
    for group in per_recording.values():
        deduped.extend(group)

    # Filtrar por score mínimo
    filtered = [m for m in deduped if m.get("score", 0) >= min_score]
    # Re-ordenar final
    filtered.sort(key=lambda x: x.get("score", 0), reverse=True)
    return filtered


# ═══════════════════════════════════════════════════════════════════════════════
# DETECCION DE CONSULTAS DE METADATA
# ═══════════════════════════════════════════════════════════════════════════════

# Patrones para detectar consultas sobre metadata (no contenido)
METADATA_QUERY_PATTERNS = {
    'user_recordings': [
        r'(?:grabaciones?|recordings?|reuniones?|meetings?|audios?)\s+(?:de|del|de\s+la?|from|by|of)\s+(?:usuario|user|persona)?\s*["\']?([^"\'?\n,]+)["\']?',
        r'(?:que|cuales|cuantas?|how\s+many|what|which)\s+(?:grabaciones?|recordings?|reuniones?|meetings?)\s+(?:tiene|has|hay|are\s+there)\s+(?:el\s+usuario|the\s+user|la\s+persona)?\s*["\']?([^"\'?\n,]+)["\']?',
        r'(?:listar?|mostrar?|show|list)\s+(?:las?\s+)?(?:grabaciones?|recordings?)\s+(?:de|del|de\s+la?|from|by|of)\s+["\']?([^"\'?\n,]+)["\']?',
    ],
    'team_recordings': [
        r'(?:grabaciones?|recordings?|reuniones?|meetings?|audios?)\s+(?:de|del|de\s+la?|from|by|of)\s+(?:equipo|team|grupo)?\s*["\']?([^"\'?\n,]+)["\']?',
        r'(?:que|cuales|cuantas?|how\s+many|what|which)\s+(?:grabaciones?|recordings?|reuniones?|meetings?)\s+(?:tiene|has|hay|are\s+there)\s+(?:el\s+equipo|the\s+team)?\s*["\']?([^"\'?\n,]+)["\']?',
    ],
    'date_recordings': [
        r'(?:grabaciones?|recordings?|reuniones?|meetings?)\s+(?:de|del|from|in|of)\s+(?:el\s+mes\s+de\s+)?(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre|january|february|march|april|may|june|july|august|september|october|november|december)',
        r'(?:grabaciones?|recordings?|reuniones?|meetings?)\s+(?:de|del|from|in|of)\s+(?:la\s+semana|this\s+week|last\s+week|esta\s+semana|semana\s+pasada)',
        r'(?:grabaciones?|recordings?|reuniones?|meetings?)\s+(?:de|del|from|in|of)\s+(?:hoy|today|ayer|yesterday)',
        r'(?:cuantas?|how\s+many)\s+(?:grabaciones?|recordings?|reuniones?)\s+(?:hay|hubo|there\s+are|were\s+there)\s+(?:en|in|de|del)\s+(\w+)',
    ],
    'count_query': [
        r'(?:cuantas?|how\s+many|total\s+de|numero\s+de|number\s+of)\s+(?:grabaciones?|recordings?|reuniones?|meetings?)',
        r'(?:cantidad|count|total)\s+(?:de\s+)?(?:grabaciones?|recordings?|reuniones?|meetings?)',
    ],
    'list_all': [
        r'(?:listar?|mostrar?|show|list|dame|give\s+me)\s+(?:todas?\s+)?(?:las?\s+)?(?:grabaciones?|recordings?|reuniones?|meetings?)',
        r'(?:que|cuales|what|which)\s+(?:grabaciones?|recordings?|reuniones?|meetings?)\s+(?:hay|tengo|existen|are\s+there|do\s+i\s+have)',
    ],
}

# Mapeo de meses
MONTH_MAP = {
    'enero': 1, 'february': 2, 'marzo': 3, 'abril': 4, 'mayo': 5, 'junio': 6,
    'julio': 7, 'agosto': 8, 'septiembre': 9, 'octubre': 10, 'noviembre': 11, 'diciembre': 12,
    'january': 1, 'february': 2, 'march': 3, 'april': 4, 'may': 5, 'june': 6,
    'july': 7, 'august': 8, 'september': 9, 'october': 10, 'november': 11, 'december': 12,
}


def _detect_metadata_query(query: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Detecta si la consulta es sobre metadata (usuarios, equipos, fechas, conteos).
    
    Args:
        query: Consulta del usuario
        
    Returns:
        Tuple (tipo_consulta, valor_extraido) o (None, None) si no es consulta de metadata
    """
    query_lower = query.lower().strip()
    
    for query_type, patterns in METADATA_QUERY_PATTERNS.items():
        for pattern in patterns:
            match = re.search(pattern, query_lower, re.IGNORECASE)
            if match:
                # Extraer valor si hay grupo de captura
                extracted_value = match.group(1).strip() if match.lastindex else None
                logger.info(f"Detectada consulta de metadata tipo '{query_type}': valor='{extracted_value}'")
                return query_type, extracted_value
    
    return None, None


def _get_recordings_by_user_name(
    user_name: str,
    requester_id: int,
    requester_role: int,
    target_team_id: Optional[Any] = None,
    limit: int = 20
) -> List[Dict[str, Any]]:
    """
    Busca grabaciones por nombre de usuario.
    Tolerante a acentos, mayusculas y errores menores de ortografia.
    """
    try:
        # Generar variantes de busqueda (original, sin acentos, palabras individuales)
        search_variants = _generate_search_variants(user_name)
        
        # Construir query dinamica con multiples variantes
        # Intenta primero con unaccent si esta disponible, sino usa busqueda normal
        conditions = []
        params = []
        
        for variant in search_variants:
            pattern = f"%{variant}%"
            # Buscar en first_name, last_name y email (con y sin acentos)
            conditions.append("LOWER(first_name) LIKE %s")
            params.append(pattern)
            conditions.append("LOWER(last_name) LIKE %s")
            params.append(pattern)
            conditions.append("LOWER(CONCAT(first_name, ' ', last_name)) LIKE %s")
            params.append(pattern)
            conditions.append("LOWER(email) LIKE %s")
            params.append(pattern)
        
        query = f"""
            SELECT DISTINCT id, first_name, last_name, email,
                   CONCAT(first_name, ' ', last_name) as full_name
            FROM users 
            WHERE {' OR '.join(conditions)}
            LIMIT 10
        """
        
        users = execute_query(query, tuple(params), fetch_all=True)
        
        # Si no encuentra, intentar busqueda mas flexible con similaridad
        if not users:
            # Busqueda por cada palabra individualmente
            words = user_name.split()
            for word in words:
                if len(word) >= 2:
                    normalized_word = _normalize_text(word)
                    fallback_query = """
                        SELECT id, first_name, last_name, email,
                               CONCAT(first_name, ' ', last_name) as full_name
                        FROM users 
                        WHERE LOWER(first_name) LIKE %s 
                           OR LOWER(last_name) LIKE %s
                        LIMIT 5
                    """
                    pattern = f"%{normalized_word}%"
                    users = execute_query(fallback_query, (pattern, pattern), fetch_all=True)
                    if users:
                        break
        
        # Si aun no hay resultados, usar similitud difusa en Python
        if not users:
            candidate_users = execute_query(
                """
                SELECT id, first_name, last_name, email,
                       CONCAT(first_name, ' ', last_name) as full_name
                FROM users
                LIMIT 300
                """,
                fetch_all=True,
            ) or []
            users = _fuzzy_rank_entities(candidate_users, user_name, ["full_name", "first_name", "last_name", "email"])
        
        if not users:
            return []
        
        # Obtener grabaciones de los usuarios encontrados
        user_ids = [u['id'] for u in users]
        user_names = {u['id']: u['full_name'] for u in users}
        
        recordings_query = """
            SELECT r.id, r.original_filename, r.upload_date, r.duration, r.user_id, r.team_id,
                   CONCAT(u.first_name, ' ', u.last_name) as user_name, t.name as team_name
            FROM recordings r
            LEFT JOIN users u ON r.user_id = u.id
            LEFT JOIN teams t ON r.team_id = t.id
            WHERE r.user_id IN ({})
        """.format(','.join(['%s'] * len(user_ids)))
        
        params = list(user_ids)
        
        # Aplicar filtro de equipo si es necesario
        if target_team_id and target_team_id != 'personal':
            recordings_query += " AND r.team_id = %s"
            params.append(int(target_team_id))
        
        recordings_query += " ORDER BY r.upload_date DESC LIMIT %s"
        params.append(limit)
        
        recordings = execute_query(recordings_query, tuple(params), fetch_all=True)
        return [dict(r) for r in recordings] if recordings else []
        
    except Exception as e:
        logger.error(f"Error buscando grabaciones por usuario '{user_name}': {e}")
        return []


def _get_recordings_by_team_name(
    team_name: str,
    requester_id: int,
    requester_role: int,
    limit: int = 20
) -> List[Dict[str, Any]]:
    """
    Busca grabaciones por nombre de equipo.
    Tolerante a acentos y errores menores de ortografia.
    """
    try:
        # Generar variantes de busqueda
        search_variants = _generate_search_variants(team_name)
        
        # Construir query con multiples variantes
        conditions = []
        params = []
        
        for variant in search_variants:
            pattern = f"%{variant}%"
            conditions.append("LOWER(name) LIKE %s")
            params.append(pattern)
        
        query = f"""
            SELECT DISTINCT id, name FROM teams 
            WHERE {' OR '.join(conditions)}
            LIMIT 10
        """
        teams = execute_query(query, tuple(params), fetch_all=True)
        
        # Si no encuentra, usar similitud difusa
        if not teams:
            candidate_teams = execute_query(
                "SELECT id, name FROM teams LIMIT 200",
                fetch_all=True,
            ) or []
            teams = _fuzzy_rank_entities(candidate_teams, team_name, ["name"])
        
        if not teams:
            return []
        
        team_ids = [t['id'] for t in teams]
        team_names = {t['id']: t['name'] for t in teams}
        
        # Verificar permisos
        if requester_role == ROLE_USER:
            user_teams = get_user_team_ids(requester_id) or []
            team_ids = [tid for tid in team_ids if tid in user_teams]
        elif requester_role == ROLE_SUPERVISOR:
            supervised_teams = get_team_ids_by_supervisor(requester_id) or []
            user_teams = get_user_team_ids(requester_id) or []
            allowed_teams = set(supervised_teams + user_teams)
            team_ids = [tid for tid in team_ids if tid in allowed_teams]
        
        if not team_ids:
            return []
        
        recordings_query = """
            SELECT r.id, r.original_filename, r.upload_date, r.duration, r.user_id, r.team_id,
                   CONCAT(u.first_name, ' ', u.last_name) as user_name, t.name as team_name
            FROM recordings r
            LEFT JOIN users u ON r.user_id = u.id
            LEFT JOIN teams t ON r.team_id = t.id
            WHERE r.team_id IN ({})
            ORDER BY r.upload_date DESC
            LIMIT %s
        """.format(','.join(['%s'] * len(team_ids)))
        
        params = list(team_ids) + [limit]
        recordings = execute_query(recordings_query, tuple(params), fetch_all=True)
        return [dict(r) for r in recordings] if recordings else []
        
    except Exception as e:
        logger.error(f"Error buscando grabaciones por equipo '{team_name}': {e}")
        return []


def _get_recordings_by_date(
    date_reference: str,
    requester_id: int,
    requester_role: int,
    target_team_id: Optional[Any] = None,
    limit: int = 20
) -> List[Dict[str, Any]]:
    """
    Busca grabaciones por referencia de fecha (mes, semana, dia).
    """
    try:
        now = datetime.now()
        start_date = None
        end_date = None
        
        date_ref_lower = date_reference.lower()
        
        # Detectar mes
        for month_name, month_num in MONTH_MAP.items():
            if month_name in date_ref_lower:
                year = now.year
                # Si el mes es mayor al actual, asumir ano anterior
                if month_num > now.month:
                    year -= 1
                start_date = datetime(year, month_num, 1)
                if month_num == 12:
                    end_date = datetime(year + 1, 1, 1)
                else:
                    end_date = datetime(year, month_num + 1, 1)
                break
        
        # Detectar semana
        if 'semana' in date_ref_lower or 'week' in date_ref_lower:
            if 'pasada' in date_ref_lower or 'last' in date_ref_lower:
                start_date = now - timedelta(days=now.weekday() + 7)
                end_date = start_date + timedelta(days=7)
            else:  # esta semana
                start_date = now - timedelta(days=now.weekday())
                end_date = start_date + timedelta(days=7)
        
        # Detectar dia
        if 'hoy' in date_ref_lower or 'today' in date_ref_lower:
            start_date = datetime(now.year, now.month, now.day)
            end_date = start_date + timedelta(days=1)
        elif 'ayer' in date_ref_lower or 'yesterday' in date_ref_lower:
            start_date = datetime(now.year, now.month, now.day) - timedelta(days=1)
            end_date = start_date + timedelta(days=1)
        
        if not start_date:
            return []
        
        # Construir query
        recordings_query = """
            SELECT r.id, r.original_filename, r.upload_date, r.duration, r.user_id, r.team_id,
                   CONCAT(u.first_name, ' ', u.last_name) as user_name, t.name as team_name
            FROM recordings r
            LEFT JOIN users u ON r.user_id = u.id
            LEFT JOIN teams t ON r.team_id = t.id
            WHERE r.upload_date >= %s AND r.upload_date < %s
        """
        params = [start_date, end_date]
        
        # Aplicar filtros de permisos
        if requester_role == ROLE_USER:
            user_teams = get_user_team_ids(requester_id) or []
            if user_teams:
                placeholders = ','.join(['%s'] * len(user_teams))
                recordings_query += f" AND (r.user_id = %s OR r.team_id IN ({placeholders}))"
                params.append(requester_id)
                params.extend(user_teams)
            else:
                recordings_query += " AND r.user_id = %s"
                params.append(requester_id)
        elif requester_role == ROLE_SUPERVISOR:
            supervised_teams = get_team_ids_by_supervisor(requester_id) or []
            user_teams = get_user_team_ids(requester_id) or []
            all_teams = list(set(supervised_teams + user_teams))
            if all_teams:
                placeholders = ','.join(['%s'] * len(all_teams))
                recordings_query += f" AND (r.user_id = %s OR r.team_id IN ({placeholders}))"
                params.append(requester_id)
                params.extend(all_teams)
            else:
                recordings_query += " AND r.user_id = %s"
                params.append(requester_id)
        
        # Filtro de equipo especifico
        if target_team_id and target_team_id != 'personal':
            recordings_query += " AND r.team_id = %s"
            params.append(int(target_team_id))
        elif target_team_id == 'personal':
            recordings_query += " AND r.team_id IS NULL AND r.user_id = %s"
            params.append(requester_id)
        
        recordings_query += " ORDER BY r.upload_date DESC LIMIT %s"
        params.append(limit)
        
        recordings = execute_query(recordings_query, tuple(params), fetch_all=True)
        return [dict(r) for r in recordings] if recordings else []
        
    except Exception as e:
        logger.error(f"Error buscando grabaciones por fecha '{date_reference}': {e}")
        return []


def _count_accessible_recordings(
    requester_id: int,
    requester_role: int,
    target_team_id: Optional[Any] = None
) -> Dict[str, int]:
    """
    Cuenta las grabaciones accesibles para el usuario.
    """
    try:
        counts = {'total': 0, 'personal': 0, 'by_team': {}}
        
        # Query base
        base_query = "SELECT COUNT(*) as count FROM recordings r WHERE 1=1"
        params = []
        
        # Aplicar filtros de permisos
        if requester_role == ROLE_ADMIN:
            # Admin ve todo
            pass
        elif requester_role == ROLE_SUPERVISOR:
            supervised_teams = get_team_ids_by_supervisor(requester_id) or []
            user_teams = get_user_team_ids(requester_id) or []
            all_teams = list(set(supervised_teams + user_teams))
            if all_teams:
                placeholders = ','.join(['%s'] * len(all_teams))
                base_query += f" AND (r.user_id = %s OR r.team_id IN ({placeholders}))"
                params.append(requester_id)
                params.extend(all_teams)
            else:
                base_query += " AND r.user_id = %s"
                params.append(requester_id)
        else:  # ROLE_USER
            user_teams = get_user_team_ids(requester_id) or []
            if user_teams:
                placeholders = ','.join(['%s'] * len(user_teams))
                base_query += f" AND (r.user_id = %s OR r.team_id IN ({placeholders}))"
                params.append(requester_id)
                params.extend(user_teams)
            else:
                base_query += " AND r.user_id = %s"
                params.append(requester_id)
        
        # Contar total
        result = execute_query(base_query, tuple(params), fetch_one=True)
        counts['total'] = result['count'] if result else 0
        
        # Contar personales (sin equipo)
        personal_query = base_query + " AND r.team_id IS NULL"
        result = execute_query(personal_query, tuple(params), fetch_one=True)
        counts['personal'] = result['count'] if result else 0
        
        # Contar por equipo
        team_query = """
            SELECT t.id, t.name, COUNT(r.id) as count
            FROM recordings r
            JOIN teams t ON r.team_id = t.id
            WHERE 1=1
        """
        
        if requester_role != ROLE_ADMIN:
            if requester_role == ROLE_SUPERVISOR:
                supervised_teams = get_team_ids_by_supervisor(requester_id) or []
                user_teams = get_user_team_ids(requester_id) or []
                all_teams = list(set(supervised_teams + user_teams))
                if all_teams:
                    placeholders = ','.join(['%s'] * len(all_teams))
                    team_query += f" AND r.team_id IN ({placeholders})"
            else:
                user_teams = get_user_team_ids(requester_id) or []
                if user_teams:
                    placeholders = ','.join(['%s'] * len(user_teams))
                    team_query += f" AND r.team_id IN ({placeholders})"
        
        team_query += " GROUP BY t.id, t.name ORDER BY count DESC"
        
        team_params = []
        if requester_role != ROLE_ADMIN:
            if requester_role == ROLE_SUPERVISOR:
                team_params = all_teams if all_teams else []
            else:
                team_params = user_teams if user_teams else []
        
        if requester_role == ROLE_ADMIN or team_params:
            team_results = execute_query(team_query, tuple(team_params) if team_params else None, fetch_all=True)
            if team_results:
                for row in team_results:
                    counts['by_team'][row['name']] = row['count']
        
        return counts
        
    except Exception as e:
        logger.error(f"Error contando grabaciones: {e}")
        return {'total': 0, 'personal': 0, 'by_team': {}}


def _format_metadata_response(
    query_type: str,
    recordings: List[Dict[str, Any]],
    counts: Optional[Dict[str, int]] = None,
    search_value: Optional[str] = None
) -> str:
    """
    Formatea la respuesta para consultas de metadata.
    """
    if query_type == 'count_query' and counts:
        response = f"Tienes acceso a **{counts['total']} grabaciones** en total:\n\n"
        response += f"- **{counts['personal']}** grabaciones personales (sin equipo)\n"
        
        if counts['by_team']:
            response += "\nPor equipo:\n"
            for team_name, count in counts['by_team'].items():
                response += f"- **{team_name}**: {count} grabaciones\n"
        
        return response
    
    if not recordings:
        if search_value:
            return f"No encontre grabaciones relacionadas con '{search_value}'."
        return "No encontre grabaciones que coincidan con tu consulta."
    
    # Formatear lista de grabaciones
    if query_type == 'user_recordings':
        response = f"Encontre **{len(recordings)} grabaciones** del usuario '{search_value}':\n\n"
    elif query_type == 'team_recordings':
        response = f"Encontre **{len(recordings)} grabaciones** del equipo '{search_value}':\n\n"
    elif query_type == 'date_recordings':
        response = f"Encontre **{len(recordings)} grabaciones** de {search_value}:\n\n"
    else:
        response = f"Encontre **{len(recordings)} grabaciones**:\n\n"
    
    for i, rec in enumerate(recordings[:10], 1):  # Limitar a 10
        name = rec.get('original_filename', rec.get('filename', 'Sin nombre'))
        date = rec.get('upload_date', '')
        if isinstance(date, datetime):
            date = date.strftime('%Y-%m-%d %H:%M')
        user_name = rec.get('user_name', 'Desconocido')
        team_name = rec.get('team_name', 'Sin equipo')
        duration = rec.get('duration', 0)
        duration_str = f"{duration // 60}:{duration % 60:02d}" if duration else "N/A"
        
        response += f"{i}. **{name}**\n"
        response += f"   - Fecha: {date}\n"
        response += f"   - Usuario: {user_name}\n"
        response += f"   - Equipo: {team_name}\n"
        response += f"   - Duracion: {duration_str}\n\n"
    
    if len(recordings) > 10:
        response += f"\n... y {len(recordings) - 10} grabaciones mas."
    
    return response


# ═══════════════════════════════════════════════════════════════════════════════
# FUNCIONES ORIGINALES (Query Expansion, etc.)
# ═══════════════════════════════════════════════════════════════════════════════


def _perform_expanded_search(
    query: str,
    filtros: Dict[str, Any],
    top_k: int = 20,
    namespace: str = DEFAULT_NAMESPACE
) -> List[Dict[str, Any]]:
    """
    Realiza búsqueda con Query Expansion para mejorar el recall.
    
    Si ENABLE_QUERY_EXPANSION está activo:
    1. Expande la query original en múltiples variaciones
    2. Genera embedding híbrido combinando las variaciones
    3. Realiza búsqueda con mejor cobertura semántica
    
    Args:
        query: Query original del usuario
        filtros: Filtros de Pinecone
        top_k: Número de resultados
        namespace: Namespace de Pinecone
        
    Returns:
        Lista de matches de Pinecone
    """
    if not ENABLE_QUERY_EXPANSION:
        # Búsqueda normal sin expansión
        return buscar_similares(
            query=query,
            top_k=top_k,
            filtros=filtros,
            namespace=namespace
        )
    
    logger.info("Aplicando Query Expansion para mejor recuperación")
    
    try:
        # 1. Expandir la query
        expanded_queries = expand_query_for_search(
            query=query,
            add_variations=QUERY_EXPANSION_VARIATIONS,
            add_context_hints=QUERY_EXPANSION_CONTEXT_HINTS
        )
        
        logger.debug(f"Query expandida a {len(expanded_queries)} variaciones")
        
        # 2. Estrategia: Múltiples búsquedas y combinar resultados
        # Esto es más efectivo que un solo embedding híbrido
        all_matches = []
        seen_ids = set()
        
        # Búsqueda principal con query original (más peso)
        main_matches = buscar_similares(
            query=query,
            top_k=top_k,
            filtros=filtros,
            namespace=namespace
        )
        
        for match in main_matches:
            match_id = match.get('id')
            if match_id not in seen_ids:
                # Boost score para query original
                match['score'] = match.get('score', 0) * 1.2
                match['query_source'] = 'original'
                all_matches.append(match)
                seen_ids.add(match_id)
        
        # Búsquedas con variaciones (si hay pocas coincidencias)
        if len(all_matches) < top_k // 2 and len(expanded_queries) > 1:
            for i, variant_query in enumerate(expanded_queries[1:4]):  # Max 3 variaciones extra
                try:
                    variant_matches = buscar_similares(
                        query=variant_query,
                        top_k=top_k // 2,
                        filtros=filtros,
                        namespace=namespace
                    )
                    
                    for match in variant_matches:
                        match_id = match.get('id')
                        if match_id not in seen_ids:
                            # Menor peso para variaciones
                            match['score'] = match.get('score', 0) * 0.9
                            match['query_source'] = f'variation_{i}'
                            all_matches.append(match)
                            seen_ids.add(match_id)
                except Exception as e:
                    logger.warning(f"Error en búsqueda con variación {i}: {e}")
        
        # Ordenar por score y limitar
        all_matches.sort(key=lambda x: x.get('score', 0), reverse=True)
        final_matches = all_matches[:top_k]
        
        logger.info(f"Query Expansion: {len(final_matches)} resultados únicos de {len(all_matches)} totales")
        return final_matches
        
    except Exception as e:
        logger.error(f"Error en Query Expansion: {e}. Usando búsqueda normal.")
        return buscar_similares(
            query=query,
            top_k=top_k,
            filtros=filtros,
            namespace=namespace
        )

# Patrones para detectar referencias a grabaciones/reuniones especificas
RECORDING_REFERENCE_PATTERNS = [
    r'(?:en\s+(?:la|el)\s+)?(?:audio|grabacion|grabación|reunion|reunión|meeting|archivo|recording)\s+(?:llamad[oa]|de|del|titulad[oa]|con\s+nombre)?\s*["\']?([^"\'?\n]{3,50})["\']?',
    r'(?:audio|grabacion|grabación|reunion|reunión|meeting|archivo|recording)\s*[:\s]+["\']?([^"\'?\n]{3,50})["\']?',
    r'["\']([^"\']{3,50}\.(?:mp3|wav|m4a|ogg|webm|mp4))["\']',
    r'(?:sobre|acerca\s+de|en)\s+["\']([^"\']{3,50})["\']',
]


def _extract_recording_name_from_query(query: str) -> Optional[str]:
    """
    Intenta extraer el nombre de una grabacion especifica de la consulta.
    
    Args:
        query: Consulta del usuario
        
    Returns:
        Nombre de la grabacion detectada o None
    """
    query_lower = query.lower()
    
    # Verificar si la consulta parece referirse a una grabacion especifica
    reference_keywords = [
        'audio', 'grabacion', 'grabación', 'reunion', 'reunión', 
        'meeting', 'archivo', 'recording', 'llamado', 'llamada',
        'titulado', 'titulada'
    ]
    
    has_reference = any(kw in query_lower for kw in reference_keywords)
    
    if not has_reference:
        # Buscar si hay algo entre comillas
        quoted_match = re.search(r'["\']([^"\']{3,50})["\']', query)
        if quoted_match:
            return quoted_match.group(1).strip()
        return None
    
    # Intentar extraer el nombre con los patrones
    for pattern in RECORDING_REFERENCE_PATTERNS:
        match = re.search(pattern, query, re.IGNORECASE)
        if match:
            name = match.group(1).strip()
            # Limpiar el nombre
            name = re.sub(r'^(la|el|del|de)\s+', '', name, flags=re.IGNORECASE)
            if len(name) >= 3:
                return name
    
    return None


def _find_matching_recordings(
    search_term: str,
    user_id: int,
    role: int,
    target_team_id: Optional[Any] = None
) -> List[Dict[str, Any]]:
    """
    Busca grabaciones que coincidan con el termino de busqueda,
    respetando los permisos del usuario.
    
    Args:
        search_term: Termino a buscar
        user_id: ID del usuario
        role: Rol del usuario
        target_team_id: ID del equipo filtrado
        
    Returns:
        Lista de grabaciones que coinciden
    """
    try:
        # Determinar team_ids segun el rol
        team_ids = None
        filter_user_id = None
        
        is_personal = (target_team_id == 'personal' or 
                      (isinstance(target_team_id, str) and target_team_id.lower() == 'personal'))
        
        if role == ROLE_ADMIN:
            if is_personal:
                # Admin buscando en personal - sin filtro de equipo
                pass
            elif target_team_id:
                team_ids = [int(target_team_id)]
        elif role == ROLE_SUPERVISOR:
            if is_personal:
                filter_user_id = user_id
            elif target_team_id:
                team_ids = [int(target_team_id)]
        else:  # ROLE_USER
            if is_personal:
                filter_user_id = user_id
            elif target_team_id:
                team_ids = [int(target_team_id)]
        
        # Buscar grabaciones
        matches = search_recordings_by_name(
            search_term=search_term,
            user_id=filter_user_id,
            team_ids=team_ids,
            limit=5
        )
        
        logger.info(f"Busqueda por nombre '{search_term}': {len(matches)} coincidencias")
        return matches
        
    except Exception as e:
        logger.error(f"Error buscando grabaciones por nombre: {e}")
        return []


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


def _get_team_filters(user_id: int, include_owned: bool = False) -> Optional[Dict[str, Any]]:
    """
    Helper para obtener filtros de equipos de un usuario.
    Implementa herencia jerárquica: incluye equipos supervisados y todos sus descendientes.
    """
    try:
        from backend.team_service import get_all_supervised_team_ids_with_descendants

        owned_teams = get_user_team_ids(user_id) or []
        # Obtener equipos supervisados CON jerarquía (incluyendo descendientes)
        managed_teams = get_all_supervised_team_ids_with_descendants(user_id) or []
        
        # Normalizar team_ids a strings
        all_teams = managed_teams + (owned_teams if include_owned else [])
        team_ids = _normalize_team_ids(all_teams)

        if not team_ids:
            return None

        return {"team_ids": {"$in": team_ids}}
    except Exception as exc:
        logger.error("No se pudieron obtener los equipos: %s", exc)
        return None


def _get_system_prompt() -> str:
    """
    Lee y cachea el prompt principal para RAG desde SystemPrompt.xml.
    
    Raises:
        FileNotFoundError: Si el archivo XML no existe
    """
    global _SYSTEM_PROMPT_CACHE
    if _SYSTEM_PROMPT_CACHE is not None:
        return _SYSTEM_PROMPT_CACHE

    with open(SYSTEM_PROMPT_PATH, "r", encoding="utf-8") as prompt_file:
        _SYSTEM_PROMPT_CACHE = prompt_file.read().strip()
    
    logger.info("SystemPrompt.xml cargado correctamente para RAG")
    return _SYSTEM_PROMPT_CACHE


def _get_dynamic_instruction_template() -> str:
    """
    Obtiene el template de instruccion dinamica desde SystemPrompt.xml.
    El template contiene placeholders: {role_name}, {filter_context}, {recording_search_context}, {meetings_count}
    
    Raises:
        FileNotFoundError: Si el archivo XML no existe
        ValueError: Si el elemento DynamicInstruction no existe en el XML
    """
    global _DYNAMIC_INSTRUCTION_TEMPLATE
    if _DYNAMIC_INSTRUCTION_TEMPLATE is not None:
        return _DYNAMIC_INSTRUCTION_TEMPLATE

    tree = ET.parse(SYSTEM_PROMPT_PATH)
    root = tree.getroot()
    
    dynamic_elem = root.find("DynamicInstruction")
    if dynamic_elem is None:
        raise ValueError("DynamicInstruction no encontrado en SystemPrompt.xml")
    
    template_elem = dynamic_elem.find("template")
    if template_elem is None or not template_elem.text:
        raise ValueError("template no encontrado dentro de DynamicInstruction en SystemPrompt.xml")
    
    _DYNAMIC_INSTRUCTION_TEMPLATE = template_elem.text.strip()
    logger.info("DynamicInstruction template cargado desde XML")
    
    return _DYNAMIC_INSTRUCTION_TEMPLATE


def _build_system_instruction(role_name: str, filter_context: str, 
                               recording_search_context: str, meetings_count: int) -> str:
    """
    Construye la instruccion del sistema usando el template XML.
    
    Args:
        role_name: Nombre del rol del usuario
        filter_context: Contexto de filtros aplicados
        recording_search_context: Contexto de busqueda de grabacion
        meetings_count: Numero de reuniones identificadas
    
    Returns:
        str: Instruccion del sistema formateada
    """
    template = _get_dynamic_instruction_template()
    return template.format(
        role_name=role_name,
        filter_context=filter_context,
        recording_search_context=recording_search_context,
        meetings_count=meetings_count
    )


def perform_rag_chat(
    query: str,
    user: Dict[str, Any],
    target_team_id: Optional[int] = None,
    openai_api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Ejecuta el flujo RAG completo:
    1. Detecta si es consulta de metadata (usuarios, equipos, fechas)
    2. Determina filtros de seguridad según rol
    3. Busca en Pinecone (respetando filtro de equipo seleccionado)
    4. Construye contexto
    5. Genera respuesta con OpenAI
    
    Args:
        query: Pregunta del usuario
        user: Información del usuario (id, role, etc.)
        target_team_id: ID del equipo seleccionado en el filtro o 'personal' para grabaciones sin equipo
                       None = buscar en todas las grabaciones accesibles
        openai_api_key: API key de OpenAI
        
    Returns:
        Dict con success, answer, matches_count o error
    """

    if not query:
        return {"success": False, "error": "Query is empty"}

    openai_key = openai_api_key or config.OPENAI_API_KEY
    if not openai_key:
        return {"success": False, "error": "OPENAI_API_KEY is not configured"}
    
    role = user["role"]
    user_id = user["id"]
    
    # ═══════════════════════════════════════════════════════════════════════════
    # PASO 0: Detectar si es consulta de metadata (no contenido)
    # ═══════════════════════════════════════════════════════════════════════════
    metadata_query_type, metadata_value = _detect_metadata_query(query)
    
    if metadata_query_type:
        logger.info(f"Consulta de metadata detectada: tipo={metadata_query_type}, valor={metadata_value}")
        
        try:
            recordings = []
            counts = None
            
            if metadata_query_type == 'user_recordings' and metadata_value:
                recordings = _get_recordings_by_user_name(
                    user_name=metadata_value,
                    requester_id=user_id,
                    requester_role=role,
                    target_team_id=target_team_id
                )
            elif metadata_query_type == 'team_recordings' and metadata_value:
                recordings = _get_recordings_by_team_name(
                    team_name=metadata_value,
                    requester_id=user_id,
                    requester_role=role
                )
            elif metadata_query_type == 'date_recordings' and metadata_value:
                recordings = _get_recordings_by_date(
                    date_reference=metadata_value,
                    requester_id=user_id,
                    requester_role=role,
                    target_team_id=target_team_id
                )
            elif metadata_query_type == 'count_query':
                counts = _count_accessible_recordings(
                    requester_id=user_id,
                    requester_role=role,
                    target_team_id=target_team_id
                )
            elif metadata_query_type == 'list_all':
                # Obtener lista de grabaciones accesibles
                recordings = _get_recordings_by_date(
                    date_reference='esta semana',  # Default: ultima semana
                    requester_id=user_id,
                    requester_role=role,
                    target_team_id=target_team_id,
                    limit=20
                )
            
            # Si encontramos resultados de metadata, formatear y retornar
            if recordings or counts:
                response = _format_metadata_response(
                    query_type=metadata_query_type,
                    recordings=recordings,
                    counts=counts,
                    search_value=metadata_value
                )
                return {
                    "success": True,
                    "answer": response,
                    "matches_count": len(recordings) if recordings else (counts.get('total', 0) if counts else 0),
                    "query_type": "metadata"
                }
            
            # Si no hay resultados de metadata, continuar con búsqueda semántica
            logger.info("No se encontraron resultados de metadata, continuando con búsqueda semántica")
            
        except Exception as e:
            logger.error(f"Error procesando consulta de metadata: {e}")
            # Continuar con búsqueda semántica si falla
    
    # ═══════════════════════════════════════════════════════════════════════════
    # PASO 1: Configurar filtros de seguridad (flujo normal RAG)
    # ═══════════════════════════════════════════════════════════════════════════
    
    # Permitir "All Recordings" aplicando filtros por rol (similar a /api/search)
    is_all_recordings = target_team_id is None

    # 1. Configurar filtros de seguridad según ROL y filtro seleccionado
    filtros: Dict[str, Any] = {}
    
    # Manejar caso especial: "Personal" (grabaciones sin equipo)
    # En el frontend se envía 'personal' como string
    is_personal_filter = (target_team_id == 'personal' or 
                         (isinstance(target_team_id, str) and target_team_id.lower() == 'personal'))
    
    # Lógica de permisos
    # IMPORTANTE: Pinecone requiere operadores explícitos ($eq, $in, etc.) para filtros
    if is_all_recordings:
        if role == ROLE_ADMIN:
            filtros = {}  # sin restricciones adicionales
            logger.info("Admin buscando en todas las grabaciones (all recordings)")
        elif role == ROLE_SUPERVISOR:
            supervised_ids = get_team_ids_by_supervisor(user_id) or []
            own_team_ids = get_user_team_ids(user_id) or []
            all_team_ids = set(supervised_ids + own_team_ids)
            team_ids_str = _normalize_team_ids(list(all_team_ids))
            # Pinecone $or requiere operadores explícitos
            or_filters = [{"user_id": {"$eq": user_id}}]
            if team_ids_str:
                or_filters.append({"team_ids": {"$in": team_ids_str}})
            filtros = {"$or": or_filters}
            logger.info(f"Supervisor {user_id} buscando en todas las grabaciones accesibles (teams={team_ids_str})")
        else:  # ROLE_USER
            user_team_ids = get_user_team_ids(user_id) or []
            team_ids_str = _normalize_team_ids(user_team_ids)
            # Pinecone $or requiere operadores explícitos
            or_filters = [{"user_id": {"$eq": user_id}}]
            if team_ids_str:
                or_filters.append({"team_ids": {"$in": team_ids_str}})
            filtros = {"$or": or_filters}
            logger.info(f"Usuario {user_id} buscando en todas sus grabaciones y equipos (teams={team_ids_str})")
    else:
        if role == ROLE_ADMIN:
            if is_personal_filter:
                # Admin viendo grabaciones personales (sin equipo)
                # Nota: Pinecone no soporta filtros para campos vacíos directamente
                # Usaremos post-filtrado después de obtener resultados
                filtros = {}  # Buscar todo y filtrar después en post-procesamiento
                logger.info("Admin buscando en grabaciones personales (sin equipo) - usando post-filtrado")
            else:
                # Admin filtrando por equipo específico (target_team_id siempre está presente aquí)
                target_team_str = _normalize_team_ids([target_team_id])
                if not target_team_str:
                    return {"success": False, "error": "Invalid team_id format"}
                filtros = {"team_ids": {"$in": target_team_str}}
                logger.info(f"Admin buscando en equipo {target_team_id}")
                
        elif role == ROLE_SUPERVISOR:
            if is_personal_filter:
                # Supervisor viendo grabaciones personales: solo las suyas
                # Usar operador $eq explícito para Pinecone
                filtros = {"user_id": {"$eq": user_id}}
                logger.info(f"Supervisor {user_id} buscando en grabaciones personales")
            else:
                # Supervisor filtrando por equipo específico (target_team_id siempre está presente aquí)
                # Validar que tenga acceso a ese equipo (con jerarquía)
                from backend.team_service import get_all_supervised_team_ids_with_descendants
                supervised_team_ids = get_all_supervised_team_ids_with_descendants(user_id)
                
                if int(target_team_id) not in supervised_team_ids:
                    return {"success": False, "error": "Permission denied for this team"}
                
                # Filtrar SOLO por el equipo seleccionado (no expandir con descendientes)
                target_team_str = _normalize_team_ids([target_team_id])
                if not target_team_str:
                    return {"success": False, "error": "Invalid team_id format"}
                filtros = {"team_ids": {"$in": target_team_str}}
                logger.info(f"Supervisor {user_id} buscando en equipo {target_team_id}")
                    
        else:  # ROLE_USER
            if is_personal_filter:
                # Usuario viendo grabaciones personales: solo las suyas
                # Usar operador $eq explícito para Pinecone
                filtros = {"user_id": {"$eq": user_id}}
                logger.info(f"Usuario {user_id} buscando en grabaciones personales")
            else:
                # Usuario filtrando por equipo específico (target_team_id siempre está presente aquí)
                # Solo si es miembro de ese equipo
                from backend.team_service import get_user_team_ids
                user_teams = get_user_team_ids(user_id)
                
                if int(target_team_id) not in user_teams:
                    return {"success": False, "error": "Permission denied for this team"}
                
                target_team_str = _normalize_team_ids([target_team_id])
                if not target_team_str:
                    return {"success": False, "error": "Invalid team_id format"}
                filtros = {"team_ids": {"$in": target_team_str}}
                logger.info(f"Usuario {user_id} buscando en equipo {target_team_id}")

    try:
        logger.info(f"RAG Chat - User: {user_id} (Role {role}) - Filters: {filtros} - Personal filter: {is_personal_filter}")
        
        # 1.5 Detectar si la consulta menciona una grabacion especifica por nombre
        detected_recording_name = _extract_recording_name_from_query(query)
        target_recording_ids = []
        recording_name_searched = None
        
        if detected_recording_name:
            logger.info(f"Detectado nombre de grabacion en consulta: '{detected_recording_name}'")
            
            # Buscar grabaciones que coincidan con el nombre
            matching_recordings = _find_matching_recordings(
                search_term=detected_recording_name,
                user_id=user_id,
                role=role,
                target_team_id=target_team_id
            )
            
            if matching_recordings:
                target_recording_ids = [r['id'] for r in matching_recordings]
                recording_name_searched = detected_recording_name
                logger.info(f"Encontradas {len(matching_recordings)} grabaciones: {target_recording_ids}")
                
                # Agregar filtro por recording_id (Pinecone requiere sintaxis de operador)
                if len(target_recording_ids) == 1:
                    filtros["recording_id"] = {"$eq": target_recording_ids[0]}
                else:
                    filtros["recording_id"] = {"$in": target_recording_ids}
            else:
                # No se encontro la grabacion mencionada
                logger.warning(f"No se encontro grabacion con nombre: '{detected_recording_name}'")
                # Continuamos sin filtro de recording_id, pero informaremos al usuario
        
        # 2. Buscar en Pinecone con Query Expansion
        matches = _perform_expanded_search(
            query=query,
            filtros=filtros,
            top_k=40 if target_recording_ids else 30,  # Mas resultados si buscamos especifico
            namespace=DEFAULT_NAMESPACE,
        )
        
        # 2.1 Buscar tambien en namespace de resumenes para enriquecer contexto
        if RAG_SEARCH_SUMMARIES:
            try:
                summary_namespace = NAMESPACES.get("resumenes", "resumenes")
                summary_matches = buscar_similares(
                    query=query,
                    top_k=8,
                    filtros=filtros,
                    namespace=summary_namespace
                )
                if summary_matches:
                    # Marcar matches de resumenes y agregar
                    seen_rec_ids = {m.get("metadata", {}).get("recording_id") for m in matches}
                    for sm in summary_matches:
                        rec_id = sm.get("metadata", {}).get("recording_id")
                        # Solo agregar si no tenemos ya chunks de esa grabacion
                        if rec_id not in seen_rec_ids:
                            sm["metadata"]["_source"] = "summary"
                            matches.append(sm)
                    logger.info(f"Agregados {len(summary_matches)} matches de resumenes")
            except Exception as e:
                logger.warning(f"Error buscando en namespace resumenes: {e}")
        
        # 2.1 Post-filtrado para asegurar que los resultados coincidan con el filtro
        if matches:
            if is_personal_filter:
                # Filtrar grabaciones que NO tienen team_ids o tienen lista vacía
                filtered_matches = []
                for match in matches:
                    meta = match.get("metadata", {})
                    team_ids = meta.get("team_ids", [])
                    is_empty = (
                        not team_ids or 
                        team_ids == [] or 
                        team_ids == [''] or 
                        team_ids == [None] or
                        team_ids == ['None'] or
                        (isinstance(team_ids, list) and len(team_ids) == 0)
                    )
                    if is_empty:
                        filtered_matches.append(match)
                original_count = len(matches)
                matches = filtered_matches
                logger.info(f"Post-filtrado personal: {len(matches)} grabaciones personales de {original_count} resultados")
            elif target_team_id:
                target_team_str = str(target_team_id)
                filtered_matches = []
                for match in matches:
                    meta = match.get("metadata", {})
                    team_ids = meta.get("team_ids", [])
                    if target_team_str in team_ids:
                        filtered_matches.append(match)
                original_count = len(matches)
                matches = filtered_matches
                logger.info(f"Post-filtrado por equipo {target_team_id}: {len(matches)} de {original_count} resultados")
        
        matches_count = len(matches or [])

        if not matches_count:
            # Construir mensaje de error mas especifico
            if recording_name_searched and not target_recording_ids:
                # Se busco por nombre pero no se encontro la grabacion
                return {
                    "success": True,
                    "answer": f"No encontré ninguna grabación con el nombre '{recording_name_searched}'. "
                              "Verifica que el nombre sea correcto o intenta con una parte del nombre del archivo.",
                    "matches_count": 0,
                    "searched_name": recording_name_searched
                }
            elif recording_name_searched and target_recording_ids:
                # Se encontro la grabacion pero no hay contenido relevante
                return {
                    "success": True,
                    "answer": f"Encontré la grabación '{recording_name_searched}', pero no hay información relevante "
                              "en su contenido para responder a tu pregunta específica.",
                    "matches_count": 0,
                    "recording_ids": target_recording_ids
                }
            
            filter_context = ""
            if is_personal_filter:
                filter_context = " personales (sin equipo asignado)"
            elif target_team_id:
                filter_context = f" del equipo seleccionado"
            
            return {
                "success": True, 
                "answer": f"No encontré información relevante en tus grabaciones{filter_context} para responder a esta pregunta.",
                "matches_count": 0
            }

        # 3. Construir contexto enriquecido con TOON
        contexto_partes = []
        reuniones_vistas = set()
        recording_titles_cache: Dict[Any, Optional[str]] = {}
        participants_mentioned = set()
        
        # Deduplicar, ajustar scores y filtrar por score mínimo (con fallback dinámico)
        filtered_matches = _deduplicate_and_score_matches(
            matches,
            min_score=RAG_MIN_SCORE_THRESHOLD,
            summary_boost=1.12,
            max_per_recording=5,
        )
        if not filtered_matches:
            # Fallback: relajar el umbral si no hubo matches suficientes
            filtered_matches = _deduplicate_and_score_matches(
                matches,
                min_score=0.18,
                summary_boost=1.12,
                max_per_recording=5,
            )
        # Limitar a RAG_MAX_CONTEXT_CHUNKS
        filtered_matches = filtered_matches[:RAG_MAX_CONTEXT_CHUNKS]
        
        # LOGGING: Mostrar metadata de los matches para debugging
        logger.info(f"Matches recibidos: {len(matches)}, filtrados por score >= {RAG_MIN_SCORE_THRESHOLD}: {len(filtered_matches)}")
        for idx, m in enumerate(filtered_matches[:3]):  # Solo primeros 3 para no saturar logs
            meta = m.get("metadata", {})
            logger.info(f"  Match {idx+1}: recording_id={meta.get('recording_id')}, team_ids={meta.get('team_ids')}, score={m.get('score'):.3f}")
        
        for m in filtered_matches:
            meta = m.get("metadata", {})
            rec_id = meta.get("recording_id")
            # Soportar ambos campos para compatibilidad con datos legacy
            fecha = meta.get("fecha") or meta.get("datetime", "Fecha desconocida")
            texto = meta.get("text") or meta.get("summary_snippet") or ""
            
            # Extraer metadata enriquecida (TOON)
            speaker_names_json = meta.get("speaker_names", "{}")
            try:
                speaker_names = json.loads(speaker_names_json) if isinstance(speaker_names_json, str) else (speaker_names_json or {})
            except:
                speaker_names = {}
            
            participant_names = meta.get("participant_names", [])
            # Soportar ambos nombres de campos para compatibilidad
            context_before = meta.get("context_before") or meta.get("context_summary", "")
            has_continuation = meta.get("has_continuation") or meta.get("has_next", False)
            dialogue_count = meta.get("dialogue_count", 1)
            # Obtener lista de speakers del chunk
            speakers_in_chunk = meta.get("speakers", [])
            
            # Agregar participantes mencionados
            for name in participant_names:
                if name:
                    participants_mentioned.add(name)
            for name in speaker_names.values():
                if name and not name.startswith("Speaker "):
                    participants_mentioned.add(name)
            # Resolver nombres de speakers en el chunk
            for speaker_label in speakers_in_chunk:
                if speaker_label in speaker_names:
                    participants_mentioned.add(speaker_names[speaker_label])

            # Resolver nombre de la reunion
            meeting_name = meta.get("recording_title")
            if not meeting_name and rec_id is not None:
                if rec_id in recording_titles_cache:
                    meeting_name = recording_titles_cache[rec_id]
                else:
                    try:
                        rec_obj = get_recording_by_id(int(rec_id))
                        if rec_obj:
                            meeting_name = rec_obj.get("original_filename") or rec_obj.get("filename")
                    except Exception as db_exc:
                        logger.warning("No se pudo obtener el nombre de la grabacion %s: %s", rec_id, db_exc)
                    recording_titles_cache[rec_id] = meeting_name

            meeting_label = meeting_name or f"Recording {rec_id}"
            
            # Obtener info de usuario y equipo desde la metadata o la DB
            user_name = meta.get("user_name", "")
            team_name = meta.get("team_name", "")
            
            # Si no hay nombres en metadata, intentar obtenerlos de la DB
            if not user_name and rec_id is not None:
                try:
                    rec_obj = get_recording_by_id(int(rec_id)) if rec_id not in recording_titles_cache else None
                    if rec_obj:
                        user_id_rec = rec_obj.get("user_id")
                        team_id_rec = rec_obj.get("team_id")
                        if user_id_rec:
                            user_obj = get_user_by_id(user_id_rec)
                            if user_obj:
                                first_name = user_obj.get("first_name", "")
                                last_name = user_obj.get("last_name", "")
                                user_name = f"{first_name} {last_name}".strip()
                        if team_id_rec:
                            team_result = execute_query("SELECT name FROM teams WHERE id = %s", (team_id_rec,), fetch_one=True)
                            if team_result:
                                team_name = team_result.get("name", "")
                except Exception as e:
                    logger.debug(f"No se pudo obtener info de usuario/equipo: {e}")

            # Construir entrada de contexto enriquecida
            header_parts = [f"[Reunion: {meeting_label}]", f"[Fecha: {fecha}]"]
            
            # Agregar info de usuario si disponible
            if user_name:
                header_parts.append(f"[Usuario: {user_name}]")
            
            # Agregar info de equipo si disponible
            if team_name:
                header_parts.append(f"[Equipo: {team_name}]")
            
            # Agregar info de participantes si disponible
            if participant_names:
                header_parts.append(f"[Participantes: {', '.join(participant_names[:5])}]")
            
            # Agregar contexto previo si existe
            context_entry = " | ".join(header_parts)
            if context_before:
                context_entry += f"\n{context_before}"
            
            context_entry += f"\n{texto}"
            
            # Indicar continuidad
            if has_continuation:
                context_entry += "\n[...conversacion continua...]"
            
            contexto_partes.append(context_entry)
            reuniones_vistas.add(rec_id)

        contexto_completo = "\n\n---\n\n".join(contexto_partes)
        
        # Agregar resumen de participantes al contexto
        if participants_mentioned:
            participants_summary = f"\n\nPARTICIPANTES IDENTIFICADOS: {', '.join(list(participants_mentioned)[:10])}"
            contexto_completo += participants_summary
        
        # 4. Prompt del sistema (SystemPrompt.xml + instruccion dinamica de rol)
        role_name = ["Admin", "Supervisor", "Usuario"][role] if role <= 2 else "Usuario"
        
        # Agregar contexto de filtro activo
        filter_context = ""
        if is_personal_filter:
            filter_context = " El usuario ha filtrado por grabaciones PERSONALES (sin equipo asignado)."
        else:
            filter_context = f" El usuario ha filtrado por un EQUIPO ESPECÍFICO (ID: {target_team_id})."
        
        # Agregar contexto de busqueda por nombre si aplica
        recording_search_context = ""
        if recording_name_searched and target_recording_ids:
            if len(target_recording_ids) == 1:
                recording_search_context = (
                    f" El usuario preguntó específicamente sobre la grabación '{recording_name_searched}'. "
                    "Enfoca tu respuesta en el contenido de esta grabación específica."
                )
            else:
                recording_search_context = (
                    f" El usuario mencionó '{recording_name_searched}' y se encontraron {len(target_recording_ids)} "
                    "grabaciones con nombres similares. El contexto incluye información de todas ellas."
                )
        
        # Construir instruccion dinamica desde template XML
        system_instruction = _build_system_instruction(
            role_name=role_name,
            filter_context=filter_context,
            recording_search_context=recording_search_context,
            meetings_count=len(reuniones_vistas)
        )

        system_prompt = _get_system_prompt()

        # 5. Generar respuesta (OpenAI)
        # Separar instrucciones (system) del contexto/pregunta (user) para mejor control.
        system_message = f"{system_prompt}\n\n{system_instruction}"
        user_message = f"CONTEXTO:\n{contexto_completo}\n\nPREGUNTA:\n{query}\n\nRESPUESTA:"

        respuesta = chat_messages_with_openai(
            messages=[
                {"role": "system", "content": system_message},
                {"role": "user", "content": user_message},
            ],
            api_key=openai_key,
        )

        return {"success": True, "answer": respuesta, "matches_count": matches_count}

    except Exception as e:
        logger.error("Error en RAG Service: %s", e)
        return {"success": False, "error": str(e)}


