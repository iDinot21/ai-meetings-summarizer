"""
Utilidades para procesamiento de archivos de audio.
Funciones para comprimir, normalizar y obtener informacion de archivos de audio.
Soporta conversion de formatos del navegador (WebM/Opus) a formatos compatibles.
"""

import os
import logging
import uuid
import subprocess
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

logger = logging.getLogger(__name__)

# Configuracion de audio
SAMPLE_RATE = 48000  # [Hz] sample rate de entrada comun
TARGET_SAMPLE_RATE = 16000  # [Hz] recomendado para transcripcion (Speechmatics)
OUTPUT_EXTENSION = ".flac"
OUTPUT_FORMAT = "FLAC"
OUTPUT_SUBTYPE = "PCM_16"

# Formatos que soundfile puede leer directamente
SOUNDFILE_SUPPORTED = {'.wav', '.flac', '.ogg', '.aiff', '.aif', '.au', '.raw', '.mp3'}

# Formatos que requieren conversion previa (del navegador u otros)
BROWSER_FORMATS = {'.webm', '.opus', '.m4a', '.aac', '.weba'}


def _find_ffmpeg():
    """
    Busca el ejecutable de ffmpeg en el sistema.
    Prioriza el ffmpeg incluido con imageio/moviepy.
    
    Returns:
        str: Ruta a ffmpeg
    """
    # Primero intentar con imageio_ffmpeg (incluido con moviepy)
    try:
        import imageio_ffmpeg
        ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
        if ffmpeg_path and os.path.exists(ffmpeg_path):
            return ffmpeg_path
    except ImportError:
        pass
    
    # Intentar obtener de moviepy config
    try:
        from moviepy.config import FFMPEG_BINARY
        if FFMPEG_BINARY and os.path.exists(FFMPEG_BINARY):
            return FFMPEG_BINARY
    except ImportError:
        pass
    
    # Intentar con ffmpeg en PATH
    try:
        result = subprocess.run(
            ['ffmpeg', '-version'],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            return 'ffmpeg'
    except (subprocess.SubprocessError, FileNotFoundError):
        pass
    
    # Buscar en ubicaciones comunes de Windows
    common_paths = [
        r'C:\ffmpeg\bin\ffmpeg.exe',
        r'C:\Program Files\ffmpeg\bin\ffmpeg.exe',
        r'C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe',
        os.path.expanduser(r'~\ffmpeg\bin\ffmpeg.exe'),
    ]
    
    for path in common_paths:
        if os.path.exists(path):
            return path
    
    return 'ffmpeg'  # Ultimo recurso: asumir que esta en PATH


def _is_browser_format(file_path):
    """
    Verifica si el archivo es un formato del navegador que requiere conversion.
    """
    ext = os.path.splitext(file_path)[1].lower()
    return ext in BROWSER_FORMATS


def _convert_to_wav_ffmpeg(source_path, output_dir=None):
    """
    Convierte un archivo de audio (WebM, Opus, etc.) a WAV usando ffmpeg directamente.
    Mas robusto que moviepy para archivos del navegador sin duracion en metadatos.
    
    Args:
        source_path (str): Ruta al archivo de audio original
        output_dir (str): Directorio de salida (opcional, usa el mismo del source)
    
    Returns:
        str: Ruta al archivo WAV convertido, o None si hay error
    """
    ffmpeg_path = _find_ffmpeg()
    
    try:
        if output_dir is None:
            output_dir = os.path.dirname(source_path)
        
        # Generar nombre unico para el archivo WAV temporal
        base_name = os.path.splitext(os.path.basename(source_path))[0]
        wav_filename = f"{base_name}_{uuid.uuid4().hex[:6]}.wav"
        wav_path = os.path.join(output_dir, wav_filename)
        
        logger.info("Convirtiendo %s a WAV usando ffmpeg...", source_path)
        
        # Comando ffmpeg para convertir a WAV 16kHz mono
        cmd = [
            ffmpeg_path,
            '-y',  # Sobrescribir sin preguntar
            '-i', source_path,  # Archivo de entrada
            '-vn',  # Sin video
            '-acodec', 'pcm_s16le',  # Codec PCM 16-bit
            '-ar', str(TARGET_SAMPLE_RATE),  # Sample rate 16kHz
            '-ac', '1',  # Mono
            wav_path  # Archivo de salida
        ]
        
        # Ejecutar ffmpeg
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300  # 5 minutos max
        )
        
        if result.returncode != 0:
            logger.error("ffmpeg error (code %d): %s", result.returncode, result.stderr)
            return None
        
        # Verificar que el archivo se creo
        if not os.path.exists(wav_path) or os.path.getsize(wav_path) == 0:
            logger.error("ffmpeg no genero archivo de salida valido")
            return None
        
        logger.info("Conversion completada: %s (%.2f KB)", wav_path, os.path.getsize(wav_path) / 1024)
        return wav_path
        
    except subprocess.TimeoutExpired:
        logger.error("Timeout al convertir %s (mas de 5 minutos)", source_path)
        return None
    except FileNotFoundError:
        logger.error("ffmpeg no encontrado. Instala ffmpeg y agregalo al PATH.")
        return None
    except Exception as exc:
        logger.error("Error al convertir %s a WAV: %s", source_path, exc, exc_info=True)
        return None


