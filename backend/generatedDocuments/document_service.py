"""
Servicio de generación de documentos.
Coordina la conversión de resúmenes y transcripciones a diferentes formatos.
"""

import logging
from typing import Dict, Any, Optional, Tuple, List
from datetime import datetime

from .markdown_converter import MarkdownConverter, check_dependencies

logger = logging.getLogger(__name__)

# Instancia global del convertidor
_converter = None


def _get_converter() -> MarkdownConverter:
    """Obtiene o crea la instancia del convertidor."""
    global _converter
    if _converter is None:
        _converter = MarkdownConverter()
    return _converter


def get_supported_formats() -> Dict[str, Dict[str, Any]]:
    """
    Obtiene los formatos de exportación disponibles.
    
    Returns:
        Dict con formatos disponibles y su información
    """
    converter = _get_converter()
    formats = converter.get_available_formats()
    
    # Agregar información adicional para el frontend
    format_info = {}
    for fmt, info in formats.items():
        format_info[fmt] = {
            **info,
            'icon': _get_format_icon(fmt),
            'description': _get_format_description(fmt)
        }
    
    return format_info


def _get_format_icon(fmt: str) -> str:
    """Retorna un icono para el formato."""
    icons = {
        'docx': '📄',
        'pdf': '📕',
        'txt': '📝'
    }
    return icons.get(fmt, '📄')


def _get_format_description(fmt: str) -> str:
    """Retorna una descripción para el formato."""
    descriptions = {
        'docx': 'Documento editable de Microsoft Word',
        'pdf': 'Documento PDF para compartir e imprimir',
        'txt': 'Texto plano sin formato'
    }
    return descriptions.get(fmt, 'Documento')


def generate_document(
    content: str,
    output_format: str,
    title: str = "Documento",
    document_type: str = "summary",
    metadata: Optional[Dict[str, Any]] = None
) -> Tuple[bytes, str, str]:
    """
    Genera un documento en el formato especificado.
    
    Args:
        content: Contenido en formato Markdown
        output_format: Formato de salida ('docx', 'pdf', 'html', 'txt', 'md')
        title: Título del documento
        document_type: Tipo ('summary', 'transcription', 'custom')
        metadata: Metadata adicional
        
    Returns:
        Tuple: (contenido_bytes, nombre_archivo, mime_type)
        
    Raises:
        ValueError: Si el formato no está soportado
        ImportError: Si faltan dependencias
    """
    converter = _get_converter()
    
    # Preparar metadata
    doc_metadata = metadata or {}
    doc_metadata['document_type'] = document_type
    doc_metadata['generated_at'] = datetime.now().isoformat()
    
    try:
        content_bytes, filename, mime_type = converter.convert(
            markdown_text=content,
            output_format=output_format,
            title=title,
            metadata=doc_metadata
        )
        
        logger.info(f"Documento generado: {filename} ({output_format})")
        return content_bytes, filename, mime_type
        
    except Exception as e:
        logger.error(f"Error generando documento: {e}")
        raise


def generate_summary_document(
    summary_text: str,
    recording_name: str,
    output_format: str,
    recording_date: Optional[str] = None,
    agent_name: Optional[str] = None,
    participants: Optional[List[str]] = None
) -> Tuple[bytes, str, str]:
    """
    Genera un documento de resumen de reunión.
    
    Args:
        summary_text: Texto del resumen (Markdown)
        recording_name: Nombre de la grabación
        output_format: Formato de salida
        recording_date: Fecha de la grabación
        agent_name: Nombre del agente que generó el resumen
        participants: Lista de participantes
        
    Returns:
        Tuple: (contenido_bytes, nombre_archivo, mime_type)
    """
    # Construir título
    title = f"Resumen - {recording_name}"
    
    # Preparar metadata
    metadata = {
        'recording_name': recording_name,
        'date': recording_date or datetime.now().strftime('%Y-%m-%d'),
        'agent': agent_name,
        'participants': participants or []
    }
    
    # Enriquecer el contenido si hay participantes
    enriched_content = summary_text
    if participants:
        participants_section = "\n\n## Participantes\n\n"
        for p in participants:
            participants_section += f"- {p}\n"
        enriched_content = participants_section + "\n---\n\n" + summary_text
    
    return generate_document(
        content=enriched_content,
        output_format=output_format,
        title=title,
        document_type='summary',
        metadata=metadata
    )


