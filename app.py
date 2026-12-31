"""
Servidor Flask para Audio Summarizer
Este servidor proporciona una API REST para transcribir y resumir archivos de audio
"""

from flask import Flask, jsonify, send_from_directory, redirect, g, request
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.middleware.proxy_fix import ProxyFix
import os
import sys
import logging
import jwt

# Agregar el directorio backend al path ANTES de importar modulos del backend
sys.path.append(os.path.join(os.path.dirname(__file__), 'backend'))

# Importar configuracion centralizada
from config import config

# Importar las funciones de los scripts existentes desde backend/
from endpoints import media_blueprint, db_blueprint
from endpoints.search_endpoints import search_blueprint
from endpoints.document_endpoints import document_blueprint
from backend.storage import is_s3_available, generate_presigned_get_url
from backend.auth_service import get_user_by_id

# ==================== LOGGING =====================
# Controlado por env: LOG_LEVEL=WARNING|ERROR|INFO|DEBUG|OFF
_level_name = getattr(config, "LOG_LEVEL", "WARNING")
_level_name = (_level_name or "WARNING").upper()

if _level_name == "OFF":
    logging.basicConfig(level=logging.CRITICAL)
    logging.disable(logging.CRITICAL)
else:
    _level = getattr(logging, _level_name, logging.WARNING)
    logging.basicConfig(
        level=_level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    # Reducir ruido de librerías comunes
    for noisy in ("werkzeug", "urllib3", "boto3", "botocore", "s3transfer"):
        logging.getLogger(noisy).setLevel(max(_level, logging.WARNING))

logger = logging.getLogger(__name__)

# Inicializar Flask
app = Flask(__name__)

# =========================================================================
# SOPORTE PARA REVERSE PROXY (Nginx/ALB)
# =========================================================================
# Si no se aplica ProxyFix, request.remote_addr suele ser la IP del proxy
# (ej: 127.0.0.1) y el rate limiting por IP termina compartiéndose entre todos
# los usuarios -> 429 con 2+ usuarios.
if getattr(config, "PROXY_FIX_ENABLED", True):
    app.wsgi_app = ProxyFix(
        app.wsgi_app,
        x_for=getattr(config, "PROXY_FIX_X_FOR", 1),
        x_proto=getattr(config, "PROXY_FIX_X_PROTO", 1),
        x_host=getattr(config, "PROXY_FIX_X_HOST", 1),
        x_port=getattr(config, "PROXY_FIX_X_PORT", 1),
    )

# =========================================================================
# CONFIGURACION DE CORS (Cross-Origin Resource Sharing)
# =========================================================================
# En desarrollo: permite cualquier origen (CORS_ORIGINS=*)
# En produccion: configurar CORS_ORIGINS con dominios especificos
cors_origins = config.get_cors_origins()
CORS(app, resources={
    r"/api/*": {
        "origins": cors_origins,
        "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        "allow_headers": ["Content-Type", "Authorization"]
    }
})

# =========================================================================
# CONFIGURACION DE RATE LIMITING (Proteccion contra ataques de fuerza bruta)
# =========================================================================
def _rate_limit_key():
    """
    Key function para rate limiting.
    - Si el usuario esta autenticado (JWT), limitar por usuario (no por IP), para
      soportar NAT/oficinas y reverse proxies.
    - Si no hay usuario, caer a IP.
    """
    try:
        if getattr(g, "user_id", None):
            return f"user:{g.user_id}"
    except Exception:
        pass
    return get_remote_address()

limiter = Limiter(
    key_func=_rate_limit_key,
    app=app,
    # Si no se define por env, usar defaults razonables para no romper el arranque.
    default_limits=[config.RATELIMIT_DEFAULT or "1000 per minute"],
    storage_uri=config.RATELIMIT_STORAGE_URI or "memory://"
)


# Registrar blueprints
app.register_blueprint(db_blueprint)
app.register_blueprint(media_blueprint)
app.register_blueprint(search_blueprint)
app.register_blueprint(document_blueprint)

# Aplicar configuracion centralizada desde config.py
app.config.update(config.get_flask_config())

# =========================================================================
# APLICAR RATE LIMITING A ENDPOINTS SENSIBLES
# =========================================================================
# Login: maximo 5 intentos por minuto para prevenir ataques de fuerza bruta
# Change password: maximo 3 intentos por minuto
with app.app_context():
    # Decorar endpoints sensibles con rate limits especificos
    if 'db_endpoints.login' in app.view_functions:
        app.view_functions['db_endpoints.login'] = limiter.limit(
            config.RATELIMIT_LOGIN,
            error_message='Too many login attempts. Please try again later.'
        )(app.view_functions['db_endpoints.login'])
    
    if 'db_endpoints.change_user_password' in app.view_functions:
        app.view_functions['db_endpoints.change_user_password'] = limiter.limit(
            '3 per minute',
            error_message='Too many password change attempts. Please try again later.'
        )(app.view_functions['db_endpoints.change_user_password'])


# MIDDLEWARE PARA AUTENTICACION JWT
@app.before_request
def parse_jwt_token():
    """
    Middleware que intenta parsear el token JWT de cada request.
    Si el token es valido, almacena el usuario en g.current_user y g.user_id.
    Esto permite que los endpoints obtengan el usuario autenticado sin
    necesidad de recibir requester_id en la URL (mejora de seguridad).
    """
    g.current_user = None
    g.user_id = None
    
    # Obtener el header Authorization
    auth_header = request.headers.get('Authorization', '') if hasattr(request, 'headers') else ''
    
    if not auth_header.startswith('Bearer '):
        return  # No hay token, continuar sin autenticacion
    
    token = auth_header[7:]  # Remover 'Bearer '
    
    try:
        # Decodificar el token
        payload = jwt.decode(
            token,
            config.JWT_SECRET_KEY,
            algorithms=['HS256']
        )
        
        # Obtener el usuario de la base de datos
        user_id = payload.get('user_id')
        user = get_user_by_id(user_id)
        
        if user and user.get('state', True):
            g.current_user = user
            g.user_id = user['id']
        else:
            logger.warning("JWT valid but user not found or inactive: user_id=%s", user_id)
            
    except jwt.ExpiredSignatureError:
        logger.debug("JWT token expired")
    except jwt.InvalidTokenError as e:
        logger.debug("JWT token invalid: %s", e)
    except Exception as e:
        logger.error("Error parsing JWT: %s", e, exc_info=True)


# ENDPOINTS BASICOS
@app.route('/')
def index():
    """Sirve la pagina de login del frontend"""
    frontend_path = os.path.join(os.path.dirname(__file__), 'frontend')
    return send_from_directory(frontend_path, 'login.html')

# SERVIR ARCHIVOS DE UPLOADS
@app.route('/uploads/<path:filename>')
@limiter.exempt
def serve_upload(filename):
    """Sirve archivos de la carpeta uploads o desde S3 si no existe localmente"""
    # Intentar servir desde el almacenamiento local primero
    local_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    if os.path.exists(local_path):
        return send_from_directory(app.config['UPLOAD_FOLDER'], filename)
    
    # Si no existe localmente y S3 esta disponible, redirigir a URL pre-firmada
    if is_s3_available():
        presigned_url = generate_presigned_get_url(filename, expires_in=300)
        if presigned_url:
            return redirect(presigned_url)
    
    # Si no se encuentra en ningun lado, devolver 404
    return jsonify({'error': 'File not found'}), 404

# SERVIR ARCHIVOS ESTATICOS DEL FRONTEND
@app.route('/<path:path>')
@limiter.exempt
def serve_frontend(path):
    """Sirve archivos estaticos del frontend"""
    frontend_path = os.path.join(os.path.dirname(__file__), 'frontend')
    return send_from_directory(frontend_path, path)


@app.route('/frontend')
@app.route('/frontend/')
@limiter.exempt
def serve_index():
    """Sirve el index.html del frontend"""
    frontend_path = os.path.join(os.path.dirname(__file__), 'frontend')
    return send_from_directory(frontend_path, 'index.html')


@app.route('/frontend/<path:path>')
@limiter.exempt
def serve_frontend_files(path):
    """Sirve archivos estaticos desde /frontend/ (img, js, css, etc.)"""
    frontend_path = os.path.join(os.path.dirname(__file__), 'frontend')
    return send_from_directory(frontend_path, path)


# MANEJO DE ERRORES
@app.errorhandler(413)
def request_entity_too_large(error):
    max_mb = app.config.get('MAX_UPLOAD_MB', 750)
    return jsonify({'error': f'File too large. Maximum size is {max_mb}MB'}), 413

@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint not found'}), 404

@app.errorhandler(500)
def internal_error(error):
    return jsonify({'error': 'Internal server error'}), 500

@app.errorhandler(429)
def ratelimit_handler(error):
    return jsonify({
        'success': False,
        'error': 'Too many requests. Please slow down and try again later.'
    }), 429

# EJECUTAR SERVIDOR
if __name__ == '__main__':
    # Verificar configuracion de API keys usando config centralizado
    if not config.is_speechmatics_configured():
        logger.warning("SPEECHMATICS_API_KEY no esta configurada")
    
    # Usar configuracion centralizada
    port = config.PORT
    debug_mode = config.DEBUG

    print(f"\n{'='*60}")
    print(f"  Audio Summarizer - Server Running")
    print(f"{'='*60}")
    print(f"  Frontend (Login):  http://localhost:{port}/")
    print(f"  App Principal:     http://localhost:{port}/index.html")
    print(f"  API Info:          http://localhost:{port}/api")
    print(f"{'='*60}\n")
    
    app.run(
        host=config.HOST,
        port=port,
        debug=debug_mode
    )