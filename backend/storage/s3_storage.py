"""
Abstracciones para interactuar con S3 y manejar las grabaciones.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

import boto3
from botocore.exceptions import BotoCoreError, ClientError

logger = logging.getLogger(__name__)

_s3_client = None


def is_s3_available() -> bool:
    """
    Indica si hay configuración mínima para intentar usar S3.
    """
    return bool(os.getenv("S3_BUCKET_RECORDINGS"))


def _get_bucket_name() -> str:
    bucket = os.getenv("S3_BUCKET_RECORDINGS")
    if not bucket:
        raise RuntimeError("S3_BUCKET_RECORDINGS no está configurado")
    return bucket


def _get_client():
    global _s3_client
    if _s3_client is not None:
        return _s3_client

    session_kwargs = {}
    region = os.getenv("AWS_REGION")
    if region:
        session_kwargs["region_name"] = region

    endpoint_url = os.getenv("S3_ENDPOINT_URL")

    _s3_client = boto3.client(
        "s3",
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
        aws_session_token=os.getenv("AWS_SESSION_TOKEN"),
        endpoint_url=endpoint_url,
        **session_kwargs,
    )
    return _s3_client


def build_recording_key(upload_date: datetime, original_filename: str) -> str:
    """
    Construye el nombre único del objeto usando la fecha de carga y el nombre original.
    """
    prefix = os.getenv("S3_RECORDINGS_PREFIX", "recordings")
    prefix = prefix.strip("/")
    ext = Path(original_filename).suffix.lower() or ".wav"
    timestamp = upload_date.strftime("%Y%m%d_%H%M%S")
    random_token = uuid.uuid4().hex[:8]
    base = f"{timestamp}_{random_token}{ext}"
    if prefix:
        return f"{prefix}/{base}"
    return base


def _build_s3_uri(object_key: str) -> str:
    bucket = _get_bucket_name()
    return f"s3://{bucket}/{object_key}"


def upload_file_to_s3(
    local_path: str, object_key: str, mimetype: Optional[str] = None
) -> Optional[str]:
    """
    Sube un archivo local a S3. Devuelve la URI s3://... si se logró subir.
    """
    if not is_s3_available():
        return None

    extra_args = {}
    if mimetype:
        extra_args["ContentType"] = mimetype

    try:
        _get_client().upload_file(
            Filename=local_path,
            Bucket=_get_bucket_name(),
            Key=object_key,
            ExtraArgs=extra_args or None,
        )
        return _build_s3_uri(object_key)
    except (BotoCoreError, ClientError, FileNotFoundError) as exc:
        logger.error("Error al subir archivo a S3: %s", exc, exc_info=True)
        return None


def extract_key_from_identifier(identifier: str) -> str:
    """
    Normaliza un identificador (key puro o URI s3://bucket/key) y devuelve el key.
    """
    if not identifier:
        return ""

    if identifier.startswith("s3://"):
        without_scheme = identifier[5:]
        parts = without_scheme.split("/", 1)
        return parts[1] if len(parts) == 2 else ""

    # Si se pasó solo el key, regresarlo tal cual
    return identifier


def download_file_from_s3(identifier: str, destination_path: str) -> bool:
    """
    Descarga un objeto de S3 hacia destination_path (sobrescribe si existe).
    """
    if not is_s3_available():
        return False

    object_key = extract_key_from_identifier(identifier)
    if not object_key:
        return False

    try:
        _get_client().download_file(
            Bucket=_get_bucket_name(),
            Key=object_key,
            Filename=destination_path,
        )
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("No se pudo descargar %s de S3: %s", object_key, exc, exc_info=True)
        return False


def delete_file_from_s3(identifier: str) -> bool:
    """
    Elimina un objeto del bucket.
    """
    if not is_s3_available():
        return False

    object_key = extract_key_from_identifier(identifier)
    if not object_key:
        return False

    try:
        _get_client().delete_object(Bucket=_get_bucket_name(), Key=object_key)
        return True
    except (BotoCoreError, ClientError) as exc:
        logger.error("No se pudo eliminar %s en S3: %s", object_key, exc, exc_info=True)
        return False


def ensure_local_file(identifier: str, upload_dir: str) -> Tuple[Optional[str], bool]:
    """
    Garantiza que exista una copia local. Si no existe, intenta descargarla desde S3.
    
    Returns:
        (ruta_local, es_archivo_temporal)
    """
    sanitized_name = os.path.basename(identifier)
    local_candidate = os.path.join(upload_dir, sanitized_name)
    
    if os.path.exists(local_candidate):
        return local_candidate, False
    
    if not is_s3_available():
        return None, False
    
    temp_ext = Path(sanitized_name).suffix or ".tmp"
    temp_filename = f"tmp_{uuid.uuid4().hex}{temp_ext}"
    temp_path = os.path.join(upload_dir, temp_filename)
    
    if download_file_from_s3(identifier, temp_path):
        return temp_path, True
    
    return None, False


def generate_presigned_get_url(identifier: str, expires_in: int = 300) -> Optional[str]:
    """
    Genera una URL firmada temporal para descargar un objeto.
    """
    if not is_s3_available():
        return None

    object_key = extract_key_from_identifier(identifier)
    if not object_key:
        return None

    try:
        return _get_client().generate_presigned_url(
            ClientMethod="get_object",
            Params={"Bucket": _get_bucket_name(), "Key": object_key},
            ExpiresIn=expires_in,
        )
    except (BotoCoreError, ClientError) as exc:
        logger.error("No se pudo generar URL firmada para %s: %s", object_key, exc, exc_info=True)
        return None