def _find_ffprobe():
    """
    Busca el ejecutable de ffprobe en el sistema.
    
    Returns:
        str: Ruta a ffprobe o None si no se encuentra
    """
    ffmpeg_path = _find_ffmpeg()
    
    # ffprobe suele estar junto a ffmpeg
    if ffmpeg_path and ffmpeg_path != 'ffmpeg':
        ffprobe_path = ffmpeg_path.replace('ffmpeg', 'ffprobe')
        if os.path.exists(ffprobe_path):
            return ffprobe_path
    
    # Intentar ffprobe en PATH
    try:
        result = subprocess.run(
            ['ffprobe', '-version'],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            return 'ffprobe'
    except (subprocess.SubprocessError, FileNotFoundError):
        pass
    
    return None


def _get_duration_ffmpeg_fallback(file_path):
    """
    Obtiene la duracion decodificando el archivo con ffmpeg.
    Usado como fallback cuando ffprobe no esta disponible.
    
    Args:
        file_path (str): Ruta al archivo de audio
        
    Returns:
        float: Duracion en segundos, o None si hay error
    """
    ffmpeg_path = _find_ffmpeg()
    
    try:
        # Usar ffmpeg para decodificar y reportar duracion
        cmd = [
            ffmpeg_path,
            '-i', file_path,
            '-f', 'null',
            '-'
        ]
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=60
        )
        
        # Buscar "time=" en stderr que muestra el tiempo procesado
        import re
        time_matches = re.findall(r'time=(\d+):(\d+):(\d+\.\d+)', result.stderr)
        if time_matches:
            last_time = time_matches[-1]
            hours, minutes, seconds = float(last_time[0]), float(last_time[1]), float(last_time[2])
            return hours * 3600 + minutes * 60 + seconds
        
        return None
        
    except Exception as exc:
        logger.warning("Error al obtener duracion con ffmpeg fallback: %s", exc)
        return None


