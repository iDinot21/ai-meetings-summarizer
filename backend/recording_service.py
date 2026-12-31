"""
Servicio para operaciones CRUD de grabaciones (recordings)
"""

import os
import json
import logging
from database import execute_query
from storage import delete_file_from_s3

logger = logging.getLogger(__name__)


def hard_delete_recording(recording_id):
    """
    Elimina permanentemente una grabación y todos sus datos relacionados.
    Esto incluye:
    - Metadata de la base de datos (recordings, transcriptions, summaries, participants, vectors)
    - Archivo de audio de S3
    - Vectores de Pinecone
    
    Args:
        recording_id (int): ID de la grabación a eliminar
        
    Returns:
        dict: Resultado de la operación con detalles
    """
    try:
        # Obtener información de la grabación antes de eliminarla
        recording = get_recording_by_id(recording_id)
        if not recording:
            return {
                'success': False,
                'error': 'Recording not found'
            }
        
        file_path = recording.get('file_path')
        deleted_items = []
        
        # 1. Eliminar vectores de Pinecone (primero obtener los vector_ids)
        try:
            query_vectors = "SELECT vector_id FROM pinecone_vectors WHERE recording_id = %s"
            vector_records = execute_query(query_vectors, (recording_id,), fetch_all=True)
            
            if vector_records:
                from vectorstore.pinecone_service import eliminar_por_filtro
                # Eliminar por filtro de recording_id
                pinecone_deleted = eliminar_por_filtro(
                    filtros={'recording_id': recording_id},
                    namespace='transcripciones'
                )
                if pinecone_deleted:
                    deleted_items.append(f'{len(vector_records)} vectors from Pinecone')
        except Exception as e:
            logger.warning(f"Error deleting from Pinecone (non-fatal): {str(e)}")
        
        # 2. Eliminar metadata de vectores de la BD
        query_vectors_meta = "DELETE FROM pinecone_vectors WHERE recording_id = %s"
        vectors_result = execute_query(query_vectors_meta, (recording_id,))
        if vectors_result:
            deleted_items.append(f'{vectors_result} vector metadata records')
        
        # 3. Eliminar participantes
        query_participants = "DELETE FROM recording_participants WHERE recording_id = %s"
        participants_result = execute_query(query_participants, (recording_id,))
        if participants_result:
            deleted_items.append(f'{participants_result} participant records')
        
        # 4. Eliminar resúmenes
        query_summaries = "DELETE FROM summaries WHERE recording_id = %s"
        summaries_result = execute_query(query_summaries, (recording_id,))
        if summaries_result:
            deleted_items.append(f'{summaries_result} summary records')
        
        # 5. Eliminar transcripción
        query_transcription = "DELETE FROM transcriptions WHERE recording_id = %s"
        transcription_result = execute_query(query_transcription, (recording_id,))
        if transcription_result:
            deleted_items.append(f'{transcription_result} transcription record')
        
        # 6. Eliminar archivo de S3
        if file_path:
            try:
                # Extraer el key del file_path (puede ser s3://bucket/key o solo el key)
                if file_path.startswith('s3://'):
                    # Formato: s3://bucket-name/path/to/file.ext
                    parts = file_path.replace('s3://', '').split('/', 1)
                    if len(parts) > 1:
                        s3_key = parts[1]
                    else:
                        s3_key = file_path
                elif file_path.startswith('uploads/'):
                    s3_key = file_path
                else:
                    # Asumir que es solo el nombre del archivo
                    s3_key = f"uploads/{file_path}"
                
                s3_deleted = delete_file_from_s3(s3_key)
                if s3_deleted:
                    deleted_items.append('audio file from S3')
            except Exception as e:
                logger.warning(f"Error deleting from S3 (non-fatal): {str(e)}")
        
        # 7. Eliminar registro de grabación
        query_recording = "DELETE FROM recordings WHERE id = %s"
        recording_result = execute_query(query_recording, (recording_id,))
        if recording_result:
            deleted_items.append('recording record')
        
        logger.info(f"Recording {recording_id} hard deleted successfully. Items deleted: {deleted_items}")
        
        return {
            'success': True,
            'message': 'Recording deleted successfully',
            'deleted_items': deleted_items,
            'recording_id': recording_id
        }
        
    except Exception as e:
        logger.error(f"Error in hard_delete_recording: {str(e)}", exc_info=True)
        return {
            'success': False,
            'error': str(e)
        }

# ==================== CREATE ====================

def create_recording(user_id, filename, original_filename, file_path, 
                     file_size, duration=None, mimetype=None, status='uploaded', team_id=None):
    """
    Crea un nuevo registro de grabación en la base de datos
    
    Args:
        user_id (int): ID del usuario que subió el archivo
        filename (str): Nombre único generado (UUID)
        original_filename (str): Nombre original del archivo
        file_path (str): Ruta completa del archivo
        file_size (int): Tamaño en bytes
        duration (float): Duración en segundos (opcional)
        mimetype (str): Tipo MIME del archivo (opcional)
        status (str): Estado inicial ('uploaded', 'processing', etc.)
        team_id (int): ID del equipo (opcional, NULL = grabación personal)
        
    Returns:
        int: ID de la grabación creada o None si falla
    """
    try:
        query = """
            INSERT INTO recordings 
            (user_id, filename, original_filename, file_path, file_size, 
             duration, mimetype, status, team_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """
        result = execute_query(
            query,
            (user_id, filename, original_filename, file_path, file_size, 
             duration, mimetype, status, team_id),
            fetch_one=True
        )
        
        if result:
            team_info = f", team={team_id}" if team_id else ""
            logger.info(f"Grabación creada: ID={result['id']}, usuario={user_id}{team_info}")
            return result['id']
        return None
        
    except Exception as e:
        logger.error(f"Error al crear grabación: {e}")
        return None


# ==================== READ ====================

