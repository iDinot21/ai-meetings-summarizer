"""
Servicio de transcripcion de audio usando Speechmatics API
OPTIMIZADO: Configuraciones flexibles para balancear velocidad vs precision
"""

from speechmatics.models import ConnectionSettings
from speechmatics.batch_client import BatchClient
from httpx import HTTPStatusError
import logging
import os
import time

logger = logging.getLogger(__name__)

# ============================================================================
# CONFIGURACION DE SPEECHMATICS (via variables de entorno)
# ============================================================================

# Operating point: 'standard' (rapido) vs 'enhanced' (preciso, +30-50% tiempo)
SPEECHMATICS_OPERATING_POINT = os.getenv("SPEECHMATICS_OPERATING_POINT", "enhanced")

# Diarization: 'speaker' (identificar hablantes, +20-40% tiempo) o 'none'
SPEECHMATICS_DIARIZATION = os.getenv("SPEECHMATICS_DIARIZATION", "speaker")

# Entidades: detectar nombres, lugares, etc. (+5-10% tiempo)
SPEECHMATICS_ENABLE_ENTITIES = os.getenv("SPEECHMATICS_ENABLE_ENTITIES", "true").lower() == "true"

# Resumen automatico de Speechmatics (+10-20% tiempo)
SPEECHMATICS_ENABLE_SUMMARY = os.getenv("SPEECHMATICS_ENABLE_SUMMARY", "true").lower() == "true"

# Tipo de resumen: 'brief' (rapido) o 'detailed' (completo)
SPEECHMATICS_SUMMARY_LENGTH = os.getenv("SPEECHMATICS_SUMMARY_LENGTH", "detailed")


def transcribir_audio_service(
    archivo_audio, 
    api_key, 
    idioma, 
    enable_summarization=None,
    operating_point=None,
    enable_diarization=None,
    enable_entities=None,
    fast_mode=False
):
    """
    Transcribe un archivo de audio usando Speechmatics API (modo batch)
    
    OPTIMIZADO: Permite configurar features para balancear velocidad vs precision.
    
    Args:
        archivo_audio (str): Ruta al archivo de audio (mp3, wav, m4a, etc.)
        api_key (str): Tu clave API de Speechmatics
        idioma (str): Codigo del idioma ('es', 'en', etc.)
        enable_summarization (bool): Habilitar resumen automatico (default: env var)
        operating_point (str): 'standard' (rapido) o 'enhanced' (preciso)
        enable_diarization (bool): Identificar hablantes (default: env var)
        enable_entities (bool): Detectar entidades (default: env var)
        fast_mode (bool): Si True, usa config optimizada para velocidad
    
    Returns:
        dict: Diccionario con la transcripcion, resumen y metadatos, o None si hay error
    
    Tiempos aproximados para audio de 36 min:
        - fast_mode=True:  ~2-2.5 min (standard, sin diarization, sin summary)
        - fast_mode=False: ~3.5-4 min (enhanced, con diarization, con summary)
    """
    start_time = time.time()
    
    # Modo rapido: override de todas las configuraciones
    if fast_mode:
        operating_point = "standard"
        enable_diarization = False
        enable_summarization = False
        enable_entities = False
        logger.info("Speechmatics: Modo rapido activado (standard, sin diarization, sin summary)")
    else:
        # Usar valores proporcionados o defaults de env vars
        operating_point = operating_point or SPEECHMATICS_OPERATING_POINT
        enable_diarization = enable_diarization if enable_diarization is not None else (SPEECHMATICS_DIARIZATION == "speaker")
        enable_summarization = enable_summarization if enable_summarization is not None else SPEECHMATICS_ENABLE_SUMMARY
        enable_entities = enable_entities if enable_entities is not None else SPEECHMATICS_ENABLE_ENTITIES
    
    # Configurar la conexion
    settings = ConnectionSettings(
        url="https://asr.api.speechmatics.com/v2",
        auth_token=api_key,
    )
    
    # Configuracion de la transcripcion
    transcription_config = {
        "language": idioma,
        "operating_point": operating_point,
    }
    
    # Diarization (identificar hablantes)
    if enable_diarization:
        transcription_config["diarization"] = "speaker"
    
    # Entidades (nombres, lugares, etc.)
    if enable_entities:
        transcription_config["enable_entities"] = True
    
    config = {
        "type": "transcription",
        "transcription_config": transcription_config
    }
    
    # Summarization
    if enable_summarization:
        config["summarization_config"] = {
            "content_type": "auto",
            "summary_length": SPEECHMATICS_SUMMARY_LENGTH,
            "summary_type": "bullets"
        }
    
    # Log configuracion
    logger.info(
        f"Speechmatics config: operating_point={operating_point}, "
        f"diarization={enable_diarization}, entities={enable_entities}, "
        f"summarization={enable_summarization}"
    )
    
    try:
        with BatchClient(settings) as client:
            try:
                # Enviar el trabajo de transcripcion
                submit_start = time.time()
                job_id = client.submit_job(
                    audio=archivo_audio,
                    transcription_config=config,
                )
                submit_time = time.time() - submit_start
                logger.info(f"Speechmatics job {job_id} enviado en {submit_time:.2f}s")
                
                # Esperar a que se complete
                wait_start = time.time()
                transcript = client.wait_for_completion(job_id, transcription_format="json-v2")
                wait_time = time.time() - wait_start
                
                total_time = time.time() - start_time
                logger.info(
                    f"Speechmatics completado: job={job_id}, "
                    f"wait={wait_time:.2f}s, total={total_time:.2f}s"
                )
                
                return transcript
                
            except HTTPStatusError as e:
                if e.response.status_code == 401:
                    logger.error("API key invalida - Verifica tu SPEECHMATICS_API_KEY")
                    return None
                elif e.response.status_code == 400:
                    error_detail = e.response.json().get("detail", "Error desconocido")
                    logger.error(f"Error en la solicitud: {error_detail}")
                    return None
                else:
                    logger.error(f"Error HTTP {e.response.status_code}: {str(e)}")
                    raise e
                    
    except FileNotFoundError:
        logger.error(f"No se encontro el archivo '{archivo_audio}'")
        return None
    except Exception as e:
        logger.error(f"Error inesperado en transcripcion: {str(e)}")
        return None


