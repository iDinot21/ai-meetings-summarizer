"""
Tareas de RQ (Redis Queue) para procesamiento en segundo plano.

Este modulo define las funciones que seran ejecutadas por los workers de RQ.
Cada funcion aqui debe ser:
- Serializable (no puede contener objetos Flask request/response)
- Idempotente cuando sea posible (puede re-ejecutarse sin efectos duplicados)
- Auto-contenida (importa sus propias dependencias)

Uso:
    from backend.tasks import process_audio_task
    from backend.queue_service import enqueue_task
    
    job = enqueue_task(process_audio_task, file_id, recording_id, ...)
"""

import logging
import os
import sys

# Asegurar que el path del proyecto este disponible
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

logger = logging.getLogger(__name__)


def process_audio_task(
    file_id: str,
    recording_id: int = None,
    api_key: str = None,
    language: str = None,
    participants_data: list = None,
    upload_dir: str = None
) -> dict:
    """
    Tarea para procesar un archivo de audio (transcribir y resumir).
    
    Esta funcion es ejecutada por un worker de RQ en segundo plano.
    El estado del recording se actualiza en la base de datos durante el proceso.
    
    Args:
        file_id: Identificador del archivo (nombre o S3 key)
        recording_id: ID de la grabacion en BD
        api_key: API key de Speechmatics
        language: Idioma para transcripcion
        participants_data: Lista de participantes
        upload_dir: Directorio de uploads
        
    Returns:
        dict con el resultado del procesamiento
    """
    from config import config
    from backend.process_service import ProcessService
    
    logger.info(f"[RQ Task] Iniciando procesamiento: recording_id={recording_id}, file_id={file_id}")
    
    try:
        result = ProcessService.process_audio(
            file_id=file_id,
            recording_id=recording_id,
            api_key=api_key or config.SPEECHMATICS_API_KEY,
            language=language,
            participants_data=participants_data or [],
            upload_dir=upload_dir or config.UPLOAD_FOLDER
        )
        
        if result.success:
            logger.info(f"[RQ Task] Procesamiento completado: recording_id={recording_id}")
        else:
            logger.error(f"[RQ Task] Procesamiento fallido: recording_id={recording_id}, error={result.error}")
        
        return result.to_dict()
        
    except Exception as e:
        logger.error(f"[RQ Task] Error critico: recording_id={recording_id}, error={str(e)}", exc_info=True)
        # Re-lanzar para que RQ lo marque como fallido y pueda reintentar
        raise


