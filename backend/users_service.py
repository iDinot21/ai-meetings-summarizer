"""
Servicios para la administración de usuarios de la plataforma.
Proveen operaciones CRUD sobre la tabla users de Supabase.
"""

import logging
import re
from typing import Dict, List, Optional, Tuple

from database import execute_query
from auth_service import hash_password

logger = logging.getLogger(__name__)

USER_SELECT_FIELDS = "id, first_name, last_name, email, role, created_at, state"
ALLOWED_ROLES = {0, 1, 2, 3}  # 0=Admin, 1=Supervisor, 2=User, 3=Pending Approval
ROLE_PENDING_APPROVAL = 3


def _serialize_user(record: Dict) -> Dict:
    """Normaliza los campos del usuario para respuestas JSON."""
    if not record:
        return {}

    user = dict(record)
    created_at = user.get("created_at")
    if created_at and hasattr(created_at, "isoformat"):
        user["created_at"] = created_at.isoformat()
    return user


def _normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def _validate_role(role: int):
    if role not in ALLOWED_ROLES:
        raise ValueError("Invalid role value")


def _validate_email(email: str):
    normalized = _normalize_email(email)
    if not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", normalized):
        raise ValueError("Invalid email address")
    return normalized


def _email_exists(email: str, exclude_user_id: Optional[int] = None) -> bool:
    query = "SELECT id FROM users WHERE LOWER(email) = %s"
    params: Tuple = (email,)
    if exclude_user_id is not None:
        query += " AND id <> %s"
        params = (email, exclude_user_id)
    result = execute_query(query, params, fetch_one=True)
    return bool(result)


def _get_user_teams(user_id: int) -> List[Dict]:
    """Obtiene los equipos a los que pertenece un usuario (como miembro o supervisor)."""
    query = """
        SELECT DISTINCT t.id, t.name
        FROM teams t
        LEFT JOIN team_members tm ON t.id = tm.team_id AND tm.user_id = %s
        WHERE tm.user_id = %s OR t.supervisor_id = %s
        ORDER BY t.name
    """
    rows = execute_query(query, (user_id, user_id, user_id), fetch_all=True)
    if not rows:
        return []
    return [{"id": row["id"], "name": row["name"]} for row in rows]


def list_users(
    include_inactive: bool = False, 
    only_inactive: bool = False,
    only_pending: bool = False,
    role_filter: Optional[int] = None,
    team_id_filter: Optional[int] = None,
    page: int = 1,
    per_page: int = 10
) -> Tuple[List[Dict], int]:
    """
    Obtiene la lista de usuarios con sus equipos, con filtros opcionales y paginacion.
    
    Args:
        include_inactive: Incluir usuarios inactivos
        only_inactive: Mostrar solo usuarios inactivos
        only_pending: Mostrar solo usuarios con registro pendiente (role=3)
        role_filter: Filtrar por rol especifico
        team_id_filter: Filtrar por equipo
        page: Numero de pagina (1-indexed)
        per_page: Usuarios por pagina
    
    Returns:
        Tuple[List[Dict], int]: (lista de usuarios, total de usuarios)
    """
    conditions = []
    params: List = []
    
    # Si se pide solo pendientes, mostrar solo role=3
    if only_pending:
        conditions.append("u.role = %s")
        params.append(ROLE_PENDING_APPROVAL)
    else:
        # Por defecto excluir usuarios con role=3 (pendientes de aprobacion)
        conditions.append("u.role <> %s")
        params.append(ROLE_PENDING_APPROVAL)
        
        # Filtro de rol (solo aplica si no es only_pending)
        if role_filter is not None:
            conditions.append("u.role = %s")
            params.append(role_filter)
    
    # Filtro de estado
    if only_inactive:
        conditions.append("u.state = FALSE")
    elif not include_inactive:
        conditions.append("u.state = TRUE")
    
    # Filtro de equipo
    if team_id_filter is not None:
        conditions.append("""
            (u.id IN (SELECT tm.user_id FROM team_members tm WHERE tm.team_id = %s)
             OR u.id IN (SELECT t.supervisor_id FROM teams t WHERE t.id = %s))
        """)
        params.append(team_id_filter)
        params.append(team_id_filter)
    
    # Query base
    base_query = f"SELECT {USER_SELECT_FIELDS} FROM users u"
    count_query = "SELECT COUNT(*) as total FROM users u"
    
    where_clause = ""
    if conditions:
        where_clause = " WHERE " + " AND ".join(conditions)
    
    # Obtener total
    total_result = execute_query(count_query + where_clause, tuple(params) if params else None, fetch_one=True)
    total = total_result['total'] if total_result else 0
    
    # Query con paginacion
    offset = (page - 1) * per_page
    query = base_query + where_clause + " ORDER BY u.created_at DESC LIMIT %s OFFSET %s"
    params.extend([per_page, offset])

    rows = execute_query(query, tuple(params), fetch_all=True)
    if not rows:
        return [], total
    
    users = []
    for row in rows:
        user = _serialize_user(row)
        user["teams"] = _get_user_teams(user["id"])
        users.append(user)
    
    return users, total