def transcribir_audio_rapido(archivo_audio, api_key, idioma):
    """
    Version RAPIDA de transcripcion - prioriza velocidad sobre precision.
    
    Usa: standard operating point, sin diarization, sin summary, sin entities.
    
    Ideal para:
    - Audio de un solo hablante
    - Cuando no necesitas resumen automatico de Speechmatics
    - Cuando la velocidad es mas importante que la precision
    
    Args:
        archivo_audio (str): Ruta al archivo de audio
        api_key (str): API key de Speechmatics
        idioma (str): Codigo del idioma
        
    Returns:
        dict: Resultado de transcripcion
        
    Mejora de tiempo: ~40-50% mas rapido que el modo estandar
    """
    return transcribir_audio_service(
        archivo_audio=archivo_audio,
        api_key=api_key,
        idioma=idioma,
        fast_mode=True
    )


def transcribir_audio_preciso(archivo_audio, api_key, idioma):
    """
    Version PRECISA de transcripcion - maxima calidad.
    
    Usa: enhanced operating point, con diarization, con summary, con entities.
    
    Ideal para:
    - Reuniones con multiples participantes
    - Cuando necesitas el resumen de Speechmatics
    - Cuando la precision es mas importante que la velocidad
    
    Args:
        archivo_audio (str): Ruta al archivo de audio
        api_key (str): API key de Speechmatics
        idioma (str): Codigo del idioma
        
    Returns:
        dict: Resultado de transcripcion con todas las features
    """
    return transcribir_audio_service(
        archivo_audio=archivo_audio,
        api_key=api_key,
        idioma=idioma,
        operating_point="enhanced",
        enable_diarization=True,
        enable_summarization=True,
        enable_entities=True
    )


def extraer_resumen_speechmatics(resultado):
    """
    Extrae el resumen generado por Speechmatics (si está disponible)
    
    Args:
        resultado (dict): Resultado JSON de Speechmatics
    
    Returns:
        dict: Resumen de Speechmatics o None si no está disponible
    """
    if not resultado:
        return None
    
    # El resumen de Speechmatics viene en la sección 'summary'
    summary = resultado.get('summary', {})
    
    if not summary:
        return None
    
    return {
        'content': summary.get('content', ''),
        'summary_type': summary.get('summary_type', 'bullets'),
        'summary_length': summary.get('summary_length', 'detailed')
    }


def procesar_transcripcion_para_texto(resultado):
    """
    Procesa el resultado de la transcripción y lo convierte en texto plano
    
    Args:
        resultado (dict): Resultado JSON de Speechmatics
    
    Returns:
        str: Texto completo de la transcripción con hablantes identificados
    """
    
    if not resultado:
        return ""
    
    # Extraer el texto completo
    resultados = resultado.get('results', [])
    
    texto_completo = ""
    hablante_actual = None
    
    for resultado_item in resultados:
        if resultado_item['type'] == 'word':
            # El speaker está dentro de alternatives[0] en el formato json-v2
            alternative = resultado_item.get('alternatives', [{}])[0]
            
            # Cambio de hablante
            if 'speaker' in alternative:
                hablante = alternative['speaker']
                if hablante != hablante_actual:
                    hablante_actual = hablante
                    texto_completo += f"\n\n[SPEAKER_{hablante}]"
            
            # Añadir palabra
            texto_completo += alternative.get('content', '')
            
            # Añadir espacio si es necesario
            if resultado_item.get('is_eos', False):
                texto_completo += ". "
            else:
                texto_completo += " "
    
    return texto_completo.strip()


def procesar_transcripcion_estructurada(resultado):
    """
    Procesa el resultado de la transcripción y lo convierte en una estructura de diálogos
    
    Args:
        resultado (dict): Resultado JSON de Speechmatics
    
    Returns:
        list: Lista de diálogos con información de hablante y texto
    """
    
    if not resultado:
        return []
    
    # Extraer el texto completo
    resultados = resultado.get('results', [])
    
    dialogos = []
    hablante_actual = None
    texto_actual = ""
    
    for resultado_item in resultados:
        if resultado_item['type'] == 'word':
            # El speaker está dentro de alternatives[0] en el formato json-v2
            alternative = resultado_item.get('alternatives', [{}])[0]
            
            # Cambio de hablante
            if 'speaker' in alternative:
                hablante = alternative['speaker']
                
                if hablante != hablante_actual:
                    # Guardar el diálogo anterior si existe
                    if hablante_actual is not None and texto_actual.strip():
                        dialogos.append({
                            'speaker': hablante_actual,
                            'text': texto_actual.strip()
                        })
                    
                    # Iniciar nuevo diálogo
                    hablante_actual = hablante
                    texto_actual = ""
            
            # Añadir palabra
            texto_actual += alternative.get('content', '')
            
            # Añadir espacio si es necesario
            if resultado_item.get('is_eos', False):
                texto_actual += ". "
            else:
                texto_actual += " "
    
    # Guardar el último diálogo
    if hablante_actual is not None and texto_actual.strip():
        dialogos.append({
            'speaker': hablante_actual,
            'text': texto_actual.strip()
        })
    
    return dialogos