def process_audio_with_agent_task(
    file_id: str,
    recording_id: int = None,
    agent_id: int = None,
    api_key: str = None,
    language: str = None,
    participants_data: list = None,
    upload_dir: str = None
) -> dict:
    """
    Tarea para procesar audio usando un agente personalizado.
    
    Similar a process_audio_task pero usa un agente especifico para
    generar el resumen.
    
    Args:
        file_id: Identificador del archivo
        recording_id: ID de la grabacion en BD
        agent_id: ID del agente a usar
        api_key: API key de Speechmatics
        language: Idioma para transcripcion
        participants_data: Lista de participantes
        upload_dir: Directorio de uploads
        
    Returns:
        dict con el resultado del procesamiento
    """
    from config import config
    from backend.process_service import ProcessService
    from backend.recording_service import (
        get_recording_by_id,
        update_recording_status,
        save_transcription_record,
        save_summary_record,
        get_transcription_by_recording,
    )
    from backend.transcription_service import (
        transcribir_audio_service,
        procesar_transcripcion_para_texto,
        procesar_transcripcion_estructurada,
    )
    from backend.summary_service import generar_resumen_con_agente
    from backend.agents.agents_service import get_agent_by_id
    from backend.participants_service import add_recording_participants
    from backend.storage import ensure_local_file
    from backend.vector_pipeline import (
        index_recording_chunks_advanced,
        extract_keywords,
        index_summary_text,
    )
    
    logger.info(f"[RQ Task] Iniciando procesamiento con agente: recording_id={recording_id}, agent_id={agent_id}")
    
    upload_dir = upload_dir or config.UPLOAD_FOLDER
    api_key = api_key or config.SPEECHMATICS_API_KEY
    participants_data = participants_data or []
    
    def _update_status_safe(status):
        if recording_id:
            try:
                update_recording_status(recording_id, status)
            except Exception as e:
                logger.warning(f"No se pudo actualizar status: {e}")
    
    try:
        # Verificar agente
        if agent_id:
            agent = get_agent_by_id(agent_id)
            if not agent:
                _update_status_safe('failed_processing')
                return {'success': False, 'error': 'Agent not found'}
        else:
            agent = None
        
        _update_status_safe('processing')
        
        # Obtener archivo local
        file_path, _temp = ensure_local_file(file_id, upload_dir)
        if not file_path:
            _update_status_safe('failed_processing')
            return {'success': False, 'error': 'File not found'}
        
        # Transcribir
        resultado_transcripcion = transcribir_audio_service(
            archivo_audio=file_path,
            api_key=api_key,
            idioma=language
        )
        
        if not resultado_transcripcion:
            _update_status_safe('failed_processing')
            return {'success': False, 'error': 'Transcription failed'}
        
        texto_transcrito = procesar_transcripcion_para_texto(resultado_transcripcion)
        dialogos = procesar_transcripcion_estructurada(resultado_transcripcion)
        
        # Guardar transcripcion
        if recording_id:
            save_transcription_record(recording_id, texto_transcrito, dialogos, language)
        
        # Generar resumen con agente
        resumen_agente = None
        if agent:
            try:
                resumen_agente = generar_resumen_con_agente(
                    transcription=texto_transcrito,
                    agent_config=agent,
                    openai_api_key=config.OPENAI_API_KEY
                )
            except Exception as e:
                logger.error(f"Error generando resumen con agente: {e}")
        
        # Guardar resumen
        if recording_id and resumen_agente:
            recording = get_recording_by_id(recording_id)
            save_summary_record(
                recording_id=recording_id,
                summary=resumen_agente,
                summary_type='agent',
                agent_id=agent_id,
                user_id=recording.get('user_id') if recording else None
            )
            
            # Indexar
            keywords = extract_keywords(resumen_agente)
            if recording:
                index_summary_text(
                    recording=recording,
                    summary_text=resumen_agente,
                    keywords=keywords,
                    summary_type='agent',
                )
                index_recording_chunks_advanced(
                    recording=recording,
                    dialogues=dialogos,
                    transcription_text=texto_transcrito,
                    summary_snippet=resumen_agente[:500] if resumen_agente else None,
                    keywords=keywords,
                    language=language,
                )
        
        # Guardar participantes
        if recording_id and participants_data:
            try:
                add_recording_participants(recording_id, participants_data)
            except Exception as e:
                logger.warning(f"No se pudieron agregar participantes: {e}")
        
        # Limpiar archivo temporal
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except Exception:
                pass
        
        _update_status_safe('processed')
        
        logger.info(f"[RQ Task] Procesamiento con agente completado: recording_id={recording_id}")
        
        return {
            'success': True,
            'transcription': texto_transcrito,
            'dialogues': dialogos,
            'summary': resumen_agente or '',
            'agent_id': agent_id,
        }
        
    except Exception as e:
        logger.error(f"[RQ Task] Error critico con agente: recording_id={recording_id}, error={str(e)}", exc_info=True)
        _update_status_safe('failed_processing')
        raise


