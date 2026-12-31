"""
Endpoints principales de la API (upload, procesamiento, chat, etc.).

Los endpoints delegan la logica de negocio a servicios especializados:
- UploadService: Gestion de uploads de archivos
- ProcessService: Procesamiento de audio (transcripcion y resumenes)
"""

import logging
import os

from flask import Blueprint, jsonify, request, current_app, url_for, copy_current_request_context

from summary_service import (
    chat_con_openai,
    editar_resumen_con_openai,
)
from database import test_connection
from recording_service import get_recording_by_id
from storage import generate_presigned_get_url, is_s3_available
from upload_service import UploadService
from process_service import ProcessService
from config import config
from backend.background_jobs import (
    get_background_job_manager,
    enqueue_processing_task,
)
from backend.queue_service import get_queue_service, get_job_status

logger = logging.getLogger(__name__)

media_blueprint = Blueprint("media_endpoints", __name__)


def _safe_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _build_download_payload(identifier: str, expires_in: int):
    if not identifier:
        return None

    if identifier.startswith("s3://"):
        presigned = generate_presigned_get_url(identifier, expires_in)
        if presigned:
            return {"backend": "s3", "url": presigned, "expires_in": expires_in}
    elif is_s3_available():
        presigned = generate_presigned_get_url(identifier, expires_in)
        if presigned:
            return {"backend": "s3", "url": presigned, "expires_in": expires_in}

    filename = os.path.basename(identifier)
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    local_path = os.path.join(upload_dir, filename)
    if os.path.exists(local_path):
        return {
            "backend": "local",
            "url": url_for("serve_upload", filename=filename, _external=True),
            "expires_in": None,
        }
    return None


@media_blueprint.route("/api")
@media_blueprint.route("/api/")
def api_info():
    """Endpoint con informacion de la API"""
    return jsonify(
        {
            "name": "Audio Summarizer API",
            "version": "1.0.0",
            "endpoints": {
                "upload": "/api/upload",
                "process": "/api/process",
                "health": "/api/health",
                "login": "/api/login",
                "config": "/api/config",
            },
            "max_upload_mb": config.MAX_UPLOAD_MB,
        }
    )


@media_blueprint.route("/api/config", methods=["GET"])
def api_config():
    """Configuracion publica para el frontend."""
    return jsonify(
        {
            "success": True,
            "max_upload_mb": config.MAX_UPLOAD_MB,
            "max_upload_bytes": config.MAX_UPLOAD_BYTES,
            "allowed_extensions": sorted(list(config.ALLOWED_EXTENSIONS)),
        }
    )


@media_blueprint.route("/api/health", methods=["GET"])
def health_check():
    """Endpoint para verificar que el servidor esta funcionando"""
    # Verificar estado de la cola
    queue_status = "unknown"
    queue_backend = "unknown"
    try:
        service = get_queue_service()
        queue_backend = "rq" if service.is_rq_available else "fallback"
        queue_status = "connected" if service.is_rq_available else "fallback_mode"
    except Exception:
        queue_status = "error"
    
    return jsonify(
        {
            "status": "healthy",
            "message": "Server is running",
            "database_connected": test_connection(),
            "queue_backend": queue_backend,
            "queue_status": queue_status,
        }
    )


@media_blueprint.route("/api/upload", methods=["POST"])
def upload_audio():
    """
    Endpoint para subir archivos de audio o video.
    Si es video, se extrae automaticamente el audio.
    Delega la logica a UploadService.
    """
    try:
        user_id = _safe_int(request.form.get("user_id") or request.args.get("user_id"))
        if not user_id:
            return jsonify({"error": "user_id is required to register the recording"}), 400
        
        team_id = _safe_int(request.form.get("team_id") or request.args.get("team_id"))

        if "audio" not in request.files:
            return jsonify({"error": "No audio file provided"}), 400

        file = request.files["audio"]
        if file.filename == "":
            return jsonify({"error": "No file selected"}), 400

        display_name = (request.form.get("display_name") or file.filename or "").strip()

        # Delegar a UploadService
        result = UploadService.process_upload(
            file=file,
            user_id=user_id,
            team_id=team_id,
            display_name=display_name,
            upload_dir=config.UPLOAD_FOLDER
        )

        if not result.success:
            status_code = 413 if "too large" in (result.error or "").lower() else 400
            return jsonify({"error": result.error}), status_code

        return jsonify(result.to_dict()), 200

    except Exception as exc:
        logger.error("Error al subir archivo: %s", exc, exc_info=True)
        return jsonify({"error": f"Error uploading file: {exc}"}), 500