def get_recording_by_id(recording_id):
    """
    Obtiene una grabación por su ID
    
    Args:
        recording_id (int): ID de la grabación
        
    Returns:
        dict: Datos de la grabación o None
    """
    try:
        query = """
            SELECT r.*, 
                   u.first_name, u.last_name, u.email,
                   CASE WHEN t.id IS NOT NULL THEN true ELSE false END as has_transcription,
                   CASE WHEN s.id IS NOT NULL THEN true ELSE false END as has_summary
            FROM recordings r
            JOIN users u ON r.user_id = u.id
            LEFT JOIN transcriptions t ON r.id = t.recording_id
            LEFT JOIN summaries s ON r.id = s.recording_id
            WHERE r.id = %s
        """
        result = execute_query(query, (recording_id,), fetch_one=True)
        
        if result:
            return dict(result)
        return None
        
    except Exception as e:
        logger.error(f"Error al obtener grabación {recording_id}: {e}")
        return None


def _normalize_text(text):
    """
    Normaliza texto para busqueda tolerante a errores:
    - Quita tildes/acentos
    - Convierte a minusculas
    - Quita caracteres especiales
    """
    import unicodedata
    if not text:
        return ""
    # Normalizar unicode (NFD separa caracteres base de acentos)
    normalized = unicodedata.normalize('NFD', text)
    # Quitar marcas de acento (categoria 'Mn')
    without_accents = ''.join(c for c in normalized if unicodedata.category(c) != 'Mn')
    # Minusculas y quitar caracteres especiales excepto espacios y guiones
    cleaned = ''.join(c if c.isalnum() or c in ' -_.' else ' ' for c in without_accents.lower())
    # Reducir espacios multiples
    return ' '.join(cleaned.split())


def _generate_search_variants(term):
    """
    Genera variantes del termino de busqueda para encontrar coincidencias
    con errores ortograficos comunes.
    """
    variants = [term]
    term_lower = term.lower()
    
    # Variante sin acentos
    normalized = _normalize_text(term)
    if normalized != term_lower:
        variants.append(normalized)
    
    # Variantes comunes de errores
    replacements = [
        ('v', 'b'), ('b', 'v'),
        ('s', 'c'), ('c', 's'),
        ('z', 's'), ('s', 'z'),
        ('j', 'g'), ('g', 'j'),
        ('ll', 'y'), ('y', 'll'),
        ('cion', 'sion'), ('sion', 'cion'),
        ('qu', 'k'), ('k', 'qu'),
        ('x', 's'), ('s', 'x'),
    ]
    
    for old, new in replacements:
        if old in term_lower:
            variants.append(term_lower.replace(old, new))
    
    # Quitar letras duplicadas (errror -> error)
    import re
    deduplicated = re.sub(r'(.)\1+', r'\1', term_lower)
    if deduplicated != term_lower:
        variants.append(deduplicated)
    
    return list(set(variants))


def search_recordings_by_name(search_term, user_id=None, team_ids=None, limit=10):
    """
    Busca grabaciones por nombre (original_filename o filename).
    Usa busqueda fuzzy tolerante a errores ortograficos:
    - Ignora acentos/tildes
    - Encuentra coincidencias parciales
    - Tolera errores comunes (b/v, s/c, etc.)
    
    Args:
        search_term (str): Termino de busqueda
        user_id (int, optional): Filtrar por usuario
        team_ids (list, optional): Filtrar por equipos
        limit (int): Maximo de resultados
        
    Returns:
        list: Lista de grabaciones que coinciden
    """
    try:
        if not search_term or len(search_term) < 2:
            return []
        
        # Limpiar y normalizar el termino de busqueda
        search_term = search_term.strip()
        normalized_term = _normalize_text(search_term)
        
        # Generar variantes para errores ortograficos
        variants = _generate_search_variants(search_term)
        
        # Construir condiciones de busqueda para todas las variantes
        # Usamos una funcion para normalizar en SQL tambien
        # PostgreSQL: unaccent() requiere extension, usamos alternativa con translate
        
        query = """
            WITH normalized_recordings AS (
                SELECT 
                    r.id, 
                    r.original_filename, 
                    r.filename, 
                    r.upload_date,
                    r.user_id, 
                    r.team_id, 
                    r.duration,
                    LOWER(TRANSLATE(r.original_filename, 
                        'ÁÉÍÓÚáéíóúÀÈÌÒÙàèìòùÂÊÎÔÛâêîôûÄËÏÖÜäëïöüÑñ',
                        'AEIOUaeiouAEIOUaeiouAEIOUaeiouAEIOUaeiouNn')) as norm_original,
                    LOWER(TRANSLATE(r.filename,
                        'ÁÉÍÓÚáéíóúÀÈÌÒÙàèìòùÂÊÎÔÛâêîôûÄËÏÖÜäëïöüÑñ',
                        'AEIOUaeiouAEIOUaeiouAEIOUaeiouAEIOUaeiouNn')) as norm_filename
                FROM recordings r
            )
            SELECT id, original_filename, filename, upload_date, user_id, team_id, duration,
                   CASE 
                       WHEN norm_original = %s THEN 100
                       WHEN norm_original LIKE %s THEN 90
                       WHEN norm_original LIKE %s THEN 70
        """
        
        # Agregar casos para cada variante adicional
        case_additions = ""
        variant_params = []
        for i, variant in enumerate(variants[1:], start=1):
            case_additions += f"""
                       WHEN norm_original LIKE %s THEN {60 - i*5}
                       WHEN norm_filename LIKE %s THEN {50 - i*5}"""
            variant_params.extend([f"%{variant}%", f"%{variant}%"])
        
        query += case_additions
        query += """
                       WHEN norm_filename LIKE %s THEN 40
                       ELSE 20
                   END as match_score
            FROM normalized_recordings
            WHERE (
                norm_original LIKE %s
                OR norm_filename LIKE %s
        """
        
        # Agregar condiciones OR para cada variante
        for variant in variants[1:]:
            query += f"""
                OR norm_original LIKE %s
                OR norm_filename LIKE %s"""
        
        query += ")"
        
        # Parametros base
        exact_match = normalized_term
        starts_with = f"{normalized_term}%"
        contains = f"%{normalized_term}%"
        
        params = [exact_match, starts_with, contains]
        params.extend(variant_params)
        params.extend([contains, contains, contains])
        
        # Agregar parametros para variantes en WHERE
        for variant in variants[1:]:
            params.extend([f"%{variant}%", f"%{variant}%"])
        
        # Agregar filtros opcionales
        if user_id:
            query += " AND user_id = %s"
            params.append(user_id)
        
        if team_ids:
            placeholders = ','.join(['%s'] * len(team_ids))
            query += f" AND (team_id IN ({placeholders}) OR team_id IS NULL)"
            params.extend(team_ids)
        
        query += " ORDER BY match_score DESC, upload_date DESC LIMIT %s"
        params.append(limit)
        
        results = execute_query(query, tuple(params), fetch_all=True)
        
        if results:
            return [dict(r) for r in results]
        return []
        
    except Exception as e:
        logger.error(f"Error buscando grabaciones por nombre '{search_term}': {e}")
        # Fallback a busqueda simple si falla la avanzada
        return _search_recordings_simple(search_term, user_id, team_ids, limit)


