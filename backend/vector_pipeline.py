"""
Integración de Pinecone con el flujo principal de grabaciones.
Pipeline de chunking avanzado para maximizar la recuperación de información
en búsquedas vectoriales.
"""

from __future__ import annotations

import logging
import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from vectorstore import almacenar_transcripcion
from vectorstore.config import (
    DEFAULT_NAMESPACE,
    CHUNK_SIZE,
    NAMESPACES,
    # Advanced chunking config
    DEFAULT_CHUNKING_STRATEGY,
    MULTI_SCALE_SIZES,
    PARENT_CHUNK_SIZE,
    CHILD_CHUNK_SIZE,
    CHILD_CHUNK_OVERLAP,
    DIALOGUE_WINDOW_SIZE,
    DIALOGUE_STEP_SIZE,
    SENTENCE_OVERLAP_COUNT,
    MIN_SENTENCE_CHUNK_SIZE,
    MIN_CHUNK_QUALITY,
    MIN_CHUNK_WORDS,
)
from vectorstore.advanced_chunking import (
    sentence_aware_chunking,
    multi_scale_chunking,
    hierarchical_chunking,
    contextual_window_chunking,
    filter_low_quality_chunks,
)
from recording_service import save_vector_reference

logger = logging.getLogger(__name__)


def _clean_metadata(metadata: Dict[str, Any]) -> Dict[str, Any]:
    """
    Limpia el diccionario de metadata eliminando valores None.
    Pinecone no acepta valores null en metadata.
    """
    return {k: v for k, v in metadata.items() if v is not None}


def _ensure_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            pass
    return datetime.utcnow()


def extract_keywords(text: Optional[str], max_keywords: int = 8) -> List[str]:
    """
    Heurística simple para extraer palabras clave de un texto.
    """
    if not text:
        return []

    tokens = []
    current = []
    for char in text.lower():
        if char.isalnum() or char in ("-", "_"):
            current.append(char)
        else:
            if current:
                tokens.append("".join(current))
                current = []
    if current:
        tokens.append("".join(current))

    stopwords = {
        "de",
        "la",
        "el",
        "los",
        "las",
        "y",
        "en",
        "the",
        "to",
        "a",
        "of",
        "que",
        "se",
        "del",
        "para",
    }

    freq: Dict[str, int] = {}
    for token in tokens:
        if len(token) < 4 or token in stopwords:
            continue
        freq[token] = freq.get(token, 0) + 1

    sorted_tokens = sorted(freq.items(), key=lambda item: item[1], reverse=True)
    return [token for token, _ in sorted_tokens[:max_keywords]]


def _get_speaker_mapping(recording_id: int) -> Dict[str, str]:
    """
    Obtiene el mapeo de speaker labels a nombres de participantes.
    """
    try:
        from participants_service import get_speaker_mapping
        return get_speaker_mapping(recording_id) or {}
    except Exception as e:
        logger.warning(f"No se pudo obtener speaker mapping: {e}")
        return {}


def _get_participants_info(recording_id: int) -> List[Dict[str, Any]]:
    """
    Obtiene informacion de participantes de una grabacion.
    """
    try:
        from participants_service import get_recording_participants
        result = get_recording_participants(recording_id)
        if result.get('success'):
            return result.get('participants', [])
        return []
    except Exception as e:
        logger.warning(f"No se pudo obtener participantes: {e}")
        return []