@media_blueprint.route("/api/recordings/<int:recording_id>/download-url", methods=["GET"])
def get_recording_download_url(recording_id: int):
    """
    Devuelve una URL (firmada si es S3) para descargar la grabacion.
    """
    expires_in = request.args.get("expires_in", default=300, type=int)
    recording = get_recording_by_id(recording_id)
    if not recording:
        return jsonify({"error": "Recording not found"}), 404

    identifier = recording.get("file_path") or recording.get("filename")
    payload = _build_download_payload(identifier, expires_in)
    if not payload:
        return jsonify({"error": "Recording file is not available"}), 404

    return jsonify({"success": True, **payload}), 200


@media_blueprint.route("/api/files/<path:file_identifier>/download-url", methods=["GET"])
def get_download_url_by_file(file_identifier: str):
    """
    Genera URL de descarga usando el identificador directo (S3 key o nombre local).
    """
    expires_in = request.args.get("expires_in", default=300, type=int)
    payload = _build_download_payload(file_identifier, expires_in)
    if not payload:
        return jsonify({"error": "File not available"}), 404
    return jsonify({"success": True, **payload}), 200


@media_blueprint.route("/api/process", methods=["POST"])
def process_audio():
    """
    Endpoint para procesar un archivo de audio (transcribir y resumir).
    
    Usa RQ (Redis Queue) para procesamiento asincrono con:
    - Persistencia de jobs (sobrevive reinicios)
    - Reintentos automaticos en caso de fallo
    - Monitoreo de estado via /api/jobs/<job_id>
    
    Si Redis no esta disponible, usa fallback a ThreadPoolExecutor.
    """
    data = request.get_json()
    if not data or "file_id" not in data:
        return jsonify({"error": "file_id is required"}), 400

    recording_id = _safe_int(data.get("recording_id"))
    file_id = data["file_id"]
    language = data.get("language")
    api_key = data.get("api_key") or config.SPEECHMATICS_API_KEY
    participants_data = data.get('participants', [])
    queue = data.get('queue', config.RQ_DEFAULT_QUEUE)  # Permite especificar prioridad

    # Usar el nuevo sistema de colas con tareas definidas
    job_id = enqueue_processing_task(
        file_id=file_id,
        recording_id=recording_id,
        api_key=api_key,
        language=language,
        participants_data=participants_data,
        queue=queue,
    )

    if not job_id:
        # Sistema de colas lleno o no disponible
        return jsonify({
            "success": False,
            "error": "Server is busy processing other jobs. Please try again in a few moments."
        }), 429

    # Responder de inmediato con job_id para seguimiento
    response = {
        "success": True, 
        "message": "Processing started in background",
        "recording_id": recording_id,
        "job_id": job_id,
    }
    
    # Indicar el backend usado
    manager = get_background_job_manager()
    response["queue_backend"] = manager.limits.get("backend", "unknown")
    
    return jsonify(response), 202


@media_blueprint.route("/api/chat", methods=["POST"])
def chat_with_ai():
    """
    Endpoint para chat con IA (OpenAI) sobre la transcripcion
    """
    try:
        data = request.get_json()

        if not data or "message" not in data:
            return jsonify({"error": "message is required"}), 400

        if "context" not in data or not data["context"]:
            return jsonify({"error": "context (transcription) is required"}), 400

        message = data["message"]
        context = data["context"]
        openai_api_key = data.get("openai_api_key") or data.get("api_key") or config.OPENAI_API_KEY

        if not openai_api_key:
            return jsonify({"error": "OPENAI_API_KEY is required. Please configure it or provide openai_api_key."}), 400

        respuesta = chat_con_openai(
            mensaje=message, contexto_transcripcion=context, api_key=openai_api_key
        )

        if respuesta.startswith("Error:"):
            return jsonify({"success": False, "error": respuesta}), 500

        return jsonify({"success": True, "response": respuesta}), 200

    except Exception as exc:
        logger.error("Error en chat: %s", exc, exc_info=True)
        return jsonify({"error": f"Error in chat: {exc}"}), 500