def count_pending_users() -> int:
    """Cuenta el numero de usuarios con registro pendiente (role=3)."""
    query = "SELECT COUNT(*) as total FROM users WHERE role = %s AND state = TRUE"
    result = execute_query(query, (ROLE_PENDING_APPROVAL,), fetch_one=True)
    return result['total'] if result else 0


def get_all_teams() -> List[Dict]:
    """Obtiene la lista de todos los equipos para filtros."""
    query = "SELECT id, name FROM teams ORDER BY name"
    rows = execute_query(query, fetch_all=True)
    if not rows:
        return []
    return [{"id": row["id"], "name": row["name"]} for row in rows]


def get_user_detail(user_id: int) -> Optional[Dict]:
    """Obtiene la información de un usuario por ID (incluye estado)."""
    query = f"SELECT {USER_SELECT_FIELDS} FROM users WHERE id = %s"
    result = execute_query(query, (user_id,), fetch_one=True)
    return _serialize_user(result) if result else None


def create_user_account(first_name: str, last_name: str, email: str, password: str, role: int) -> Dict:
    """Crea un nuevo usuario con validaciones de email y rol."""
    first_name = (first_name or "").strip()
    last_name = (last_name or "").strip()
    if not first_name or not last_name:
        raise ValueError("First name and last name are required")

    email = _validate_email(email)
    _validate_role(role)

    if _email_exists(email):
        raise ValueError("Email already exists")

    if not password or len(password) < 4:
        raise ValueError("Password must be at least 4 characters long")

    password_hash = hash_password(password)

    query = f"""
        INSERT INTO users (first_name, last_name, email, password, role)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING {USER_SELECT_FIELDS}
    """

    new_user = execute_query(
        query,
        (first_name, last_name, email, password_hash, role),
        fetch_one=True,
    )

    if not new_user:
        raise RuntimeError("Failed to create user")

    return _serialize_user(new_user)


def update_user_account(user_id: int, **fields) -> Optional[Dict]:
    """Actualiza la información de un usuario. Solo aplica campos permitidos."""
    if not fields:
        raise ValueError("No fields provided to update")

    allowed_fields = {"first_name", "last_name", "email", "role", "state", "password"}
    updates = []
    params: List = []

    for key, value in fields.items():
        if key not in allowed_fields or value is None:
            continue

        if key == "email":
            normalized = _validate_email(value)
            if _email_exists(normalized, exclude_user_id=user_id):
                raise ValueError("Email already exists")
            value = normalized
        elif key == "role":
            _validate_role(int(value))
            value = int(value)
        elif key == "state":
            if isinstance(value, str):
                value = value.strip().lower() in ("true", "1", "yes", "on")
            else:
                value = bool(value)
        elif key in ("first_name", "last_name"):
            value = (value or "").strip()
            if not value:
                raise ValueError(f"{key.replace('_', ' ').title()} cannot be empty")
        elif key == "password":
            if not value or len(value) < 4:
                raise ValueError("Password must be at least 4 characters long")
            value = hash_password(value)

        updates.append(f"{key} = %s")
        params.append(value)

    if not updates:
        raise ValueError("No valid fields to update")

    query = f"""
        UPDATE users
        SET {', '.join(updates)}
        WHERE id = %s
        RETURNING {USER_SELECT_FIELDS}
    """
    params.append(user_id)

    updated_user = execute_query(query, tuple(params), fetch_one=True)
    return _serialize_user(updated_user) if updated_user else None


def set_user_active_state(user_id: int, is_active: bool) -> Optional[Dict]:
    """Activa o desactiva un usuario."""
    query = f"""
        UPDATE users
        SET state = %s
        WHERE id = %s
        RETURNING {USER_SELECT_FIELDS}
    """
    updated_user = execute_query(query, (is_active, user_id), fetch_one=True)
    return _serialize_user(updated_user) if updated_user else None


def soft_delete_user(user_id: int) -> Optional[Dict]:
    """Realiza un borrado lógico (state = FALSE)."""
    return set_user_active_state(user_id, False)