def index_recording_task(
    recording_id: int,
    transcription_text: str = None,
    dialogues: list = None,
    summary_snippet: str = None,
    keywords: list = None,
    language: str = None,
    chunking_strategy: str = None
) -> dict:
    """
    Tarea para indexar una grabacion en el vectorstore.
    
    Puede ejecutarse de forma independiente despues de la transcripcion,
    o como parte del pipeline completo.
    
    Args:
        recording_id: ID de la grabacion
        transcription_text: Texto de la transcripcion (opcional, se obtiene de BD)
        dialogues: Dialogos estructurados
        summary_snippet: Resumen para contexto
        keywords: Palabras clave
        language: Idioma
        chunking_strategy: Estrategia de chunking
        
    Returns:
        dict con resultado de indexacion
    """
    from backend.recording_service import get_recording_by_id, get_transcription_by_recording
    from backend.vector_pipeline import index_recording_chunks_advanced
    import json
    
    logger.info(f"[RQ Task] Iniciando indexacion: recording_id={recording_id}")
    
    try:
        recording = get_recording_by_id(recording_id)
        if not recording:
            return {'success': False, 'error': 'Recording not found'}
        
        # Obtener transcripcion si no se proporciono
        if not transcription_text:
            trans = get_transcription_by_recording(recording_id)
            if trans:
                transcription_text = trans.get('transcription_text', '')
                if not dialogues:
                    dialogues = trans.get('dialogues', [])
                    if isinstance(dialogues, str):
                        try:
                            dialogues = json.loads(dialogues)
                        except:
                            dialogues = []
        
        if not transcription_text:
            return {'success': False, 'error': 'No transcription found'}
        
        result = index_recording_chunks_advanced(
            recording=recording,
            dialogues=dialogues or [],
            transcription_text=transcription_text,
            summary_snippet=summary_snippet,
            keywords=keywords,
            language=language,
            chunking_strategy=chunking_strategy,
        )
        
        logger.info(f"[RQ Task] Indexacion completada: recording_id={recording_id}, chunks={result.get('chunks_indexed')}")
        
        return result
        
    except Exception as e:
        logger.error(f"[RQ Task] Error en indexacion: recording_id={recording_id}, error={str(e)}", exc_info=True)
        raise


def generate_document_task(
    recording_id: int,
    format: str,
    include_transcription: bool = True,
    include_summary: bool = True,
    user_id: int = None
) -> dict:
    """
    Tarea para generar documentos (PDF, DOCX, TXT) de una grabacion.
    
    Args:
        recording_id: ID de la grabacion
        format: Formato del documento ('pdf', 'docx', 'txt')
        include_transcription: Incluir transcripcion
        include_summary: Incluir resumen
        user_id: ID del usuario que solicita
        
    Returns:
        dict con path del documento generado
    """
    from backend.generatedDocuments.document_service import DocumentService
    
    logger.info(f"[RQ Task] Generando documento: recording_id={recording_id}, format={format}")
    
    try:
        result = DocumentService.generate_document(
            recording_id=recording_id,
            format=format,
            include_transcription=include_transcription,
            include_summary=include_summary,
        )
        
        if result.get('success'):
            logger.info(f"[RQ Task] Documento generado: {result.get('filename')}")
        else:
            logger.error(f"[RQ Task] Error generando documento: {result.get('error')}")
        
        return result
        
    except Exception as e:
        logger.error(f"[RQ Task] Error critico generando documento: {str(e)}", exc_info=True)
        raise


def cleanup_old_files_task(days_old: int = 7) -> dict:
    """
    Tarea de mantenimiento para limpiar archivos temporales antiguos.
    
    Esta tarea puede programarse para ejecutarse periodicamente.
    
    Args:
        days_old: Eliminar archivos mas antiguos que estos dias
        
    Returns:
        dict con estadisticas de limpieza
    """
    from config import config
    import time
    
    logger.info(f"[RQ Task] Iniciando limpieza de archivos > {days_old} dias")
    
    try:
        upload_dir = config.UPLOAD_FOLDER
        cutoff_time = time.time() - (days_old * 86400)
        
        deleted_count = 0
        deleted_size = 0
        errors = []
        
        for filename in os.listdir(upload_dir):
            filepath = os.path.join(upload_dir, filename)
            
            if not os.path.isfile(filepath):
                continue
            
            # Solo archivos temporales (tmp_*)
            if not filename.startswith('tmp_'):
                continue
            
            try:
                file_mtime = os.path.getmtime(filepath)
                if file_mtime < cutoff_time:
                    file_size = os.path.getsize(filepath)
                    os.remove(filepath)
                    deleted_count += 1
                    deleted_size += file_size
                    logger.debug(f"Eliminado: {filename}")
            except Exception as e:
                errors.append(f"{filename}: {str(e)}")
        
        result = {
            'success': True,
            'deleted_count': deleted_count,
            'deleted_size_mb': round(deleted_size / (1024 * 1024), 2),
            'errors': errors if errors else None,
        }
        
        logger.info(f"[RQ Task] Limpieza completada: {deleted_count} archivos, {result['deleted_size_mb']} MB")
        
        return result
        
    except Exception as e:
        logger.error(f"[RQ Task] Error en limpieza: {str(e)}", exc_info=True)
        raise