@media_blueprint.route("/api/edit-summary", methods=["POST"])
def edit_summary():
    """
    Endpoint para editar el resumen usando IA (OpenAI)
    """
    try:
        data = request.get_json()

        if not data or "instruction" not in data:
            return jsonify({"error": "instruction is required"}), 400
        if "current_summary" not in data or not data["current_summary"]:
            return jsonify({"error": "current_summary is required"}), 400
        if "context" not in data or not data["context"]:
            return jsonify({"error": "context (transcription) is required"}), 400

        instruction = data["instruction"]
        current_summary = data["current_summary"]
        context = data["context"]
        openai_api_key = data.get("openai_api_key") or data.get("api_key") or config.OPENAI_API_KEY

        if not openai_api_key:
            return jsonify({"error": "OPENAI_API_KEY is required. Please configure it or provide openai_api_key."}), 400

        nuevo_resumen = editar_resumen_con_openai(
            instruccion=instruction,
            resumen_actual=current_summary,
            contexto_transcripcion=context,
            api_key=openai_api_key,
        )

        if nuevo_resumen.startswith("Error:"):
            return jsonify({"success": False, "error": nuevo_resumen}), 500

        return jsonify({"success": True, "edited_summary": nuevo_resumen}), 200

    except Exception as exc:
        logger.error("Error al editar resumen: %s", exc, exc_info=True)
        return jsonify({"error": f"Error editing summary: {exc}"}), 500


# ============================================================================
# ENDPOINTS DE MONITOREO DE JOBS
# ============================================================================

@media_blueprint.route("/api/jobs/<job_id>", methods=["GET"])
def get_job_info(job_id: str):
    """
    Obtiene el estado de un job de procesamiento.
    
    Args:
        job_id: ID del job retornado por /api/process
        
    Returns:
        Estado del job (queued, started, finished, failed)
    """
    try:
        job_info = get_job_status(job_id)
        
        if not job_info:
            return jsonify({
                "success": False,
                "error": "Job not found"
            }), 404
        
        return jsonify({
            "success": True,
            "job": job_info.to_dict()
        }), 200
        
    except Exception as exc:
        logger.error("Error obteniendo estado del job: %s", exc, exc_info=True)
        return jsonify({"error": f"Error getting job status: {exc}"}), 500


@media_blueprint.route("/api/queues/stats", methods=["GET"])
def get_queues_stats():
    """
    Obtiene estadisticas de las colas de procesamiento.
    
    Util para monitoreo y dashboards.
    """
    try:
        service = get_queue_service()
        stats = service.get_queue_stats()
        
        return jsonify({
            "success": True,
            "stats": stats
        }), 200
        
    except Exception as exc:
        logger.error("Error obteniendo stats de colas: %s", exc, exc_info=True)
        return jsonify({"error": f"Error getting queue stats: {exc}"}), 500


@media_blueprint.route("/api/queues/failed", methods=["GET"])
def get_failed_jobs():
    """
    Obtiene la lista de jobs fallidos.
    
    Query params:
        - queue: Nombre de la cola (opcional)
        - limit: Maximo de jobs a retornar (default: 100)
    """
    try:
        queue_name = request.args.get("queue")
        limit = request.args.get("limit", default=100, type=int)
        
        service = get_queue_service()
        failed = service.get_failed_jobs(queue_name=queue_name, limit=limit)
        
        return jsonify({
            "success": True,
            "failed_jobs": [j.to_dict() for j in failed],
            "count": len(failed)
        }), 200
        
    except Exception as exc:
        logger.error("Error obteniendo jobs fallidos: %s", exc, exc_info=True)
        return jsonify({"error": f"Error getting failed jobs: {exc}"}), 500


@media_blueprint.route("/api/jobs/<job_id>/retry", methods=["POST"])
def retry_job(job_id: str):
    """
    Reintenta un job fallido.
    
    Args:
        job_id: ID del job a reintentar
    """
    try:
        service = get_queue_service()
        success = service.retry_failed_job(job_id)
        
        if success:
            return jsonify({
                "success": True,
                "message": f"Job {job_id} requeued successfully"
            }), 200
        else:
            return jsonify({
                "success": False,
                "error": "Could not retry job"
            }), 400
        
    except Exception as exc:
        logger.error("Error reintentando job: %s", exc, exc_info=True)
        return jsonify({"error": f"Error retrying job: {exc}"}), 500


@media_blueprint.route("/api/jobs/<job_id>/cancel", methods=["POST"])
def cancel_job(job_id: str):
    """
    Cancela un job pendiente.
    
    Args:
        job_id: ID del job a cancelar
    """
    try:
        service = get_queue_service()
        success = service.cancel_job(job_id)
        
        if success:
            return jsonify({
                "success": True,
                "message": f"Job {job_id} cancelled"
            }), 200
        else:
            return jsonify({
                "success": False,
                "error": "Could not cancel job (may be already running or completed)"
            }), 400
        
    except Exception as exc:
        logger.error("Error cancelando job: %s", exc, exc_info=True)
        return jsonify({"error": f"Error cancelling job: {exc}"}), 500
