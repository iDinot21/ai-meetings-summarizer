"""
Endpoints para generación y descarga de documentos.
Permite exportar resúmenes y transcripciones en diferentes formatos.
"""

import logging
from flask import Blueprint, jsonify, request, Response
from io import BytesIO

from auth_service import get_user_by_id
from permission_service import can_access_recording
from recording_service import (
    get_recording_by_id,
    get_transcription_by_recording,
    get_summaries_by_recording,
)
from participants_service import (
    get_dialogues_with_names,
)
from backend.generatedDocuments import (
    get_supported_formats,
    generate_summary_document,
    generate_transcription_document,
    generate_document,
)
from backend.generatedDocuments.document_service import (
    generate_combined_document,
    get_dependencies_status,
)

document_blueprint = Blueprint('document_endpoints', __name__)
logger = logging.getLogger(__name__)


def _safe_int(value):
    """Convierte valor a int de forma segura."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ═══════════════════════════════════════════════════════════════════════════════
# ENDPOINTS DE INFORMACIÓN
# ═══════════════════════════════════════════════════════════════════════════════

@document_blueprint.route('/api/documents/formats', methods=['GET'])
def get_available_formats():
    """
    Obtiene los formatos de exportación disponibles.
    
    Returns:
        JSON con formatos disponibles y su información
    """
    try:
        formats = get_supported_formats()
        return jsonify({
            'success': True,
            'formats': formats
        }), 200
    except Exception as e:
        logger.error(f"Error getting formats: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@document_blueprint.route('/api/documents/status', methods=['GET'])
def get_document_service_status():
    """
    Obtiene el estado del servicio de documentos y dependencias.
    
    Returns:
        JSON con estado de dependencias
    """
    try:
        status = get_dependencies_status()
        return jsonify({
            'success': True,
            'status': status
        }), 200
    except Exception as e:
        logger.error(f"Error getting status: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


# ═══════════════════════════════════════════════════════════════════════════════
# ENDPOINTS DE DESCARGA DE RESÚMENES
# ═══════════════════════════════════════════════════════════════════════════════

@document_blueprint.route('/api/documents/summary/<int:recording_id>/download', methods=['GET'])
def download_summary(recording_id):
    """
    Descarga el resumen de una grabación en el formato especificado.
    
    Query params:
        - format: Formato de salida (docx, pdf, html, txt, md)
        - user_id: ID del usuario (para verificar permisos)
        - agent_id: ID del agente específico (opcional)
        
    Returns:
        Archivo en el formato solicitado
    """
    try:
        # Parámetros
        output_format = request.args.get('format', 'docx')
        user_id = _safe_int(request.args.get('user_id'))
        agent_id = _safe_int(request.args.get('agent_id'))
        
        if not user_id:
            return jsonify({'success': False, 'error': 'user_id is required'}), 400
        
        # Verificar usuario
        user = get_user_by_id(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'User not found'}), 404
        
        # Verificar acceso a la grabación
        user_role = user.get('role', 2)  # Default to regular user if role not found
        if not can_access_recording(user_id, user_role, recording_id):
            return jsonify({'success': False, 'error': 'Permission denied'}), 403
        
        # Obtener grabación
        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'success': False, 'error': 'Recording not found'}), 404
        
        # Obtener resúmenes
        summaries = get_summaries_by_recording(recording_id)
        if not summaries:
            return jsonify({'success': False, 'error': 'No summary found for this recording'}), 404
        
        # Seleccionar resumen (por agent_id o el primero)
        summary = None
        if agent_id:
            for s in summaries:
                if s.get('agent_id') == agent_id:
                    summary = s
                    break
        
        if not summary:
            summary = summaries[0]
        
        summary_text = summary.get('summary', '')
        if not summary_text:
            return jsonify({'success': False, 'error': 'Summary is empty'}), 404
        
        # Obtener metadata
        recording_name = recording.get('original_filename') or recording.get('filename', 'Recording')
        recording_date = None
        if recording.get('upload_date'):
            try:
                recording_date = recording['upload_date'].strftime('%Y-%m-%d')
            except:
                recording_date = str(recording.get('upload_date'))
        
        provider = summary.get('provider') or ''
        model_name = summary.get('model_name') or ''
        agent_name = provider + (' - ' + model_name if model_name else '')
        
        # Generar documento
        content_bytes, filename, mime_type = generate_summary_document(
            summary_text=summary_text,
            recording_name=recording_name,
            output_format=output_format,
            recording_date=recording_date,
            agent_name=agent_name
        )
        
        # Retornar archivo
        return Response(
            content_bytes,
            mimetype=mime_type,
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"',
                'Content-Length': len(content_bytes)
            }
        )
        
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except ImportError as e:
        return jsonify({
            'success': False, 
            'error': f'Format not available: {str(e)}. Check dependencies.'
        }), 501
    except Exception as e:
        logger.error(f"Error downloading summary: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error generating document: {str(e)}'
        }), 500


# ═══════════════════════════════════════════════════════════════════════════════
# ENDPOINTS DE DESCARGA DE TRANSCRIPCIONES
# ═══════════════════════════════════════════════════════════════════════════════

@document_blueprint.route('/api/documents/transcription/<int:recording_id>/download', methods=['GET'])
def download_transcription(recording_id):
    """
    Descarga la transcripción de una grabación en el formato especificado.
    
    Query params:
        - format: Formato de salida (docx, pdf, html, txt, md)
        - user_id: ID del usuario (para verificar permisos)
        - include_timestamps: Incluir timestamps (true/false)
        
    Returns:
        Archivo en el formato solicitado
    """
    try:
        # Parámetros
        output_format = request.args.get('format', 'docx')
        user_id = _safe_int(request.args.get('user_id'))
        include_timestamps = request.args.get('include_timestamps', 'false').lower() == 'true'
        
        if not user_id:
            return jsonify({'success': False, 'error': 'user_id is required'}), 400
        
        # Verificar usuario
        user = get_user_by_id(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'User not found'}), 404
        
        # Verificar acceso a la grabación
        user_role = user.get('role', 2)  # Default to regular user if role not found
        if not can_access_recording(user_id, user_role, recording_id):
            return jsonify({'success': False, 'error': 'Permission denied'}), 403
        
        # Obtener grabación
        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'success': False, 'error': 'Recording not found'}), 404
        
        # Obtener transcripción
        transcription = get_transcription_by_recording(recording_id)
        if not transcription:
            return jsonify({'success': False, 'error': 'No transcription found'}), 404
        
        transcription_text = transcription.get('transcription_text', '')
        dialogues = transcription.get('dialogues', [])
        language = transcription.get('language')
        
        if not transcription_text and not dialogues:
            return jsonify({'success': False, 'error': 'Transcription is empty'}), 404
        
        # Parsear dialogues si es string
        if isinstance(dialogues, str):
            import json
            try:
                dialogues = json.loads(dialogues)
            except:
                dialogues = []
        
        # Aplicar mapeo de speakers a los diálogos (nombres de participantes)
        if dialogues:
            logger.info(f"Diálogos antes del mapeo (primero): {dialogues[0] if dialogues else 'None'}")
            dialogues = get_dialogues_with_names(recording_id, dialogues)
            logger.info(f"Diálogos después del mapeo (primero): {dialogues[0] if dialogues else 'None'}")
        
        # Obtener metadata
        recording_name = recording.get('original_filename') or recording.get('filename', 'Recording')
        recording_date = None
        if recording.get('upload_date'):
            try:
                recording_date = recording['upload_date'].strftime('%Y-%m-%d')
            except:
                recording_date = str(recording.get('upload_date'))
        
        duration = recording.get('duration')
        if duration:
            try:
                minutes = int(float(duration) // 60)
                seconds = int(float(duration) % 60)
                duration = f"{minutes:02d}:{seconds:02d}"
            except:
                duration = str(duration)
        
        # Generar documento
        # Siempre pasar los diálogos si existen (tienen los nombres de participantes mapeados)
        # El parámetro include_timestamps solo controla si se muestran los tiempos
        content_bytes, filename, mime_type = generate_transcription_document(
            transcription_text=transcription_text,
            recording_name=recording_name,
            output_format=output_format,
            recording_date=recording_date,
            duration=duration,
            language=language,
            dialogues=dialogues if dialogues else None,
            include_timestamps=include_timestamps
        )
        
        # Retornar archivo
        return Response(
            content_bytes,
            mimetype=mime_type,
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"',
                'Content-Length': len(content_bytes)
            }
        )
        
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except ImportError as e:
        return jsonify({
            'success': False, 
            'error': f'Format not available: {str(e)}. Check dependencies.'
        }), 501
    except Exception as e:
        logger.error(f"Error downloading transcription: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error generating document: {str(e)}'
        }), 500


# ═══════════════════════════════════════════════════════════════════════════════
# ENDPOINTS DE DESCARGA COMBINADA
# ═══════════════════════════════════════════════════════════════════════════════

@document_blueprint.route('/api/documents/report/<int:recording_id>/download', methods=['GET'])
def download_full_report(recording_id):
    """
    Descarga un reporte completo (resumen + transcripción) de una grabación.
    
    Query params:
        - format: Formato de salida (docx, pdf, html, txt, md)
        - user_id: ID del usuario (para verificar permisos)
        - include_transcription: Incluir transcripción completa (true/false)
        
    Returns:
        Archivo en el formato solicitado
    """
    try:
        # Parámetros
        output_format = request.args.get('format', 'docx')
        user_id = _safe_int(request.args.get('user_id'))
        include_transcription = request.args.get('include_transcription', 'true').lower() == 'true'
        
        if not user_id:
            return jsonify({'success': False, 'error': 'user_id is required'}), 400
        
        # Verificar usuario y acceso
        user = get_user_by_id(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'User not found'}), 404
        
        user_role = user.get('role', 2)  # Default to regular user if role not found
        if not can_access_recording(user_id, user_role, recording_id):
            return jsonify({'success': False, 'error': 'Permission denied'}), 403
        
        # Obtener grabación
        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'success': False, 'error': 'Recording not found'}), 404
        
        # Obtener resumen
        summaries = get_summaries_by_recording(recording_id)
        summary_text = summaries[0].get('summary', '') if summaries else "No hay resumen disponible."
        
        # Obtener transcripción
        transcription = get_transcription_by_recording(recording_id)
        transcription_text = transcription.get('transcription_text', '') if transcription else ""
        
        # Metadata
        recording_name = recording.get('original_filename') or recording.get('filename', 'Recording')
        recording_date = None
        if recording.get('upload_date'):
            try:
                recording_date = recording['upload_date'].strftime('%Y-%m-%d')
            except:
                recording_date = str(recording.get('upload_date'))
        
        # Generar documento combinado
        content_bytes, filename, mime_type = generate_combined_document(
            summary_text=summary_text,
            transcription_text=transcription_text,
            recording_name=recording_name,
            output_format=output_format,
            recording_date=recording_date,
            include_transcription=include_transcription
        )
        
        # Retornar archivo
        return Response(
            content_bytes,
            mimetype=mime_type,
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"',
                'Content-Length': len(content_bytes)
            }
        )
        
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except ImportError as e:
        return jsonify({
            'success': False, 
            'error': f'Format not available: {str(e)}. Check dependencies.'
        }), 501
    except Exception as e:
        logger.error(f"Error downloading report: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error generating document: {str(e)}'
        }), 500


# ═══════════════════════════════════════════════════════════════════════════════
# ENDPOINT DE CONVERSIÓN DIRECTA
# ═══════════════════════════════════════════════════════════════════════════════

@document_blueprint.route('/api/documents/convert', methods=['POST'])
def convert_markdown_to_document():
    """
    Convierte texto Markdown a un documento en el formato especificado.
    
    Body:
        - content: Texto en Markdown
        - format: Formato de salida
        - title: Título del documento
        - metadata: Metadata adicional (opcional)
        
    Returns:
        Archivo en el formato solicitado
    """
    try:
        data = request.get_json() or {}
        
        content = data.get('content', '')
        output_format = data.get('format', 'docx')
        title = data.get('title', 'Documento')
        metadata = data.get('metadata', {})
        
        if not content:
            return jsonify({'success': False, 'error': 'content is required'}), 400
        
        # Generar documento
        content_bytes, filename, mime_type = generate_document(
            content=content,
            output_format=output_format,
            title=title,
            metadata=metadata
        )
        
        # Retornar archivo
        return Response(
            content_bytes,
            mimetype=mime_type,
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"',
                'Content-Length': len(content_bytes)
            }
        )
        
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except ImportError as e:
        return jsonify({
            'success': False, 
            'error': f'Format not available: {str(e)}. Check dependencies.'
        }), 501
    except Exception as e:
        logger.error(f"Error converting document: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error generating document: {str(e)}'
        }), 500