def generate_transcription_document(
    transcription_text: str,
    recording_name: str,
    output_format: str,
    recording_date: Optional[str] = None,
    duration: Optional[str] = None,
    language: Optional[str] = None,
    dialogues: Optional[List[Dict[str, Any]]] = None,
    include_timestamps: bool = False
) -> Tuple[bytes, str, str]:
    """
    Genera un documento de transcripción.
    
    Args:
        transcription_text: Texto de la transcripción o dialogues formateados
        recording_name: Nombre de la grabación
        output_format: Formato de salida
        recording_date: Fecha de la grabación
        duration: Duración de la grabación
        language: Idioma detectado
        dialogues: Lista de diálogos estructurados (opcional)
        include_timestamps: Si incluir timestamps en el documento
        
    Returns:
        Tuple: (contenido_bytes, nombre_archivo, mime_type)
    """
    title = f"Transcripción - {recording_name}"
    
    # Preparar metadata
    metadata = {
        'recording_name': recording_name,
        'date': recording_date or datetime.now().strftime('%Y-%m-%d'),
        'duration': duration,
        'language': language
    }
    
    # Si hay diálogos estructurados, formatearlos como Markdown
    if dialogues:
        formatted_content = _format_dialogues_as_markdown(dialogues, include_timestamps)
    else:
        formatted_content = transcription_text or ""
    
    # Asegurar que formatted_content no sea None
    if formatted_content is None:
        formatted_content = ""
    
    # Agregar información de la grabación
    header_info = ""
    if duration:
        header_info += f"**Duración:** {duration}\n"
    if language:
        header_info += f"**Idioma:** {language}\n"
    
    if header_info and formatted_content:
        formatted_content = header_info + "\n---\n\n" + formatted_content
    elif header_info:
        formatted_content = header_info
    
    return generate_document(
        content=formatted_content,
        output_format=output_format,
        title=title,
        document_type='transcription',
        metadata=metadata
    )


def _format_dialogues_as_markdown(dialogues: List[Dict[str, Any]], include_timestamps: bool = False) -> str:
    """
    Formatea diálogos estructurados como Markdown.
    
    Args:
        dialogues: Lista de diálogos [{speaker, text, start_time, speaker_name, ...}]
        include_timestamps: Si incluir timestamps en el formato
        
    Returns:
        Texto en formato Markdown
    """
    lines = []
    current_speaker = None
    
    for dialogue in dialogues:
        # Usar speaker_name si está disponible (nombres de participantes mapeados)
        speaker = dialogue.get('speaker_name') or dialogue.get('speaker', 'Unknown')
        text = dialogue.get('text', '').strip()
        timestamp = dialogue.get('start_time', '')
        
        if not text:
            continue
        
        # Agrupar por speaker
        if speaker != current_speaker:
            if current_speaker is not None:
                lines.append("")  # Línea en blanco entre speakers
            
            # Formatear timestamp si se solicita
            time_str = ""
            if include_timestamps and timestamp:
                try:
                    if isinstance(timestamp, (int, float)):
                        minutes = int(timestamp // 60)
                        seconds = int(timestamp % 60)
                        time_str = f" *[{minutes:02d}:{seconds:02d}]*"
                except:
                    pass
            
            lines.append(f"**{speaker}**{time_str}:")
            current_speaker = speaker
        
        lines.append(f"> {text}")
    
    return "\n".join(lines)


def generate_combined_document(
    summary_text: str,
    transcription_text: str,
    recording_name: str,
    output_format: str,
    recording_date: Optional[str] = None,
    include_transcription: bool = True
) -> Tuple[bytes, str, str]:
    """
    Genera un documento combinado con resumen y transcripción.
    
    Args:
        summary_text: Texto del resumen
        transcription_text: Texto de la transcripción
        recording_name: Nombre de la grabación
        output_format: Formato de salida
        recording_date: Fecha
        include_transcription: Si incluir la transcripción completa
        
    Returns:
        Tuple: (contenido_bytes, nombre_archivo, mime_type)
    """
    title = f"Reporte - {recording_name}"
    
    metadata = {
        'recording_name': recording_name,
        'date': recording_date or datetime.now().strftime('%Y-%m-%d'),
        'type': 'combined_report'
    }
    
    # Construir documento combinado
    content = f"""## Resumen Ejecutivo

{summary_text}

"""
    
    if include_transcription and transcription_text:
        content += f"""---

## Transcripción Completa

{transcription_text}
"""
    
    return generate_document(
        content=content,
        output_format=output_format,
        title=title,
        document_type='combined',
        metadata=metadata
    )


def get_dependencies_status() -> Dict[str, Any]:
    """
    Obtiene el estado de las dependencias para generación de documentos.
    
    Returns:
        Dict con estado de dependencias y formatos disponibles
    """
    deps = check_dependencies()
    formats = get_supported_formats()
    
    return {
        'dependencies': deps,
        'all_installed': all(deps.values()),
        'available_formats': list(formats.keys()),
        'formats_info': formats,
        'missing_dependencies': [k for k, v in deps.items() if not v]
    }