def _search_recordings_simple(search_term, user_id=None, team_ids=None, limit=10):
    """
    Busqueda simple de fallback si la busqueda avanzada falla.
    """
    try:
        query = """
            SELECT r.id, r.original_filename, r.filename, r.upload_date, 
                   r.user_id, r.team_id, r.duration
            FROM recordings r
            WHERE (
                LOWER(r.original_filename) LIKE LOWER(%s)
                OR LOWER(r.filename) LIKE LOWER(%s)
            )
        """
        contains = f"%{search_term}%"
        params = [contains, contains]
        
        if user_id:
            query += " AND r.user_id = %s"
            params.append(user_id)
        
        if team_ids:
            placeholders = ','.join(['%s'] * len(team_ids))
            query += f" AND (r.team_id IN ({placeholders}) OR r.team_id IS NULL)"
            params.extend(team_ids)
        
        query += " ORDER BY r.upload_date DESC LIMIT %s"
        params.append(limit)
        
        results = execute_query(query, tuple(params), fetch_all=True)
        return [dict(r) for r in results] if results else []
        
    except Exception as e:
        logger.error(f"Error en busqueda simple: {e}")
        return []


def get_all_recording_names(user_id=None, team_ids=None):
    """
    Obtiene todos los nombres de grabaciones accesibles para un usuario.
    Util para busqueda por nombre en RAG.
    
    Args:
        user_id (int, optional): Filtrar por usuario
        team_ids (list, optional): Filtrar por equipos
        
    Returns:
        list: Lista de diccionarios con id y nombre
    """
    try:
        query = """
            SELECT r.id, r.original_filename, r.filename, r.upload_date, r.team_id
            FROM recordings r
            WHERE 1=1
        """
        params = []
        
        if user_id:
            query += " AND r.user_id = %s"
            params.append(user_id)
        
        if team_ids:
            placeholders = ','.join(['%s'] * len(team_ids))
            query += f" AND (r.team_id IN ({placeholders}) OR r.team_id IS NULL)"
            params.extend(team_ids)
        
        query += " ORDER BY r.upload_date DESC"
        
        results = execute_query(query, tuple(params) if params else None, fetch_all=True)
        
        if results:
            return [dict(r) for r in results]
        return []
        
    except Exception as e:
        logger.error(f"Error obteniendo nombres de grabaciones: {e}")
        return []


def get_user_recordings(user_id, limit=100, offset=0, status=None):
    """
    Obtiene todas las grabaciones de un usuario
    
    Args:
        user_id (int): ID del usuario
        limit (int): Máximo de resultados
        offset (int): Desplazamiento para paginación
        status (str): Filtrar por estado (opcional)
        
    Returns:
        list: Lista de grabaciones
    """
    try:
        # Optimizado: usar LEFT JOIN en lugar de EXISTS subconsultas
        # transcriptions tiene relacion 1:1, summaries se agrupa en subconsulta
        base_query = """
            SELECT r.*,
                   tm.name as team_name,
                   (t.id IS NOT NULL) as has_transcription,
                   COALESCE(sc.has_summary, false) as has_summary
            FROM recordings r
            LEFT JOIN teams tm ON r.team_id = tm.id
            LEFT JOIN transcriptions t ON t.recording_id = r.id
            LEFT JOIN (
                SELECT recording_id, true as has_summary 
                FROM summaries 
                GROUP BY recording_id
            ) sc ON sc.recording_id = r.id
            WHERE r.user_id = %s
        """
        params = [user_id]
        if status:
            base_query += " AND r.status = %s"
            params.append(status)

        query = base_query + """
            ORDER BY r.upload_date DESC, r.id DESC
            LIMIT %s OFFSET %s
        """
        params.extend([limit, offset])

        results = execute_query(query, tuple(params), fetch_all=True)
        return [dict(r) for r in (results or [])]
        
    except Exception as e:
        logger.error(f"Error al obtener grabaciones del usuario {user_id}: {e}")
        return []


def get_all_recordings(limit=100, offset=0, status=None):
    """
    Obtiene todas las grabaciones del sistema (solo para Admin).
    
    El Admin puede ver TODAS las grabaciones sin restricciones.
    
    Args:
        limit (int): Maximo de resultados
        offset (int): Desplazamiento para paginacion
        status (str): Filtrar por estado (opcional)
        
    Returns:
        list: Lista de todas las grabaciones del sistema
    """
    try:
        # Optimizado: usar LEFT JOIN en lugar de EXISTS subconsultas
        base_query = """
            SELECT r.*,
                   COALESCE(tm.name, 'Personal') as team_name,
                   (t.id IS NOT NULL) as has_transcription,
                   COALESCE(sc.has_summary, false) as has_summary
            FROM recordings r
            LEFT JOIN teams tm ON r.team_id = tm.id
            LEFT JOIN transcriptions t ON t.recording_id = r.id
            LEFT JOIN (
                SELECT recording_id, true as has_summary 
                FROM summaries 
                GROUP BY recording_id
            ) sc ON sc.recording_id = r.id
            WHERE 1=1
        """
        params = []

        if status:
            base_query += " AND r.status = %s"
            params.append(status)
        
        query = base_query + """
            ORDER BY r.upload_date DESC, r.id DESC
            LIMIT %s OFFSET %s
        """
        params.extend([limit, offset])

        results = execute_query(query, tuple(params), fetch_all=True)
        return [dict(r) for r in (results or [])]
        
    except Exception as e:
        logger.error(f"Error al obtener todas las grabaciones: {e}")
        return []


