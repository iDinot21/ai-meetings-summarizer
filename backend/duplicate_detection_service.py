"""
Servicio para deteccion de reuniones duplicadas basado en similitud semantica.
Usa Pinecone para comparar transcripciones y determinar si una reunion ya existe.

Flujo de manejo de duplicados:
1. Cuando Speechmatics devuelve la transcripcion, se compara con transcripciones existentes
2. Si es duplicado y el agente es el mismo: devuelve el resumen existente
3. Si es duplicado y el agente es diferente: genera nuevo resumen con el nuevo agente
4. Fusiona participantes nuevos con los existentes
5. Elimina la grabacion duplicada (la nueva) de BD, Pinecone y S3
"""

import logging
import os
from typing import Dict, Any, Optional, List, Tuple
from vectorstore.pinecone_service import generar_embedding, buscar_similares
from recording_service import (
    get_recording_by_id, 
    get_transcription_by_recording,
    get_summaries_by_recording,
    get_summary_by_agent,
    save_summary_record,
    hard_delete_recording
)
from participants_service import get_recording_participants, add_recording_participants
from database import execute_query

logger = logging.getLogger(__name__)

# Umbral de similitud para considerar una reunion como duplicada
# Un score de 0.98+ indica muy alta probabilidad de ser la misma reunion
SIMILARITY_THRESHOLD_VERY_HIGH = 0.995  # Para 1 chunk, necesita score muy muy alto
SIMILARITY_THRESHOLD_HIGH = 0.98  # Para 2 chunks, necesita score muy alto
SIMILARITY_THRESHOLD_MEDIUM = 0.95  # Para 3+ chunks, puede ser un poco menor

# Cantidad de fragmentos similares requeridos para confirmar duplicado
MIN_SIMILAR_CHUNKS = 2  # Requiere al menos 2 chunks coincidentes para reducir falsos positivos
MIN_SIMILAR_CHUNKS_SINGLE = 1  # Con 1 solo chunk pero score muy alto tambien se considera duplicado


def calculate_text_hash(text: str) -> str:
    """
    Genera un hash simple del texto para comparacion rapida.
    """
    import hashlib
    # Normalizar: quitar espacios extra, convertir a minusculas
    normalized = ' '.join(text.lower().split())
    return hashlib.sha256(normalized.encode('utf-8')).hexdigest()


def find_duplicate_by_hash(
    transcription_text: str,
    exclude_recording_id: int = None
) -> Optional[Dict[str, Any]]:
    """
    Busca duplicados por hash exacto del texto en la base de datos.
    Esta busqueda es rapida y no depende de Pinecone.
    
    Args:
        transcription_text: Texto de la transcripcion a comparar
        exclude_recording_id: ID de grabacion a excluir de la busqueda
        
    Returns:
        Dict con info del duplicado o None si no existe
    """
    if not transcription_text or len(transcription_text.strip()) < 100:
        return None
    
    try:
        text_hash = calculate_text_hash(transcription_text)
        logger.info(f"[DUPLICATE_HASH] Buscando por hash: {text_hash[:16]}...")
        
        # Buscar transcripciones con el mismo hash
        query = """
            SELECT t.recording_id, t.transcription_text, t.dialogues,
                   r.original_filename, r.user_id, r.status
            FROM transcriptions t
            JOIN recordings r ON t.recording_id = r.id
            WHERE r.status = 'processed'
        """
        params = []
        
        if exclude_recording_id:
            query += " AND t.recording_id != %s"
            params.append(exclude_recording_id)
        
        results = execute_query(query, tuple(params) if params else None, fetch_all=True)
        
        if not results:
            logger.info("[DUPLICATE_HASH] No hay transcripciones procesadas para comparar")
            return None
        
        for row in results:
            existing_text = row.get('transcription_text', '')
            if not existing_text:
                continue
            
            existing_hash = calculate_text_hash(existing_text)
            
            if text_hash == existing_hash:
                logger.info(f"[DUPLICATE_HASH] DUPLICADO EXACTO encontrado: recording_id={row['recording_id']}")
                
                # Obtener info completa
                recording = get_recording_by_id(row['recording_id'])
                summaries = get_summaries_by_recording(row['recording_id'])
                
                participants = []
                try:
                    participants_result = get_recording_participants(row['recording_id'])
                    if participants_result.get('success'):
                        participants = participants_result.get('participants', [])
                except Exception:
                    pass
                
                return {
                    'is_duplicate': True,
                    'recording_id': row['recording_id'],
                    'similarity_score': 1.0,  # Hash exacto = 100% similar
                    'match_type': 'exact_hash',
                    'recording': recording,
                    'transcription': {
                        'transcription_text': existing_text,
                        'dialogues': row.get('dialogues', [])
                    },
                    'summaries': summaries or [],
                    'participants': participants
                }
        
        logger.info("[DUPLICATE_HASH] No se encontro duplicado por hash")
        return None
        
    except Exception as e:
        logger.error(f"[DUPLICATE_HASH] Error buscando duplicado por hash: {e}")
        return None