def _get_duration_ffprobe(file_path):
    """
    Obtiene la duracion de un archivo usando ffprobe.
    Funciona incluso cuando los metadatos no tienen duracion.
    
    Args:
        file_path (str): Ruta al archivo de audio
        
    Returns:
        float: Duracion en segundos, o None si hay error
    """
    ffprobe_path = _find_ffprobe()
    
    if not ffprobe_path:
        # Si no hay ffprobe, usar ffmpeg para obtener duracion aproximada
        return _get_duration_ffmpeg_fallback(file_path)
    
    try:
        # Comando ffprobe para obtener duracion
        cmd = [
            ffprobe_path,
            '-v', 'error',
            '-show_entries', 'format=duration',
            '-of', 'default=noprint_wrappers=1:nokey=1',
            file_path
        ]
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        if result.returncode == 0 and result.stdout.strip():
            duration = float(result.stdout.strip())
            if duration > 0:
                return duration
        
        # Si no se obtuvo duracion, intentar decodificando todo el archivo
        cmd_decode = [
            ffprobe_path,
            '-v', 'error',
            '-select_streams', 'a:0',
            '-show_entries', 'stream=duration',
            '-of', 'default=noprint_wrappers=1:nokey=1',
            file_path
        ]
        
        result = subprocess.run(
            cmd_decode,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        if result.returncode == 0 and result.stdout.strip():
            try:
                return float(result.stdout.strip())
            except ValueError:
                pass
        
        return None
        
    except Exception as exc:
        logger.warning("Error al obtener duracion con ffprobe: %s", exc)
        return None


def _prepare_audio_for_storage(audio_array, source_rate=SAMPLE_RATE):
    """
    Re-muestrea y normaliza el audio para reducir tamano sin perder calidad.
    
    Args:
        audio_array (numpy.array): Array con datos de audio
        source_rate (int): Frecuencia de muestreo original
    
    Returns:
        tuple: (audio_procesado, frecuencia_final)
    """
    if audio_array.size == 0:
        return audio_array, source_rate

    processed = audio_array.astype(np.float32)

    if source_rate != TARGET_SAMPLE_RATE:
        processed = resample_poly(processed, TARGET_SAMPLE_RATE, source_rate)
        final_rate = TARGET_SAMPLE_RATE
    else:
        final_rate = source_rate

    max_val = np.max(np.abs(processed))
    if max_val > 0:
        processed = processed / max_val

    return processed.astype(np.float32), final_rate


def get_audio_duration(file_path):
    """
    Obtiene la duracion de un archivo de audio en segundos.
    Soporta formatos del navegador (WebM, Opus) usando ffprobe.
    
    Args:
        file_path (str): Ruta al archivo de audio
        
    Returns:
        float: Duracion en segundos, o None si hay error
    """
    # Para formatos del navegador, usar ffprobe
    if _is_browser_format(file_path):
        duration = _get_duration_ffprobe(file_path)
        if duration:
            return duration
        logger.warning("No se pudo obtener duracion de %s", file_path)
        return None
    
    # Para formatos soportados por soundfile
    try:
        info = sf.info(file_path)
        return info.duration
    except Exception as exc:
        # Intentar con ffprobe como fallback
        duration = _get_duration_ffprobe(file_path)
        if duration:
            return duration
        logger.error("Error al obtener duracion del archivo %s: %s", file_path, exc)
        return None


def compress_audio_file(source_path, target_extension=OUTPUT_EXTENSION):
    """
    Convierte y comprime un archivo de audio a formato FLAC optimizado para transcripcion.
    Soporta formatos del navegador (WebM/Opus) mediante conversion automatica con ffmpeg.
    
    Args:
        source_path (str): Ruta al archivo de audio original
        target_extension (str): Extension del archivo de salida (default: .flac)
    
    Returns:
        str: Ruta al archivo comprimido, o la ruta original si hay error
    """
    if not os.path.exists(source_path):
        logger.warning("No se encontro el archivo para comprimir: %s", source_path)
        return source_path

    temp_wav_path = None
    file_to_process = source_path
    
    try:
        # Si es un formato del navegador, convertir primero a WAV con ffmpeg
        if _is_browser_format(source_path):
            logger.info("Formato del navegador detectado, convirtiendo: %s", source_path)
            temp_wav_path = _convert_to_wav_ffmpeg(source_path)
            
            if temp_wav_path is None:
                logger.error("No se pudo convertir el archivo del navegador: %s", source_path)
                return source_path
            
            file_to_process = temp_wav_path
        
        # Leer el archivo de audio (ahora en formato WAV)
        data, sample_rate = sf.read(file_to_process, always_2d=False)

        if data.size == 0:
            logger.warning("Archivo vacio, se omite compresion: %s", source_path)
            if temp_wav_path and os.path.exists(temp_wav_path):
                os.remove(temp_wav_path)
            return source_path

        # Convertir a mono si es estereo
        if len(data.shape) > 1:
            data = data.mean(axis=1)

        # Procesar y normalizar
        processed_audio, processed_rate = _prepare_audio_for_storage(data, sample_rate)

        # Determinar ruta de salida
        target_path = os.path.splitext(source_path)[0] + target_extension

        # Guardar como FLAC comprimido
        sf.write(
            file=target_path,
            data=processed_audio,
            samplerate=processed_rate,
            format=OUTPUT_FORMAT,
            subtype=OUTPUT_SUBTYPE,
        )

        # Limpiar archivos temporales y originales
        if temp_wav_path and os.path.exists(temp_wav_path):
            os.remove(temp_wav_path)
        
        if target_path != source_path and os.path.exists(source_path):
            os.remove(source_path)

        logger.info("Audio comprimido exitosamente: %s -> %s (%.2f KB)", 
                   source_path, target_path, os.path.getsize(target_path) / 1024)
        return target_path

    except Exception as exc:
        logger.error("Error al comprimir archivo %s: %s", source_path, exc, exc_info=True)
        # Limpiar archivo temporal si existe
        if temp_wav_path and os.path.exists(temp_wav_path):
            try:
                os.remove(temp_wav_path)
            except:
                pass
        return source_path


def get_audio_info(file_path):
    """
    Obtiene informacion detallada de un archivo de audio.
    Soporta formatos del navegador (WebM, Opus).
    
    Args:
        file_path (str): Ruta al archivo de audio
        
    Returns:
        dict: Informacion del archivo (duracion, sample_rate, channels, format)
              o None si hay error
    """
    # Para formatos del navegador, usar ffprobe
    if _is_browser_format(file_path):
        duration = _get_duration_ffprobe(file_path)
        ext = os.path.splitext(file_path)[1].upper().replace('.', '')
        return {
            'duration': duration,
            'sample_rate': 48000,  # Asumido para formatos del navegador
            'channels': 2,  # Asumido estereo
            'format': ext,
            'subtype': 'browser_audio',
            'frames': int(duration * 48000) if duration else 0
        }
    
    # Para formatos soportados por soundfile
    try:
        info = sf.info(file_path)
        return {
            'duration': info.duration,
            'sample_rate': info.samplerate,
            'channels': info.channels,
            'format': info.format,
            'subtype': info.subtype,
            'frames': info.frames
        }
    except Exception as exc:
        logger.error("Error al obtener info del archivo %s: %s", file_path, exc)
        return None


def is_supported_audio_format(file_path):
    """
    Verifica si el formato de audio es soportado (directamente o via conversion).
    
    Args:
        file_path (str): Ruta al archivo de audio
        
    Returns:
        bool: True si el formato es soportado
    """
    ext = os.path.splitext(file_path)[1].lower()
    return ext in SOUNDFILE_SUPPORTED or ext in BROWSER_FORMATS
