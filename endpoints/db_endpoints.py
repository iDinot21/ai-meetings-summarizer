"""
Endpoints que interactuan con la base de datos (autenticacion y agentes).

Los endpoints delegan la logica de negocio a servicios especializados.
Usa configuracion centralizada desde config.py
"""

import logging
import os
import threading
from flask import Blueprint, request, jsonify, current_app, copy_current_request_context

from config import config
from backend.database import execute_query
from backend.auth_service import authenticate_user, get_user_by_id, change_password
from backend.jwt_service import generate_token, token_required, get_current_user_id, get_current_user
from backend.permission_service import (
    is_admin,
    is_supervisor,
    ROLE_ADMIN,
    ROLE_SUPERVISOR,
    can_create_user,
    can_edit_user,
    can_delete_user,
    can_access_recording,
    can_create_team,
    can_manage_team,
)
from backend.agents.agents_service import (
    create_agent,
    get_agent_by_id,
    get_agents_by_user,
    get_agents_by_owner_role,
    update_agent,
    delete_agent,
    hard_delete_agent,
)
from backend.transcription_service import (
    transcribir_audio_service,
    procesar_transcripcion_para_texto,
    extraer_resumen_speechmatics,
    procesar_transcripcion_estructurada,
)
from backend.summary_service import generar_resumen_completo, generar_resumen_con_agente
from backend.storage import ensure_local_file
from backend.recording_service import (
    update_recording_status,
    save_transcription_record,
    save_summary_record,
    get_recording_by_id,
    get_summaries_by_recording,
    get_summary_by_agent,
    get_summaries_by_user,
    summary_exists,
    get_transcription_by_recording,
    get_user_recordings,
    count_user_recordings,
    hard_delete_recording,
    get_supervisor_team_recordings,
    count_supervisor_team_recordings,
    get_all_recordings,
    get_team_recordings,
    get_personal_recordings,
    count_all_recordings,
    count_team_recordings,
    count_personal_recordings,
    user_has_access_to_recording,
    update_recording_name,
    update_recording_team,
)
from backend.users_service import (
    list_users as list_users_service,
    create_user_account,
    update_user_account,
    soft_delete_user,
    get_all_teams as get_all_teams_for_filter,
    count_pending_users,
)
from backend.team_service import (
    list_teams,
    get_team_detail,
    create_team,
    update_team,
    deactivate_team,
    delete_team,
    get_team_members,
    add_team_member,
    remove_team_member,
    get_available_supervisors,
    get_available_parent_teams,
    get_user_member_teams,
    get_available_members_for_team,
)
from backend.vector_pipeline import (
    extract_keywords, 
    index_summary_text,
    index_recording_chunks_advanced,
    get_available_chunking_strategies,
)
from backend.participants_service import add_recording_participants, get_recording_participants
from backend.rag import perform_rag_chat
from backend.duplicate_detection_service import (
    find_duplicate_meeting,
    get_or_generate_summary_for_duplicate,
    merge_participants,
    format_duplicate_response,
    handle_duplicate_recording,
    parse_duplicate_status,
    get_duplicate_info_for_recording,
    cleanup_duplicate_recording,
)

db_blueprint = Blueprint('db_endpoints', __name__)
logger = logging.getLogger(__name__)


def serialize_agent(agent):
    """Convierte campos datetime de un agente a cadenas ISO 8601."""
    if not agent:
        return agent
    agent_dict = dict(agent)
    # El proyecto opera con OpenAI como proveedor único.
    agent_dict["provider"] = "openai"
    for field in ('created_at', 'updated_at'):
        value = agent_dict.get(field)
        if value and hasattr(value, 'isoformat'):
            agent_dict[field] = value.isoformat()
    return agent_dict


def _get_request_user(identifier=None):
    """
    Resuelve y retorna el usuario que realiza la peticion.
    
    Primero intenta obtener el usuario desde el token JWT (g.current_user).
    Si no hay token, usa el identifier como fallback (compatibilidad).
    
    Args:
        identifier (str|int|None): ID del usuario recibido desde la peticion (fallback).
    
    Returns:
        dict|None: Informacion del usuario o None si no existe.
    """
    from flask import g
    
    # Primero intentar obtener del token JWT
    if hasattr(g, 'current_user') and g.current_user:
        return g.current_user
    
    # Fallback al metodo antiguo (requester_id) para compatibilidad
    if identifier is None:
        return None
    try:
        user_id = int(identifier)
    except (TypeError, ValueError):
        return None
    return get_user_by_id(user_id)


def _get_user_id_from_request(param_name='requester_id'):
    """
    Obtiene el ID del usuario de la peticion.
    
    Primero intenta obtener del token JWT, luego del parametro.
    
    Args:
        param_name: Nombre del parametro a buscar en la request
        
    Returns:
        int|None: ID del usuario o None
    """
    from flask import g
    
    # Primero intentar obtener del token JWT
    if hasattr(g, 'user_id') and g.user_id:
        return g.user_id
    
    # Fallback al parametro de la request
    identifier = request.args.get(param_name) or request.json.get(param_name) if request.is_json else request.args.get(param_name)
    if identifier is None:
        return None
    try:
        return int(identifier)
    except (TypeError, ValueError):
        return None


def _safe_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _update_recording_status_safe(recording_id, status):
    if not recording_id:
        return
    try:
        update_recording_status(recording_id, status)
    except Exception as exc:
        logger.warning("No se pudo actualizar status de recording %s: %s", recording_id, exc)


def _is_agent_owned_by_admin(agent):
    """Verifica si el agente pertenece a un administrador."""
    if not agent or 'user_id' not in agent:
        return False
    owner = get_user_by_id(agent['user_id'])
    return owner is not None and owner.get('role') == ROLE_ADMIN


@db_blueprint.route('/api/login', methods=['POST'])
def login():
    """
    Endpoint para autenticar usuarios
    
    Espera:
        - email: Email del usuario
        - password: Contraseña del usuario
    
    Retorna:
        - user: Informacion del usuario autenticado (sin ID expuesto)
        - token: Token JWT para autenticacion
        - success: true/false
    """
    try:
        data = request.get_json()
        
        if not data or 'email' not in data or 'password' not in data:
            return jsonify({'error': 'Email and password are required'}), 400
        
        email = data['email'].strip()
        password = data['password']
        
        # Validar que no esten vacios
        if not email or not password:
            return jsonify({'error': 'Email and password cannot be empty'}), 400
        
        # Autenticar usuario
        user = authenticate_user(email, password)
        
        if user is None:
            return jsonify({
                'success': False,
                'error': 'Invalid credentials'
            }), 401
        
        # Verificar si el usuario tiene registro pendiente de aprobacion (role=3)
        ROLE_PENDING_APPROVAL = 3
        if user.get('role') == ROLE_PENDING_APPROVAL:
            return jsonify({
                'success': False,
                'error': 'Your account is pending approval by an administrator. Please wait for approval before logging in.'
            }), 403
        
        # Generar token JWT
        token = generate_token(
            user_id=user['id'],
            email=user['email'],
            role=user['role']
        )
        
        # Convertir el objeto datetime a string para JSON
        if 'created_at' in user and user['created_at']:
            user['created_at'] = user['created_at'].isoformat()
        
        # Preparar datos del usuario para el frontend
        # El ID se incluye para uso interno del frontend (ej: verificar participantes)
        # La seguridad esta protegida por JWT - el ID ya no se envia en URLs
        user_response = {
            'id': user['id'],
            'email': user['email'],
            'first_name': user['first_name'],
            'last_name': user['last_name'],
            'role': user['role'],
            'created_at': user.get('created_at')
        }
        
        return jsonify({
            'success': True,
            'user': user_response,
            'token': token
        }), 200
        
    except Exception as e:
        logger.error(f"Error en login: {str(e)}", exc_info=True)
        return jsonify({'error': 'An internal error occurred. Please try again.'}), 500


@db_blueprint.route('/api/refresh-token', methods=['POST'])
def refresh_token():
    """
    Endpoint para renovar el token JWT.
    
    Permite renovar un token que esta por expirar o que ya expiro
    (dentro de la ventana de renovacion configurada).
    
    Espera:
        - Authorization header con Bearer token
    
    Retorna:
        - token: Nuevo token JWT
        - expires_in: Tiempo de expiracion en segundos
        - success: true/false
    """
    import jwt
    from datetime import datetime, timedelta, timezone
    
    try:
        # Obtener el token del header Authorization
        auth_header = request.headers.get('Authorization', '')
        
        if not auth_header.startswith('Bearer '):
            return jsonify({
                'success': False,
                'error': 'Token de autenticacion requerido'
            }), 401
        
        token = auth_header[7:]  # Remover 'Bearer '
        
        try:
            # Intentar decodificar el token (verificando firma pero no expiracion)
            payload = jwt.decode(
                token,
                config.JWT_SECRET_KEY,
                algorithms=['HS256'],
                options={'verify_exp': False}  # No verificar expiracion
            )
            
            # Verificar que el token no sea demasiado viejo para renovar
            exp_timestamp = payload.get('exp')
            if exp_timestamp:
                exp_datetime = datetime.fromtimestamp(exp_timestamp, tz=timezone.utc)
                refresh_window = timedelta(hours=config.JWT_REFRESH_WINDOW_HOURS)
                max_refresh_time = exp_datetime + refresh_window
                
                if datetime.now(timezone.utc) > max_refresh_time:
                    return jsonify({
                        'success': False,
                        'error': 'Token demasiado antiguo para renovar. Por favor inicie sesion nuevamente.'
                    }), 401
            
            # Obtener el usuario de la base de datos
            user_id = payload.get('user_id')
            user = get_user_by_id(user_id)
            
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
            
            # Generar nuevo token
            new_token = generate_token(
                user_id=user['id'],
                email=user['email'],
                role=user['role']
            )
            
            # Calcular tiempo de expiracion en segundos
            expires_in_seconds = config.JWT_EXPIRATION_HOURS * 3600
            
            logger.info(f"Token renovado para usuario: {user['email']}")
            
            return jsonify({
                'success': True,
                'token': new_token,
                'expires_in': expires_in_seconds
            }), 200
            
        except jwt.InvalidTokenError as e:
            logger.warning(f"Token invalido en refresh: {e}")
            return jsonify({
                'success': False,
                'error': 'Token invalido'
            }), 401
            
    except Exception as e:
        logger.error(f"Error en refresh-token: {str(e)}", exc_info=True)
        return jsonify({
            'success': False,
            'error': 'Error interno al renovar token'
        }), 500


@db_blueprint.route('/api/register', methods=['POST'])
def register():
    """
    Endpoint para registrar nuevos usuarios.
    Los usuarios creados por este medio tienen role=3 (Pending Approval).
    
    Espera:
        - first_name: Nombre del usuario
        - last_name: Apellido del usuario
        - email: Email del usuario
        - password: Contrasena del usuario
        - confirm_password: Confirmacion de la contrasena
    
    Retorna:
        - success: true/false
        - message: Mensaje de confirmacion o error
    """
    try:
        from backend.auth_service import create_user, get_user_by_email
        
        data = request.get_json()
        
        # Validar campos requeridos
        required_fields = ['first_name', 'last_name', 'email', 'password', 'confirm_password']
        for field in required_fields:
            if not data or field not in data or not data[field]:
                return jsonify({
                    'success': False,
                    'error': f'{field.replace("_", " ").title()} is required'
                }), 400
        
        first_name = data['first_name'].strip()
        last_name = data['last_name'].strip()
        email = data['email'].strip().lower()
        password = data['password']
        confirm_password = data['confirm_password']
        
        # Validar formato de email
        import re
        email_regex = r'^[^\s@]+@[^\s@]+\.[^\s@]+$'
        if not re.match(email_regex, email):
            return jsonify({
                'success': False,
                'error': 'Please enter a valid email address'
            }), 400
        
        # Validar que las contrasenas coincidan
        if password != confirm_password:
            return jsonify({
                'success': False,
                'error': 'Passwords do not match'
            }), 400
        
        # Validar longitud minima de contrasena
        if len(password) < 6:
            return jsonify({
                'success': False,
                'error': 'Password must be at least 6 characters long'
            }), 400
        
        # Verificar que el email no este registrado
        existing_user = get_user_by_email(email)
        if existing_user:
            return jsonify({
                'success': False,
                'error': 'An account with this email already exists'
            }), 400
        
        # Crear usuario con role=3 (Pending Approval)
        ROLE_PENDING_APPROVAL = 3
        user = create_user(
            first_name=first_name,
            last_name=last_name,
            email=email,
            password=password,
            role=ROLE_PENDING_APPROVAL
        )
        
        if user:
            logger.info(f"New user registered: {email} (pending approval)")
            return jsonify({
                'success': True,
                'message': 'Registration successful! Your account is pending approval by an administrator.'
            }), 201
        else:
            return jsonify({
                'success': False,
                'error': 'Failed to create account. Please try again.'
            }), 500
        
    except Exception as e:
        logger.error(f"Error en register: {str(e)}", exc_info=True)
        return jsonify({
            'success': False,
            'error': 'An internal error occurred. Please try again.'
        }), 500