def find_duplicate_meeting(
    transcription_text: str,
    user_id: int = None,
    team_ids: List[int] = None,
    exclude_recording_id: int = None
) -> Optional[Dict[str, Any]]:
    """
    Busca si existe una reunion duplicada basandose en la transcripcion.
    
    Args:
        transcription_text: Texto de la transcripcion a comparar
        user_id: ID del usuario para filtrar busqueda (opcional)
        team_ids: Lista de IDs de equipos para filtrar (opcional)
        exclude_recording_id: ID de grabacion a excluir de la busqueda
        
    Returns:
        Dict con informacion del duplicado encontrado o None si no existe:
        {
            'is_duplicate': bool,
            'recording_id': int,
            'similarity_score': float,
            'recording': dict,
            'transcription': dict,
            'summaries': list,
            'participants': list
        }
    """
    text_length = len(transcription_text.strip()) if transcription_text else 0
    logger.info(f"[DUPLICATE_CHECK] Iniciando busqueda de duplicados, texto len={text_length}")
    
    if not transcription_text or text_length < 100:
        logger.warning(f"[DUPLICATE_CHECK] Transcripcion muy corta ({text_length} chars), saltando busqueda")
        return None
    
    try:
        # PASO 1: Buscar primero por hash exacto (mas rapido y confiable)
        # Esto detecta duplicados incluso si Pinecone aun no tiene los vectores
        hash_result = find_duplicate_by_hash(
            transcription_text=transcription_text,
            exclude_recording_id=exclude_recording_id
        )
        
        if hash_result:
            logger.info(f"[DUPLICATE_CHECK] Duplicado encontrado por HASH EXACTO: recording_id={hash_result['recording_id']}")
            return hash_result
        
        # PASO 2: Buscar por similitud semantica en Pinecone
        # Tomar los primeros 2000 caracteres como muestra representativa
        sample_text = transcription_text[:2000]
        logger.info(f"[DUPLICATE_CHECK] Buscando por similitud semantica en Pinecone...")
        logger.info(f"[DUPLICATE_CHECK] Muestra de texto: {sample_text[:150]}...")
        
        # Buscar transcripciones similares en Pinecone
        resultados = buscar_similares(
            query=sample_text,
            top_k=10,
            filtros=None,
            namespace='transcripciones',
            include_metadata=True
        )
        
        logger.info(f"[DUPLICATE_CHECK] Resultados de Pinecone: {len(resultados) if resultados else 0}")
        
        if not resultados:
            logger.info("[DUPLICATE_CHECK] No se encontraron resultados similares en Pinecone")
            return None
        
        # Analizar resultados para determinar si es duplicado
        # Agrupar por recording_id y contar coincidencias
        recording_scores = {}
        
        for resultado in resultados:
            score = resultado.get('score', 0)
            metadata = resultado.get('metadata', {})
            rec_id = metadata.get('recording_id')
            
            if not rec_id:
                continue
                
            # Convertir a entero si es string
            try:
                rec_id = int(rec_id)
            except (ValueError, TypeError):
                continue
            
            # Excluir la grabacion actual si se especifica
            if exclude_recording_id and rec_id == exclude_recording_id:
                continue
            
            if rec_id not in recording_scores:
                recording_scores[rec_id] = {
                    'scores': [],
                    'chunks_count': 0
                }
            
            recording_scores[rec_id]['scores'].append(score)
            recording_scores[rec_id]['chunks_count'] += 1
        
        # Encontrar el mejor candidato a duplicado
        best_match = None
        best_avg_score = 0
        best_max_score = 0
        
        logger.info(f"[DUPLICATE_CHECK] Analizando {len(recording_scores)} recordings candidatos")
        
        for rec_id, data in recording_scores.items():
            scores = data['scores']
            chunks = data['chunks_count']
            
            # Calcular score promedio y maximo
            avg_score = sum(scores) / len(scores) if scores else 0
            max_score = max(scores) if scores else 0
            
            logger.info(
                f"[DUPLICATE_CHECK] Recording {rec_id}: chunks={chunks}, "
                f"max_score={max_score:.4f}, avg_score={avg_score:.4f}"
            )
            
            # Logica de deteccion de duplicados:
            # - Si hay 1 chunk con score >= 0.995, es muy probable duplicado (audio casi identico)
            # - Si hay 2+ chunks con score maximo >= 0.98, es probable duplicado
            # - Si hay 3+ chunks con score promedio >= 0.95, es probable duplicado
            is_duplicate = False
            reason = ""
            
            if chunks >= MIN_SIMILAR_CHUNKS_SINGLE and max_score >= SIMILARITY_THRESHOLD_VERY_HIGH:
                is_duplicate = True
                reason = f"1+ chunk con score muy alto ({max_score:.4f} >= 0.995)"
            elif chunks >= MIN_SIMILAR_CHUNKS and max_score >= SIMILARITY_THRESHOLD_HIGH:
                is_duplicate = True
                reason = f"2+ chunks con score alto ({max_score:.4f} >= 0.98)"
            elif chunks >= 3 and avg_score >= SIMILARITY_THRESHOLD_MEDIUM:
                is_duplicate = True
                reason = f"3+ chunks con score promedio ({avg_score:.4f} >= 0.95)"
            
            if is_duplicate:
                logger.info(f"[DUPLICATE_CHECK] Recording {rec_id} ES DUPLICADO: {reason}")
                if max_score > best_max_score:
                    best_match = rec_id
                    best_avg_score = avg_score
                    best_max_score = max_score
            else:
                logger.info(f"[DUPLICATE_CHECK] Recording {rec_id} NO cumple criterios de duplicado")
        
        if not best_match:
            logger.info("[DUPLICATE_CHECK] No se encontro duplicado que cumpla los criterios")
            return None
        
        logger.info(f"[DUPLICATE_CHECK] Mejor candidato: recording_id={best_match}, score={best_max_score:.4f}")
        
        # Obtener informacion completa de la grabacion duplicada
        recording = get_recording_by_id(best_match)
        if not recording:
            return None
        
        transcription = get_transcription_by_recording(best_match)
        summaries = get_summaries_by_recording(best_match)
        
        # Obtener participantes
        participants = []
        try:
            participants_result = get_recording_participants(best_match)
            if participants_result.get('success'):
                participants = participants_result.get('participants', [])
        except Exception as e:
            logger.warning(f"Error obteniendo participantes: {e}")
        
        logger.info(
            f"Duplicado encontrado: recording_id={best_match}, "
            f"similarity={best_avg_score:.4f}, chunks={recording_scores[best_match]['chunks_count']}"
        )
        
        return {
            'is_duplicate': True,
            'recording_id': best_match,
            'similarity_score': best_avg_score,
            'recording': recording,
            'transcription': transcription,
            'summaries': summaries,
            'participants': participants
        }
        
    except Exception as e:
        logger.error(f"Error en busqueda de duplicados: {e}", exc_info=True)
        return None


