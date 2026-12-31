"""
Servicio de autenticacion JWT para la aplicacion.

Este modulo maneja la generacion y verificacion de tokens JWT
para autenticar usuarios de forma segura sin exponer IDs en las URLs.
"""

import jwt
import logging
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import request, jsonify, g

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import config
from backend.auth_service import get_user_by_id

logger = logging.getLogger(__name__)


def generate_token(user_id: int, email: str, role: int) -> str:
    """
    Genera un token JWT para el usuario autenticado.
    
    Args:
        user_id: ID del usuario
        email: Email del usuario
        role: Rol del usuario (0=Admin, 1=Supervisor, 2=User)
        
    Returns:
        Token JWT como string
    """
    try:
        payload = {
            'user_id': user_id,
            'email': email,
            'role': role,
            'iat': datetime.now(timezone.utc),
            'exp': datetime.now(timezone.utc) + timedelta(hours=config.JWT_EXPIRATION_HOURS)
        }
        
        token = jwt.encode(
            payload,
            config.JWT_SECRET_KEY,
            algorithm='HS256'
        )
        
        logger.info(f"Token generado para usuario: {email}")
        return token
        
    except Exception as e:
        logger.error(f"Error generando token: {e}")
        raise


def verify_token(token: str) -> dict:
    """
    Verifica y decodifica un token JWT.
    
    Args:
        token: Token JWT a verificar
        
    Returns:
        Payload del token si es valido
        
    Raises:
        jwt.ExpiredSignatureError: Si el token expiro
        jwt.InvalidTokenError: Si el token es invalido
    """
    try:
        payload = jwt.decode(
            token,
            config.JWT_SECRET_KEY,
            algorithms=['HS256']
        )
        return payload
        
    except jwt.ExpiredSignatureError:
        logger.warning("Token expirado")
        raise
    except jwt.InvalidTokenError as e:
        logger.warning(f"Token invalido: {e}")
        raise


def get_token_from_request() -> str:
    """
    Extrae el token del header Authorization de la request.
    
    Returns:
        Token JWT o None si no existe
    """
    auth_header = request.headers.get('Authorization', '')
    
    if auth_header.startswith('Bearer '):
        return auth_header[7:]  # Remover 'Bearer '
    
    return None


def token_required(f):
    """
    Decorator que requiere un token JWT valido para acceder al endpoint.
    
    El usuario autenticado se almacena en g.current_user
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        token = get_token_from_request()
        
        if not token:
            return jsonify({
                'success': False,
                'error': 'Token de autenticacion requerido'
            }), 401
        
        try:
            payload = verify_token(token)
            
            # Verificar que el usuario aun existe y esta activo
            user = get_user_by_id(payload['user_id'])
            if not user:
                return jsonify({
                    'success': False,
                    'error': 'Usuario no encontrado'
                }), 401
            
            if not user.get('state', True):
                return jsonify({
                    'success': False,
                    'error': 'Cuenta de usuario desactivada'
                }), 403
            
            # Almacenar usuario en el contexto de la request
            g.current_user = user
            g.user_id = user['id']
            
        except jwt.ExpiredSignatureError:
            return jsonify({
                'success': False,
                'error': 'Token expirado, por favor inicie sesion nuevamente'
            }), 401
        except jwt.InvalidTokenError:
            return jsonify({
                'success': False,
                'error': 'Token invalido'
            }), 401
        except Exception as e:
            logger.error(f"Error verificando token: {e}")
            return jsonify({
                'success': False,
                'error': 'Error de autenticacion'
            }), 401
        
        return f(*args, **kwargs)
    
    return decorated


def admin_required(f):
    """
    Decorator que requiere que el usuario sea administrador (role=0).
    Debe usarse despues de @token_required.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        if not hasattr(g, 'current_user'):
            return jsonify({
                'success': False,
                'error': 'Autenticacion requerida'
            }), 401
        
        if g.current_user.get('role') != 0:
            return jsonify({
                'success': False,
                'error': 'Se requieren permisos de administrador'
            }), 403
        
        return f(*args, **kwargs)
    
    return decorated


def admin_or_supervisor_required(f):
    """
    Decorator que requiere que el usuario sea administrador o supervisor.
    Debe usarse despues de @token_required.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        if not hasattr(g, 'current_user'):
            return jsonify({
                'success': False,
                'error': 'Autenticacion requerida'
            }), 401
        
        role = g.current_user.get('role')
        if role not in [0, 1]:  # 0=Admin, 1=Supervisor
            return jsonify({
                'success': False,
                'error': 'Se requieren permisos de administrador o supervisor'
            }), 403
        
        return f(*args, **kwargs)
    
    return decorated


def get_current_user_id() -> int:
    """
    Obtiene el ID del usuario actual desde el contexto de la request.
    
    Returns:
        ID del usuario o None si no hay usuario autenticado
    """
    return getattr(g, 'user_id', None)


def get_current_user() -> dict:
    """
    Obtiene los datos del usuario actual desde el contexto de la request.
    
    Returns:
        Diccionario con datos del usuario o None
    """
    return getattr(g, 'current_user', None)