@db_blueprint.route('/api/verify-token', methods=['GET'])
@token_required
def verify_token_endpoint():
    """
    Endpoint para verificar que el token JWT es valido.
    Retorna la informacion del usuario actual.
    """
    try:
        user = get_current_user()
        if not user:
            return jsonify({
                'success': False,
                'error': 'User not found'
            }), 401
        
        user_response = {
            'email': user['email'],
            'first_name': user['first_name'],
            'last_name': user['last_name'],
            'role': user['role'],
        }
        
        return jsonify({
            'success': True,
            'user': user_response
        }), 200
        
    except Exception as e:
        logger.error(f"Error verificando token: {str(e)}", exc_info=True)
        return jsonify({'error': 'Error verifying token'}), 500


@db_blueprint.route('/api/change-password', methods=['POST'])
def change_user_password():
    """
    Endpoint para cambiar la contraseña del usuario
    
    Espera:
        - email: Email del usuario
        - current_password: Contraseña actual
        - new_password: Nueva contraseña
    
    Retorna:
        - success: true/false
    """
    try:
        data = request.get_json()
        
        if not data or 'email' not in data or 'current_password' not in data or 'new_password' not in data:
            return jsonify({'error': 'Email, current password and new password are required'}), 400
        
        email = data['email'].strip()
        current_password = data['current_password']
        new_password = data['new_password']
        
        # Validar que no estén vacíos
        if not email or not current_password or not new_password:
            return jsonify({'error': 'All fields are required'}), 400
        
        # Validar longitud de la nueva contraseña
        if len(new_password) < 4:
            return jsonify({'error': 'New password must be at least 4 characters long'}), 400
        
        # Cambiar contraseña
        success = change_password(email, current_password, new_password)
        
        if not success:
            return jsonify({
                'success': False,
                'error': 'Current password is incorrect'
            }), 401
        
        return jsonify({
            'success': True,
            'message': 'Password changed successfully'
        }), 200
        
    except Exception as e:
        logger.error(f"Error al cambiar contraseña: {str(e)}", exc_info=True)
        return jsonify({'error': 'An error occurred while changing password. Please try again.'}), 500


# ============================ GESTIÓN DE USUARIOS ============================ #

@db_blueprint.route('/api/users', methods=['GET'])
def list_users_endpoint():
    """Lista todos los usuarios con paginacion y filtros."""
    try:
        requester_id = request.args.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        # Admin y Supervisor pueden listar usuarios
        if not is_admin(requester['role']) and not is_supervisor(requester['role']):
            return jsonify({'error': 'You do not have permission to list users'}), 403

        include_inactive = request.args.get('include_inactive', 'false').lower() == 'true'
        only_inactive = request.args.get('only_inactive', 'false').lower() == 'true'
        only_pending = request.args.get('only_pending', 'false').lower() == 'true'
        
        # Paginacion
        page = request.args.get('page', '1')
        per_page = request.args.get('per_page', '10')
        page = int(page) if page.isdigit() else 1
        per_page = int(per_page) if per_page.isdigit() else 10
        per_page = min(per_page, 100)  # Limite maximo de 100
        
        # Filtros opcionales
        role_filter = request.args.get('role')
        team_id_filter = request.args.get('team_id')
        
        role_filter = int(role_filter) if role_filter is not None and role_filter != '' else None
        team_id_filter = int(team_id_filter) if team_id_filter is not None and team_id_filter != '' else None
        
        users, total = list_users_service(
            include_inactive=include_inactive, 
            only_inactive=only_inactive,
            only_pending=only_pending,
            role_filter=role_filter,
            team_id_filter=team_id_filter,
            page=page,
            per_page=per_page
        )
        
        # Obtener conteo de pendientes para mostrar en el badge
        pending_count = count_pending_users()

        return jsonify({
            'success': True,
            'users': users,
            'pagination': {
                'page': page,
                'per_page': per_page,
                'total': total,
                'total_pages': (total + per_page - 1) // per_page if per_page > 0 else 0
            },
            'pending_count': pending_count
        }), 200

    except Exception as exc:
        logger.error("Error al listar usuarios: %s", exc, exc_info=True)
        return jsonify({'error': 'An error occurred while listing users. Please try again.'}), 500


@db_blueprint.route('/api/users/filters/teams', methods=['GET'])
def get_teams_for_filter_endpoint():
    """Obtiene la lista de equipos para el filtro de usuarios."""
    try:
        requester_id = request.args.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        # Admin y Supervisor pueden acceder a este recurso
        if not is_admin(requester['role']) and not is_supervisor(requester['role']):
            return jsonify({'error': 'You do not have permission to access this resource'}), 403

        teams = get_all_teams_for_filter()
        return jsonify({
            'success': True,
            'teams': teams
        }), 200

    except Exception as exc:
        logger.error("Error al obtener equipos para filtro: %s", exc, exc_info=True)
        return jsonify({'error': 'An error occurred while getting teams. Please try again.'}), 500


@db_blueprint.route('/api/users', methods=['POST'])
def create_user_endpoint():
    """Crea un nuevo usuario."""
    try:
        data = request.get_json() or {}
        requester_id = data.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        if not can_create_user(requester['role']):
            return jsonify({'error': 'You do not have permission to create users'}), 403

        required_fields = ['first_name', 'last_name', 'email', 'password']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'error': f'{field} is required'}), 400
        
        # Validar role separadamente porque 0 es un valor valido
        if data.get('role') is None:
            return jsonify({'error': 'role is required'}), 400

        role_value = int(data['role'])
        new_user = create_user_account(
            first_name=data['first_name'].strip(),
            last_name=data['last_name'].strip(),
            email=data['email'].strip(),
            password=data['password'],
            role=role_value
        )

        return jsonify({
            'success': True,
            'user': new_user
        }), 201

    except ValueError as exc:
        logger.warning(f"Validation error creating user: {exc}")
        return jsonify({'error': 'Invalid data provided. Please check your input.'}), 400
    except Exception as exc:
        logger.error("Error al crear usuario: %s", exc, exc_info=True)
        return jsonify({'error': 'An error occurred while creating the user. Please try again.'}), 500


@db_blueprint.route('/api/users/<int:user_id>', methods=['PUT'])
def update_user_endpoint(user_id):
    """Actualiza un usuario existente."""
    try:
        data = request.get_json() or {}
        requester_id = data.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400

        if not can_edit_user(requester['id'], requester['role'], user_id):
            return jsonify({'error': 'You do not have permission to update this user'}), 403

        update_payload = {}
        for field in ['first_name', 'last_name', 'email', 'role', 'state', 'password']:
            if field in data:
                update_payload[field] = data[field]

        if not update_payload:
            return jsonify({'error': 'No fields to update'}), 400

        updated_user = update_user_account(user_id, **update_payload)

        if not updated_user:
            return jsonify({'error': 'User not found'}), 404

        return jsonify({
            'success': True,
            'user': updated_user
        }), 200

    except ValueError as exc:
        logger.warning(f"Validation error updating user: {exc}")
        return jsonify({'error': 'Invalid data provided. Please check your input.'}), 400
    except Exception as exc:
        logger.error("Error al actualizar usuario: %s", exc, exc_info=True)
        return jsonify({'error': 'An error occurred while updating the user. Please try again.'}), 500