def _normalize_agent_id(agent_id) -> Optional[int]:
    """
    Normaliza el agent_id a entero para comparacion consistente.
    """
    if agent_id is None:
        return None
    if agent_id == 'local':
        return None
    try:
        return int(agent_id)
    except (ValueError, TypeError):
        return None


def get_or_generate_summary_for_duplicate(
    duplicate_info: Dict[str, Any],
    agent_id = None
) -> Optional[Dict[str, Any]]:
    """
    Obtiene el resumen existente para un duplicado segun el agente seleccionado.
    
    Args:
        duplicate_info: Informacion del duplicado (de find_duplicate_meeting)
        agent_id: ID del agente seleccionado (None = resumen por defecto)
        
    Returns:
        Dict con el resumen encontrado o None si no existe para ese agente
    """
    if not duplicate_info or not duplicate_info.get('is_duplicate'):
        return None
    
    summaries = duplicate_info.get('summaries', [])
    
    if not summaries:
        return None
    
    # Normalizar el agent_id de busqueda
    normalized_search_id = _normalize_agent_id(agent_id)
    
    # Si se especifica un agente, buscar resumen de ese agente
    if normalized_search_id is not None:
        for summary in summaries:
            summary_agent_id = _normalize_agent_id(summary.get('agent_id'))
            if summary_agent_id == normalized_search_id:
                return summary
        return None
    
    # Si no hay agente especificado, buscar resumen baseline o speechmatics
    for summary in summaries:
        if summary.get('summary_type') in ('baseline', 'speechmatics'):
            return summary
    
    # Devolver el primer resumen disponible
    return summaries[0] if summaries else None