def get_team_recordings(team_id, limit=100, offset=0, status=None):
    """
    Obtiene todas las grabaciones de un equipo especifico.
    
    Args:
        team_id (int): ID del equipo
        limit (int): Maximo de resultados
        offset (int): Desplazamiento para paginacion
        status (str): Filtrar por estado (opcional)
        
    Returns:
        list: Lista de grabaciones del equipo
    """
    try:
        # Optimizado: usar LEFT JOIN en lugar de EXISTS subconsultas
        base_query = """
            SELECT r.*,
                   tm.name as team_name,
                   (t.id IS NOT NULL) as has_transcription,
                   COALESCE(sc.has_summary, false) as has_summary
            FROM recordings r
            LEFT JOIN teams tm ON r.team_id = tm.id
            LEFT JOIN transcriptions t ON t.recording_id = r.id
            LEFT JOIN (
                SELECT recording_id, true as has_summary 
                FROM summaries 
                GROUP BY recording_id
            ) sc ON sc.recording_id = r.id
            WHERE r.team_id = %s
        """
        params = [team_id]

        if status:
            base_query += " AND r.status = %s"
            params.append(status)
        
        query = base_query + """
            ORDER BY r.upload_date DESC, r.id DESC
            LIMIT %s OFFSET %s
        """
        params.extend([limit, offset])

        results = execute_query(query, tuple(params), fetch_all=True)
        return [dict(r) for r in (results or [])]
        
    except Exception as e:
        logger.error(f"Error al obtener grabaciones del equipo {team_id}: {e}")
        return []


# ==================== UPDATE ====================

def update_recording_status(recording_id, status):
    """
    Actualiza el estado de una grabación
    
    Args:
        recording_id (int): ID de la grabación
        status (str): Nuevo estado
        
    Returns:
        bool: True si se actualizó correctamente
    """
    try:
        query = """
            UPDATE recordings 
            SET status = %s
            WHERE id = %s
        """
        rows = execute_query(query, (status, recording_id))
        
        if rows and rows > 0:
            logger.info(f"Grabación {recording_id} actualizada a estado: {status}")
            return True
        return False
        
    except Exception as e:
        logger.error(f"Error al actualizar estado de grabación {recording_id}: {e}")
        return False


def update_recording_name(recording_id, new_name):
    """
    Actualiza el nombre visible y lógico de una grabación.
    """
    try:
        query = """
            UPDATE recordings
            SET original_filename = %s,
                filename = %s
            WHERE id = %s
            RETURNING *
        """
        result = execute_query(query, (new_name, new_name, recording_id), fetch_one=True)
        return dict(result) if result else None
    except Exception as e:
        logger.error(f"Error al renombrar grabación {recording_id}: {e}")
        return None


def update_recording_duration(recording_id, duration):
    """
    Actualiza la duración de una grabación
    
    Args:
        recording_id (int): ID de la grabación
        duration (float): Duración en segundos
        
    Returns:
        bool: True si se actualizó correctamente
    """
    try:
        query = """
            UPDATE recordings 
            SET duration = %s
            WHERE id = %s
        """
        rows = execute_query(query, (duration, recording_id))
        return rows and rows > 0
        
    except Exception as e:
        logger.error(f"Error al actualizar duración de grabación {recording_id}: {e}")
        return False


def update_recording_team(recording_id, team_id):
    """
    Actualiza el equipo asociado a una grabación.

    Args:
        recording_id (int): ID de la grabación
        team_id (int|None): ID del equipo o None para personal

    Returns:
        bool: True si se actualizó correctamente
    """
    try:
        query = """
            UPDATE recordings
            SET team_id = %s
            WHERE id = %s
        """
        rows = execute_query(query, (team_id, recording_id))
        return rows and rows > 0
    except Exception as e:
        logger.error(f"Error al actualizar equipo de grabación {recording_id}: {e}")
        return False


# ==================== DELETE ====================

def delete_recording(recording_id):
    """
    Elimina una grabación de la base de datos
    NOTA: Esto también eliminará automáticamente (CASCADE):
    - transcriptions
    - summaries
    - pinecone_vectors
    
    Args:
        recording_id (int): ID de la grabación
        
    Returns:
        bool: True si se eliminó correctamente
    """
    try:
        query = "DELETE FROM recordings WHERE id = %s"
        rows = execute_query(query, (recording_id,))
        
        if rows and rows > 0:
            logger.info(f"Grabación {recording_id} eliminada de la base de datos")
            return True
        return False
        
    except Exception as e:
        logger.error(f"Error al eliminar grabación {recording_id}: {e}")
        return False


def delete_recording_file(file_path):
    """
    Elimina el archivo físico de una grabación
    
    Args:
        file_path (str): Ruta del archivo
        
    Returns:
        bool: True si se eliminó correctamente
    """
    try:
        if not file_path:
            return False

        if file_path.startswith("s3://"):
            deleted = delete_file_from_s3(file_path)
            if deleted:
                logger.info("Objeto eliminado de S3: %s", file_path)
            return deleted

        if os.path.exists(file_path):
            os.remove(file_path)
            logger.info(f"Archivo eliminado: {file_path}")
            return True
        return False
        
    except Exception as e:
        logger.error(f"Error al eliminar archivo {file_path}: {e}")
        return False


# ==================== UTILIDADES ====================

def count_user_recordings(user_id):
    """
    Cuenta el total de grabaciones de un usuario
    
    Args:
        user_id (int): ID del usuario
        
    Returns:
        int: Número de grabaciones
    """
    try:
        query = "SELECT COUNT(*) as count FROM recordings WHERE user_id = %s"
        result = execute_query(query, (user_id,), fetch_one=True)
        return result['count'] if result else 0
        
    except Exception as e:
        logger.error(f"Error al contar grabaciones del usuario {user_id}: {e}")
        return 0


def get_team_member_ids(supervisor_id):
    """
    Obtiene los IDs de todos los usuarios que son miembros de equipos supervisados por un usuario.
    
    Args:
        supervisor_id (int): ID del supervisor
        
    Returns:
        list: Lista de user_ids de los miembros de los equipos
    """
    try:
        # Obtener todos los equipos donde el usuario es supervisor
        query_teams = """
            SELECT id FROM teams 
            WHERE supervisor_id = %s AND status = TRUE
        """
        teams = execute_query(query_teams, (supervisor_id,), fetch_all=True)
        
        if not teams:
            return []
        
        team_ids = [team['id'] for team in teams]
        
        # Obtener todos los miembros de esos equipos (excluyendo al propio supervisor)
        placeholders = ','.join(['%s'] * len(team_ids))
        query_members = f"""
            SELECT DISTINCT user_id 
            FROM team_members 
            WHERE team_id IN ({placeholders})
            AND user_id != %s
        """
        params = tuple(team_ids) + (supervisor_id,)
        
        members = execute_query(query_members, params, fetch_all=True)
        
        return [member['user_id'] for member in members] if members else []
        
    except Exception as e:
        logger.error(f"Error al obtener miembros del equipo del supervisor {supervisor_id}: {e}")
        return []