def index_summary_text(
    recording: Dict[str, Any],
    summary_text: str,
    keywords: Optional[List[str]] = None,
    summary_type: Optional[str] = None,
    provider: Optional[str] = None,
    model_name: Optional[str] = None,
) -> None:
    """Indexa un resumen completo en la VDB con metadata enriquecida."""
    if not recording or not summary_text:
        return

    owner_id = recording.get("user_id")
    recording_id = recording.get("id")
    if not recording_id:
        logger.warning("No se pudo indexar resumen: recording_id faltante")
        return

    namespace = NAMESPACES.get("resumenes", DEFAULT_NAMESPACE)
    vector_id = f"rec_{recording_id}_summary_{summary_type or 'default'}"
    upload_ts = _ensure_datetime(recording.get("upload_date"))
    recording_team_id = recording.get("team_id")
    original_filename = recording.get("original_filename", "")
    filename = recording.get("filename", "")

    # Guardar solo el team_id de la grabacion (si existe)
    team_ids_str = [str(recording_team_id)] if recording_team_id else []
    
    # Obtener participantes para enriquecer metadata
    participants = _get_participants_info(recording_id)
    participant_names = []
    for p in participants:
        # get_recording_participants returns 'name' field for all participants
        if p.get('name'):
            participant_names.append(p['name'])

    metadata = {
        "id": vector_id,
        "user_id": owner_id,
        "recording_id": recording_id,
        "datetime": upload_ts.isoformat(),
        "fecha": upload_ts.strftime("%Y-%m-%d %H:%M"),  # Formato legible para RAG
        "keywords": keywords or [],
        "summary_type": summary_type or "unknown",
        "provider": provider,
        "model_name": model_name,
        "text": summary_text[:3000],
        "team_ids": team_ids_str,
        "recording_title": original_filename or filename,
        "participant_names": participant_names[:10],
        "content_type": "summary",
    }

    try:
        clean_metadata = _clean_metadata(metadata)
        stored_vector_id = almacenar_transcripcion(
            id_audio=vector_id,
            transcripcion=summary_text,
            metadata=clean_metadata,
            namespace=namespace,
            vector_id=vector_id,
        )
        if stored_vector_id:
            save_vector_reference(
                recording_id=recording_id,
                vector_id=stored_vector_id,
                chunk_index=None,
                speaker="summary",
                metadata=metadata,
            )
    except Exception as exc:
        logger.error("No se pudo indexar el resumen de la grabacion %s: %s", recording_id, exc, exc_info=True)


def reindex_recording_with_updated_speakers(recording_id: int) -> Dict[str, Any]:
    """
    Reindexa una grabacion cuando se actualizan los mappings de speakers.
    Esto asegura que la VDB tenga la informacion actualizada de nombres.
    
    Args:
        recording_id: ID de la grabacion a reindexar
        
    Returns:
        Dict con success y mensaje
    """
    try:
        from recording_service import get_recording_by_id, get_transcription_by_recording
        from vectorstore.pinecone_service import eliminar_por_filtro
        
        logger.info(f"Reindexando grabacion {recording_id} con speakers actualizados")
        
        # Obtener datos de la grabacion
        recording = get_recording_by_id(recording_id)
        if not recording:
            return {"success": False, "error": "Recording not found"}
        
        # Obtener transcripcion
        transcription = get_transcription_by_recording(recording_id)
        if not transcription:
            return {"success": False, "error": "Transcription not found"}
        
        # Parsear dialogues si es string
        dialogues = transcription.get('dialogues', [])
        if isinstance(dialogues, str):
            try:
                dialogues = json.loads(dialogues)
            except:
                dialogues = []
        
        transcription_text = transcription.get('transcription_text', '')
        language = transcription.get('language')
        
        # Eliminar vectores antiguos de esta grabacion
        try:
            eliminar_por_filtro(
                filtros={"recording_id": recording_id},
                namespace=DEFAULT_NAMESPACE
            )
            logger.info(f"Vectores antiguos eliminados para grabacion {recording_id}")
        except Exception as e:
            logger.warning(f"Error eliminando vectores antiguos: {e}")
        
        # Obtener un resumen existente para usar como snippet
        from recording_service import get_summaries_by_recording
        summaries = get_summaries_by_recording(recording_id)
        summary_snippet = None
        if summaries:
            summary_snippet = summaries[0].get('summary', '')[:500]
        
        # Reindexar con chunking avanzado
        result = index_recording_chunks_advanced(
            recording=recording,
            dialogues=dialogues,
            transcription_text=transcription_text,
            summary_snippet=summary_snippet,
            language=language
        )
        
        if result.get('success'):
            logger.info(f"Grabacion {recording_id} reindexada exitosamente con {result.get('chunks_indexed')} chunks")
            return {"success": True, "message": f"Recording {recording_id} reindexed successfully", "chunks_indexed": result.get('chunks_indexed')}
        else:
            return {"success": False, "error": result.get('error', 'Unknown error')}
        
    except Exception as e:
        logger.error(f"Error reindexando grabacion {recording_id}: {e}")
        return {"success": False, "error": str(e)}