def merge_participants(
    recording_id: int,
    new_participants: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Fusiona nuevos participantes con los existentes sin eliminar ninguno.
    Solo agrega participantes que no existan ya en la grabacion.
    
    Args:
        recording_id: ID de la grabacion
        new_participants: Lista de nuevos participantes a agregar
        
    Returns:
        Dict con resultado de la operacion
    """
    try:
        # Obtener participantes actuales
        current_result = get_recording_participants(recording_id)
        current_participants = []
        if current_result.get('success'):
            current_participants = current_result.get('participants', [])
        
        # Crear set de IDs de usuarios actuales para comparacion rapida
        current_user_ids = set()
        current_names = set()
        
        for p in current_participants:
            if p.get('user_id'):
                current_user_ids.add(p['user_id'])
            if p.get('participant_name'):
                current_names.add(p['participant_name'].lower().strip())
        
        # Filtrar solo participantes nuevos
        participants_to_add = []
        
        for new_p in new_participants:
            user_id = new_p.get('user_id')
            name = new_p.get('participant_name', '')
            
            # Verificar si ya existe
            if user_id and user_id in current_user_ids:
                continue
            if name and name.lower().strip() in current_names:
                continue
            
            participants_to_add.append(new_p)
        
        if not participants_to_add:
            return {
                'success': True,
                'message': 'No new participants to add',
                'added_count': 0,
                'total_count': len(current_participants)
            }
        
        # Agregar nuevos participantes
        result = add_recording_participants(recording_id, participants_to_add)
        
        if result.get('success'):
            return {
                'success': True,
                'message': f'Added {len(participants_to_add)} new participants',
                'added_count': len(participants_to_add),
                'total_count': len(current_participants) + len(participants_to_add)
            }
        else:
            return result
            
    except Exception as e:
        logger.error(f"Error fusionando participantes: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e)
        }


def check_duplicate_by_hash(transcription_text: str) -> Optional[int]:
    """
    Verificacion rapida de duplicado exacto usando hash.
    
    Args:
        transcription_text: Texto de la transcripcion
        
    Returns:
        recording_id si existe duplicado exacto, None si no
    """
    try:
        text_hash = calculate_text_hash(transcription_text)
        
        # Buscar en la base de datos por hash de transcripcion
        query = """
            SELECT t.recording_id 
            FROM transcriptions t
            WHERE MD5(LOWER(REGEXP_REPLACE(t.transcription_text, '\\s+', ' ', 'g'))) = MD5(%s)
            LIMIT 1
        """
        
        # Normalizar el texto de la misma manera
        normalized = ' '.join(transcription_text.lower().split())
        result = execute_query(query, (normalized,), fetch_one=True)
        
        if result:
            return result['recording_id']
        return None
        
    except Exception as e:
        logger.warning(f"Error en verificacion de hash: {e}")
        return None


def format_duplicate_response(
    duplicate_info: Dict[str, Any],
    selected_summary: Dict[str, Any] = None,
    agent_id: int = None
) -> Dict[str, Any]:
    """
    Formatea la respuesta cuando se detecta un duplicado.
    
    Args:
        duplicate_info: Informacion del duplicado
        selected_summary: Resumen seleccionado segun el agente
        agent_id: ID del agente solicitado
        
    Returns:
        Dict formateado para respuesta API
    """
    recording = duplicate_info.get('recording', {})
    transcription = duplicate_info.get('transcription', {})
    
    response = {
        'success': True,
        'is_duplicate': True,
        'duplicate_recording_id': duplicate_info.get('recording_id'),
        'similarity_score': duplicate_info.get('similarity_score'),
        'transcription': transcription.get('transcription_text', ''),
        'dialogues': transcription.get('dialogues', []),
        'original_recording': {
            'id': recording.get('id'),
            'filename': recording.get('original_filename'),
            'upload_date': recording.get('upload_date'),
            'duration': recording.get('duration')
        },
        'participants': duplicate_info.get('participants', [])
    }
    
    # Agregar resumen segun el contexto
    if selected_summary:
        response['summary'] = selected_summary.get('summary', '')
        response['agent_summary'] = selected_summary.get('summary', '')
        response['agent_used'] = {
            'id': selected_summary.get('agent_id'),
            'name': selected_summary.get('agent_name', 'Unknown'),
            'provider': selected_summary.get('provider')
        }
        response['summary_exists_for_agent'] = True
    else:
        # No hay resumen para este agente, indicar que se debe generar
        response['summary_exists_for_agent'] = False
        response['needs_summary_generation'] = True
        
        # Incluir el speechmatics summary si existe como fallback
        summaries = duplicate_info.get('summaries', [])
        for s in summaries:
            if s.get('summary_type') == 'speechmatics':
                response['speechmatics_summary'] = {
                    'content': s.get('summary')
                }
                break
    
    return response


def handle_duplicate_recording(
    duplicate_info: Dict[str, Any],
    new_recording_id: int,
    agent_id: int = None,
    agent_config: Dict[str, Any] = None,
    participants_data: List[Dict[str, Any]] = None,
    openai_api_key: str = None,
    user_id: int = None,
    file_path: str = None
) -> Dict[str, Any]:
    """
    Maneja el procesamiento completo de una grabacion duplicada.
    
    Este flujo:
    1. Verifica si existe resumen con el agente seleccionado en la grabacion original
    2. Si existe, devuelve el resumen existente
    3. Si no existe, genera nuevo resumen con el agente y lo guarda en la grabacion original
    4. Fusiona participantes nuevos con los existentes en la grabacion original
    5. Elimina la grabacion duplicada (nueva) de BD, Pinecone y S3
    6. Elimina el archivo temporal si existe
    
    Args:
        duplicate_info: Informacion del duplicado (de find_duplicate_meeting)
        new_recording_id: ID de la grabacion nueva (duplicada) a eliminar
        agent_id: ID del agente seleccionado (None = resumen por defecto)
        agent_config: Configuracion del agente para generar resumen si es necesario
        participants_data: Lista de participantes nuevos a fusionar
        openai_api_key: API key de OpenAI para generar resumen
        user_id: ID del usuario que genera el resumen
        file_path: Ruta del archivo temporal a eliminar
        
    Returns:
        Dict con el resultado del procesamiento:
        {
            'success': bool,
            'is_duplicate': True,
            'original_recording_id': int,
            'summary_generated': bool (True si se genero nuevo resumen),
            'summary': str,
            'transcription': str,
            'dialogues': list,
            'participants_merged': int (cantidad de participantes nuevos agregados),
            'duplicate_deleted': bool
        }
    """
    if not duplicate_info or not duplicate_info.get('is_duplicate'):
        return {
            'success': False,
            'error': 'No duplicate info provided'
        }
    
    original_recording_id = duplicate_info.get('recording_id')
    original_transcription = duplicate_info.get('transcription', {})
    original_summaries = duplicate_info.get('summaries', [])
    
    result = {
        'success': True,
        'is_duplicate': True,
        'original_recording_id': original_recording_id,
        'summary_generated': False,
        'summary': '',
        'transcription': original_transcription.get('transcription_text', ''),
        'dialogues': original_transcription.get('dialogues', []),
        'participants_merged': 0,
        'duplicate_deleted': False,
        'all_summaries': original_summaries
    }
    
    try:
        # 1. Verificar si existe resumen con el agente seleccionado
        normalized_agent_id = _normalize_agent_id(agent_id)
        existing_summary = get_or_generate_summary_for_duplicate(duplicate_info, agent_id)
        
        if existing_summary:
            # El resumen ya existe para este agente
            logger.info(
                f"Resumen existente encontrado para recording {original_recording_id} "
                f"con agent_id={normalized_agent_id}"
            )
            result['summary'] = existing_summary.get('summary', '')
            result['summary_exists_for_agent'] = True
            result['agent_used'] = {
                'id': existing_summary.get('agent_id'),
                'name': existing_summary.get('agent_name', 'Default Summary'),
                'provider': existing_summary.get('provider')
            }
        else:
            # No existe resumen para este agente, generar uno nuevo
            if agent_config and openai_api_key:
                logger.info(
                    f"Generando nuevo resumen para recording {original_recording_id} "
                    f"con agent_id={normalized_agent_id}"
                )
                
                # Importar localmente para evitar dependencias circulares
                from summary_service import generar_resumen_con_agente
                from vector_pipeline import extract_keywords, index_summary_text
                
                # Generar resumen con el nuevo agente
                transcription_text = original_transcription.get('transcription_text', '')
                new_summary = generar_resumen_con_agente(
                    transcription=transcription_text,
                    agent_config=agent_config,
                    openai_api_key=openai_api_key
                )
                
                if new_summary and not new_summary.startswith('Error:'):
                    # Extraer keywords del nuevo resumen
                    keywords = extract_keywords(new_summary)
                    
                    # Guardar el nuevo resumen en la grabacion ORIGINAL
                    summary_id = save_summary_record(
                        recording_id=original_recording_id,
                        summary=new_summary,
                        summary_type='agent',
                        keywords=', '.join(keywords),
                        agent_id=normalized_agent_id,
                        provider=agent_config.get('provider'),
                        model_name=agent_config.get('model_name'),
                        user_id=user_id
                    )
                    
                    # Indexar el nuevo resumen en Pinecone
                    try:
                        original_recording = get_recording_by_id(original_recording_id)
                        if original_recording:
                            index_summary_text(
                                recording=original_recording,
                                summary_text=new_summary,
                                keywords=keywords,
                                summary_type='agent'
                            )
                    except Exception as idx_err:
                        logger.warning(f"Error indexando resumen: {idx_err}")
                    
                    result['summary'] = new_summary
                    result['summary_generated'] = True
                    result['summary_id'] = summary_id
                    result['agent_used'] = {
                        'id': normalized_agent_id,
                        'name': agent_config.get('name', 'Agent'),
                        'provider': agent_config.get('provider')
                    }
                    
                    logger.info(
                        f"Nuevo resumen generado y guardado con ID {summary_id} "
                        f"para recording {original_recording_id}"
                    )
                else:
                    logger.warning(f"Error generando resumen: {new_summary}")
                    result['summary_generation_error'] = new_summary
            else:
                # No hay agente configurado, usar resumen por defecto si existe
                result['summary_exists_for_agent'] = False
                result['needs_summary_generation'] = True
                
                # Buscar speechmatics summary como fallback
                for s in original_summaries:
                    if s.get('summary_type') == 'speechmatics':
                        result['summary'] = s.get('summary', '')
                        result['speechmatics_summary'] = {'content': s.get('summary')}
                        break
        
        # 2. Fusionar participantes nuevos con la grabacion original
        if participants_data:
            merge_result = merge_participants(original_recording_id, participants_data)
            result['participants_merged'] = merge_result.get('added_count', 0)
            if merge_result.get('added_count', 0) > 0:
                logger.info(
                    f"Agregados {merge_result['added_count']} nuevos participantes "
                    f"a recording {original_recording_id}"
                )
        
        # 3. Eliminar archivo temporal si existe
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
                logger.info(f"Archivo temporal eliminado: {file_path}")
            except Exception as del_err:
                logger.warning(f"No se pudo eliminar archivo temporal: {del_err}")
        
        # 4. Marcar la grabacion duplicada con status especial y guardar referencia al original
        # NO eliminar inmediatamente para que el frontend pueda detectar el duplicado via polling
        if new_recording_id and new_recording_id != original_recording_id:
            try:
                # Marcar el recording duplicado con status especial que incluye el ID original
                from recording_service import update_recording_status
                
                # Usar status con formato especial: 'duplicate:{original_id}'
                duplicate_status = f"duplicate:{original_recording_id}"
                update_recording_status(new_recording_id, duplicate_status)
                
                result['duplicate_status_set'] = True
                result['new_recording_marked_as_duplicate'] = True
                logger.info(
                    f"Grabacion {new_recording_id} marcada como duplicado de {original_recording_id}"
                )
            except Exception as mark_err:
                logger.warning(f"Error marcando grabacion como duplicado: {mark_err}")
        
        # Actualizar lista de resumenes despues de posible generacion
        if result['summary_generated']:
            result['all_summaries'] = get_summaries_by_recording(original_recording_id)
        
        return result
        
    except Exception as e:
        logger.error(f"Error en handle_duplicate_recording: {e}", exc_info=True)
        return {
            'success': False,
            'is_duplicate': True,
            'original_recording_id': original_recording_id,
            'error': str(e)
        }


def check_agent_summary_exists(recording_id: int, agent_id: int) -> bool:
    """
    Verifica si ya existe un resumen para una combinacion de recording + agent.
    
    Args:
        recording_id: ID de la grabacion
        agent_id: ID del agente
        
    Returns:
        bool: True si existe, False si no
    """
    normalized_agent_id = _normalize_agent_id(agent_id)
    
    if normalized_agent_id is None:
        # Buscar resumen por defecto (speechmatics o baseline)
        query = """
            SELECT id FROM summaries 
            WHERE recording_id = %s 
            AND (summary_type = 'speechmatics' OR summary_type = 'baseline')
            LIMIT 1
        """
        result = execute_query(query, (recording_id,), fetch_one=True)
    else:
        query = """
            SELECT id FROM summaries 
            WHERE recording_id = %s AND agent_id = %s
            LIMIT 1
        """
        result = execute_query(query, (recording_id, normalized_agent_id), fetch_one=True)
    
    return result is not None


def parse_duplicate_status(status: str) -> Optional[Dict[str, Any]]:
    """
    Parsea el status de un recording para detectar si es un duplicado.
    
    El status de duplicado tiene formato: 'duplicate:{original_recording_id}'
    
    Args:
        status: Status del recording
        
    Returns:
        Dict con informacion del duplicado o None si no es duplicado:
        {
            'is_duplicate': True,
            'original_recording_id': int
        }
    """
    if not status or not isinstance(status, str):
        return None
    
    if not status.startswith('duplicate:'):
        return None
    
    try:
        original_id = int(status.split(':')[1])
        return {
            'is_duplicate': True,
            'original_recording_id': original_id
        }
    except (IndexError, ValueError):
        return None


def cleanup_duplicate_recording(duplicate_recording_id: int) -> Dict[str, Any]:
    """
    Elimina un recording que fue marcado como duplicado.
    
    Esta funcion debe llamarse DESPUES de que el frontend haya procesado
    la respuesta de duplicado y cargado los datos del recording original.
    
    Args:
        duplicate_recording_id: ID del recording duplicado a eliminar
        
    Returns:
        Dict con resultado de la operacion
    """
    try:
        # Verificar que el recording esta marcado como duplicado
        recording = get_recording_by_id(duplicate_recording_id)
        if not recording:
            return {
                'success': False,
                'error': 'Recording not found'
            }
        
        status = recording.get('status', '')
        duplicate_info = parse_duplicate_status(status)
        
        if not duplicate_info:
            return {
                'success': False,
                'error': 'Recording is not marked as duplicate'
            }
        
        # Eliminar el recording duplicado
        delete_result = hard_delete_recording(duplicate_recording_id)
        
        if delete_result.get('success'):
            logger.info(
                f"Recording duplicado {duplicate_recording_id} eliminado. "
                f"Original: {duplicate_info['original_recording_id']}"
            )
            return {
                'success': True,
                'deleted_recording_id': duplicate_recording_id,
                'original_recording_id': duplicate_info['original_recording_id'],
                'deleted_items': delete_result.get('deleted_items', [])
            }
        else:
            return delete_result
            
    except Exception as e:
        logger.error(f"Error en cleanup_duplicate_recording: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e)
        }


def get_duplicate_info_for_recording(recording_id: int) -> Optional[Dict[str, Any]]:
    """
    Obtiene informacion completa de un duplicado si el recording esta marcado como tal.
    
    Args:
        recording_id: ID del recording a verificar
        
    Returns:
        Dict con informacion del duplicado incluyendo datos del original, o None
    """
    try:
        recording = get_recording_by_id(recording_id)
        if not recording:
            return None
        
        status = recording.get('status', '')
        duplicate_info = parse_duplicate_status(status)
        
        if not duplicate_info:
            return None
        
        original_recording_id = duplicate_info['original_recording_id']
        
        # Obtener informacion completa del recording original
        original_recording = get_recording_by_id(original_recording_id)
        if not original_recording:
            return duplicate_info
        
        original_transcription = get_transcription_by_recording(original_recording_id)
        original_summaries = get_summaries_by_recording(original_recording_id)
        
        # Obtener participantes del original
        participants = []
        try:
            participants_result = get_recording_participants(original_recording_id)
            if participants_result.get('success'):
                participants = participants_result.get('participants', [])
        except Exception as e:
            logger.warning(f"Error obteniendo participantes: {e}")
        
        return {
            'is_duplicate': True,
            'original_recording_id': original_recording_id,
            'original_recording': original_recording,
            'transcription': original_transcription,
            'summaries': original_summaries,
            'participants': participants
        }
        
    except Exception as e:
        logger.error(f"Error en get_duplicate_info_for_recording: {e}", exc_info=True)
        return None