def get_supervisor_team_recordings(supervisor_id, limit=100, offset=0, status=None):
    """
    Obtiene las grabaciones de un supervisor y todos los miembros de sus equipos.
    Incluye jerarquia de equipos: un supervisor de equipo padre puede ver
    grabaciones de todos los equipos hijos (herencia hacia abajo).
    
    Incluye:
    - Grabaciones de equipos que supervisa (directamente y equipos descendientes)
    - Sus propias grabaciones
    - Grabaciones de miembros de sus equipos
    - Grabaciones donde el supervisor es participante
    
    Args:
        supervisor_id (int): ID del supervisor
        limit (int): Maximo de resultados
        offset (int): Desplazamiento para paginacion
        status (str): Filtrar por estado (opcional)
        
    Returns:
        list: Lista de grabaciones
    """
    try:
        from team_service import get_all_supervised_team_ids_with_descendants
        
        # Obtener todos los equipos supervisados (incluyendo descendientes)
        supervised_team_ids = get_all_supervised_team_ids_with_descendants(supervisor_id)
        
        if not supervised_team_ids:
            # Si no supervisa equipos, solo ver sus propias grabaciones y donde participa
            return get_user_recordings(supervisor_id, limit, offset, status)
        
        # Construir placeholders para los team_ids
        team_placeholders = ','.join(['%s'] * len(supervised_team_ids))
        
        # Optimizado: usar LEFT JOIN en lugar de EXISTS subconsultas
        if status:
            query = f"""
                SELECT DISTINCT r.*, 
                       tm.name as team_name,
                       (t.id IS NOT NULL) as has_transcription,
                       COALESCE(sc.has_summary, false) as has_summary
                FROM recordings r
                LEFT JOIN teams tm ON r.team_id = tm.id
                LEFT JOIN transcriptions t ON t.recording_id = r.id
                LEFT JOIN (
                    SELECT recording_id, true as has_summary 
                    FROM summaries 
                    GROUP BY recording_id
                ) sc ON sc.recording_id = r.id
                LEFT JOIN recording_participants rp ON r.id = rp.recording_id AND rp.user_id = %s
                WHERE r.status = %s AND (
                    r.team_id IN ({team_placeholders})
                    OR r.user_id = %s
                    OR rp.user_id IS NOT NULL
                )
                ORDER BY r.upload_date DESC
                LIMIT %s OFFSET %s
            """
            params = tuple([supervisor_id, status] + supervised_team_ids + [supervisor_id] + [limit, offset])
        else:
            query = f"""
                SELECT DISTINCT r.*, 
                       tm.name as team_name,
                       (t.id IS NOT NULL) as has_transcription,
                       COALESCE(sc.has_summary, false) as has_summary
                FROM recordings r
                LEFT JOIN teams tm ON r.team_id = tm.id
                LEFT JOIN transcriptions t ON t.recording_id = r.id
                LEFT JOIN (
                    SELECT recording_id, true as has_summary 
                    FROM summaries 
                    GROUP BY recording_id
                ) sc ON sc.recording_id = r.id
                LEFT JOIN recording_participants rp ON r.id = rp.recording_id AND rp.user_id = %s
                WHERE (
                    r.team_id IN ({team_placeholders})
                    OR r.user_id = %s
                    OR rp.user_id IS NOT NULL
                )
                ORDER BY r.upload_date DESC
                LIMIT %s OFFSET %s
            """
            params = tuple([supervisor_id] + supervised_team_ids + [supervisor_id] + [limit, offset])
        
        results = execute_query(query, params, fetch_all=True)
        return [dict(r) for r in results] if results else []
        
    except Exception as e:
        logger.error(f"Error al obtener grabaciones del supervisor {supervisor_id}: {e}")
        return []


def count_supervisor_team_recordings(supervisor_id):
    """
    Cuenta el total de grabaciones del supervisor.
    Consistente con get_supervisor_team_recordings.
    
    Incluye:
    - Grabaciones asignadas a equipos que supervisa (directamente y equipos descendientes)
    - Sus propias grabaciones
    - Grabaciones donde el supervisor es participante
    
    NO incluye:
    - Grabaciones personales de otros miembros de sus equipos
    
    Args:
        supervisor_id (int): ID del supervisor
        
    Returns:
        int: Número total de grabaciones
    """
    try:
        from team_service import get_all_supervised_team_ids_with_descendants
        
        # Obtener todos los equipos supervisados (incluyendo descendientes)
        supervised_team_ids = get_all_supervised_team_ids_with_descendants(supervisor_id)
        
        if not supervised_team_ids:
            # Si no supervisa equipos, contar sus propias grabaciones y donde participa
            query = """
                SELECT COUNT(DISTINCT r.id) as count
                FROM recordings r
                LEFT JOIN recording_participants rp ON r.id = rp.recording_id AND rp.user_id = %s
                WHERE r.user_id = %s OR rp.user_id IS NOT NULL
            """
            result = execute_query(query, (supervisor_id, supervisor_id), fetch_one=True)
            return result['count'] if result else 0
        
        # Construir placeholders para los team_ids
        team_placeholders = ','.join(['%s'] * len(supervised_team_ids))
        
        query = f"""
            SELECT COUNT(DISTINCT r.id) as count
            FROM recordings r
            LEFT JOIN recording_participants rp ON r.id = rp.recording_id AND rp.user_id = %s
            WHERE (
                r.team_id IN ({team_placeholders})
                OR r.user_id = %s
                OR rp.user_id IS NOT NULL
            )
        """
        params = tuple([supervisor_id] + supervised_team_ids + [supervisor_id])
        result = execute_query(query, params, fetch_one=True)
        return result['count'] if result else 0
        
    except Exception as e:
        logger.error(f"Error al contar grabaciones del supervisor {supervisor_id}: {e}")
        return 0


