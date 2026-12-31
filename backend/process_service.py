"""
Servicio de procesamiento de audio.

Este servicio centraliza la lógica de:
- Transcripción de audio
- Detección de duplicados
- Generación de resúmenes
- Indexación vectorial

Uso:
    from process_service import ProcessService
    result = ProcessService.process_audio(file_id, recording_id, api_key)
"""

import logging
import os
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from config import config
from storage import ensure_local_file
from transcription_service import (
    transcribir_audio_service,
    procesar_transcripcion_para_texto,
    extraer_resumen_speechmatics,
    procesar_transcripcion_estructurada,
)
from summary_service import generar_resumen_completo
from recording_service import (
    get_recording_by_id,
    update_recording_status,
    save_transcription_record,
    save_summary_record,
    hard_delete_recording,
)
from vector_pipeline import (
    index_recording_chunks_advanced,
    extract_keywords,
    index_summary_text,
)
from participants_service import add_recording_participants
from duplicate_detection_service import (
    find_duplicate_meeting,
    get_or_generate_summary_for_duplicate,
    merge_participants,
    handle_duplicate_recording,
)
from team_service import get_user_member_teams

logger = logging.getLogger(__name__)


@dataclass
class ProcessResult:
    """Resultado de una operación de procesamiento."""
    success: bool
    is_duplicate: bool = False
    duplicate_recording_id: Optional[int] = None
    transcription: str = ""
    dialogues: List[Dict] = field(default_factory=list)
    summary: str = ""
    speechmatics_summary: Optional[Dict] = None
    error: Optional[str] = None
    message: Optional[str] = None
    
    def to_dict(self) -> dict:
        """Convierte el resultado a diccionario para respuesta JSON."""
        if not self.success:
            return {"success": False, "error": self.error}
        
        result = {
            "success": True,
            "is_duplicate": self.is_duplicate,
            "transcription": self.transcription,
            "dialogues": self.dialogues,
            "summary": self.summary,
        }
        
        if self.is_duplicate and self.duplicate_recording_id:
            result["duplicate_recording_id"] = self.duplicate_recording_id
        
        if self.speechmatics_summary:
            result["speechmatics_summary"] = self.speechmatics_summary
        
        if self.message:
            result["message"] = self.message
        
        return result