def update_recording_metadata_in_vectors(
    recording_id: int,
    metadata_updates: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Actualiza metadata especifica en los vectores de una grabacion
    sin necesidad de regenerar embeddings.
    
    Util para actualizar:
    - team_ids cuando se cambia el equipo
    - participant_names cuando se agregan participantes
    - speaker_names cuando se mapean speakers
    
    Args:
        recording_id: ID de la grabacion
        metadata_updates: Dict con campos a actualizar
        
    Returns:
        Dict con success y mensaje
    """
    try:
        from vectorstore.pinecone_service import _get_pinecone_index
        from vectorstore.config import DEFAULT_NAMESPACE
        
        idx = _get_pinecone_index()
        
        # Buscar todos los vectores de esta grabacion
        # Usamos un fetch por patron de IDs
        vector_ids = []
        for i in range(100):  # Max 100 chunks
            vector_ids.append(f"rec_{recording_id}_chunk_{i}")
        
        # Intentar actualizar (Pinecone permite update de metadata)
        # Nota: Esto requiere conocer los IDs exactos
        updated_count = 0
        
        for vid in vector_ids:
            try:
                # Pinecone update requiere valores y metadata
                # Solo actualizamos si el vector existe
                idx.update(
                    id=vid,
                    set_metadata=_clean_metadata(metadata_updates),
                    namespace=DEFAULT_NAMESPACE
                )
                updated_count += 1
            except Exception:
                # Vector no existe, continuar
                pass
        
        logger.info(f"Actualizados {updated_count} vectores para grabacion {recording_id}")
        return {"success": True, "updated_count": updated_count}
        
    except Exception as e:
        logger.error(f"Error actualizando metadata de vectores: {e}")
        return {"success": False, "error": str(e)}


# ═══════════════════════════════════════════════════════════════════════════════
# CHUNKING AVANZADO - FUNCIONES DE INTEGRACIÓN
# ═══════════════════════════════════════════════════════════════════════════════

def _apply_advanced_chunking(
    text: str,
    dialogues: Optional[List[Dict[str, Any]]] = None,
    speaker_mapping: Optional[Dict[str, str]] = None,
    strategy: Optional[str] = None,
    summary_snippet: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Aplica estrategias de chunking avanzado al texto o diálogos.
    
    Estrategias disponibles:
    - 'sentence_aware': Respeta límites de oraciones (nunca corta ideas)
    - 'multi_scale': Múltiples granularidades (micro, standard, macro)
    - 'hierarchical': Estructura padre-hijo para contexto expandible
    - 'dialogue_window': Ventana deslizante para conversaciones
    - 'combined': Combina sentence_aware + multi_scale (recomendado)
    
    Args:
        text: Texto plano de la transcripción
        dialogues: Lista de diálogos estructurados (opcional)
        speaker_mapping: Mapeo de speakers a nombres reales
        strategy: Estrategia a usar (default: config.DEFAULT_CHUNKING_STRATEGY)
        summary_snippet: Resumen para incluir en metadata
        
    Returns:
        Lista de chunks procesados con metadata enriquecida
    """
    strategy = strategy or DEFAULT_CHUNKING_STRATEGY
    speaker_mapping = speaker_mapping or {}
    
    logger.info(f"Aplicando estrategia de chunking: {strategy}")
    
    # Pre-procesar texto: reemplazar labels de speakers con nombres reales
    processed_text = text
    if speaker_mapping and text:
        import re
        for label, name in speaker_mapping.items():
            # Reemplazar patrones como [S1]: o S1: o Speaker S1:
            patterns = [
                rf'\[{re.escape(label)}\]:',  # [S1]:
                rf'(?<!\w){re.escape(label)}:',  # S1: (no precedido de letra)
                rf'Speaker {re.escape(label)}:',  # Speaker S1:
            ]
            for pattern in patterns:
                processed_text = re.sub(pattern, f'[{name}]:', processed_text)
        logger.debug(f"Texto procesado con speaker_mapping: {len(speaker_mapping)} speakers reemplazados")
    
    chunks = []
    
    try:
        if strategy == 'sentence_aware':
            # Chunking que respeta oraciones completas
            chunks = sentence_aware_chunking(
                text=processed_text,
                max_chunk_size=CHUNK_SIZE,
                min_chunk_size=MIN_SENTENCE_CHUNK_SIZE,
                overlap_sentences=SENTENCE_OVERLAP_COUNT
            )
            
        elif strategy == 'multi_scale':
            # Multiples granularidades para diferentes tipos de queries
            chunks = multi_scale_chunking(
                text=processed_text,
                scales=MULTI_SCALE_SIZES
            )
            
        elif strategy == 'hierarchical':
            # Estructura padre-hijo para contexto expandible
            parents, children = hierarchical_chunking(
                text=processed_text,
                parent_size=PARENT_CHUNK_SIZE,
                child_size=CHILD_CHUNK_SIZE,
                child_overlap=CHILD_CHUNK_OVERLAP
            )
            # Combinar padres e hijos, marcando la relación
            chunks = parents + children
            
        elif strategy == 'dialogue_window' and dialogues:
            # Para conversaciones: ventana deslizante con contexto
            formatted_dialogues = []
            for d in dialogues:
                speaker = d.get('speaker', 'Unknown')
                speaker_name = speaker_mapping.get(speaker, f"Speaker {speaker}")
                formatted_dialogues.append({
                    'speaker': speaker_name,
                    'text': d.get('text', ''),
                    'timestamp': d.get('start_time', '')
                })
            
            chunks = contextual_window_chunking(
                dialogues=formatted_dialogues,
                window_size=DIALOGUE_WINDOW_SIZE,
                step_size=DIALOGUE_STEP_SIZE,
                include_summary=True
            )
            
        elif strategy == 'combined':
            # Estrategia combinada: sentence_aware + chunks macro
            base_chunks = sentence_aware_chunking(
                text=processed_text,
                max_chunk_size=CHUNK_SIZE,
                min_chunk_size=MIN_SENTENCE_CHUNK_SIZE,
                overlap_sentences=SENTENCE_OVERLAP_COUNT
            )
            
            # Agregar chunks macro para contexto amplio
            macro_chunks = sentence_aware_chunking(
                text=processed_text,
                max_chunk_size=MULTI_SCALE_SIZES.get('macro', 4000),
                min_chunk_size=500,
                overlap_sentences=3
            )
            for c in macro_chunks:
                c['level'] = 'macro'
            
            chunks = base_chunks + macro_chunks
            
        else:
            # Default: usar sentence_aware
            chunks = sentence_aware_chunking(
                text=processed_text,
                max_chunk_size=CHUNK_SIZE,
                min_chunk_size=MIN_SENTENCE_CHUNK_SIZE,
                overlap_sentences=SENTENCE_OVERLAP_COUNT
            )
        
        # Filtrar chunks de baja calidad
        if chunks:
            original_count = len(chunks)
            chunks = filter_low_quality_chunks(
                chunks,
                min_quality=MIN_CHUNK_QUALITY,
                min_words=MIN_CHUNK_WORDS
            )
            logger.info(f"Chunks después de filtrar calidad: {original_count} → {len(chunks)}")
        
        # Enriquecer cada chunk con metadata adicional
        for i, chunk in enumerate(chunks):
            chunk['strategy'] = strategy
            chunk['summary_snippet'] = (summary_snippet or "")[:500]
            if 'index' not in chunk:
                chunk['index'] = i
                
    except Exception as e:
        logger.error(f"Error en chunking avanzado ({strategy}): {e}")
        # Fallback a chunking simple
        chunks = [{'text': processed_text[:CHUNK_SIZE], 'index': 0, 'strategy': 'fallback'}]
    
    return chunks


def index_recording_chunks_advanced(
    recording: Dict[str, Any],
    dialogues: List[Dict[str, Any]],
    transcription_text: str,
    summary_snippet: Optional[str],
    keywords: Optional[List[str]] = None,
    language: Optional[str] = None,
    chunking_strategy: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Versión avanzada de indexación que usa estrategias de chunking mejoradas.
    
    Esta función reemplaza/complementa index_recording_chunks con capacidades
    de chunking más sofisticadas para mejorar la recuperación de información.
    
    Args:
        recording: Datos de la grabación
        dialogues: Lista de diálogos
        transcription_text: Texto completo de transcripción
        summary_snippet: Resumen para contexto
        keywords: Palabras clave
        language: Idioma detectado
        chunking_strategy: Estrategia a usar (default: config)
        
    Returns:
        Dict con success, chunks_indexed, strategy_used
    """
    if not recording:
        logger.warning("Se intento indexar una grabacion inexistente")
        return {"success": False, "error": "Recording is None"}

    strategy = chunking_strategy or DEFAULT_CHUNKING_STRATEGY
    owner_id = recording.get("user_id")
    recording_id = recording.get("id")
    upload_ts = _ensure_datetime(recording.get("upload_date"))
    recording_team_id = recording.get("team_id")
    
    logger.info(
        f"[INDEXACION] Iniciando indexacion avanzada: recording_id={recording_id}, "
        f"strategy={strategy}, text_len={len(transcription_text) if transcription_text else 0}"
    )
    original_filename = recording.get("original_filename", "")
    filename = recording.get("filename", "")

    team_ids_str = [str(recording_team_id)] if recording_team_id else []

    # Obtener información enriquecida
    speaker_mapping = _get_speaker_mapping(recording_id) if recording_id else {}
    participants = _get_participants_info(recording_id) if recording_id else []
    
    participant_names = []
    for p in participants:
        # get_recording_participants returns 'name' field for all participants
        if p.get('name'):
            participant_names.append(p['name'])
    
    base_keywords = keywords or extract_keywords(summary_snippet or transcription_text)
    if participant_names:
        base_keywords = list(set(base_keywords + [n.lower() for n in participant_names[:5]]))

    # Construir texto completo si tenemos diálogos
    full_text = transcription_text
    if dialogues and not full_text:
        full_text = "\n".join([
            f"[{speaker_mapping.get(d.get('speaker'), d.get('speaker', 'Unknown'))}]: {d.get('text', '')}"
            for d in dialogues
        ])

    # Aplicar chunking avanzado (siempre pasar dialogues y speaker_mapping para contexto)
    chunks = _apply_advanced_chunking(
        text=full_text,
        dialogues=dialogues if dialogues else None,
        speaker_mapping=speaker_mapping if speaker_mapping else None,
        strategy=strategy,
        summary_snippet=summary_snippet
    )

    if not chunks:
        logger.warning(f"No se generaron chunks para grabación {recording_id}")
        return {"success": False, "error": "No chunks generated"}

    logger.info(f"Indexando {len(chunks)} chunks ({strategy}) para grabación {recording_id}")
    
    indexed_count = 0
    errors = []

    for idx, chunk in enumerate(chunks):
        # Determinar el ID del vector según el tipo de chunk
        chunk_level = chunk.get('level', 'standard')
        if chunk_level == 'parent':
            vector_id = f"rec_{recording_id}_parent_{idx}"
        elif chunk_level == 'child':
            vector_id = f"rec_{recording_id}_child_{chunk.get('parent_index', 0)}_{idx}"
        elif chunk_level == 'macro':
            vector_id = f"rec_{recording_id}_macro_{idx}"
        elif chunk_level == 'micro':
            vector_id = f"rec_{recording_id}_micro_{idx}"
        else:
            vector_id = f"rec_{recording_id}_chunk_{idx}"
        
        # Metadata enriquecida
        metadata = {
            # Identificadores
            "id": vector_id,
            "user_id": owner_id,
            "recording_id": recording_id,
            "chunk_index": idx,
            
            # Temporal
            "datetime": upload_ts.isoformat(),
            "fecha": upload_ts.strftime("%Y-%m-%d %H:%M"),  # Formato legible para RAG
            
            # Contenido principal
            "text": chunk.get("text", "")[:2000],
            "summary_snippet": chunk.get("summary_snippet", "")[:500],
            
            # Contexto de chunking avanzado
            "chunk_level": chunk_level,
            "chunking_strategy": strategy,
            "sentence_count": chunk.get("sentence_count", 0),
            "word_count": chunk.get("word_count", 0) or len(chunk.get("text", "").split()),
            
            # Para chunks jerárquicos
            "parent_id": chunk.get("parent_id"),
            "has_children": chunk.get("child_count", 0) > 0,
            
            # Contexto conversacional (nombres alineados para RAG)
            "context_summary": chunk.get("context_summary", ""),
            "context_before": chunk.get("context_summary", ""),  # Alias para RAG
            "has_previous": chunk.get("has_previous", False),
            "has_next": chunk.get("has_next", False),
            "has_continuation": chunk.get("has_next", False),  # Alias para RAG
            "speakers": chunk.get("speakers", []),
            "speaker_names": json.dumps(speaker_mapping) if speaker_mapping else "{}",  # Mapeo de labels a nombres
            
            # Participantes
            "participant_names": participant_names[:10],
            
            # Metadata de grabación
            "recording_title": original_filename or filename,
            "keywords": base_keywords,
            "team_ids": team_ids_str,
            "language": language or recording.get("mimetype", "unknown"),
            
            # Quality metrics
            "quality_score": chunk.get("quality_metrics", {}).get("quality_score", 0),
        }

        try:
            clean_metadata = _clean_metadata(metadata)
            stored_vector_id = almacenar_transcripcion(
                id_audio=vector_id,
                transcripcion=chunk.get("text", ""),
                metadata=clean_metadata,
                namespace=DEFAULT_NAMESPACE,
                vector_id=vector_id,
            )
            if stored_vector_id:
                save_vector_reference(
                    recording_id=recording_id,
                    vector_id=stored_vector_id,
                    chunk_index=idx,
                    speaker=chunk.get("speakers", ["Unknown"])[0] if chunk.get("speakers") else "Unknown",
                    metadata=metadata,
                )
                indexed_count += 1
        except Exception as exc:
            error_msg = f"Error indexando chunk {idx}: {exc}"
            logger.error(error_msg, exc_info=True)
            errors.append(error_msg)

    result = {
        "success": indexed_count > 0,
        "chunks_indexed": indexed_count,
        "total_chunks": len(chunks),
        "strategy_used": strategy,
        "errors": errors if errors else None
    }
    
    logger.info(f"Indexación completada: {indexed_count}/{len(chunks)} chunks ({strategy})")
    return result


def get_available_chunking_strategies() -> Dict[str, Any]:
    """
    Retorna información sobre las estrategias de chunking disponibles.
    
    Returns:
        Dict con estrategias disponibles y sus descripciones
    """
    return {
        "strategies": {
            "sentence_aware": {
                "name": "Sentence-Aware",
                "description": "Respeta límites de oraciones. Nunca corta ideas a la mitad.",
                "best_for": "Textos narrativos, documentos, transcripciones planas",
                "config": {
                    "max_chunk_size": CHUNK_SIZE,
                    "min_chunk_size": MIN_SENTENCE_CHUNK_SIZE,
                    "overlap_sentences": SENTENCE_OVERLAP_COUNT
                }
            },
            "multi_scale": {
                "name": "Multi-Scale",
                "description": "Múltiples granularidades para capturar diferentes niveles de contexto.",
                "best_for": "Cuando las queries pueden ser de diferente especificidad",
                "config": {
                    "scales": MULTI_SCALE_SIZES
                }
            },
            "hierarchical": {
                "name": "Hierarchical",
                "description": "Estructura padre-hijo. Match preciso + contexto disponible.",
                "best_for": "Documentos largos donde se necesita contexto amplio",
                "config": {
                    "parent_size": PARENT_CHUNK_SIZE,
                    "child_size": CHILD_CHUNK_SIZE,
                    "child_overlap": CHILD_CHUNK_OVERLAP
                }
            },
            "dialogue_window": {
                "name": "Dialogue Window",
                "description": "Ventana deslizante para conversaciones. Preserva flujo conversacional.",
                "best_for": "Conversaciones, reuniones, entrevistas",
                "config": {
                    "window_size": DIALOGUE_WINDOW_SIZE,
                    "step_size": DIALOGUE_STEP_SIZE
                }
            },
            "combined": {
                "name": "Combined (Recomendado)",
                "description": "Combina sentence-aware con chunks macro. Balance entre precisión y contexto.",
                "best_for": "Uso general, mejor balance de recuperación",
                "config": {
                    "base_chunk_size": CHUNK_SIZE,
                    "macro_chunk_size": MULTI_SCALE_SIZES.get('macro', 4000)
                }
            }
        },
        "default_strategy": DEFAULT_CHUNKING_STRATEGY,
        "quality_settings": {
            "min_quality": MIN_CHUNK_QUALITY,
            "min_words": MIN_CHUNK_WORDS
        }
    }