def count_all_recordings():
    """
    Cuenta el total de grabaciones en el sistema (solo para Admin).
    
    El Admin puede ver TODAS las grabaciones sin restricciones.
    
    Returns:
        int: Numero total de grabaciones en el sistema
    """
    try:
        query = "SELECT COUNT(*) as count FROM recordings"
        result = execute_query(query, fetch_one=True)
        return result['count'] if result else 0
        
    except Exception as e:
        logger.error(f"Error al contar todas las grabaciones: {e}")
        return 0


def count_team_recordings(team_id):
    """
    Cuenta el número total de grabaciones de un equipo específico
    
    Args:
        team_id (int): ID del equipo
        
    Returns:
        int: Número total de grabaciones del equipo
    """
    try:
        query = "SELECT COUNT(*) as count FROM recordings WHERE team_id = %s"
        result = execute_query(query, (team_id,), fetch_one=True)
        return result['count'] if result else 0
    except Exception as e:
        logger.error(f"Error al contar grabaciones del equipo {team_id}: {e}")
        return 0


def get_personal_recordings(limit=100, offset=0, status=None, user_id=None):
    """
    Obtiene grabaciones personales (sin equipo asignado).
    
    Args:
        limit (int): Maximo de resultados
        offset (int): Desplazamiento para paginacion
        status (str): Filtrar por estado (opcional)
        user_id (int): ID del usuario para filtrar solo sus grabaciones personales (opcional)
                       Si se especifica, incluye grabaciones donde el usuario es propietario O participante
        
    Returns:
        list: Lista de grabaciones personales
    """
    try:
        # Optimizado: usar LEFT JOIN en lugar de EXISTS subconsultas
        base_query = """
            SELECT DISTINCT r.*,
                   'Personal' as team_name,
                   (t.id IS NOT NULL) as has_transcription,
                   COALESCE(sc.has_summary, false) as has_summary
            FROM recordings r
            LEFT JOIN transcriptions t ON t.recording_id = r.id
            LEFT JOIN (
                SELECT recording_id, true as has_summary 
                FROM summaries 
                GROUP BY recording_id
            ) sc ON sc.recording_id = r.id
            LEFT JOIN recording_participants rp ON r.id = rp.recording_id
            WHERE r.team_id IS NULL
        """
        params = []

        # Filtrar por usuario si se especifica (propietario O participante)
        if user_id is not None:
            base_query += " AND (r.user_id = %s OR rp.user_id = %s)"
            params.extend([user_id, user_id])

        if status:
            base_query += " AND r.status = %s"
            params.append(status)
        
        query = base_query + """
            ORDER BY r.upload_date DESC, r.id DESC
            LIMIT %s OFFSET %s
        """
        params.extend([limit, offset])

        results = execute_query(query, tuple(params), fetch_all=True)
        return [dict(r) for r in (results or [])]
        
    except Exception as e:
        logger.error(f"Error al obtener grabaciones personales: {e}")
        return []


def count_personal_recordings(user_id=None):
    """
    Cuenta el numero total de grabaciones personales (sin equipo asignado)
    
    Args:
        user_id (int): ID del usuario para filtrar solo sus grabaciones personales (opcional)
                       Si se especifica, cuenta grabaciones donde el usuario es propietario O participante
    
    Returns:
        int: Numero total de grabaciones personales
    """
    try:
        if user_id is not None:
            # Contar grabaciones donde el usuario es propietario O participante
            query = """
                SELECT COUNT(DISTINCT r.id) as count 
                FROM recordings r
                LEFT JOIN recording_participants rp ON r.id = rp.recording_id
                WHERE r.team_id IS NULL AND (r.user_id = %s OR rp.user_id = %s)
            """
            result = execute_query(query, (user_id, user_id), fetch_one=True)
        else:
            query = "SELECT COUNT(*) as count FROM recordings WHERE team_id IS NULL"
            result = execute_query(query, fetch_one=True)
        return result['count'] if result else 0
    except Exception as e:
        logger.error(f"Error al contar grabaciones personales: {e}")
        return 0


def user_has_access_to_recording(user_id, user_role, recording_id):
    """
    Verifica si un usuario tiene acceso a una grabación según su rol y membresía de equipo.
    
    REGLA ESPECIAL PARA EQUIPOS HIJOS:
    - Si la grabación está en un equipo hijo (equipo con parent_team_id), 
      solo el supervisor del equipo PADRE (teams.supervisor_id) puede acceder.
    - Los administradores (role=0) NO tienen acceso automático a grabaciones de equipos hijos.
    
    Args:
        user_id (int): ID del usuario
        user_role (int): Rol del usuario (0=Admin, 1=Supervisor, 2=Usuario)
        recording_id (int): ID de la grabación
        
    Returns:
        bool: True si tiene acceso, False si no
    """
    try:
        # Obtener la grabación con información del equipo
        recording = get_recording_by_id(recording_id)
        if not recording:
            return False
        
        recording_owner_id = recording.get('user_id')
        recording_team_id = recording.get('team_id')
        
        # Si es el propietario, tiene acceso
        if recording_owner_id == user_id:
            return True
        
        # Verificar si es participante de la grabación
        query_participant = """
            SELECT COUNT(*) as count 
            FROM recording_participants 
            WHERE recording_id = %s AND user_id = %s
        """
        result_participant = execute_query(query_participant, (recording_id, user_id), fetch_one=True)
        if result_participant and result_participant['count'] > 0:
            return True
        
        # Si la grabación pertenece a un equipo
        if recording_team_id:
            # Obtener información del equipo (incluyendo parent_team_id y supervisor_id)
            query_team = """
                SELECT t.id, t.parent_team_id, t.supervisor_id,
                       pt.supervisor_id as parent_supervisor_id
                FROM teams t
                LEFT JOIN teams pt ON t.parent_team_id = pt.id
                WHERE t.id = %s
            """
            team_info = execute_query(query_team, (recording_team_id,), fetch_one=True)
            
            if team_info:
                is_child_team = team_info.get('parent_team_id') is not None
                
                # REGLA ESPECIAL: Si es un equipo hijo, solo el supervisor del equipo padre tiene acceso
                if is_child_team:
                    parent_supervisor_id = team_info.get('parent_supervisor_id')
                    
                    # Solo el supervisor del equipo padre puede acceder
                    if parent_supervisor_id and user_id == parent_supervisor_id:
                        return True
                    
                    # El supervisor del equipo hijo (teams.supervisor_id) tambien tiene acceso
                    child_supervisor_id = team_info.get('supervisor_id')
                    if child_supervisor_id and user_id == child_supervisor_id:
                        return True
                    
                    # Verificar si el usuario es miembro del equipo hijo
                    query_member = """
                        SELECT COUNT(*) as count 
                        FROM team_members 
                        WHERE team_id = %s AND user_id = %s
                    """
                    result_member = execute_query(query_member, (recording_team_id, user_id), fetch_one=True)
                    if result_member and result_member['count'] > 0:
                        return True
                    
                    # Admin y otros NO tienen acceso automatico a grabaciones de equipos hijos
                    return False
                
                # Para equipos raiz (sin parent_team_id), aplicar logica normal
                else:
                    # Admin tiene acceso a grabaciones de equipos raiz
                    if user_role == 0:
                        return True
                    
                    # Verificar si es el supervisor del equipo
                    team_supervisor_id = team_info.get('supervisor_id')
                    if team_supervisor_id and user_id == team_supervisor_id:
                        return True
                    
                    # Verificar si es miembro del equipo
                    query_member = """
                        SELECT COUNT(*) as count 
                        FROM team_members 
                        WHERE team_id = %s AND user_id = %s
                    """
                    result_member = execute_query(query_member, (recording_team_id, user_id), fetch_one=True)
                    if result_member and result_member['count'] > 0:
                        return True
        
        # Grabaciones sin equipo (personales)
        else:
            # Admin tiene acceso a grabaciones personales
            if user_role == 0:
                return True
            
            # Supervisor: verificar si el propietario es miembro de su equipo
            if user_role == 1:
                member_ids = get_team_member_ids(user_id)
                return recording_owner_id in member_ids
        
        return False
        
    except Exception as e:
        logger.error(f"Error verificando acceso a grabación {recording_id}: {e}")
        return False