class ProcessService:
    """Servicio para procesar archivos de audio."""
    
    @staticmethod
    def _update_status_safe(recording_id: Optional[int], status: str) -> None:
        """Actualiza el estado de una grabación de forma segura."""
        if not recording_id:
            return
        try:
            update_recording_status(recording_id, status)
        except Exception as exc:
            logger.warning("No se pudo actualizar status de recording %s: %s", recording_id, exc)
    
    @staticmethod
    def _get_user_team_ids(user_id: int) -> List[int]:
        """Obtiene los IDs de equipos del usuario."""
        try:
            user_teams = get_user_member_teams(user_id)
            return [t['id'] for t in user_teams]
        except Exception:
            return []
    
    @classmethod
    def _handle_duplicate(
        cls,
        duplicate_info: dict,
        texto_transcrito: str,
        dialogos: List[Dict],
        participants_data: List[Dict],
        file_path: str,
        recording_id: Optional[int],
        agent_id: Optional[int] = None,
        agent_config: Dict[str, Any] = None,
        openai_api_key: str = None,
        user_id: int = None
    ) -> ProcessResult:
        """
        Maneja el caso de una reunion duplicada usando el servicio centralizado.
        
        Flujo:
        1. Si el agente es el mismo que el del resumen existente: devuelve el resumen existente
        2. Si el agente es diferente: genera nuevo resumen con el nuevo agente
        3. Fusiona participantes nuevos con los existentes
        4. Elimina la grabacion duplicada (nueva) de BD, Pinecone y S3
        
        Args:
            duplicate_info: Informacion del duplicado detectado
            texto_transcrito: Texto transcrito
            dialogos: Dialogos procesados
            participants_data: Datos de participantes
            file_path: Ruta del archivo
            recording_id: ID de la grabacion actual (duplicada)
            agent_id: ID del agente seleccionado
            agent_config: Configuracion del agente para generar resumen
            openai_api_key: API key de OpenAI
            user_id: ID del usuario
            
        Returns:
            ProcessResult con los datos del duplicado
        """
        original_recording_id = duplicate_info['recording_id']
        logger.info(
            "Reunion duplicada detectada: recording_id=%s, similarity=%.4f",
            original_recording_id,
            duplicate_info['similarity_score']
        )
        
        # Usar la funcion centralizada de manejo de duplicados
        result = handle_duplicate_recording(
            duplicate_info=duplicate_info,
            new_recording_id=recording_id,
            agent_id=agent_id,
            agent_config=agent_config,
            participants_data=participants_data,
            openai_api_key=openai_api_key,
            user_id=user_id,
            file_path=file_path
        )
        
        if not result.get('success'):
            logger.warning("Error en handle_duplicate_recording: %s", result.get('error'))
            return None
        
        # Formatear respuesta
        original_transcription = duplicate_info.get('transcription', {})
        speechmatics_summary = None
        
        for s in duplicate_info.get('summaries', []):
            if s.get('summary_type') == 'speechmatics':
                speechmatics_summary = {"content": s.get('summary')}
                break
        
        message = "Duplicate meeting detected. "
        if result.get('summary_generated'):
            message += "New summary generated with selected agent."
        else:
            message += "Returning existing data."
        
        if result.get('duplicate_deleted'):
            message += " Duplicate recording removed."
        
        return ProcessResult(
            success=True,
            is_duplicate=True,
            duplicate_recording_id=original_recording_id,
            transcription=result.get('transcription', original_transcription.get('transcription_text', texto_transcrito)),
            dialogues=result.get('dialogues', original_transcription.get('dialogues', dialogos)),
            summary=result.get('summary', ''),
            speechmatics_summary=speechmatics_summary or result.get('speechmatics_summary'),
            message=message
        )
    
    @classmethod
    def _save_and_index(
        cls,
        recording_id: int,
        recording: dict,
        texto_transcrito: str,
        dialogos: List[Dict],
        resumen_speechmatics: Optional[Dict],
        keywords: List[str],
        participants_data: List[Dict],
        language: Optional[str]
    ) -> None:
        """
        Guarda los registros y realiza la indexación vectorial.
        
        Args:
            recording_id: ID de la grabación
            recording: Datos de la grabación
            texto_transcrito: Texto transcrito
            dialogos: Diálogos procesados
            resumen_speechmatics: Resumen de Speechmatics
            keywords: Palabras clave extraídas
            participants_data: Datos de participantes
            language: Idioma
        """
        recording_user_id = recording.get('user_id') if recording else None
        
        # Guardar transcripción
        save_transcription_record(recording_id, texto_transcrito, dialogos, language)
        
        # Guardar participantes
        if participants_data and isinstance(participants_data, list):
            try:
                participants_result = add_recording_participants(recording_id, participants_data)
                if not participants_result.get('success'):
                    logger.warning("Could not add participants: %s", participants_result.get('error'))
            except Exception as e:
                logger.error("Error adding participants: %s", str(e))
        
        # Guardar resumen de Speechmatics
        if resumen_speechmatics and resumen_speechmatics.get("content"):
            save_summary_record(
                recording_id,
                resumen_speechmatics["content"],
                summary_type="speechmatics",
                keywords=", ".join(keywords),
                user_id=recording_user_id
            )
            if recording:
                index_summary_text(
                    recording=recording,
                    summary_text=resumen_speechmatics["content"],
                    keywords=keywords,
                    summary_type="speechmatics",
                )
        
        # Indexar en Pinecone
        try:
            index_recording_chunks_advanced(
                recording=recording,
                dialogues=dialogos,
                transcription_text=texto_transcrito,
                summary_snippet=(resumen_speechmatics or {}).get("content"),
                keywords=keywords,
                language=language,
            )
        except Exception as exc:
            logger.error("Error al indexar grabacion %s en Pinecone: %s", recording_id, exc, exc_info=True)
    
    @classmethod
    def process_audio(
        cls,
        file_id: str,
        recording_id: Optional[int] = None,
        api_key: Optional[str] = None,
        language: Optional[str] = None,
        participants_data: Optional[List[Dict]] = None,
        upload_dir: Optional[str] = None
    ) -> ProcessResult:
        """
        Procesa un archivo de audio (transcribir y resumir).
        
        Args:
            file_id: Identificador del archivo
            recording_id: ID de la grabación en BD (opcional)
            api_key: API key de Speechmatics
            language: Idioma para transcripción
            participants_data: Lista de participantes
            upload_dir: Directorio de uploads
            
        Returns:
            ProcessResult con el resultado del procesamiento
        """
        upload_dir = upload_dir or config.UPLOAD_FOLDER
        api_key = api_key or config.SPEECHMATICS_API_KEY
        participants_data = participants_data or []
        
        # Validar API key
        if not api_key:
            cls._update_status_safe(recording_id, "failed_processing")
            return ProcessResult(success=False, error="Speechmatics API key is required")
        
        # Obtener archivo local
        file_path, _temp_downloaded = ensure_local_file(file_id, upload_dir)
        if not file_path:
            cls._update_status_safe(recording_id, "failed_processing")
            return ProcessResult(success=False, error="File not found")
        
        try:
            cls._update_status_safe(recording_id, "processing")
            
            # Transcribir
            resultado_transcripcion = transcribir_audio_service(
                archivo_audio=file_path,
                api_key=api_key,
                idioma=language
            )
            
            if not resultado_transcripcion:
                cls._update_status_safe(recording_id, "failed_processing")
                return ProcessResult(success=False, error="Transcription failed")
            
            texto_transcrito = procesar_transcripcion_para_texto(resultado_transcripcion)
            dialogos = procesar_transcripcion_estructurada(resultado_transcripcion)
            
            # Detectar duplicados
            user_id = None
            user_team_ids = []
            recording = get_recording_by_id(recording_id) if recording_id else None
            
            if recording:
                user_id = recording.get('user_id')
                if user_id:
                    user_team_ids = cls._get_user_team_ids(user_id)
            
            duplicate_info = find_duplicate_meeting(
                transcription_text=texto_transcrito,
                user_id=user_id,
                team_ids=user_team_ids if user_team_ids else None,
                exclude_recording_id=recording_id
            )
            
            # Manejar duplicado si existe
            if duplicate_info and duplicate_info.get('is_duplicate'):
                duplicate_result = cls._handle_duplicate(
                    duplicate_info=duplicate_info,
                    texto_transcrito=texto_transcrito,
                    dialogos=dialogos,
                    participants_data=participants_data,
                    file_path=file_path,
                    recording_id=recording_id,
                    agent_id=None,  # Sin agente en el proceso estandar
                    agent_config=None,
                    openai_api_key=config.OPENAI_API_KEY,
                    user_id=user_id
                )
                if duplicate_result:
                    return duplicate_result
            
            # Procesar normalmente
            resumen_speechmatics = extraer_resumen_speechmatics(resultado_transcripcion)
            resumen = generar_resumen_completo(texto_transcrito, resultado_transcripcion)
            
            # Limpiar archivo temporal
            if os.path.exists(file_path):
                os.remove(file_path)
            
            keywords = extract_keywords(
                resumen_speechmatics.get("content") if resumen_speechmatics else texto_transcrito
            )
            
            # Guardar e indexar si tenemos recording_id
            if recording_id:
                recording = get_recording_by_id(recording_id)
                cls._save_and_index(
                    recording_id=recording_id,
                    recording=recording,
                    texto_transcrito=texto_transcrito,
                    dialogos=dialogos,
                    resumen_speechmatics=resumen_speechmatics,
                    keywords=keywords,
                    participants_data=participants_data,
                    language=language
                )
            
            cls._update_status_safe(recording_id, "processed")
            
            return ProcessResult(
                success=True,
                is_duplicate=False,
                transcription=texto_transcrito,
                dialogues=dialogos,
                summary=resumen.get("resumen_basico", ""),
                speechmatics_summary=resumen_speechmatics
            )
            
        except Exception as exc:
            cls._update_status_safe(recording_id, "failed_processing")
            logger.error("Error al procesar audio: %s", exc, exc_info=True)
            return ProcessResult(success=False, error=f"Error processing audio: {exc}")

