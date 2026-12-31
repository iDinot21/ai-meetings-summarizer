"""
Servicio de gestión de uploads de archivos.

Este servicio centraliza la lógica de:
- Validación de archivos
- Almacenamiento local y en S3
- Compresión y procesamiento de archivos
- Registro en base de datos

Uso:
    from upload_service import UploadService
    result = UploadService.process_upload(file, user_id)
"""

import logging
import os
import uuid
from datetime import datetime
from typing import Optional, Dict, Any, Tuple
from dataclasses import dataclass

from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from config import config
from system_Audio import compress_audio_file, get_audio_duration
from video_service import extraer_audio_de_video, es_archivo_video, verificar_es_video_real
from storage import (
    build_recording_key,
    delete_file_from_s3,
    generate_presigned_get_url,
    is_s3_available,
    upload_file_to_s3,
)
from recording_service import create_recording

logger = logging.getLogger(__name__)


@dataclass
class UploadResult:
    """Resultado de una operación de upload."""
    success: bool
    file_id: Optional[str] = None
    filename: Optional[str] = None
    original_filename: Optional[str] = None
    file_size: Optional[int] = None
    duration: Optional[float] = None
    storage_backend: str = "local"
    recording_id: Optional[int] = None
    s3_uri: Optional[str] = None
    is_video: bool = False
    error: Optional[str] = None
    upload_date: Optional[str] = None
    
    def to_dict(self) -> dict:
        """Convierte el resultado a diccionario para respuesta JSON."""
        result = {"success": self.success}
        
        if self.success:
            result.update({
                "file_id": self.file_id,
                "filename": self.original_filename or self.filename,
                "size": self.file_size,
                "upload_date": self.upload_date,
                "storage_backend": self.storage_backend,
                "recording_id": self.recording_id,
            })
            if self.s3_uri:
                result["s3_uri"] = self.s3_uri
            if self.is_video:
                result["is_video"] = True
                result["message"] = "Audio extracted from video successfully"
        else:
            result["error"] = self.error
            
        return result