def get_recording_with_content(recording_id):
    """
    Obtiene una grabación con toda su información relacionada
    (transcripción y resumen)
    
    Args:
        recording_id (int): ID de la grabación
        
    Returns:
        dict: Grabación completa con transcripción y resumen
    """
    try:
        query = """
            SELECT 
                r.*,
                u.first_name, u.last_name, u.email,
                t.transcription_text, t.dialogues, t.language,
                s.summary, s.keywords
            FROM recordings r
            JOIN users u ON r.user_id = u.id
            LEFT JOIN transcriptions t ON r.id = t.recording_id
            LEFT JOIN summaries s ON r.id = s.recording_id
            WHERE r.id = %s
        """
        result = execute_query(query, (recording_id,), fetch_one=True)
        return dict(result) if result else None
        
    except Exception as e:
        logger.error(f"Error al obtener grabación completa {recording_id}: {e}")
        return None



# ==================== CONTENIDO RELACIONADO ====================

def get_transcription_by_recording(recording_id):
    """
    Obtiene la transcripción de una grabación
    
    Args:
        recording_id (int): ID de la grabación
        
    Returns:
        dict|None: Datos de la transcripción o None si no existe
    """
    try:
        query = """
            SELECT id, recording_id, transcription_text, dialogues, language, created_at
            FROM transcriptions
            WHERE recording_id = %s
        """
        result = execute_query(query, (recording_id,), fetch_one=True)
        
        if result:
            transcription_dict = dict(result)
            # Convertir datetime a string para JSON
            if 'created_at' in transcription_dict and transcription_dict['created_at']:
                transcription_dict['created_at'] = transcription_dict['created_at'].isoformat()
            return transcription_dict
        return None
        
    except Exception as e:
        logger.error(f"Error al obtener transcripción de recording {recording_id}: {e}")
        return None


def save_transcription_record(recording_id, transcription_text, dialogues, language):
    """
    Guarda o actualiza la transcripción asociada a una grabación.
    """
    try:
        query = """
            INSERT INTO transcriptions (recording_id, transcription_text, dialogues, language)
            VALUES (%s, %s, %s::jsonb, %s)
            ON CONFLICT (recording_id) DO UPDATE SET
                transcription_text = EXCLUDED.transcription_text,
                dialogues = EXCLUDED.dialogues,
                language = EXCLUDED.language,
                updated_at = NOW()
        """
        dialogues_json = json.dumps(dialogues or [])
        execute_query(query, (recording_id, transcription_text, dialogues_json, language))
        logger.info("Transcripción guardada para recording %s", recording_id)
        return True
    except Exception as exc:
        logger.error("Error al guardar transcripción %s: %s", recording_id, exc)
        return False


def save_summary_record(recording_id, summary, summary_type="baseline", keywords=None,
                        agent_id=None, provider=None, model_name=None, user_id=None):
    """
    Guarda un resumen asociado a una grabacion.
    Si ya existe un resumen para el mismo recording_id + agent_id/summary_type, lo actualiza.
    
    Args:
        recording_id (int): ID de la grabacion
        summary (str): Texto del resumen
        summary_type (str): Tipo de resumen ('baseline', 'agent', 'speechmatics')
        keywords (str): Palabras clave extraidas
        agent_id (int): ID del agente usado (opcional)
        provider (str): Proveedor del modelo (openai)
        model_name (str): Nombre del modelo usado
        user_id (int): ID del usuario que genero el resumen
    
    Returns:
        int|None: ID del resumen creado/actualizado o None si falla
    """
    try:
        # Si no se proporciona user_id, obtenerlo del recording
        if not user_id:
            recording = get_recording_by_id(recording_id)
            if recording:
                user_id = recording.get('user_id')
        
        # Buscar si ya existe un resumen para este recording + agent_id (o summary_type si no hay agent)
        if agent_id is not None:
            check_query = """
                SELECT id FROM summaries 
                WHERE recording_id = %s AND agent_id = %s
            """
            existing = execute_query(check_query, (recording_id, agent_id), fetch_one=True)
        else:
            # Para resumenes sin agent_id (speechmatics/baseline), buscar por summary_type
            check_query = """
                SELECT id FROM summaries 
                WHERE recording_id = %s AND agent_id IS NULL AND summary_type = %s
            """
            existing = execute_query(check_query, (recording_id, summary_type), fetch_one=True)
        
        if existing:
            # Actualizar resumen existente
            update_query = """
                UPDATE summaries SET
                    summary = %s,
                    keywords = %s,
                    summary_type = %s,
                    provider = %s,
                    model_name = %s,
                    created_at = NOW()
                WHERE id = %s
                RETURNING id
            """
            result = execute_query(
                update_query,
                (summary, keywords, summary_type, provider, model_name, existing['id']),
                fetch_one=True
            )
        else:
            # Insertar nuevo resumen
            insert_query = """
                INSERT INTO summaries (recording_id, user_id, summary, keywords, summary_type, agent_id, provider, model_name)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """
            result = execute_query(
                insert_query,
                (recording_id, user_id, summary, keywords, summary_type, agent_id, provider, model_name),
                fetch_one=True
            )
        
        if result:
            summary_id = result.get('id')
            logger.info("Resumen '%s' guardado para recording %s (ID: %s)", summary_type, recording_id, summary_id)
            return summary_id
        return None
    except Exception as exc:
        logger.error("Error al guardar resumen para recording %s: %s", recording_id, exc, exc_info=True)
        return None