@db_blueprint.route('/api/users/<int:user_id>', methods=['DELETE'])
def delete_user_endpoint(user_id):
    """Realiza un borrado lógico de un usuario (state = FALSE)."""
    try:
        requester_id = request.args.get('requester_id') or request.args.get('user_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400

        if not can_delete_user(requester['role']):
            return jsonify({'error': 'You do not have permission to delete users'}), 403

        if requester['id'] == user_id:
            return jsonify({'error': 'You cannot delete your own account'}), 400

        deleted_user = soft_delete_user(user_id)

        if not deleted_user:
            return jsonify({'error': 'User not found'}), 404

        return jsonify({
            'success': True,
            'message': 'User deactivated successfully'
        }), 200

    except Exception as exc:
        logger.error("Error al eliminar usuario: %s", exc, exc_info=True)
        return jsonify({'error': 'An error occurred while deleting the user. Please try again.'}), 500


@db_blueprint.route('/api/agents', methods=['POST'])
def create_custom_agent():
    """
    Endpoint para crear un agente personalizado
    """
    try:
        data = request.get_json() or {}
        
        # Validar campos requeridos
        required_fields = ['user_id', 'name', 'prompt_template']
        for field in required_fields:
            if field not in data:
                return jsonify({'error': f'{field} is required'}), 400
        
        requester_id = data.get('requester_id') or data.get('user_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'Invalid requester_id or user_id'}), 400
        
        try:
            user_id = int(data['user_id'])
        except (TypeError, ValueError):
            return jsonify({'error': 'user_id must be an integer'}), 400
        
        name = data['name']
        description = data.get('description', '')
        provider = (data.get('provider') or 'openai')
        prompt_template = data['prompt_template']
        model_name = data.get('model_name')
        
        # Validar permisos: solo admins pueden crear agentes para otros usuarios
        if not is_admin(requester['role']) and requester['id'] != user_id:
            return jsonify({'error': 'You do not have permission to create agents for other users'}), 403
        
        # Validar proveedor (OpenAI único)
        if str(provider).lower() != 'openai':
            return jsonify({'error': 'provider must be "openai"'}), 400
        
        # Crear agente
        agent = create_agent(
            user_id=user_id,
            name=name,
            description=description,
            provider="openai",
            prompt_template=prompt_template,
            model_name=model_name
        )
        
        if not agent:
            return jsonify({
                'success': False,
                'error': 'Failed to create agent'
            }), 500
        
        # Convertir datetime a string para JSON
        agent = serialize_agent(agent)
        
        return jsonify({
            'success': True,
            'agent': agent
        }), 201
        
    except ValueError as e:
        logger.warning(f"Invalid value in create agent: {str(e)}")
        return jsonify({'error': 'Invalid value provided. Please check your input.'}), 400
    except Exception as e:
        logger.error(f"Error al crear agente: {str(e)}", exc_info=True)
        return jsonify({'error': 'An error occurred while creating the agent. Please try again.'}), 500


@db_blueprint.route('/api/agents', methods=['GET'])
def list_agents():
    """
    Endpoint para listar agentes.
    Admins: ven todos por defecto u opcionalmente filtran con owner_id.
    Usuarios: solo ven los suyos.
    """
    try:
        only_active = request.args.get('only_active', 'true').lower() == 'true'
        requester_id = request.args.get('requester_id') or request.args.get('user_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        owner_param = request.args.get('owner_id')
        owner_id = None
        if owner_param:
            try:
                owner_id = int(owner_param)
            except ValueError:
                return jsonify({'error': 'owner_id must be an integer'}), 400
        
        agents = []
        
        if is_admin(requester['role']):
            agents_source_id = owner_id  # None => todos
            agents = get_agents_by_user(agents_source_id, only_active=only_active)
        else:
            # Usuarios generales ven sus agentes y los creados por administradores
            own_agents = get_agents_by_user(requester['id'], only_active=only_active)
            admin_agents = get_agents_by_owner_role(ROLE_ADMIN, only_active=only_active)
            
            agents_map = {agent['id']: agent for agent in own_agents}
            for agent in admin_agents:
                agents_map[agent['id']] = agent
            
            # Si se especificó owner_id, filtrar en consecuencia (permitido solo para admins)
            if owner_id:
                if owner_id == requester['id']:
                    agents = list(agents_map.values())
                    agents = [agent for agent in agents if agent['user_id'] == requester['id']]
                else:
                    # Solo permitir filtrar por administradores
                    admin_ids = {agent['user_id'] for agent in admin_agents}
                    if owner_id not in admin_ids:
                        return jsonify({'error': 'You do not have permission to list agents for this user'}), 403
                    agents = [agent for agent in admin_agents if agent['user_id'] == owner_id]
            else:
                agents = list(agents_map.values())
        
        serialized_agents = [serialize_agent(agent) for agent in agents]
        
        return jsonify({
            'success': True,
            'agents': serialized_agents
        }), 200
        
    except ValueError:
        return jsonify({'error': 'Invalid user_id'}), 400
    except Exception as e:
        logger.error(f"Error al listar agentes: {str(e)}", exc_info=True)
        return jsonify({'error': 'An error occurred while listing agents. Please try again.'}), 500


@db_blueprint.route('/api/agents/<int:agent_id>', methods=['GET'])
def get_agent(agent_id):
    """
    Endpoint para obtener un agente por ID
    """
    try:
        requester_id = request.args.get('requester_id') or request.args.get('user_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        agent = get_agent_by_id(agent_id)
        if not agent:
            return jsonify({
                'success': False,
                'error': 'Agent not found'
            }), 404
        
        if not is_admin(requester['role']):
            if agent['user_id'] != requester['id'] and not _is_agent_owned_by_admin(agent):
                return jsonify({'error': 'You do not have permission to view this agent'}), 403
        
        agent = serialize_agent(agent)
        
        return jsonify({
            'success': True,
            'agent': agent
        }), 200
        
    except ValueError:
        return jsonify({'error': 'Invalid user_id'}), 400
    except Exception as e:
        logger.error(f"Error al obtener agente: {str(e)}", exc_info=True)
        return jsonify({'error': 'An error occurred while getting the agent. Please try again.'}), 500


@db_blueprint.route('/api/agents/<int:agent_id>', methods=['PUT'])
def update_custom_agent(agent_id):
    """
    Endpoint para actualizar un agente existente
    """
    try:
        data = request.get_json() or {}
        
        requester_id = data.get('requester_id') or data.get('user_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        agent = get_agent_by_id(agent_id)
        if not agent:
            return jsonify({'error': 'Agent not found'}), 404
        
        if not is_admin(requester['role']) and agent['user_id'] != requester['id']:
            return jsonify({'error': 'You do not have permission to update this agent'}), 403
        
        # Preparar campos a actualizar
        update_fields = {}
        allowed_fields = ['name', 'description', 'provider', 'prompt_template', 
                         'model_name', 'is_active']
        
        for field in allowed_fields:
            if field in data:
                update_fields[field] = data[field]
        
        if not update_fields:
            return jsonify({'error': 'No fields to update'}), 400
        
        # Validar proveedor si se está actualizando
        if 'provider' in update_fields and str(update_fields['provider']).lower() != 'openai':
            return jsonify({'error': 'provider must be "openai"'}), 400
        
        # Actualizar agente usando el propietario original
        agent = update_agent(agent_id, agent['user_id'], **update_fields)
        
        if not agent:
            return jsonify({
                'success': False,
                'error': 'Agent not found or update failed'
            }), 404
        
        agent = serialize_agent(agent)
        
        return jsonify({
            'success': True,
            'agent': agent
        }), 200
        
    except ValueError as e:
        logger.warning(f"Invalid value in update agent: {str(e)}")
        return jsonify({'error': 'Invalid value provided. Please check your input.'}), 400
    except Exception as e:
        logger.error(f"Error al actualizar agente: {str(e)}", exc_info=True)
        return jsonify({'error': 'An error occurred while updating the agent. Please try again.'}), 500


@db_blueprint.route('/api/agents/<int:agent_id>', methods=['DELETE'])
def delete_custom_agent(agent_id):
    """
    Endpoint para eliminar un agente (soft delete)
    """
    try:
        requester_id = request.args.get('requester_id') or request.args.get('user_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        agent = get_agent_by_id(agent_id)
        if not agent:
            return jsonify({'success': False, 'error': 'Agent not found'}), 404
        
        if not is_admin(requester['role']) and agent['user_id'] != requester['id']:
            return jsonify({'error': 'You do not have permission to delete this agent'}), 403
        
        hard = request.args.get('hard', 'false').lower() == 'true'
        
        if hard:
            success = hard_delete_agent(agent_id, agent['user_id'])
            message = 'Agent deleted permanently'
        else:
            success = delete_agent(agent_id, agent['user_id'])
            message = 'Agent deactivated'
        
        if not success:
            return jsonify({
                'success': False,
                'error': 'Agent not found or delete failed'
            }), 404
        
        return jsonify({
            'success': True,
            'message': message
        }), 200
        
    except ValueError:
        return jsonify({'error': 'Invalid user_id'}), 400
    except Exception as e:
        logger.error(f"Error al eliminar agente: {str(e)}", exc_info=True)
        return jsonify({'error': 'An error occurred while deleting the agent. Please try again.'}), 500


@db_blueprint.route('/api/regenerate-summary', methods=['POST'])
def regenerate_summary_with_agent():
    """
    Endpoint para regenerar SOLO el resumen usando un agente diferente
    sin volver a transcribir el audio (reutiliza la transcripción existente)
    """
    try:
        data = request.get_json()
        
        # Validar campos requeridos
        if not data or 'recording_id' not in data:
            return jsonify({'error': 'recording_id is required'}), 400
        
        recording_id = _safe_int(data.get('recording_id'))
        if not recording_id:
            return jsonify({'error': 'Invalid recording_id'}), 400
        
        requester_id = data.get('requester_id') or data.get('user_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        # Verificar permisos sobre la grabación
        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'error': 'Recording not found'}), 404
        
        if recording.get('user_id') != requester['id'] and not is_admin(requester.get('role')):
            return jsonify({'error': 'You do not have permission to access this recording'}), 403
        
        # Obtener API key (usa config centralizado como fallback)
        openai_api_key = data.get('openai_api_key') or data.get('api_key') or config.OPENAI_API_KEY
        
        # Determinar el agente
        agent = None
        if 'agent_config' in data:
            agent = data['agent_config']
            if 'provider' not in agent or 'prompt_template' not in agent:
                return jsonify({'error': 'Invalid agent config: provider and prompt_template are required'}), 400
        elif 'agent_id' in data:
            try:
                agent_id = int(data['agent_id'])
            except (TypeError, ValueError):
                return jsonify({'error': 'agent_id must be an integer'}), 400
            
            agent = get_agent_by_id(agent_id)
            if not agent:
                return jsonify({'error': 'Agent not found in database'}), 404
            
            if not agent.get('is_active'):
                return jsonify({'error': 'Agent is not active'}), 400
            
            if not is_admin(requester['role']):
                if agent['user_id'] != requester['id'] and not _is_agent_owned_by_admin(agent):
                    return jsonify({'error': 'You do not have permission to use this agent'}), 403
        else:
            return jsonify({'error': 'Either agent_config OR agent_id must be provided'}), 400
        
        if not openai_api_key:
            return jsonify({'error': 'OpenAI API key is required for this agent'}), 400
        
        # Obtener la transcripción existente desde la BD
        from backend.recording_service import get_transcription_by_recording
        transcription_data = get_transcription_by_recording(recording_id)
        
        if not transcription_data or not transcription_data.get('transcription_text'):
            return jsonify({'error': 'No transcription found for this recording. Please process the audio first.'}), 404
        
        texto_transcrito = transcription_data['transcription_text']
        dialogos = transcription_data.get('dialogues')
        
        # Generar resumen con el agente
        resumen_agente = generar_resumen_con_agente(
            transcription=texto_transcrito,
            agent_config=agent,
            openai_api_key=openai_api_key
        )
        
        # Extraer keywords del nuevo resumen
        keywords = extract_keywords(resumen_agente)
        
        # Guardar el nuevo resumen en la BD
        summary_id = save_summary_record(
            recording_id,
            resumen_agente,
            summary_type='agent',
            keywords=', '.join(keywords),
            agent_id=agent.get('id') if agent else None,
            provider=agent.get('provider'),
            model_name=agent.get('model_name'),
            user_id=recording.get('user_id')
        )
        
        logger.info(f"Resumen regenerado con ID: {summary_id} para recording {recording_id}, agente {agent.get('id')}")
        
        response_data = {
            'success': True,
            'agent_summary': resumen_agente,
            'transcription': texto_transcrito,
            'dialogues': dialogos,
            'agent_used': {
                'id': agent.get('id', 'local'),
                'name': agent.get('name', 'Local Agent'),
                'provider': 'openai'
            },
            'summary_id': summary_id,
            'reused_transcription': True
        }
        
        return jsonify(response_data), 200
        
    except Exception as e:
        logger.error(f"Error al regenerar resumen: {str(e)}", exc_info=True)
        return jsonify({'error': 'An error occurred while regenerating the summary. Please try again.'}), 500


@db_blueprint.route('/api/process-with-agent', methods=['POST'])
def process_audio_with_agent():
    """
    Endpoint para procesar audio usando un agente personalizado
    """
    try:
        data = request.get_json()
        
        # Validar campos básicos
        if not data or 'file_id' not in data:
            return jsonify({'error': 'file_id is required'}), 400
        
        file_id = data['file_id']
        recording_id = _safe_int(data.get('recording_id'))
        language = data.get('language')
        participants_data = data.get('participants', [])  # Participantes asignados
        # Obtener API keys (usa config centralizado como fallback)
        speechmatics_api_key = data.get('speechmatics_api_key') or config.SPEECHMATICS_API_KEY
        openai_api_key = data.get('openai_api_key') or data.get('api_key') or config.OPENAI_API_KEY
        requester_id = data.get('requester_id') or data.get('user_id')
        requester = _get_request_user(requester_id)
        if 'agent_config' not in data and not requester:
            return jsonify({'error': 'requester_id is required when using stored agents'}), 400
        
        # Determinar el agente (Local vs DB)
        agent = None
        
        # CASO 1: Agente Local (enviado completo desde frontend)
        if 'agent_config' in data:
            logger.info("Usando configuración de agente local proporcionada en la petición")
            agent = data['agent_config']
            # Validar campos mínimos del agente local
            if 'provider' not in agent or 'prompt_template' not in agent:
                 return jsonify({'error': 'Invalid local agent config: provider and prompt_template are required'}), 400
                 
        # CASO 2: Agente de Base de Datos (búsqueda por ID)
        elif 'agent_id' in data:
            try:
                agent_id = int(data['agent_id'])
            except (TypeError, ValueError):
                return jsonify({'error': 'agent_id must be an integer'}), 400
            
            owner_id_param = data.get('user_id')
            if owner_id_param is not None:
                try:
                    owner_id = int(owner_id_param)
                except ValueError:
                    return jsonify({'error': 'user_id must be an integer'}), 400
                agent = get_agent_by_id(agent_id, user_id=owner_id)
            else:
                agent = get_agent_by_id(agent_id)
            
            if not agent:
                return jsonify({'error': 'Agent not found in database'}), 404
            
            if not agent.get('is_active'):
                return jsonify({'error': 'Agent is not active'}), 400
            
            if not requester:
                return jsonify({'error': 'requester_id is required to use stored agents'}), 400
            
            if not is_admin(requester['role']):
                if agent['user_id'] != requester['id'] and not _is_agent_owned_by_admin(agent):
                    return jsonify({'error': 'You do not have permission to use this agent'}), 403
        else:
            return jsonify({'error': 'Either agent_config OR agent_id must be provided'}), 400
        
        
        # Verificar que existe el archivo (usa config centralizado)
        upload_dir = config.UPLOAD_FOLDER
        file_path, _temp_downloaded = ensure_local_file(file_id, upload_dir)
        if not file_path:
            _update_recording_status_safe(recording_id, 'failed_processing')
            return jsonify({'error': 'File not found'}), 404
        
        # Verificar Speechmatics API key
        if not speechmatics_api_key:
            _update_recording_status_safe(recording_id, 'failed_processing')
            return jsonify({'error': 'Speechmatics API key is required'}), 400
            
        # Verificar OpenAI API key
        if not openai_api_key:
            _update_recording_status_safe(recording_id, 'failed_processing')
            return jsonify({'error': 'OpenAI API key is required for this agent'}), 400
        
        # Transcribir con Speechmatics
        _update_recording_status_safe(recording_id, 'processing')

        # Responder de inmediato (Procesamiento asincrono)
        def background_agent_processing():
            try:
                # Importar localmente lo necesario para evitar dependencias circulares
                from backend.transcription_service import (
                    transcribir_audio_service, 
                    procesar_transcripcion_para_texto, 
                    procesar_transcripcion_estructurada,
                    extraer_resumen_speechmatics
                )
                from backend.duplicate_detection_service import (
                    find_duplicate_meeting, 
                    handle_duplicate_recording
                )
                from backend.recording_service import (
                    save_transcription_record, 
                    save_summary_record, 
                    get_recording_by_id
                )
                from backend.participants_service import add_recording_participants
                from backend.vector_pipeline import index_recording_chunks_advanced, extract_keywords

                resultado_transcripcion = transcribir_audio_service(
                    archivo_audio=file_path,
                    api_key=speechmatics_api_key,
                    idioma=language
                )
                
                if not resultado_transcripcion:
                    _update_recording_status_safe(recording_id, 'failed_processing')
                    return
                
                texto_transcrito = procesar_transcripcion_para_texto(resultado_transcripcion)
                dialogos = procesar_transcripcion_estructurada(resultado_transcripcion)
                
                # Detectar duplicados usando similitud semantica
                duplicate_info = find_duplicate_meeting(
                    transcription_text=texto_transcrito,
                    user_id=requester['id'] if requester else None,
                    exclude_recording_id=recording_id
                )
                
                if duplicate_info and duplicate_info.get('is_duplicate'):
                    # Usar la funcion centralizada de manejo de duplicados
                    # Esta funcion:
                    # 1. Verifica si existe resumen con el agente seleccionado
                    # 2. Si no existe, genera nuevo resumen con el agente
                    # 3. Fusiona participantes nuevos al recording original
                    # 4. Elimina la grabacion duplicada (nueva) de BD, Pinecone y S3
                    agent_id_to_check = agent.get('id') if agent else None
                    
                    dup_result = handle_duplicate_recording(
                        duplicate_info=duplicate_info,
                        new_recording_id=recording_id,
                        agent_id=agent_id_to_check,
                        agent_config=agent,
                        participants_data=participants_data,
                        openai_api_key=openai_api_key,
                        user_id=requester['id'] if requester else None,
                        file_path=file_path
                    )
                    
                    if dup_result.get('success'):
                        logger.info(
                            f"Duplicado procesado: original={dup_result.get('original_recording_id')}, "
                            f"summary_generated={dup_result.get('summary_generated')}, "
                            f"participants_merged={dup_result.get('participants_merged')}, "
                            f"duplicate_deleted={dup_result.get('duplicate_deleted')}"
                        )
                    else:
                        logger.warning(f"Error procesando duplicado: {dup_result.get('error')}")
                    return

                # No es duplicado - Procesar normalmente con agente
                resumen_agente = generar_resumen_con_agente(
                    transcription=texto_transcrito,
                    agent_config=agent,
                    openai_api_key=openai_api_key
                )
                
                # Limpiar archivo temporal
                if os.path.exists(file_path):
                    os.remove(file_path)
                
                if recording_id:
                    # Guardar transcripcion
                    save_transcription_record(recording_id, texto_transcrito, dialogos, language)
                    
                    # Guardar resumen del agente
                    keywords = extract_keywords(resumen_agente or texto_transcrito)
                    save_summary_record(
                        recording_id, resumen_agente, summary_type='agent',
                        keywords=', '.join(keywords), agent_id=agent.get('id') if agent else None,
                        user_id=requester['id'] if requester else None
                    )
                    
                    # Guardar participantes
                    if participants_data:
                        try:
                            add_recording_participants(recording_id, participants_data)
                        except Exception as pe:
                            logger.warning(f"Could not add participants to recording {recording_id}: {pe}")
                    
                    # Indexar en Pinecone
                    try:
                        recording = get_recording_by_id(recording_id)
                        if recording:
                            index_recording_chunks_advanced(
                                recording=recording,
                                dialogues=dialogos,
                                transcription_text=texto_transcrito,
                                summary_snippet=resumen_agente[:500] if resumen_agente else None,
                                keywords=keywords,
                                language=language
                            )
                    except Exception as idx_err:
                        logger.warning(f"Error indexando en Pinecone: {idx_err}")
                    
                    _update_recording_status_safe(recording_id, 'processed')

            except Exception as e:
                logger.error(f"Error in background processing: {e}", exc_info=True)
                _update_recording_status_safe(recording_id, 'failed_processing')

        from backend.background_jobs import get_background_job_manager
        manager = get_background_job_manager()
        accepted = manager.try_submit(
            fn=background_agent_processing,
            job_name=f"process_with_agent:{recording_id or file_id}",
        )
        if not accepted:
            # No se pudo encolar el trabajo. Revertir status para no dejarlo "processing"
            # sin un job real en ejecución.
            _update_recording_status_safe(recording_id, 'uploaded')
            return jsonify({
                'success': False,
                'error': 'Server is busy processing other jobs. Please try again in a few moments.'
            }), 429

        return jsonify({
            'success': True,
            'message': 'Processing started in background with agent',
            'recording_id': recording_id
        }), 202

    except Exception as exc:
        logger.error("Error al procesar audio con agente: %s", exc, exc_info=True)
        return jsonify({'error': f'Error processing audio with agent: {exc}'}), 500


# ============================ DETECCION DE DUPLICADOS ============================ #

@db_blueprint.route('/api/check-duplicate', methods=['POST'])
def check_duplicate_meeting():
    """
    Endpoint para verificar si una transcripcion corresponde a una reunion duplicada.
    
    Request body:
        - transcription_text: Texto de la transcripcion a verificar
        - user_id: ID del usuario (para filtrar busqueda)
        - team_ids: Lista de IDs de equipos (opcional)
        - agent_id: ID del agente para obtener resumen especifico (opcional)
        - exclude_recording_id: ID de grabacion a excluir de la busqueda (opcional)
    
    Returns:
        - is_duplicate: bool indicando si es duplicado
        - duplicate_info: Informacion de la reunion duplicada si existe
    """
    try:
        data = request.get_json()
        
        if not data or 'transcription_text' not in data:
            return jsonify({'error': 'transcription_text is required'}), 400
        
        transcription_text = data['transcription_text']
        user_id = _safe_int(data.get('user_id'))
        team_ids = data.get('team_ids', [])
        agent_id = _safe_int(data.get('agent_id'))
        exclude_recording_id = _safe_int(data.get('exclude_recording_id'))
        
        # Buscar duplicado
        duplicate_info = find_duplicate_meeting(
            transcription_text=transcription_text,
            user_id=user_id,
            team_ids=team_ids if team_ids else None,
            exclude_recording_id=exclude_recording_id
        )
        
        if not duplicate_info:
            return jsonify({
                'success': True,
                'is_duplicate': False,
                'message': 'No duplicate meeting found'
            }), 200
        
        # Obtener resumen segun el agente seleccionado
        selected_summary = get_or_generate_summary_for_duplicate(duplicate_info, agent_id)
        
        # Formatear respuesta
        response = format_duplicate_response(duplicate_info, selected_summary, agent_id)
        
        return jsonify(response), 200
        
    except Exception as e:
        logger.error(f"Error checking duplicate meeting: {str(e)}", exc_info=True)
        return jsonify({'error': 'An error occurred while checking for duplicates. Please try again.'}), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/merge-participants', methods=['POST'])
def merge_recording_participants(recording_id):
    """
    Endpoint para fusionar nuevos participantes con los existentes.
    Solo agrega participantes nuevos, nunca elimina los existentes.
    
    Request body:
        - participants: Lista de participantes a agregar
        - requester_id: ID del usuario que hace la peticion
    
    Returns:
        - success: bool
        - added_count: Numero de participantes agregados
        - total_count: Total de participantes despues de la fusion
    """
    try:
        data = request.get_json()
        
        requester_id = data.get('requester_id') or data.get('user_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required'}), 400
        
        # Verificar que la grabacion existe
        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'error': 'Recording not found'}), 404
        
        # Verificar permisos
        if not is_admin(requester['role']):
            if not user_has_access_to_recording(requester['id'], requester['role'], recording_id):
                return jsonify({'error': 'You do not have permission to modify this recording'}), 403
        
        participants = data.get('participants', [])
        if not participants:
            return jsonify({
                'success': True,
                'message': 'No participants provided',
                'added_count': 0
            }), 200
        
        # Fusionar participantes
        result = merge_participants(recording_id, participants)
        
        if result.get('success'):
            return jsonify(result), 200
        else:
            return jsonify(result), 400
            
    except Exception as e:
        logger.error(f"Error merging participants: {str(e)}", exc_info=True)
        return jsonify({'error': 'An error occurred while merging participants. Please try again.'}), 500


# ============================ GESTIÓN DE RESÚMENES ============================ #

@db_blueprint.route('/api/recordings/<int:recording_id>/summaries/<int:agent_id>', methods=['GET'])
def get_recording_summary_by_agent(recording_id, agent_id):
    """
    Endpoint para obtener un resumen específico de una grabación por agente
    
    Returns:
        - summary: Resumen generado por el agente especificado
    """
    try:
        requester_id = request.args.get('requester_id') or request.args.get('user_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        # Verificar que la grabación existe
        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'error': 'Recording not found'}), 404
        
        # Verificar permisos
        if not is_admin(requester['role']) and recording.get('user_id') != requester['id']:
            return jsonify({'error': 'You do not have permission to view this summary'}), 403
        
        # Obtener el resumen específico
        summary = get_summary_by_agent(recording_id, agent_id)
        
        if not summary:
            return jsonify({
                'success': False,
                'error': 'Summary not found for this recording and agent combination'
            }), 404
        
        return jsonify({
            'success': True,
            'summary': summary
        }), 200
        
    except Exception as e:
        logger.error(f"Error al obtener resumen: {str(e)}", exc_info=True)
        return jsonify({'error': 'An error occurred while getting the summary. Please try again.'}), 500


@db_blueprint.route('/api/users/<int:user_id>/summaries', methods=['GET'])
def get_user_summaries(user_id):
    """
    Endpoint para obtener todos los resúmenes generados por un usuario
    
    Query params:
        - limit: Máximo de resultados (default: 50)
        - offset: Desplazamiento para paginación (default: 0)
    
    Returns:
        - summaries: Lista de resúmenes del usuario
    """
    try:
        requester_id = request.args.get('requester_id') or request.args.get('user_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        # Verificar permisos: solo el usuario mismo o admin pueden ver sus resúmenes
        if not is_admin(requester['role']) and requester['id'] != user_id:
            return jsonify({'error': 'You do not have permission to view summaries for this user'}), 403
        
        limit = int(request.args.get('limit', 50))
        offset = int(request.args.get('offset', 0))
        
        # Obtener resúmenes del usuario
        summaries = get_summaries_by_user(user_id, limit=limit, offset=offset)
        
        return jsonify({
            'success': True,
            'user_id': user_id,
            'summaries': summaries,
            'count': len(summaries),
            'limit': limit,
            'offset': offset
        }), 200
        
    except ValueError:
        return jsonify({'error': 'Invalid limit or offset parameter'}), 400
    except Exception as e:
        logger.error(f"Error al obtener resúmenes del usuario {user_id}: {str(e)}", exc_info=True)
        return jsonify({'error': 'An error occurred while getting user summaries. Please try again.'}), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/summaries/check', methods=['GET'])
def check_summary_exists(recording_id):
    """
    Endpoint para verificar si existe un resumen para una combinación recording + agent
    
    Query params:
        - agent_id: ID del agente
    
    Returns:
        - exists: true/false
    """
    try:
        requester_id = request.args.get('requester_id') or request.args.get('user_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        agent_id = request.args.get('agent_id')
        if not agent_id:
            return jsonify({'error': 'agent_id is required'}), 400
        
        try:
            agent_id = int(agent_id)
        except ValueError:
            return jsonify({'error': 'agent_id must be an integer'}), 400
        
        # Verificar que la grabación existe
        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'error': 'Recording not found'}), 404
        
        # Verificar permisos
        if not is_admin(requester['role']) and recording.get('user_id') != requester['id']:
            return jsonify({'error': 'You do not have permission to check this recording'}), 403
        
        # Verificar existencia
        exists = summary_exists(recording_id, agent_id)
        
        return jsonify({
            'success': True,
            'exists': exists,
            'recording_id': recording_id,
            'agent_id': agent_id
        }), 200
        
    except Exception as e:
        logger.error(f"Error al verificar resumen: {str(e)}", exc_info=True)
        return jsonify({'error': 'An error occurred while checking the summary. Please try again.'}), 500


# ============================ GESTIÓN DE EQUIPOS ============================ #

@db_blueprint.route('/api/teams', methods=['GET'])
def list_teams_endpoint():
    """Lista equipos según el rol del usuario."""
    try:
        from backend.team_service import list_teams_with_supervisors
        
        requester_id = request.args.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400

        include_inactive = request.args.get('include_inactive', 'false').lower() == 'true'
        only_inactive = request.args.get('only_inactive', 'false').lower() == 'true'
        
        # Usar la nueva función que soporta múltiples supervisores
        teams = list_teams_with_supervisors(
            requester_role=requester['role'],
            requester_id=requester['id'],
            include_inactive=include_inactive,
            only_inactive=only_inactive
        )

        return jsonify({
            'success': True,
            'teams': teams
        }), 200

    except Exception as exc:
        logger.error("Error al listar equipos: %s", exc, exc_info=True)
        return jsonify({'error': 'An error occurred while listing teams. Please try again.'}), 500


@db_blueprint.route('/api/user-teams', methods=['GET'])
def get_user_member_teams_endpoint():
    """
    Obtiene los equipos donde el usuario es miembro explícito.
    Útil para seleccionar equipos al crear grabaciones.
    """
    try:
        user_id = request.args.get('user_id')
        if not user_id:
            return jsonify({'error': 'user_id is required'}), 400
        
        try:
            user_id = int(user_id)
        except ValueError:
            return jsonify({'error': 'user_id must be a valid integer'}), 400
        
        # Verificar que el usuario existe
        user = get_user_by_id(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        # Obtener equipos donde el usuario es miembro
        teams = get_user_member_teams(user_id)
        
        return jsonify({
            'success': True,
            'teams': teams
        }), 200
        
    except Exception as exc:
        logger.error("Error al obtener equipos del usuario: %s", exc, exc_info=True)
        return jsonify({'error': 'An error occurred while getting user teams. Please try again.'}), 500


@db_blueprint.route('/api/teams/<int:team_id>', methods=['GET'])
def get_team_endpoint(team_id):
    """Obtiene detalles de un equipo."""
    try:
        requester_id = request.args.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400

        team = get_team_detail(team_id, requester['role'], requester['id'])
        
        if not team:
            return jsonify({'error': 'Team not found or access denied'}), 404

        return jsonify({
            'success': True,
            'team': team
        }), 200

    except Exception as exc:
        logger.error("Error al obtener equipo: %s", exc, exc_info=True)
        return jsonify({'error': 'An error occurred while getting team details. Please try again.'}), 500


@db_blueprint.route('/api/teams', methods=['POST'])
def create_team_endpoint():
    """Crea un nuevo equipo (administradores y supervisores)."""
    try:
        from backend.team_service import set_team_supervisors
        
        data = request.get_json() or {}
        requester_id = data.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        if not can_create_team(requester['role']):
            return jsonify({'error': 'You do not have permission to create teams'}), 403

        # Validar nombre requerido
        if not data.get('name'):
            return jsonify({'error': 'name is required'}), 400
        
        # Soporte para múltiples supervisores (supervisor_ids) o un solo supervisor (supervisor_id)
        supervisor_ids = data.get('supervisor_ids', [])
        if not supervisor_ids and data.get('supervisor_id'):
            supervisor_ids = [int(data['supervisor_id'])]
        
        if not supervisor_ids:
            return jsonify({'error': 'At least one supervisor is required'}), 400

        # Crear el equipo con el primer supervisor como principal
        team = create_team(
            name=data['name'],
            description=data.get('description', ''),
            supervisor_id=int(supervisor_ids[0]),
            parent_team_id=int(data['parent_team_id']) if data.get('parent_team_id') else None
        )
        
        # Configurar supervisores (siempre, para marcar is_supervisor=TRUE)
        set_team_supervisors(team['id'], supervisor_ids)
        
        # Agregar miembros si se proporcionaron
        member_ids = data.get('member_ids', [])
        if member_ids:
            for member_id in member_ids:
                try:
                    # No agregar si ya es supervisor (ya se agrego automaticamente)
                    if int(member_id) not in [int(sid) for sid in supervisor_ids]:
                        add_team_member(
                            team_id=team['id'],
                            user_id=int(member_id),
                            requester_role=requester['role'],
                            requester_id=requester['id']
                        )
                except ValueError:
                    # Si el usuario ya es miembro o hay otro error, continuar
                    pass

        return jsonify({
            'success': True,
            'team': team
        }), 201

    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    except Exception as exc:
        logger.error("Error al crear equipo: %s", exc, exc_info=True)
        return jsonify({'error': f'Error creating team: {exc}'}), 500


@db_blueprint.route('/api/teams/<int:team_id>', methods=['PUT'])
def update_team_endpoint(team_id):
    """Actualiza un equipo existente (administradores y supervisores del equipo)."""
    try:
        from backend.team_service import set_team_supervisors, get_team_members, remove_team_member
        
        data = request.get_json() or {}
        requester_id = data.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        if not can_manage_team(requester['id'], requester['role'], team_id):
            return jsonify({'error': 'You do not have permission to update this team'}), 403

        # Soporte para múltiples supervisores (supervisor_ids) o un solo supervisor (supervisor_id)
        supervisor_ids = data.get('supervisor_ids')
        if not supervisor_ids and data.get('supervisor_id'):
            supervisor_ids = [int(data['supervisor_id'])]
        
        # Actualizar equipo (campos básicos)
        team = update_team(
            team_id=team_id,
            name=data.get('name'),
            description=data.get('description'),
            supervisor_id=int(supervisor_ids[0]) if supervisor_ids else (int(data['supervisor_id']) if data.get('supervisor_id') else None),
            parent_team_id=int(data['parent_team_id']) if data.get('parent_team_id') else None,
            status=data.get('status')
        )
        
        # Si se proporcionaron supervisor_ids, actualizar los supervisores
        if supervisor_ids:
            set_team_supervisors(team_id, supervisor_ids)
        
        # Si se proporcionaron member_ids, sincronizar los miembros
        if 'member_ids' in data:
            member_ids = data.get('member_ids', [])
            member_ids_set = set(int(mid) for mid in member_ids)
            supervisor_ids_set = set(int(sid) for sid in (supervisor_ids or []))
            
            # Obtener miembros actuales
            current_members = get_team_members(team_id, requester['role'], requester['id'])
            current_member_ids = set(m['user_id'] for m in current_members)
            
            # Agregar nuevos miembros (que no sean supervisores, ya estan agregados)
            for member_id in member_ids_set:
                if member_id not in current_member_ids and member_id not in supervisor_ids_set:
                    try:
                        add_team_member(
                            team_id=team_id,
                            user_id=member_id,
                            requester_role=requester['role'],
                            requester_id=requester['id']
                        )
                    except ValueError:
                        pass
            
            # Remover miembros que ya no estan en la lista (excepto supervisores)
            for current_member in current_members:
                member_user_id = current_member['user_id']
                if member_user_id not in member_ids_set and member_user_id not in supervisor_ids_set:
                    try:
                        remove_team_member(
                            team_id=team_id,
                            user_id=member_user_id,
                            requester_role=requester['role'],
                            requester_id=requester['id']
                        )
                    except ValueError:
                        pass

        return jsonify({
            'success': True,
            'team': team
        }), 200

    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    except Exception as exc:
        logger.error("Error al actualizar equipo: %s", exc, exc_info=True)
        return jsonify({'error': f'Error updating team: {exc}'}), 500


@db_blueprint.route('/api/teams/<int:team_id>', methods=['DELETE'])
def delete_team_endpoint(team_id):
    """Elimina un equipo (soft o hard delete según parámetro)."""
    try:
        requester_id = request.args.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        if not is_admin(requester['role']):
            return jsonify({'error': 'Only administrators can delete teams'}), 403

        hard_delete = request.args.get('hard', 'false').lower() == 'true'

        if hard_delete:
            delete_team(team_id)
            message = 'Team permanently deleted'
        else:
            deactivate_team(team_id)
            message = 'Team deactivated'

        return jsonify({
            'success': True,
            'message': message
        }), 200

    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    except Exception as exc:
        logger.error("Error al eliminar equipo: %s", exc, exc_info=True)
        return jsonify({'error': f'Error deleting team: {exc}'}), 500


@db_blueprint.route('/api/teams/<int:team_id>/members', methods=['GET'])
def list_team_members_endpoint(team_id):
    """Lista los miembros de un equipo."""
    try:
        requester_id = request.args.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400

        members = get_team_members(team_id, requester['role'], requester['id'])

        return jsonify({
            'success': True,
            'members': members
        }), 200

    except ValueError as exc:
        return jsonify({'error': str(exc)}), 403
    except Exception as exc:
        logger.error("Error al listar miembros del equipo: %s", exc, exc_info=True)
        return jsonify({'error': f'Error listing team members: {exc}'}), 500


@db_blueprint.route('/api/teams/<int:team_id>/members', methods=['POST'])
def add_team_member_endpoint(team_id):
    """Agrega un miembro a un equipo."""
    try:
        data = request.get_json() or {}
        requester_id = data.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400

        user_id = data.get('user_id')
        if not user_id:
            return jsonify({'error': 'user_id is required'}), 400

        member = add_team_member(
            team_id=team_id,
            user_id=int(user_id),
            requester_role=requester['role'],
            requester_id=requester['id']
        )

        return jsonify({
            'success': True,
            'member': member
        }), 201

    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    except Exception as exc:
        logger.error("Error al agregar miembro al equipo: %s", exc, exc_info=True)
        return jsonify({'error': f'Error adding team member: {exc}'}), 500


@db_blueprint.route('/api/teams/<int:team_id>/members/<int:user_id>', methods=['DELETE'])
def remove_team_member_endpoint(team_id, user_id):
    """Remueve un miembro de un equipo."""
    try:
        requester_id = request.args.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400

        remove_team_member(
            team_id=team_id,
            user_id=user_id,
            requester_role=requester['role'],
            requester_id=requester['id']
        )

        return jsonify({
            'success': True,
            'message': 'Member removed from team'
        }), 200

    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    except Exception as exc:
        logger.error("Error al remover miembro del equipo: %s", exc, exc_info=True)
        return jsonify({'error': f'Error removing team member: {exc}'}), 500


@db_blueprint.route('/api/teams/supervisors', methods=['GET'])
def list_supervisors_endpoint():
    """Lista usuarios que pueden ser supervisores (admin o supervisor)."""
    try:
        requester_id = request.args.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        if not can_create_team(requester['role']):
            return jsonify({'error': 'You do not have permission to access this endpoint'}), 403

        supervisors = get_available_supervisors()

        return jsonify({
            'success': True,
            'supervisors': supervisors
        }), 200

    except Exception as exc:
        logger.error("Error al listar supervisores: %s", exc, exc_info=True)
        return jsonify({'error': f'Error listing supervisors: {exc}'}), 500


@db_blueprint.route('/api/teams/parent-teams', methods=['GET'])
def list_parent_teams_endpoint():
    """Lista equipos disponibles como padres."""
    try:
        requester_id = request.args.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        if not can_create_team(requester['role']):
            return jsonify({'error': 'You do not have permission to access this endpoint'}), 403

        exclude_id = request.args.get('exclude_id')
        parent_teams = get_available_parent_teams(
            exclude_team_id=int(exclude_id) if exclude_id else None
        )

        return jsonify({
            'success': True,
            'teams': parent_teams
        }), 200

    except Exception as exc:
        logger.error("Error al listar equipos padre: %s", exc, exc_info=True)
        return jsonify({'error': f'Error listing parent teams: {exc}'}), 500


@db_blueprint.route('/api/teams/available-members', methods=['GET'])
def list_available_members_endpoint():
    """Lista usuarios disponibles para agregar como miembros de un equipo."""
    try:
        requester_id = request.args.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400
        
        if not can_create_team(requester['role']):
            return jsonify({'error': 'You do not have permission to access this endpoint'}), 403

        members = get_available_members_for_team()

        return jsonify({
            'success': True,
            'users': members
        }), 200

    except Exception as exc:
        logger.error("Error al listar usuarios disponibles: %s", exc, exc_info=True)
        return jsonify({'error': f'Error listing available members: {exc}'}), 500


@db_blueprint.route('/api/teams/<int:team_id>/supervisors', methods=['GET'])
def get_team_supervisors_endpoint(team_id):
    """Obtiene la lista de supervisores de un equipo."""
    try:
        from backend.team_service import get_team_supervisors
        
        requester_id = request.args.get('requester_id')
        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400

        supervisors = get_team_supervisors(team_id)

        return jsonify({
            'success': True,
            'supervisors': supervisors
        }), 200

    except Exception as exc:
        logger.error("Error al listar supervisores del equipo: %s", exc, exc_info=True)
        return jsonify({'error': f'Error listing team supervisors: {exc}'}), 500


# ==================== RECORDINGS ENDPOINTS ====================

@db_blueprint.route('/api/recordings/search', methods=['GET'])
def search_recordings_by_name_endpoint():
    """
    Busca grabaciones por nombre.
    Util para autocompletado y busquedas especificas en el chat RAG.
    
    Query params:
        - q (str, requerido): Termino de busqueda
        - user_id (int, requerido): ID del usuario que busca
        - team_id (int, opcional): Filtrar por equipo
        - limit (int, opcional): Maximo de resultados (default: 10)
    
    Returns:
        - success: true/false
        - recordings: Lista de grabaciones que coinciden
    """
    try:
        search_term = request.args.get('q', '').strip()
        user_id = request.args.get('user_id')
        team_filter = request.args.get('team_id')
        limit = int(request.args.get('limit', 10))
        
        if not search_term:
            return jsonify({
                'success': False,
                'error': 'Search term (q) is required'
            }), 400
        
        if not user_id:
            return jsonify({
                'success': False,
                'error': 'user_id is required'
            }), 400
        
        try:
            user_id = int(user_id)
        except ValueError:
            return jsonify({
                'success': False,
                'error': 'user_id must be an integer'
            }), 400
        
        # Obtener usuario y su rol
        user = get_user_by_id(user_id)
        if not user:
            return jsonify({
                'success': False,
                'error': 'User not found'
            }), 404
        
        user_role = user.get('role')
        
        # Determinar filtros segun rol
        filter_user_id = None
        team_ids = None
        
        is_personal = team_filter == 'personal' if team_filter else False
        
        if user_role == 0:  # Admin
            if team_filter and team_filter != 'personal':
                try:
                    team_ids = [int(team_filter)]
                except ValueError:
                    pass
        elif user_role == 1:  # Supervisor
            if is_personal:
                filter_user_id = user_id
            elif team_filter:
                try:
                    team_ids = [int(team_filter)]
                except ValueError:
                    pass
        else:  # User
            if is_personal:
                filter_user_id = user_id
            elif team_filter:
                try:
                    team_ids = [int(team_filter)]
                except ValueError:
                    pass
        
        # Buscar
        from backend.recording_service import search_recordings_by_name
        results = search_recordings_by_name(
            search_term=search_term,
            user_id=filter_user_id,
            team_ids=team_ids,
            limit=limit
        )
        
        return jsonify({
            'success': True,
            'recordings': results,
            'count': len(results),
            'search_term': search_term
        }), 200
        
    except Exception as exc:
        logger.error(f"Error searching recordings: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error searching recordings: {exc}'
        }), 500


@db_blueprint.route('/api/recordings/names', methods=['GET'])
def list_recording_names_endpoint():
    """
    Lista todos los nombres de grabaciones accesibles para un usuario.
    Util para sugerencias en el chat.
    
    Query params:
        - user_id (int, requerido): ID del usuario
        - team_id (int, opcional): Filtrar por equipo
    
    Returns:
        - success: true/false
        - names: Lista de nombres de grabaciones
    """
    try:
        user_id = request.args.get('user_id')
        team_filter = request.args.get('team_id')
        
        if not user_id:
            return jsonify({
                'success': False,
                'error': 'user_id is required'
            }), 400
        
        try:
            user_id = int(user_id)
        except ValueError:
            return jsonify({
                'success': False,
                'error': 'user_id must be an integer'
            }), 400
        
        # Obtener usuario
        user = get_user_by_id(user_id)
        if not user:
            return jsonify({
                'success': False,
                'error': 'User not found'
            }), 404
        
        user_role = user.get('role')
        
        # Determinar filtros
        filter_user_id = None
        team_ids = None
        
        is_personal = team_filter == 'personal' if team_filter else False
        
        if user_role == 0:  # Admin - ve todo
            if team_filter and team_filter != 'personal':
                try:
                    team_ids = [int(team_filter)]
                except ValueError:
                    pass
        elif user_role == 1:  # Supervisor
            if is_personal:
                filter_user_id = user_id
            elif team_filter:
                try:
                    team_ids = [int(team_filter)]
                except ValueError:
                    pass
        else:  # User
            filter_user_id = user_id
        
        from backend.recording_service import get_all_recording_names
        recordings = get_all_recording_names(
            user_id=filter_user_id,
            team_ids=team_ids
        )
        
        # Extraer solo los nombres
        names = []
        for r in recordings:
            name = r.get('original_filename') or r.get('filename')
            if name:
                names.append({
                    'id': r['id'],
                    'name': name,
                    'date': r.get('upload_date')
                })
        
        return jsonify({
            'success': True,
            'names': names,
            'count': len(names)
        }), 200
        
    except Exception as exc:
        logger.error(f"Error listing recording names: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error listing recording names: {exc}'
        }), 500


