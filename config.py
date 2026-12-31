"""
Configuracion centralizada de la aplicacion Audio Summarizer.

Este modulo centraliza todas las configuraciones dispersas:
- Variables de entorno
- Constantes de la aplicacion
- Configuraciones de servicios externos

Uso:
    from config import config
    max_mb = config.MAX_UPLOAD_MB
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Cargar variables de entorno desde backend/.env
_backend_env_path = os.path.join(os.path.dirname(__file__), 'backend', '.env')
if os.path.exists(_backend_env_path):
    load_dotenv(_backend_env_path)


class Config:
    """Configuracion centralizada de la aplicacion."""
    
    # =========================================================================
    # RUTAS BASE
    # =========================================================================
    BASE_DIR = Path(__file__).parent
    BACKEND_DIR = BASE_DIR / 'backend'
    FRONTEND_DIR = BASE_DIR / 'frontend'
    UPLOAD_FOLDER = str(BASE_DIR / 'uploads')
    
    # =========================================================================
    # CONFIGURACION DE UPLOADS
    # =========================================================================
    MAX_UPLOAD_MB = int(os.getenv('MAX_UPLOAD_MB', '750'))
    MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
    
    # Extensiones permitidas para audio y video
    ALLOWED_EXTENSIONS = {
        # Formatos de audio
        'mp3', 'wav', 'm4a', 'ogg', 'flac', 'aac', 'wma', 'webm', 'weba', 'opus',
        # Formatos de video
        'mp4', 'avi', 'mov', 'mkv', 'flv', 'wmv', 'mpeg', 'mpg', '3gp', 'm4v', 'ts'
    }
    
    # =========================================================================
    # CONFIGURACION DE AUTENTICACION
    # =========================================================================
    # JWT Configuration
    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY')
    JWT_EXPIRATION_HOURS = int(os.getenv('JWT_EXPIRATION_HOURS', '24'))
    # Ventana de tiempo (en horas) en la que se puede renovar un token expirado
    # Permite renovar tokens hasta X horas despues de su expiracion
    JWT_REFRESH_WINDOW_HOURS = int(os.getenv('JWT_REFRESH_WINDOW_HOURS', '168'))  # 7 dias
    # Tiempo antes de expiracion (en minutos) para renovar automaticamente el token
    JWT_AUTO_REFRESH_MINUTES = int(os.getenv('JWT_AUTO_REFRESH_MINUTES', '30'))
    
    # =========================================================================
    # CONFIGURACION DEL SERVIDOR
    # =========================================================================
    PORT = int(os.getenv('PORT', '5000'))
    DEBUG = os.getenv('DEBUG', 'False').lower() == 'true'
    HOST = os.getenv('HOST', '0.0.0.0')

    # =========================================================================
    # LOGGING
    # =========================================================================
    # Valores recomendados en produccion:
    # - WARNING: reduce ruido manteniendo warnings/errores
    # - ERROR: solo errores
    # - OFF: deshabilita logging (no recomendado para diagnostico)
    LOG_LEVEL = os.getenv('LOG_LEVEL', 'WARNING').upper()

    # =========================================================================
    # CONFIGURACION PARA PROXIES (Nginx / ALB / Cloudflare)
    # =========================================================================
    # Si la app esta detras de un reverse proxy, habilitar ProxyFix permite
    # que Flask/Werkzeug use correctamente X-Forwarded-For/Proto/Host/Port.
    #
    # IMPORTANT: Ajustar los counts segun tu cadena real de proxies.
    # Ejemplo tipico: Nginx -> gunicorn/app => x_for=1, x_proto=1, x_host=1
    PROXY_FIX_ENABLED = os.getenv('PROXY_FIX_ENABLED', 'true').lower() == 'true'
    PROXY_FIX_X_FOR = int(os.getenv('PROXY_FIX_X_FOR', '1'))
    PROXY_FIX_X_PROTO = int(os.getenv('PROXY_FIX_X_PROTO', '1'))
    PROXY_FIX_X_HOST = int(os.getenv('PROXY_FIX_X_HOST', '1'))
    PROXY_FIX_X_PORT = int(os.getenv('PROXY_FIX_X_PORT', '1'))
    
    # =========================================================================
    # CONFIGURACION DE SEGURIDAD (CORS)
    # =========================================================================
    # En desarrollo: "*" permite cualquier origen
    # En produccion: especificar dominios permitidos separados por coma
    # Ejemplo: "https://app.example.com,https://admin.example.com"
    CORS_ORIGINS = os.getenv('CORS_ORIGINS', '*')
    
    @classmethod
    def get_cors_origins(cls):
        """Retorna lista de origenes permitidos para CORS."""
        if cls.CORS_ORIGINS == '*':
            return '*'
        return [origin.strip() for origin in cls.CORS_ORIGINS.split(',') if origin.strip()]
    
    # =========================================================================
    # CONFIGURACION DE RATE LIMITING
    # =========================================================================
    # Limites por defecto (pueden ser sobreescritos por variable de entorno)
    # NOTA: el limite por defecto se aplica a TODA la app (incluye assets),
    # por eso debe ser alto o deben eximirse rutas estaticas.
    RATELIMIT_DEFAULT = os.getenv('RATELIMIT_DEFAULT')
    RATELIMIT_LOGIN = os.getenv('RATELIMIT_LOGIN')
    RATELIMIT_API = os.getenv('RATELIMIT_API')
    RATELIMIT_STORAGE_URI = os.getenv('RATELIMIT_STORAGE_URI')

    # =========================================================================
    # CONFIGURACION DE REDIS Y COLAS (RQ)
    # =========================================================================
    # URL de conexion a Redis. Formatos soportados:
    # - redis://localhost:6379/0 (local sin password)
    # - redis://:password@host:port/db (con password)
    # - rediss://... (SSL, requerido por Redis Cloud)
    # 
    # Proveedores gratuitos/baratos:
    # - Redis Cloud: https://redis.com/try-free/ (30MB gratis)
    # - Railway: https://railway.app ($5/mes)
    # - Render: https://render.com ($7/mes)
    REDIS_URL = os.getenv('REDIS_URL', 'redis://localhost:6379/0')
    
    # Nombres de las colas (prioridad de mayor a menor)
    RQ_QUEUES = os.getenv('RQ_QUEUES', 'critical,high,default,low').split(',')
    RQ_DEFAULT_QUEUE = os.getenv('RQ_DEFAULT_QUEUE', 'default')
    
    # Timeout por defecto para jobs (en segundos)
    # Transcripciones largas pueden tomar varios minutos
    RQ_JOB_TIMEOUT = int(os.getenv('RQ_JOB_TIMEOUT', '1800'))  # 30 minutos
    
    # Tiempo que se guardan los resultados de jobs completados
    RQ_RESULT_TTL = int(os.getenv('RQ_RESULT_TTL', '86400'))  # 24 horas
    
    # Configuracion de reintentos
    RQ_MAX_RETRIES = int(os.getenv('RQ_MAX_RETRIES', '3'))
    RQ_RETRY_DELAYS = [int(x) for x in os.getenv('RQ_RETRY_DELAYS', '60,300,900').split(',')]
    
    # Habilitar fallback a ThreadPool si Redis no esta disponible
    # Util para desarrollo local sin Redis
    RQ_FALLBACK_TO_SYNC = os.getenv('RQ_FALLBACK_TO_SYNC', 'true').lower() == 'true'
    
    # =========================================================================
    # CONTROL DE CONCURRENCIA (LEGACY - para fallback)
    # =========================================================================
    # Estos valores se usan si Redis no esta disponible y RQ_FALLBACK_TO_SYNC=true
    BACKGROUND_MAX_WORKERS = int(os.getenv('BACKGROUND_MAX_WORKERS', '2'))
    BACKGROUND_MAX_PENDING = int(os.getenv('BACKGROUND_MAX_PENDING', '10'))
    
    # =========================================================================
    # API KEYS
    # =========================================================================
    SPEECHMATICS_API_KEY = os.getenv('SPEECHMATICS_API_KEY')
    OPENAI_API_KEY = os.getenv('OPENAI_API_KEY')
    
    # =========================================================================
    # CONFIGURACION DE BASE DE DATOS
    # =========================================================================
    DATABASE_URL = os.getenv('DATABASE_URL')
    DB_POOL_MIN_CONN = int(os.getenv('DB_POOL_MIN_CONN', '2'))
    DB_POOL_MAX_CONN = int(os.getenv('DB_POOL_MAX_CONN', '10'))
    
    # =========================================================================
    # CONFIGURACION DE S3/AWS
    # =========================================================================
    S3_BUCKET_RECORDINGS = os.getenv('S3_BUCKET_RECORDINGS')
    AWS_REGION = os.getenv('AWS_REGION')
    AWS_ACCESS_KEY_ID = os.getenv('AWS_ACCESS_KEY_ID')
    AWS_SECRET_ACCESS_KEY = os.getenv('AWS_SECRET_ACCESS_KEY')
    AWS_SESSION_TOKEN = os.getenv('AWS_SESSION_TOKEN')
    S3_ENDPOINT_URL = os.getenv('S3_ENDPOINT_URL')
    
    # =========================================================================
    # CONFIGURACION DE PINECONE
    # =========================================================================
    PINECONE_API_KEY = os.getenv('PINECONE_API_KEY')
    PINECONE_INDEX_NAME = os.getenv('PINECONE_INDEX_NAME', 'audio-summarizer-index')
    PINECONE_ENVIRONMENT = os.getenv('PINECONE_ENVIRONMENT', 'us-east-1')
    PINECONE_EMBEDDING_MODEL = os.getenv('PINECONE_EMBEDDING_MODEL', 'multilingual-e5-large')
    EMBEDDING_DIMENSION = 1024
    
    # =========================================================================
    # CONFIGURACION DE CHUNKING
    # =========================================================================
    MAX_TEXT_LENGTH = int(os.getenv('MAX_TEXT_LENGTH', '8000'))
    CHUNK_OVERLAP = int(os.getenv('CHUNK_OVERLAP', '300'))
    CHUNK_SIZE = int(os.getenv('CHUNK_SIZE', '1500'))
    DEFAULT_CHUNKING_STRATEGY = os.getenv('DEFAULT_CHUNKING_STRATEGY', 'combined')
    
    # =========================================================================
    # CONFIGURACION DE BUSQUEDA
    # =========================================================================
    DEFAULT_TOP_K = int(os.getenv('DEFAULT_TOP_K', '5'))
    MIN_SIMILARITY_THRESHOLD = float(os.getenv('MIN_SIMILARITY_THRESHOLD', '0.7'))
    
    # =========================================================================
    # METODOS DE VALIDACION
    # =========================================================================
    
    @classmethod
    def is_s3_available(cls) -> bool:
        """Verifica si S3 esta configurado."""
        return bool(cls.S3_BUCKET_RECORDINGS)
    
    @classmethod
    def is_database_configured(cls) -> bool:
        """Verifica si la base de datos esta configurada."""
        return bool(cls.DATABASE_URL)
    
    @classmethod
    def is_speechmatics_configured(cls) -> bool:
        """Verifica si Speechmatics esta configurado."""
        return bool(cls.SPEECHMATICS_API_KEY)
    
    @classmethod
    def is_pinecone_configured(cls) -> bool:
        """Verifica si Pinecone esta configurado."""
        return bool(cls.PINECONE_API_KEY)
    
    @classmethod
    def is_redis_configured(cls) -> bool:
        """Verifica si Redis esta configurado (no es localhost por defecto)."""
        return bool(cls.REDIS_URL) and cls.REDIS_URL != 'redis://localhost:6379/0'
    
    @classmethod
    def get_redis_connection(cls):
        """
        Obtiene una conexion a Redis.
        
        Returns:
            Redis connection o None si falla
        """
        try:
            from redis import Redis
            return Redis.from_url(cls.REDIS_URL, decode_responses=False)
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"No se pudo conectar a Redis: {e}")
            return None
    
    @classmethod
    def allowed_file(cls, filename: str) -> bool:
        """
        Verifica si el archivo tiene una extension permitida.
        
        Args:
            filename: Nombre del archivo
            
        Returns:
            True si la extension esta permitida
        """
        if not filename or '.' not in filename:
            return False
        ext = filename.rsplit('.', 1)[1].lower()
        return ext in cls.ALLOWED_EXTENSIONS
    
    @classmethod
    def get_flask_config(cls) -> dict:
        """
        Retorna un diccionario con la configuracion para Flask.
        
        Returns:
            Diccionario de configuracion
        """
        return {
            'MAX_CONTENT_LENGTH': cls.MAX_UPLOAD_BYTES,
            'MAX_UPLOAD_MB': cls.MAX_UPLOAD_MB,
            'MAX_UPLOAD_BYTES': cls.MAX_UPLOAD_BYTES,
            'UPLOAD_FOLDER': cls.UPLOAD_FOLDER,
            'ALLOWED_EXTENSIONS': cls.ALLOWED_EXTENSIONS,
        }
    
    @classmethod
    def get_config_summary(cls) -> dict:
        """
        Retorna un resumen de la configuracion actual (sin datos sensibles).
        
        Returns:
            Diccionario con resumen de configuracion
        """
        return {
            'server': {
                'port': cls.PORT,
                'debug': cls.DEBUG,
                'host': cls.HOST,
            },
            'uploads': {
                'max_mb': cls.MAX_UPLOAD_MB,
                'allowed_extensions': sorted(cls.ALLOWED_EXTENSIONS),
                'upload_folder': cls.UPLOAD_FOLDER,
            },
            'services': {
                's3_configured': cls.is_s3_available(),
                'database_configured': cls.is_database_configured(),
                'speechmatics_configured': cls.is_speechmatics_configured(),
                'pinecone_configured': cls.is_pinecone_configured(),
                'redis_configured': cls.is_redis_configured(),
            },
            'queues': {
                'redis_url': cls.REDIS_URL.split('@')[-1] if '@' in cls.REDIS_URL else cls.REDIS_URL,  # Ocultar password
                'queues': cls.RQ_QUEUES,
                'job_timeout': cls.RQ_JOB_TIMEOUT,
                'max_retries': cls.RQ_MAX_RETRIES,
                'fallback_enabled': cls.RQ_FALLBACK_TO_SYNC,
            }
        }


# Instancia global para importacion conveniente
config = Config()


# Crear carpeta de uploads si no existe
Path(config.UPLOAD_FOLDER).mkdir(exist_ok=True)


if __name__ == '__main__':
    import json
    print("=== Configuracion de Audio Summarizer ===\n")
    print(json.dumps(config.get_config_summary(), indent=2))