class UploadService:
    """Servicio para gestionar uploads de archivos de audio/video."""
    
    @staticmethod
    def generate_unique_filename(original_filename: str) -> str:
        """
        Genera un nombre de archivo único preservando la extensión.
        
        Args:
            original_filename: Nombre original del archivo
            
        Returns:
            Nombre único con UUID
        """
        ext = original_filename.rsplit(".", 1)[1].lower() if "." in original_filename else "bin"
        return f"{uuid.uuid4().hex}.{ext}"
    
    @staticmethod
    def validate_file(file: FileStorage, max_bytes: Optional[int] = None) -> Tuple[bool, Optional[str]]:
        """
        Valida un archivo antes de procesarlo.
        
        Args:
            file: Archivo a validar
            max_bytes: Tamaño máximo permitido en bytes
            
        Returns:
            Tupla (es_válido, mensaje_error)
        """
        if not file:
            return False, "No file provided"
        
        if not file.filename:
            return False, "No file selected"
        
        if not config.allowed_file(file.filename):
            allowed = ", ".join(sorted(config.ALLOWED_EXTENSIONS))
            return False, f"Invalid file type. Allowed types: {allowed}"
        
        return True, None
    
    @staticmethod
    def _extract_audio_from_video(video_path: str, upload_dir: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Extrae audio de un archivo de video.
        
        Args:
            video_path: Ruta al archivo de video
            upload_dir: Directorio de uploads
            
        Returns:
            Tupla (ruta_audio, nuevo_nombre) o (None, error)
        """
        audio_path = extraer_audio_de_video(video_path)
        
        if audio_path is None:
            return None, "Failed to extract audio from video"
        
        audio_ext = audio_path.rsplit(".", 1)[1].lower()
        unique_audio_filename = f"{uuid.uuid4().hex}.{audio_ext}"
        final_audio_path = os.path.join(upload_dir, unique_audio_filename)
        os.rename(audio_path, final_audio_path)
        
        return final_audio_path, unique_audio_filename
    
    @staticmethod
    def _upload_to_s3(
        local_path: str,
        original_filename: str,
        upload_timestamp: datetime,
        mimetype: str
    ) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Sube un archivo a S3.
        
        Args:
            local_path: Ruta local del archivo
            original_filename: Nombre original
            upload_timestamp: Timestamp de subida
            mimetype: Tipo MIME del archivo
            
        Returns:
            Tupla (subido_ok, storage_key, s3_uri)
        """
        if not is_s3_available():
            return False, None, None
        
        try:
            recording_key = build_recording_key(upload_timestamp, original_filename)
            uploaded_uri = upload_file_to_s3(
                local_path=local_path,
                object_key=recording_key,
                mimetype=mimetype
            )
            
            if uploaded_uri:
                return True, recording_key, uploaded_uri
                
        except Exception as exc:
            logger.error("Error al subir a S3: %s", exc, exc_info=True)
        
        return False, None, None
    
    @classmethod
    def process_upload(
        cls,
        file: FileStorage,
        user_id: int,
        team_id: Optional[int] = None,
        display_name: Optional[str] = None,
        upload_dir: Optional[str] = None
    ) -> UploadResult:
        """
        Procesa la subida de un archivo de audio o video.
        
        Args:
            file: Archivo subido
            user_id: ID del usuario
            team_id: ID del equipo (opcional)
            display_name: Nombre a mostrar (opcional)
            upload_dir: Directorio de uploads (por defecto usa config)
            
        Returns:
            UploadResult con el resultado de la operación
        """
        upload_dir = upload_dir or config.UPLOAD_FOLDER
        
        # Validar archivo
        is_valid, error = cls.validate_file(file)
        if not is_valid:
            return UploadResult(success=False, error=error)
        
        # Preparar nombres
        display_name = (display_name or file.filename or "").strip() or "recording"
        if "." in (file.filename or "") and "." not in display_name:
            original_ext = file.filename.rsplit(".", 1)[1].lower()
            display_name = f"{display_name}.{original_ext}"
        
        original_filename = secure_filename(display_name)
        unique_filename = cls.generate_unique_filename(original_filename)
        file_path = os.path.join(upload_dir, unique_filename)
        
        try:
            # Guardar archivo temporalmente
            file.save(file_path)
            
            # Validar tamaño
            file_size = os.path.getsize(file_path)
            if file_size > config.MAX_UPLOAD_BYTES:
                os.remove(file_path)
                return UploadResult(
                    success=False,
                    error=f"File too large. Maximum size is {config.MAX_UPLOAD_MB}MB"
                )
            
            upload_timestamp = datetime.utcnow()
            mimetype = getattr(file, "mimetype", None) or "application/octet-stream"
            storage_backend = "local"
            storage_identifier = unique_filename
            s3_uri = None
            is_video = False
            
            # Detectar y procesar video
            if es_archivo_video(original_filename):
                is_video = verificar_es_video_real(file_path)
                
                if is_video:
                    logger.info("Archivo de video detectado: %s. Extrayendo audio...", original_filename)
                    audio_path, audio_filename = cls._extract_audio_from_video(file_path, upload_dir)
                    
                    if audio_path is None:
                        os.remove(file_path)
                        return UploadResult(success=False, error=audio_filename)  # audio_filename contiene el error
                    
                    os.remove(file_path)
                    file_path = audio_path
                    unique_filename = audio_filename
                    storage_identifier = audio_filename
                    mimetype = "audio/wav"
            
            # Comprimir audio
            try:
                compressed_path = compress_audio_file(file_path)
                if compressed_path:
                    file_path = compressed_path
                    unique_filename = os.path.basename(file_path)
                    storage_identifier = unique_filename
                    mimetype = "audio/flac"
            except Exception as exc:
                logger.error("Error al comprimir audio: %s", exc, exc_info=True)
            
            file_size = os.path.getsize(file_path)
            audio_duration = get_audio_duration(file_path)
            
            # Subir a S3 si está disponible
            uploaded_to_s3, s3_key, s3_uri = cls._upload_to_s3(
                file_path, original_filename, upload_timestamp, mimetype
            )
            
            if uploaded_to_s3:
                storage_backend = "s3"
                storage_identifier = s3_key
                os.remove(file_path)
            
            stored_file_path = s3_uri or os.path.join(upload_dir, storage_identifier)
            
            # Crear registro en base de datos
            try:
                recording_id = create_recording(
                    user_id=user_id,
                    filename=storage_identifier,
                    original_filename=original_filename,
                    file_path=stored_file_path,
                    file_size=file_size,
                    duration=audio_duration,
                    mimetype=mimetype,
                    status="uploaded",
                    team_id=team_id,
                )
                
                if not recording_id:
                    raise RuntimeError("Database did not return recording ID")
                    
            except Exception as db_error:
                logger.error("Error al registrar en BD: %s", db_error, exc_info=True)
                # Revertir almacenamiento
                if uploaded_to_s3:
                    delete_file_from_s3(stored_file_path)
                elif os.path.exists(file_path):
                    os.remove(file_path)
                return UploadResult(
                    success=False,
                    error="Could not store recording metadata. Please try again."
                )
            
            return UploadResult(
                success=True,
                file_id=storage_identifier,
                filename=storage_identifier,
                original_filename=original_filename,
                file_size=file_size,
                duration=audio_duration,
                storage_backend=storage_backend,
                recording_id=recording_id,
                s3_uri=s3_uri,
                is_video=is_video,
                upload_date=upload_timestamp.isoformat() + "Z"
            )
            
        except Exception as exc:
            logger.error("Error en upload: %s", exc, exc_info=True)
            # Limpiar archivo si existe
            if os.path.exists(file_path):
                try:
                    os.remove(file_path)
                except Exception:
                    pass
            return UploadResult(success=False, error=f"Error uploading file: {exc}")
    
    @classmethod
    def process_system_recording_stop(
        cls,
        result: dict,
        user_id: Optional[int],
        upload_dir: Optional[str] = None
    ) -> UploadResult:
        """
        Procesa el resultado de detener una grabación del sistema.
        
        Args:
            result: Resultado de detener_grabacion_sistema()
            user_id: ID del usuario (opcional)
            upload_dir: Directorio de uploads
            
        Returns:
            UploadResult con el resultado
        """
        upload_dir = upload_dir or config.UPLOAD_FOLDER
        
        if not result or not result.get("filename"):
            return UploadResult(success=False, error="Failed to get recording filename")
        
        upload_timestamp = datetime.utcnow()
        local_path = os.path.join(upload_dir, result["filename"])
        storage_identifier = result["filename"]
        storage_backend = "local"
        s3_uri = None
        file_id = result["filename"]
        
        # Subir a S3 si está disponible
        if is_s3_available() and os.path.exists(local_path):
            try:
                recording_key = build_recording_key(upload_timestamp, result["filename"])
                uploaded_uri = upload_file_to_s3(
                    local_path=local_path,
                    object_key=recording_key,
                    mimetype="audio/flac",
                )
                if uploaded_uri:
                    storage_backend = "s3"
                    s3_uri = uploaded_uri
                    storage_identifier = recording_key
                    file_id = recording_key
                    os.remove(local_path)
            except Exception as exc:
                logger.error("Error al subir a S3: %s", exc, exc_info=True)
        
        stored_file_path = s3_uri or local_path
        recording_id = None
        
        # Crear registro en BD si tenemos user_id
        if user_id:
            try:
                recording_id = create_recording(
                    user_id=user_id,
                    filename=storage_identifier,
                    original_filename=result.get("original_filename", result["filename"]),
                    file_path=stored_file_path,
                    file_size=result["size"],
                    duration=result.get("duration"),
                    mimetype="audio/flac",
                    status="uploaded",
                )
            except Exception as db_error:
                logger.error("Error al crear registro: %s", db_error, exc_info=True)
        
        return UploadResult(
            success=True,
            file_id=file_id,
            filename=storage_identifier,
            file_size=result.get("size", 0),
            duration=result.get("duration", 0),
            storage_backend=storage_backend,
            recording_id=recording_id,
            s3_uri=s3_uri
        )