@db_blueprint.route('/api/recordings', methods=['GET'])
def list_user_recordings_endpoint():
    """
    Lista las grabaciones según el rol del usuario:
    - Admin (role=0): Ve TODAS las grabaciones del sistema o de un equipo específico
    - Supervisor (role=1): Ve sus grabaciones + grabaciones de miembros de sus equipos
    - Usuario (role=2): Ve solo sus propias grabaciones
    
    Query params:
        - user_id (int, requerido): ID del usuario que solicita
        - team_id (int, opcional): ID del equipo para filtrar, o "personal" para grabaciones sin equipo (solo para Admin)
        - page (int, opcional): Número de página (default: 1)
        - per_page (int, opcional): Registros por página (default: 5)
    """
    try:
        user_id = request.args.get('user_id')
        if not user_id:
            return jsonify({'error': 'user_id is required'}), 400
        
        try:
            user_id = int(user_id)
        except ValueError:
            return jsonify({'error': 'user_id must be a valid integer'}), 400
        
        # Verificar que el usuario existe y obtener su rol
        user = get_user_by_id(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        user_role = user.get('role')
        
        # Obtener parámetros de paginación
        page = int(request.args.get('page', 1))
        per_page = int(request.args.get('per_page', 5))
        
        # Obtener filtro de equipo (opcional, solo para Admin)
        team_filter = request.args.get('team_id')
        team_id = None
        is_personal = False
        
        if team_filter:
            if team_filter == 'personal':
                is_personal = True
            else:
                try:
                    team_id = int(team_filter)
                except ValueError:
                    team_id = None
        
        # Validar parámetros
        if page < 1:
            page = 1
        if per_page < 1 or per_page > 100:
            per_page = 5
        
        # Calcular offset
        offset = (page - 1) * per_page
        
        # Obtener grabaciones según el rol
        # NOTA: El filtro "Personal Recordings" SIEMPRE filtra por el usuario logueado
        # (grabaciones donde es propietario o participante, sin equipo asignado)
        
        if is_personal:
            # Personal Recordings: Solo grabaciones del usuario logueado (propietario O participante)
            # Aplica para TODOS los roles
            recordings = get_personal_recordings(limit=per_page, offset=offset, user_id=user_id)
            total_count = count_personal_recordings(user_id=user_id)
        elif user_role == 0:
            # ADMIN: Ver todas las grabaciones del sistema o filtradas por equipo
            if team_id:
                recordings = get_team_recordings(team_id, limit=per_page, offset=offset)
                total_count = count_team_recordings(team_id)
            else:
                recordings = get_all_recordings(limit=per_page, offset=offset)
                total_count = count_all_recordings()
            
        elif user_role == 1:
            # SUPERVISOR: Ver sus grabaciones + grabaciones de sus equipos + donde participa
            if team_id:
                recordings = get_team_recordings(team_id, limit=per_page, offset=offset)
                total_count = count_team_recordings(team_id)
            else:
                recordings = get_supervisor_team_recordings(user_id, limit=per_page, offset=offset)
                total_count = count_supervisor_team_recordings(user_id)
            
        else:
            # USUARIO GENERAL: Ver solo sus grabaciones
            if team_id:
                recordings = get_team_recordings(team_id, limit=per_page, offset=offset)
                total_count = count_team_recordings(team_id)
            else:
                recordings = get_user_recordings(user_id, limit=per_page, offset=offset)
                total_count = count_user_recordings(user_id)
        
        total_pages = (total_count + per_page - 1) // per_page if total_count > 0 else 1
        
        # Enriquecer cada grabación con información adicional
        for recording in recordings:
            # Obtener cantidad de resúmenes
            summaries = get_summaries_by_recording(recording['id'])
            recording['summaries_count'] = len(summaries) if summaries else 0
            
            # Obtener lenguaje de la transcripción
            transcription = get_transcription_by_recording(recording['id'])
            if transcription:
                recording['language'] = transcription.get('language')
            
            # Agregar información del propietario si es admin o supervisor
            if user_role in [0, 1]:
                # Obtener información completa del usuario propietario
                owner_query = """
                    SELECT first_name, last_name, email 
                    FROM users 
                    WHERE id = %s
                """
                owner = execute_query(owner_query, (recording.get('user_id'),), fetch_one=True)
                if owner:
                    recording['owner_name'] = f"{owner['first_name']} {owner['last_name']}"
                    recording['owner_email'] = owner['email']
        
        logger.info(f"Listadas {len(recordings)} grabaciones para usuario {user_id} (rol={user_role}, página {page})")
        
        return jsonify({
            'success': True,
            'recordings': recordings,
            'total': total_count,
            'page': page,
            'per_page': per_page,
            'pages': total_pages,
            'current_page': page,
            'user_role': user_role
        }), 200
        
    except Exception as exc:
        logger.error(f"Error listing recordings: {exc}", exc_info=True)
        return jsonify({'error': f'Error listing recordings: {exc}'}), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/summaries', methods=['GET'])
def get_recording_summaries_endpoint(recording_id):
    """
    Obtiene los resúmenes y transcripción de una grabación específica.
    Aplica permisos según el rol del usuario.
    
    Query params:
        - requester_id (int, requerido): ID del usuario que hace la consulta
        - user_id (int, opcional): Alias para requester_id (compatibilidad)
    """
    try:
        # Soporte para ambos parámetros: requester_id o user_id
        requester_id = request.args.get('requester_id') or request.args.get('user_id')
        if not requester_id:
            return jsonify({'error': 'requester_id is required'}), 400
        
        try:
            requester_id = int(requester_id)
        except ValueError:
            return jsonify({'error': 'requester_id must be a valid integer'}), 400
        
        # Verificar que el usuario existe
        requester = get_user_by_id(requester_id)
        if not requester:
            return jsonify({'error': 'User not found'}), 404
        
        # Obtener la grabación
        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'error': 'Recording not found'}), 404
        
        # Verificar permisos usando la función de verificación de acceso
        if not user_has_access_to_recording(requester_id, requester['role'], recording_id):
            return jsonify({'error': 'Access denied. You do not have permission to view this recording.'}), 403
        
        # Obtener transcripción
        transcription_data = get_transcription_by_recording(recording_id)
        
        # Obtener todos los resúmenes
        summaries = get_summaries_by_recording(recording_id)
        
        # Formatear resúmenes con información del agente
        formatted_summaries = []
        if summaries:
            for summary in summaries:
                summary_dict = dict(summary)
                # Agregar información del agente si existe
                if summary_dict.get('agent_id'):
                    agent = get_agent_by_id(summary_dict['agent_id'])
                    if agent:
                        summary_dict['agent_name'] = agent.get('name')
                        summary_dict['provider'] = agent.get('provider')
                    else:
                        summary_dict['agent_name'] = 'Unknown Agent'
                        summary_dict['provider'] = None
                else:
                    summary_dict['agent_name'] = 'Default Summary'
                    summary_dict['provider'] = 'speechmatics'
                    summary_dict['summary_type'] = 'speechmatics'
                
                formatted_summaries.append(summary_dict)
        
        # Preparar respuesta con transcripción si existe
        response_data = {
            'success': True,
            'recording_id': recording_id,
            'status': recording.get('status'),
            'summaries': formatted_summaries,
            'count': len(formatted_summaries)
        }
        
        # Agregar transcripción a la respuesta si existe
        if transcription_data:
            # Parsear dialogues si es un string JSON
            dialogues = transcription_data.get('dialogues')
            if isinstance(dialogues, str):
                try:
                    import json
                    dialogues = json.loads(dialogues)
                except:
                    dialogues = None
            
            response_data['transcription'] = {
                'transcription_text': transcription_data.get('transcription_text'),
                'dialogues': dialogues,
                'language': transcription_data.get('language'),
                'created_at': transcription_data.get('created_at')
            }
        
        return jsonify(response_data), 200
        
    except Exception as exc:
        logger.error(f"Error getting recording summaries: {exc}", exc_info=True)
        return jsonify({'error': f'Error getting recording summaries: {exc}'}), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/status', methods=['GET'])