def get_summaries_by_recording(recording_id):
    """
    Obtiene todos los resúmenes de una grabación
    
    Args:
        recording_id (int): ID de la grabación
        
    Returns:
        list: Lista de resúmenes con información del agente usado
    """
    try:
        query = """
            SELECT 
                s.*,
                a.name as agent_name,
                a.description as agent_description,
                a.user_id as agent_owner_id
            FROM summaries s
            LEFT JOIN agents a ON s.agent_id = a.id
            WHERE s.recording_id = %s
            ORDER BY s.created_at DESC
        """
        results = execute_query(query, (recording_id,), fetch_all=True)
        
        if results:
            summaries = []
            for row in results:
                summary_dict = dict(row)
                # Convertir datetime a string para JSON
                if 'created_at' in summary_dict and summary_dict['created_at']:
                    summary_dict['created_at'] = summary_dict['created_at'].isoformat()
                summaries.append(summary_dict)
            return summaries
        return []
        
    except Exception as e:
        logger.error(f"Error al obtener resúmenes de recording {recording_id}: {e}")
        return []


def get_summary_by_agent(recording_id, agent_id):
    """
    Obtiene un resumen específico de una grabación generado por un agente
    
    Args:
        recording_id (int): ID de la grabación
        agent_id (int): ID del agente usado
        
    Returns:
        dict|None: Resumen encontrado o None
    """
    try:
        query = """
            SELECT 
                s.*,
                a.name as agent_name,
                a.description as agent_description
            FROM summaries s
            LEFT JOIN agents a ON s.agent_id = a.id
            WHERE s.recording_id = %s AND s.agent_id = %s
        """
        result = execute_query(query, (recording_id, agent_id), fetch_one=True)
        
        if result:
            summary_dict = dict(result)
            # Convertir datetime a string para JSON
            if 'created_at' in summary_dict and summary_dict['created_at']:
                summary_dict['created_at'] = summary_dict['created_at'].isoformat()
            return summary_dict
        return None
        
    except Exception as e:
        logger.error(f"Error al obtener resumen de recording {recording_id} con agente {agent_id}: {e}")
        return None


def get_summaries_by_user(user_id, limit=50, offset=0):
    """
    Obtiene todos los resúmenes generados por un usuario
    
    Args:
        user_id (int): ID del usuario
        limit (int): Máximo de resultados
        offset (int): Desplazamiento para paginación
        
    Returns:
        list: Lista de resúmenes del usuario
    """
    try:
        query = """
            SELECT 
                s.*,
                r.original_filename,
                r.upload_date,
                a.name as agent_name,
                a.description as agent_description
            FROM summaries s
            JOIN recordings r ON s.recording_id = r.id
            LEFT JOIN agents a ON s.agent_id = a.id
            WHERE s.user_id = %s
            ORDER BY s.created_at DESC
            LIMIT %s OFFSET %s
        """
        results = execute_query(query, (user_id, limit, offset), fetch_all=True)
        
        if results:
            summaries = []
            for row in results:
                summary_dict = dict(row)
                # Convertir datetime a string para JSON
                for field in ('created_at', 'upload_date'):
                    if field in summary_dict and summary_dict[field]:
                        summary_dict[field] = summary_dict[field].isoformat()
                summaries.append(summary_dict)
            return summaries
        return []
        
    except Exception as e:
        logger.error(f"Error al obtener resúmenes del usuario {user_id}: {e}")
        return []


def summary_exists(recording_id, agent_id):
    """
    Verifica si ya existe un resumen para una combinación de recording + agent
    
    Args:
        recording_id (int): ID de la grabación
        agent_id (int): ID del agente
        
    Returns:
        bool: True si existe, False si no
    """
    try:
        query = """
            SELECT id FROM summaries 
            WHERE recording_id = %s AND agent_id = %s
        """
        result = execute_query(query, (recording_id, agent_id), fetch_one=True)
        return result is not None
        
    except Exception as e:
        logger.error(f"Error al verificar existencia de resumen: {e}")
        return False


def save_vector_reference(recording_id, vector_id, chunk_index=None, speaker=None, metadata=None):
    """
    Guarda o actualiza la referencia a un vector almacenado en Pinecone.
    Usa UPSERT para manejar re-indexaciones sin errores de duplicate key.
    """
    try:
        query = """
            INSERT INTO pinecone_vectors (recording_id, vector_id, chunk_index, speaker, metadata, indexed_at)
            VALUES (%s, %s, %s, %s, %s::jsonb, NOW())
            ON CONFLICT (vector_id) 
            DO UPDATE SET 
                recording_id = EXCLUDED.recording_id,
                chunk_index = EXCLUDED.chunk_index,
                speaker = EXCLUDED.speaker,
                metadata = EXCLUDED.metadata,
                indexed_at = NOW()
        """
        execute_query(
            query,
            (
                recording_id,
                vector_id,
                chunk_index,
                speaker,
                json.dumps(metadata or {}),
            ),
        )
        logger.debug("Vector %s registrado/actualizado para recording %s", vector_id, recording_id)
        return True
    except Exception as exc:
        logger.error("Error al persistir vector %s: %s", vector_id, exc)
        return False