def get_recording_status_endpoint(recording_id: int):
    """
    Devuelve el estado de procesamiento de una grabacion.
    
    Si el recording fue detectado como duplicado, devuelve:
    - is_duplicate: True
    - original_recording_id: ID del recording original
    - Informacion del recording original (transcripcion, resumenes, participantes)

    Query params:
        - requester_id (int, requerido): ID del usuario que hace la consulta
        - user_id (int, opcional): Alias para requester_id (compatibilidad)
    """
    try:
        requester_id = request.args.get('requester_id') or request.args.get('user_id')
        if not requester_id:
            return jsonify({'error': 'requester_id is required'}), 400
        try:
            requester_id = int(requester_id)
        except ValueError:
            return jsonify({'error': 'requester_id must be a valid integer'}), 400

        requester = get_user_by_id(requester_id)
        if not requester:
            return jsonify({'error': 'User not found'}), 404

        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'error': 'Recording not found'}), 404

        if not user_has_access_to_recording(requester_id, requester['role'], recording_id):
            return jsonify({'error': 'Access denied. You do not have permission to view this recording.'}), 403

        status = recording.get('status', '')
        
        # Verificar si es un duplicado
        duplicate_info = parse_duplicate_status(status)
        
        if duplicate_info and duplicate_info.get('is_duplicate'):
            # Es un duplicado, devolver informacion del original
            original_recording_id = duplicate_info['original_recording_id']
            
            # Obtener datos completos del original
            full_duplicate_info = get_duplicate_info_for_recording(recording_id)
            
            if full_duplicate_info:
                original_transcription = full_duplicate_info.get('transcription', {})
                original_summaries = full_duplicate_info.get('summaries', [])
                original_recording = full_duplicate_info.get('original_recording', {})
                
                # Serializar fechas
                for summary in original_summaries:
                    if 'created_at' in summary and hasattr(summary['created_at'], 'isoformat'):
                        summary['created_at'] = summary['created_at'].isoformat()
                
                return jsonify({
                    'success': True,
                    'recording_id': recording_id,
                    'status': 'processed',  # Reportar como procesado para el frontend
                    'is_duplicate': True,
                    'original_recording_id': original_recording_id,
                    'has_transcription': bool(original_transcription and original_transcription.get('transcription_text')),
                    'summaries_count': len(original_summaries),
                    'original_recording': {
                        'id': original_recording.get('id'),
                        'filename': original_recording.get('original_filename'),
                        'upload_date': original_recording.get('upload_date').isoformat() if hasattr(original_recording.get('upload_date'), 'isoformat') else original_recording.get('upload_date'),
                        'duration': original_recording.get('duration')
                    },
                    'transcription': original_transcription,
                    'summaries': original_summaries,
                    'participants': full_duplicate_info.get('participants', [])
                }), 200
            else:
                # No se pudo obtener info del original, devolver info basica
                return jsonify({
                    'success': True,
                    'recording_id': recording_id,
                    'status': 'processed',
                    'is_duplicate': True,
                    'original_recording_id': original_recording_id,
                    'has_transcription': False,
                    'summaries_count': 0
                }), 200
        
        # No es duplicado, flujo normal
        transcription = get_transcription_by_recording(recording_id)
        summaries = get_summaries_by_recording(recording_id) or []

        return jsonify({
            'success': True,
            'recording_id': recording_id,
            'status': status,
            'is_duplicate': False,
            'has_transcription': bool(transcription and transcription.get('transcription_text')),
            'summaries_count': len(summaries),
        }), 200

    except Exception as exc:
        logger.error("Error getting recording status: %s", exc, exc_info=True)
        return jsonify({'error': f'Error getting recording status: {exc}'}), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/cleanup-duplicate', methods=['DELETE'])
def cleanup_duplicate_recording_endpoint(recording_id: int):
    """
    Elimina un recording que fue marcado como duplicado.
    
    Este endpoint debe llamarse DESPUES de que el frontend haya procesado
    la respuesta de duplicado y cargado los datos del recording original.
    
    El recording debe tener status='duplicate:{original_id}' para poder ser eliminado.
    """
    try:
        requester_id = request.args.get('requester_id') or request.args.get('user_id')
        if not requester_id:
            return jsonify({'error': 'requester_id is required'}), 400
        try:
            requester_id = int(requester_id)
        except ValueError:
            return jsonify({'error': 'requester_id must be a valid integer'}), 400

        requester = get_user_by_id(requester_id)
        if not requester:
            return jsonify({'error': 'User not found'}), 404

        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'error': 'Recording not found'}), 404

        # Verificar que el recording es un duplicado
        status = recording.get('status', '')
        duplicate_info = parse_duplicate_status(status)
        
        if not duplicate_info or not duplicate_info.get('is_duplicate'):
            return jsonify({'error': 'Recording is not marked as duplicate'}), 400

        # Verificar permisos
        if not user_has_access_to_recording(requester_id, requester['role'], recording_id):
            return jsonify({'error': 'Access denied'}), 403

        # Eliminar el recording duplicado
        result = cleanup_duplicate_recording(recording_id)
        
        if result.get('success'):
            return jsonify({
                'success': True,
                'message': 'Duplicate recording cleaned up successfully',
                'deleted_recording_id': result.get('deleted_recording_id'),
                'original_recording_id': result.get('original_recording_id'),
                'deleted_items': result.get('deleted_items', [])
            }), 200
        else:
            return jsonify({
                'success': False,
                'error': result.get('error', 'Failed to cleanup duplicate recording')
            }), 400

    except Exception as exc:
        logger.error("Error cleaning up duplicate recording: %s", exc, exc_info=True)
        return jsonify({'error': f'Error cleaning up duplicate recording: {exc}'}), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/rename', methods=['PUT'])
def rename_recording_endpoint(recording_id):
    """Actualiza el nombre visible de una grabación."""
    try:
        data = request.get_json() or {}
        new_name = (data.get('new_name') or '').strip()
        requester_id = data.get('requester_id')

        if not new_name:
            return jsonify({'error': 'new_name is required'}), 400

        if len(new_name) > 255:
            return jsonify({'error': 'new_name must be 255 characters or fewer'}), 400

        if any(sep in new_name for sep in ('/', '\\')):
            return jsonify({'error': 'new_name cannot contain path separators'}), 400

        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400

        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'error': 'Recording not found'}), 404

        if not can_access_recording(requester['id'], requester['role'], recording_id):
            return jsonify({'error': 'You do not have permission to rename this recording'}), 403

        original_name = recording.get('original_filename') or recording.get('filename') or ''
        _, original_ext = os.path.splitext(original_name)
        _, provided_ext = os.path.splitext(new_name)

        if original_ext and not provided_ext:
            new_name = f"{new_name}{original_ext}"

        updated = update_recording_name(recording_id, new_name)
        if not updated:
            return jsonify({'error': 'Failed to rename recording'}), 500

        return jsonify({
            'success': True,
            'recording': {
                'id': recording_id,
                'original_filename': new_name,
                'filename': updated.get('filename')
            }
        }), 200

    except Exception as exc:
        logger.error(f"Error al renombrar grabación {recording_id}: {exc}", exc_info=True)
        return jsonify({'error': f'Error renaming recording: {exc}'}), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/team', methods=['PUT'])
def update_recording_team_endpoint(recording_id):
    """
    Actualiza el equipo asociado a una grabación.
    Permite al propietario o a un admin/supervisor con acceso mover la grabación a otro equipo
    o marcarla como personal (team_id = null).
    """
    try:
        data = request.get_json() or {}
        requester_id = data.get('requester_id')
        raw_team_id = data.get('team_id', None)

        requester = _get_request_user(requester_id)
        if not requester:
            return jsonify({'error': 'requester_id is required and must be valid'}), 400

        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'error': 'Recording not found'}), 404

        # Verificar permisos básicos de acceso a la grabación
        if not user_has_access_to_recording(requester['id'], requester['role'], recording_id):
            return jsonify({'error': 'You do not have permission to update this recording team'}), 403

        # team_id puede ser null (personal) o un entero válido perteneciente a equipos del usuario
        if raw_team_id in (None, '', 'null'):
            team_id = None
        else:
            try:
                team_id = int(raw_team_id)
            except (TypeError, ValueError):
                return jsonify({'error': 'team_id must be a valid integer or null'}), 400

        # Si se especifica un team_id, validar que el usuario pueda usar ese equipo
        if team_id is not None:
            from backend.team_service import get_user_team_ids
            allowed_team_ids = get_user_team_ids(requester['id']) or []
            if team_id not in allowed_team_ids and not is_admin(requester['role']):
                return jsonify({'error': 'You are not a member of the selected team'}), 403

        updated = update_recording_team(recording_id, team_id)
        if not updated:
            return jsonify({'error': 'Failed to update recording team'}), 500

        # IMPORTANTE: Sincronizar vectores en Pinecone para mantener filtros RAG correctos
        # Los vectores almacenan team_ids como lista de strings
        vectors_updated = False
        try:
            from backend.vector_pipeline import update_recording_metadata_in_vectors
            new_team_ids = [str(team_id)] if team_id else []
            result = update_recording_metadata_in_vectors(
                recording_id=recording_id,
                metadata_updates={"team_ids": new_team_ids}
            )
            vectors_updated = result.get('success', False)
            if vectors_updated:
                logger.info(f"Vectores de Pinecone actualizados para recording {recording_id}")
            else:
                logger.warning(f"No se pudieron actualizar vectores en Pinecone para recording {recording_id}")
        except Exception as vec_err:
            logger.warning(f"Error actualizando vectores en Pinecone (no critico): {vec_err}")

        return jsonify({
            'success': True,
            'recording_id': recording_id,
            'team_id': team_id,
            'vectors_synced': vectors_updated
        }), 200

    except Exception as exc:
        logger.error(f"Error updating recording team {recording_id}: {exc}", exc_info=True)
        return jsonify({'error': f'Error updating recording team: {exc}'}), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/participants', methods=['GET'])
def get_recording_participants_endpoint(recording_id):
    """
    Endpoint para obtener los participantes de una grabación
    """
    try:
        from backend.participants_service import get_recording_participants
        
        result = get_recording_participants(recording_id)
        
        if result.get('success'):
            return jsonify(result), 200
        else:
            return jsonify(result), 400
            
    except Exception as exc:
        logger.error(f"Error getting recording participants: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error getting recording participants: {exc}',
            'participants': []
        }), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/participants', methods=['POST'])
def add_recording_participant_endpoint(recording_id):
    """
    Endpoint para añadir un participante a una grabación.
    Solo admin (role=0) y supervisor (role=1) pueden añadir participantes.
    
    Body JSON:
        - user_id (int, opcional): ID del usuario (para participantes internos)
        - is_internal (bool): Si es un usuario interno del sistema
        - participant_name (str, opcional): Nombre del participante (para externos)
        - requester_id (int): ID del usuario que hace la petición
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'JSON body required'}), 400
        
        requester_id = data.get('requester_id')
        if not requester_id:
            return jsonify({'success': False, 'error': 'requester_id is required'}), 400
        
        # Verificar permisos del solicitante
        user = get_user_by_id(int(requester_id))
        if not user:
            return jsonify({'success': False, 'error': 'Requester not found'}), 404
        
        user_role = user.get('role')
        if user_role not in [0, 1]:  # Solo admin y supervisor
            return jsonify({'success': False, 'error': 'Permission denied. Only admins and supervisors can add participants.'}), 403
        
        from backend.participants_service import add_single_participant
        
        participant_data = {
            'user_id': data.get('user_id'),
            'is_internal': data.get('is_internal', True),
            'participant_name': data.get('participant_name')
        }
        
        result = add_single_participant(recording_id, participant_data)
        
        if result.get('success'):
            logger.info(f"Participant added to recording {recording_id} by user {requester_id}")
            return jsonify(result), 201
        else:
            return jsonify(result), 400
            
    except Exception as exc:
        logger.error(f"Error adding participant to recording {recording_id}: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error adding participant: {exc}'
        }), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/participants/<int:participant_id>', methods=['DELETE'])
def delete_recording_participant_endpoint(recording_id, participant_id):
    """
    Endpoint para eliminar un participante específico de una grabación.
    Solo admin (role=0) y supervisor (role=1) pueden eliminar participantes.
    
    Query params:
        - requester_id (int): ID del usuario que hace la petición
    """
    try:
        requester_id = request.args.get('requester_id')
        if not requester_id:
            return jsonify({'success': False, 'error': 'requester_id is required'}), 400
        
        # Verificar permisos del solicitante
        user = get_user_by_id(int(requester_id))
        if not user:
            return jsonify({'success': False, 'error': 'Requester not found'}), 404
        
        user_role = user.get('role')
        if user_role not in [0, 1]:  # Solo admin y supervisor
            return jsonify({'success': False, 'error': 'Permission denied. Only admins and supervisors can remove participants.'}), 403
        
        from backend.participants_service import remove_participant_by_id
        
        result = remove_participant_by_id(participant_id)
        
        if result.get('success'):
            logger.info(f"Participant {participant_id} removed from recording {recording_id} by user {requester_id}")
            return jsonify(result), 200
        else:
            return jsonify(result), 400
            
    except Exception as exc:
        logger.error(f"Error removing participant {participant_id} from recording {recording_id}: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error removing participant: {exc}'
        }), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/speaker-mappings', methods=['PUT'])
def update_speaker_mappings_endpoint(recording_id):
    """
    Actualiza el mapeo de speakers (S1, S2, etc.) a participantes.
    Permite asignar que speaker de Speechmatics corresponde a cada participante.
    
    Tambien reindexa la grabacion en la VDB para mantener sincronizada
    la metadata de speakers con los vectores.
    
    Body (JSON):
        - mappings: Lista de {participant_id, speaker_label}
          Ejemplo: [{"participant_id": 1, "speaker_label": "S1"}, ...]
        - reindex: (opcional) Si es true, reindexa en VDB (default: true)
    
    Returns:
        - success: true/false
        - updated_count: Cantidad de mapeos actualizados
        - reindex_result: Resultado de la reindexacion (si aplica)
    """
    try:
        from backend.participants_service import update_speaker_mappings
        from backend.vector_pipeline import reindex_recording_with_updated_speakers
        
        data = request.get_json() or {}
        mappings = data.get('mappings', [])
        should_reindex = data.get('reindex', True)
        
        if not mappings:
            return jsonify({
                'success': False,
                'error': 'mappings is required'
            }), 400
        
        result = update_speaker_mappings(recording_id, mappings)
        
        if result.get('success'):
            # Reindexar para actualizar la VDB con los nuevos nombres
            reindex_result = None
            if should_reindex:
                try:
                    reindex_result = reindex_recording_with_updated_speakers(recording_id)
                    logger.info(f"Reindexacion completada para recording {recording_id}: {reindex_result}")
                except Exception as reindex_exc:
                    logger.warning(f"Error en reindexacion (no critico): {reindex_exc}")
                    reindex_result = {"success": False, "error": str(reindex_exc)}
            
            result['reindex_result'] = reindex_result
            return jsonify(result), 200
        else:
            return jsonify(result), 400
            
    except Exception as exc:
        logger.error(f"Error updating speaker mappings: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error updating speaker mappings: {exc}'
        }), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/speaker-mappings', methods=['GET'])
def get_speaker_mappings_endpoint(recording_id):
    """
    Obtiene el mapeo actual de speakers a participantes para una grabacion.
    
    Returns:
        - success: true/false
        - mapping: Diccionario {speaker_label: participant_name}
        - participants: Lista de participantes con sus speaker_labels
    """
    try:
        from backend.participants_service import get_speaker_mapping, get_recording_participants
        
        mapping = get_speaker_mapping(recording_id)
        participants_result = get_recording_participants(recording_id)
        
        return jsonify({
            'success': True,
            'recording_id': recording_id,
            'mapping': mapping,
            'participants': participants_result.get('participants', [])
        }), 200
            
    except Exception as exc:
        logger.error(f"Error getting speaker mappings: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error getting speaker mappings: {exc}'
        }), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/dialogues-with-names', methods=['GET'])
def get_dialogues_with_names_endpoint(recording_id):
    """
    Obtiene los dialogos de una grabacion con los nombres de participantes
    en lugar de los speaker labels genericos (S1, S2, etc.).
    
    Returns:
        - success: true/false
        - dialogues: Lista de dialogos con speaker_name y original_speaker
        - unique_speakers: Lista de speakers unicos encontrados
    """
    try:
        from backend.participants_service import get_dialogues_with_names, get_unique_speakers_from_dialogues
        import json
        
        # Obtener transcripcion
        transcription = get_transcription_by_recording(recording_id)
        
        if not transcription:
            return jsonify({
                'success': False,
                'error': 'Transcription not found for this recording'
            }), 404
        
        # Parsear dialogos si es string JSON
        dialogues = transcription.get('dialogues')
        if isinstance(dialogues, str):
            try:
                dialogues = json.loads(dialogues)
            except:
                dialogues = []
        
        if not dialogues:
            return jsonify({
                'success': True,
                'dialogues': [],
                'unique_speakers': [],
                'message': 'No dialogues found in transcription'
            }), 200
        
        # Obtener speakers unicos
        unique_speakers = get_unique_speakers_from_dialogues(dialogues)
        
        # Obtener dialogos con nombres mapeados
        named_dialogues = get_dialogues_with_names(recording_id, dialogues)
        
        return jsonify({
            'success': True,
            'dialogues': named_dialogues,
            'unique_speakers': unique_speakers
        }), 200
            
    except Exception as exc:
        logger.error(f"Error getting dialogues with names: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error getting dialogues with names: {exc}'
        }), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/reindex', methods=['POST'])
def reindex_recording_endpoint(recording_id):
    """
    Reindexa una grabacion en la base de datos vectorial.
    Util para actualizar los vectores despues de cambios en:
    - Speaker mappings
    - Participantes
    - Metadata de la grabacion
    
    Returns:
        - success: true/false
        - message: Mensaje de resultado
    """
    try:
        from backend.vector_pipeline import reindex_recording_with_updated_speakers
        
        logger.info(f"Solicitud de reindexacion para recording {recording_id}")
        
        result = reindex_recording_with_updated_speakers(recording_id)
        
        if result.get('success'):
            return jsonify(result), 200
        else:
            return jsonify(result), 400
            
    except Exception as exc:
        logger.error(f"Error reindexing recording: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error reindexing recording: {exc}'
        }), 500


@db_blueprint.route('/api/recordings/<int:recording_id>', methods=['DELETE'])
def delete_recording_endpoint(recording_id):
    """
    Endpoint para eliminar permanentemente una grabación y todos sus datos relacionados.
    Requiere user_id para verificar permisos.
    
    Query params:
        - user_id: ID del usuario que solicita la eliminación
    
    Returns:
        - success: true/false
        - message: Mensaje de confirmación
        - deleted_items: Lista de elementos eliminados
    """
    try:
        user_id = request.args.get('user_id')
        if not user_id:
            return jsonify({
                'success': False,
                'error': 'user_id is required'
            }), 400
        
        try:
            user_id = int(user_id)
        except ValueError:
            return jsonify({
                'success': False,
                'error': 'user_id must be an integer'
            }), 400
        
        # Obtener el usuario solicitante
        requester = _get_request_user(user_id)
        if not requester:
            return jsonify({
                'success': False,
                'error': 'Invalid user_id'
            }), 400
        
        # Verificar que la grabación existe
        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({
                'success': False,
                'error': 'Recording not found'
            }), 404
        
        # Verificar permisos usando la función de verificación de acceso
        # Solo pueden eliminar: el propietario, supervisores del equipo del propietario, o admin
        if not user_has_access_to_recording(user_id, requester['role'], recording_id):
            return jsonify({
                'success': False,
                'error': 'You do not have permission to delete this recording'
            }), 403
        
        # Realizar la eliminación
        result = hard_delete_recording(recording_id)
        
        if result.get('success'):
            return jsonify(result), 200
        else:
            return jsonify(result), 500
            
    except Exception as exc:
        logger.error(f"Error deleting recording {recording_id}: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error deleting recording: {exc}'
        }), 500


@db_blueprint.route('/api/chat/recordings', methods=['POST'])
def chat_with_recordings():
    """
    Endpoint para chat con IA sobre grabaciones usando búsqueda semántica.
    Contexto limitado según rol y filtro seleccionado:
    - Usuario general (role=2): Solo sus propias grabaciones
    - Supervisor (role=1): Sus grabaciones + las de su equipo
    - Admin (role=0): Todas las grabaciones
    
    El filtro puede ser:
    - None: "All Recordings" (todas las accesibles según rol)
    - 'personal': Grabaciones sin equipo asignado
    - team_id (int): Grabaciones de un equipo específico
    """
    try:
        data = request.get_json() or {}
        question = (data.get('question') or '').strip()
        user_id = _safe_int(data.get('user_id'))
        
        # Manejar team_id: puede ser None, 'personal' (string), o un número
        team_id_raw = data.get('team_id')
        if team_id_raw == 'personal':
            team_id = 'personal'  # Mantener como string
        elif team_id_raw is not None:
            team_id = _safe_int(team_id_raw)  # Convertir a int si es número
        else:
            team_id = None  # All Recordings
        
        if not question:
            return jsonify({'success': False, 'error': 'question is required'}), 400
        
        if user_id is None:
            return jsonify({'success': False, 'error': 'user_id is required'}), 400
        
        user = get_user_by_id(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'user not found'}), 404
        
        # Usar config centralizado para API key
        openai_api_key = config.OPENAI_API_KEY
        result = perform_rag_chat(
            query=question,
            user=user,
            target_team_id=team_id,
            openai_api_key=openai_api_key
        )
        
        if not result.get('success'):
            error_msg = result.get('error', 'Unable to process chat request')
            status_code = 400 if 'Permission' in error_msg or 'Query' in error_msg else 500
            return jsonify({'success': False, 'error': error_msg}), status_code
        
        return jsonify({
            'success': True,
            'answer': result.get('answer'),
            'sources_count': result.get('matches_count', 0)
        }), 200
        
    except Exception as exc:
        logger.error(f"Error in chat with recordings: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error processing chat request: {str(exc)}'
        }), 500


# ═══════════════════════════════════════════════════════════════════════════════
# ENDPOINTS DE CHUNKING AVANZADO
# ═══════════════════════════════════════════════════════════════════════════════

@db_blueprint.route('/api/chunking/strategies', methods=['GET'])
def get_chunking_strategies():
    """
    Obtiene las estrategias de chunking disponibles y su configuración.
    
    Returns:
        JSON con estrategias disponibles y sus descripciones
    """
    try:
        strategies = get_available_chunking_strategies()
        return jsonify({
            'success': True,
            'data': strategies
        }), 200
    except Exception as exc:
        logger.error(f"Error getting chunking strategies: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': str(exc)
        }), 500


@db_blueprint.route('/api/recordings/<int:recording_id>/reindex-advanced', methods=['POST'])
def reindex_recording_advanced(recording_id):
    """
    Reindexa una grabación usando estrategias de chunking avanzado.
    
    Body:
        - strategy: Estrategia a usar ('sentence_aware', 'multi_scale', 'hierarchical', 
                   'dialogue_window', 'combined')
        - user_id: ID del usuario (para verificar permisos)
        
    Returns:
        JSON con resultado de la reindexación
    """
    try:
        data = request.get_json() or {}
        user_id = _safe_int(data.get('user_id'))
        strategy = data.get('strategy')
        
        if user_id is None:
            return jsonify({'success': False, 'error': 'user_id is required'}), 400
        
        # Verificar que el usuario existe y tiene permisos
        user = get_user_by_id(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'user not found'}), 404
        
        # Verificar acceso a la grabación
        if not can_access_recording(user, recording_id):
            return jsonify({'success': False, 'error': 'Permission denied'}), 403
        
        # Obtener la grabación
        recording = get_recording_by_id(recording_id)
        if not recording:
            return jsonify({'success': False, 'error': 'Recording not found'}), 404
        
        # Obtener transcripción
        transcription = get_transcription_by_recording(recording_id)
        if not transcription:
            return jsonify({'success': False, 'error': 'Transcription not found'}), 404
        
        import json as json_lib
        
        # Parsear diálogos
        dialogues = transcription.get('dialogues', [])
        if isinstance(dialogues, str):
            try:
                dialogues = json_lib.loads(dialogues)
            except:
                dialogues = []
        
        transcription_text = transcription.get('transcription_text', '')
        language = transcription.get('language')
        
        # Obtener resumen si existe
        summaries = get_summaries_by_recording(recording_id)
        summary_snippet = summaries[0].get('summary', '')[:500] if summaries else None
        
        # Extraer keywords del resumen o transcripcion
        keywords = extract_keywords(summary_snippet or transcription_text)
        
        # Eliminar vectores antiguos
        from backend.vectorstore.pinecone_service import eliminar_por_filtro
        from backend.vectorstore.config import DEFAULT_NAMESPACE
        
        try:
            eliminar_por_filtro(
                filtros={"recording_id": recording_id},
                namespace=DEFAULT_NAMESPACE
            )
            logger.info(f"Vectores antiguos eliminados para grabacion {recording_id}")
        except Exception as e:
            logger.warning(f"Error eliminando vectores antiguos: {e}")
        
        # Reindexar con estrategia avanzada
        result = index_recording_chunks_advanced(
            recording=recording,
            dialogues=dialogues,
            transcription_text=transcription_text,
            summary_snippet=summary_snippet,
            keywords=keywords,
            language=language,
            chunking_strategy=strategy
        )
        
        if result.get('success'):
            return jsonify({
                'success': True,
                'message': f"Recording {recording_id} reindexed successfully",
                'chunks_indexed': result.get('chunks_indexed'),
                'strategy_used': result.get('strategy_used'),
                'total_chunks': result.get('total_chunks')
            }), 200
        else:
            return jsonify({
                'success': False,
                'error': result.get('error', 'Unknown error during reindexing')
            }), 500
            
    except Exception as exc:
        logger.error(f"Error reindexing recording {recording_id}: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error reindexing recording: {str(exc)}'
        }), 500


@db_blueprint.route('/api/recordings/batch-reindex', methods=['POST'])
def batch_reindex_recordings():
    """
    Reindexa múltiples grabaciones con estrategia avanzada.
    
    Body:
        - recording_ids: Lista de IDs de grabaciones
        - strategy: Estrategia a usar
        - user_id: ID del usuario
        
    Returns:
        JSON con resultados de cada reindexación
    """
    try:
        data = request.get_json() or {}
        user_id = _safe_int(data.get('user_id'))
        recording_ids = data.get('recording_ids', [])
        strategy = data.get('strategy')
        
        if user_id is None:
            return jsonify({'success': False, 'error': 'user_id is required'}), 400
        
        if not recording_ids:
            return jsonify({'success': False, 'error': 'recording_ids is required'}), 400
        
        user = get_user_by_id(user_id)
        if not user:
            return jsonify({'success': False, 'error': 'user not found'}), 404
        
        # Solo admins pueden hacer batch reindex
        if not is_admin(user):
            return jsonify({'success': False, 'error': 'Admin permission required'}), 403
        
        results = []
        for rec_id in recording_ids:
            try:
                recording = get_recording_by_id(rec_id)
                if not recording:
                    results.append({
                        'recording_id': rec_id,
                        'success': False,
                        'error': 'Recording not found'
                    })
                    continue
                
                transcription = get_transcription_by_recording(rec_id)
                if not transcription:
                    results.append({
                        'recording_id': rec_id,
                        'success': False,
                        'error': 'Transcription not found'
                    })
                    continue
                
                import json as json_lib
                dialogues = transcription.get('dialogues', [])
                if isinstance(dialogues, str):
                    try:
                        dialogues = json_lib.loads(dialogues)
                    except:
                        dialogues = []
                
                summaries = get_summaries_by_recording(rec_id)
                summary_snippet = summaries[0].get('summary', '')[:500] if summaries else None
                transcription_text = transcription.get('transcription_text', '')
                
                # Extraer keywords del resumen o transcripcion
                keywords = extract_keywords(summary_snippet or transcription_text)
                
                # Eliminar vectores antiguos
                from backend.vectorstore.pinecone_service import eliminar_por_filtro
                from backend.vectorstore.config import DEFAULT_NAMESPACE
                
                try:
                    eliminar_por_filtro(
                        filtros={"recording_id": rec_id},
                        namespace=DEFAULT_NAMESPACE
                    )
                except:
                    pass
                
                result = index_recording_chunks_advanced(
                    recording=recording,
                    dialogues=dialogues,
                    transcription_text=transcription_text,
                    summary_snippet=summary_snippet,
                    keywords=keywords,
                    language=transcription.get('language'),
                    chunking_strategy=strategy
                )
                
                results.append({
                    'recording_id': rec_id,
                    'success': result.get('success'),
                    'chunks_indexed': result.get('chunks_indexed'),
                    'strategy_used': result.get('strategy_used'),
                    'error': result.get('error')
                })
                
            except Exception as e:
                results.append({
                    'recording_id': rec_id,
                    'success': False,
                    'error': str(e)
                })
        
        success_count = sum(1 for r in results if r.get('success'))
        
        return jsonify({
            'success': True,
            'message': f"Reindexed {success_count}/{len(recording_ids)} recordings",
            'results': results
        }), 200
        
    except Exception as exc:
        logger.error(f"Error in batch reindex: {exc}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Error in batch reindex: {str(exc)}'
        }), 500
