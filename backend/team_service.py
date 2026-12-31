"""
Servicios para la administración de equipos.
Proveen operaciones CRUD sobre las tablas teams y team_members.
"""

import logging
from typing import Dict, List, Optional

from database import execute_query

logger = logging.getLogger(__name__)

TEAM_SELECT_FIELDS = "t.id, t.name, t.description, t.parent_team_id, t.supervisor_id, t.created_at, t.status"
TEAM_MEMBER_SELECT_FIELDS = "tm.id, tm.team_id, tm.user_id, tm.joined_at"


def _serialize_team(record: Dict) -> Dict:
    """Normaliza los campos del equipo para respuestas JSON."""
    if not record:
        return {}
    
    team = dict(record)
    created_at = team.get("created_at")
    if created_at and hasattr(created_at, "isoformat"):
        team["created_at"] = created_at.isoformat()
    return team


def _serialize_team_member(record: Dict) -> Dict:
    """Normaliza los campos del miembro de equipo para respuestas JSON."""
    if not record:
        return {}
    
    member = dict(record)
    joined_at = member.get("joined_at")
    if joined_at and hasattr(joined_at, "isoformat"):
        member["joined_at"] = joined_at.isoformat()
    return member


def list_teams(requester_role: int, requester_id: int, include_inactive: bool = False, only_inactive: bool = False) -> List[Dict]:
    """
    Obtiene la lista de equipos según el rol del solicitante.
    - Admin (role=0): Ve todos los equipos
    - Supervisor (role=1): Ve equipos donde es supervisor o es miembro
    - Usuario (role=2): Ve equipos donde es miembro
    """
    if requester_role == 0:
        # Admin ve todos los equipos
        query = f"""
            SELECT {TEAM_SELECT_FIELDS},
                   u.first_name, u.last_name, u.email,
                   pt.name as parent_team_name
            FROM teams t
            LEFT JOIN users u ON t.supervisor_id = u.id
            LEFT JOIN teams pt ON t.parent_team_id = pt.id
        """
        
        if only_inactive:
            query += " WHERE t.status = FALSE"
        elif not include_inactive:
            query += " WHERE t.status = TRUE"
        
        query += " ORDER BY t.created_at DESC"
        
        rows = execute_query(query, fetch_all=True)
    else:
        # Supervisores y usuarios ven equipos donde son miembros
        query = f"""
            SELECT DISTINCT {TEAM_SELECT_FIELDS},
                   u.first_name, u.last_name, u.email,
                   pt.name as parent_team_name
            FROM teams t
            LEFT JOIN users u ON t.supervisor_id = u.id
            LEFT JOIN teams pt ON t.parent_team_id = pt.id
            INNER JOIN team_members tm ON t.id = tm.team_id
            WHERE tm.user_id = %s
        """
        
        if only_inactive:
            query += " AND t.status = FALSE"
        elif not include_inactive:
            query += " AND t.status = TRUE"
        
        query += " ORDER BY t.created_at DESC"
        
        rows = execute_query(query, (requester_id,), fetch_all=True)
    
    if not rows:
        return []
    
    return [_serialize_team(row) for row in rows]


def get_team_detail(team_id: int, requester_role: int, requester_id: int) -> Optional[Dict]:
    """Obtiene la información detallada de un equipo."""
    query = f"""
        SELECT {TEAM_SELECT_FIELDS},
               u.first_name, u.last_name, u.email,
               pt.name as parent_team_name
        FROM teams t
        LEFT JOIN users u ON t.supervisor_id = u.id
        LEFT JOIN teams pt ON t.parent_team_id = pt.id
        WHERE t.id = %s
    """
    
    team = execute_query(query, (team_id,), fetch_one=True)
    
    if not team:
        return None
    
    # Verificar permisos
    if requester_role != 0:
        # Si no es admin, verificar que sea miembro del equipo
        member_check = execute_query(
            "SELECT 1 FROM team_members WHERE team_id = %s AND user_id = %s",
            (team_id, requester_id),
            fetch_one=True
        )
        if not member_check:
            return None
    
    return _serialize_team(team)


def create_team(name: str, description: str, supervisor_id: int, parent_team_id: Optional[int] = None) -> Dict:
    """Crea un nuevo equipo."""
    if not name or not name.strip():
        raise ValueError("Team name is required")
    
    if not supervisor_id:
        raise ValueError("Supervisor is required")
    
    # Verificar que el supervisor existe
    supervisor = execute_query(
        "SELECT id FROM users WHERE id = %s AND state = TRUE",
        (supervisor_id,),
        fetch_one=True
    )
    if not supervisor:
        raise ValueError("Invalid supervisor")
    
    # Si tiene parent_team_id, verificar que existe
    if parent_team_id:
        parent_team = execute_query(
            "SELECT id FROM teams WHERE id = %s",
            (parent_team_id,),
            fetch_one=True
        )
        if not parent_team:
            raise ValueError("Invalid parent team")
    
    query = """
        INSERT INTO teams (name, description, supervisor_id, parent_team_id, status)
        VALUES (%s, %s, %s, %s, TRUE)
        RETURNING id, name, description, supervisor_id, parent_team_id, created_at, status
    """
    
    result = execute_query(
        query,
        (name.strip(), description.strip() if description else None, supervisor_id, parent_team_id),
        fetch_one=True
    )
    
    if not result:
        raise Exception("Failed to create team")
    
    team = _serialize_team(result)
    
    # Agregar al supervisor automáticamente como miembro
    execute_query(
        "INSERT INTO team_members (team_id, user_id) VALUES (%s, %s)",
        (team['id'], supervisor_id)
    )
    
    logger.info(f"Team created: {team['id']} - {team['name']}")
    return team


def update_team(team_id: int, name: Optional[str] = None, description: Optional[str] = None,
                supervisor_id: Optional[int] = None, parent_team_id: Optional[int] = None,
                status: Optional[bool] = None) -> Dict:
    """Actualiza un equipo existente."""
    # Verificar que el equipo existe
    existing_team = execute_query(
        "SELECT id FROM teams WHERE id = %s",
        (team_id,),
        fetch_one=True
    )
    
    if not existing_team:
        raise ValueError("Team not found")
    
    updates = []
    params = []
    
    if name is not None:
        if not name.strip():
            raise ValueError("Team name cannot be empty")
        updates.append("name = %s")
        params.append(name.strip())
    
    if description is not None:
        updates.append("description = %s")
        params.append(description.strip() if description else None)
    
    if supervisor_id is not None:
        # Verificar que el supervisor existe
        supervisor = execute_query(
            "SELECT id FROM users WHERE id = %s AND state = TRUE",
            (supervisor_id,),
            fetch_one=True
        )
        if not supervisor:
            raise ValueError("Invalid supervisor")
        updates.append("supervisor_id = %s")
        params.append(supervisor_id)
    
    if parent_team_id is not None:
        if parent_team_id == team_id:
            raise ValueError("Team cannot be its own parent")
        # Verificar que el parent team existe
        if parent_team_id:
            parent_team = execute_query(
                "SELECT id FROM teams WHERE id = %s",
                (parent_team_id,),
                fetch_one=True
            )
            if not parent_team:
                raise ValueError("Invalid parent team")
        updates.append("parent_team_id = %s")
        params.append(parent_team_id)
    
    if status is not None:
        updates.append("status = %s")
        params.append(status)
    
    if not updates:
        raise ValueError("No fields to update")
    
    params.append(team_id)
    query = f"""
        UPDATE teams
        SET {', '.join(updates)}
        WHERE id = %s
        RETURNING id, name, description, supervisor_id, parent_team_id, created_at, status
    """
    
    result = execute_query(query, tuple(params), fetch_one=True)
    
    if not result:
        raise Exception("Failed to update team")
    
    logger.info(f"Team updated: {team_id}")
    return _serialize_team(result)


def deactivate_team(team_id: int) -> bool:
    """Desactiva un equipo (soft delete)."""
    result = execute_query(
        "UPDATE teams SET status = FALSE WHERE id = %s RETURNING id",
        (team_id,),
        fetch_one=True
    )
    
    if not result:
        raise ValueError("Team not found")
    
    logger.info(f"Team deactivated: {team_id}")
    return True


def delete_team(team_id: int) -> bool:
    """Elimina permanentemente un equipo (hard delete)."""
    # Primero eliminar miembros del equipo
    execute_query("DELETE FROM team_members WHERE team_id = %s", (team_id,))
    
    # Luego eliminar el equipo
    result = execute_query(
        "DELETE FROM teams WHERE id = %s RETURNING id",
        (team_id,),
        fetch_one=True
    )
    
    if not result:
        raise ValueError("Team not found")
    
    logger.info(f"Team permanently deleted: {team_id}")
    return True


def get_user_member_teams(user_id: int) -> List[Dict]:
    """
    Obtiene los equipos donde el usuario es miembro o supervisor.
    Incluye equipos donde:
    - El usuario es miembro explícito (en team_members)
    - El usuario es supervisor del equipo
    
    Args:
        user_id (int): ID del usuario
        
    Returns:
        list: Lista de equipos donde el usuario participa
    """
    try:
        query = f"""
            SELECT DISTINCT {TEAM_SELECT_FIELDS}
            FROM teams t
            WHERE t.status = TRUE 
            AND (
                t.id IN (
                    SELECT team_id 
                    FROM team_members 
                    WHERE user_id = %s
                )
                OR t.supervisor_id = %s
            )
            ORDER BY t.name ASC
        """
        rows = execute_query(query, (user_id, user_id), fetch_all=True)
        
        if not rows:
            logger.info(f"No se encontraron equipos para el usuario {user_id}")
            return []
        
        logger.info(f"Se encontraron {len(rows)} equipos para el usuario {user_id}")
        return [_serialize_team(row) for row in rows]
        
    except Exception as e:
        logger.error(f"Error al obtener equipos del usuario {user_id}: {e}", exc_info=True)
        return []


def get_team_members(team_id: int, requester_role: int, requester_id: int) -> List[Dict]:
    """Obtiene la lista de miembros de un equipo."""
    # Verificar permisos
    if requester_role != 0:
        member_check = execute_query(
            "SELECT 1 FROM team_members WHERE team_id = %s AND user_id = %s",
            (team_id, requester_id),
            fetch_one=True
        )
        if not member_check:
            raise ValueError("You don't have permission to view this team's members")
    
    query = """
        SELECT tm.id, tm.team_id, tm.user_id, tm.joined_at,
               u.first_name, u.last_name, u.email, u.role, u.state
        FROM team_members tm
        INNER JOIN users u ON tm.user_id = u.id
        WHERE tm.team_id = %s
        ORDER BY tm.joined_at DESC
    """
    
    rows = execute_query(query, (team_id,), fetch_all=True)
    
    if not rows:
        return []
    
    return [_serialize_team_member(row) for row in rows]


def add_team_member(team_id: int, user_id: int, requester_role: int, requester_id: int) -> Dict:
    """Agrega un usuario a un equipo."""
    # Verificar que el equipo existe
    team = execute_query(
        "SELECT id, supervisor_id FROM teams WHERE id = %s",
        (team_id,),
        fetch_one=True
    )
    
    if not team:
        raise ValueError("Team not found")
    
    # Verificar permisos: Admin o supervisor del equipo
    if requester_role != 0 and team['supervisor_id'] != requester_id:
        raise ValueError("You don't have permission to add members to this team")
    
    # Verificar que el usuario existe y está activo
    user = execute_query(
        "SELECT id FROM users WHERE id = %s AND state = TRUE",
        (user_id,),
        fetch_one=True
    )
    
    if not user:
        raise ValueError("User not found or inactive")
    
    # Verificar que no es un miembro existente
    existing = execute_query(
        "SELECT id FROM team_members WHERE team_id = %s AND user_id = %s",
        (team_id, user_id),
        fetch_one=True
    )
    
    if existing:
        raise ValueError("User is already a member of this team")
    
    # Agregar el miembro
    result = execute_query(
        """
        INSERT INTO team_members (team_id, user_id)
        VALUES (%s, %s)
        RETURNING id, team_id, user_id, joined_at
        """,
        (team_id, user_id),
        fetch_one=True
    )
    
    if not result:
        raise Exception("Failed to add team member")
    
    logger.info(f"User {user_id} added to team {team_id}")
    return _serialize_team_member(result)


def remove_team_member(team_id: int, user_id: int, requester_role: int, requester_id: int) -> bool:
    """Remueve un usuario de un equipo."""
    # Verificar que el equipo existe
    team = execute_query(
        "SELECT id, supervisor_id FROM teams WHERE id = %s",
        (team_id,),
        fetch_one=True
    )
    
    if not team:
        raise ValueError("Team not found")
    
    # Verificar permisos: Admin o supervisor del equipo
    if requester_role != 0 and team['supervisor_id'] != requester_id:
        raise ValueError("You don't have permission to remove members from this team")
    
    # No permitir remover al supervisor
    if user_id == team['supervisor_id']:
        raise ValueError("Cannot remove the supervisor from the team")
    
    # Remover el miembro
    result = execute_query(
        "DELETE FROM team_members WHERE team_id = %s AND user_id = %s RETURNING id",
        (team_id, user_id),
        fetch_one=True
    )
    
    if not result:
        raise ValueError("User is not a member of this team")
    
    logger.info(f"User {user_id} removed from team {team_id}")
    return True


def get_available_supervisors() -> List[Dict]:
    """Obtiene la lista de usuarios que pueden ser supervisores (role 0 o 1)."""
    query = """
        SELECT id, first_name, last_name, email, role
        FROM users
        WHERE (role = 0 OR role = 1) AND state = TRUE
        ORDER BY first_name, last_name
    """
    
    rows = execute_query(query, fetch_all=True)
    
    if not rows:
        return []
    
    return [dict(row) for row in rows]


def get_available_parent_teams(exclude_team_id: Optional[int] = None) -> List[Dict]:
    """Obtiene la lista de equipos que pueden ser padres."""
    query = """
        SELECT id, name, parent_team_id
        FROM teams
        WHERE status = TRUE
    """
    
    params = []
    if exclude_team_id:
        query += " AND id != %s"
        params.append(exclude_team_id)
    
    query += " ORDER BY name"
    
    rows = execute_query(query, tuple(params) if params else None, fetch_all=True)
    
    if not rows:
        return []
    
    return [dict(row) for row in rows]


def get_available_members_for_team() -> List[Dict]:
    """Obtiene la lista de usuarios activos que pueden ser miembros de un equipo."""
    query = """
        SELECT id, first_name, last_name, email, role
        FROM users
        WHERE state = TRUE
        ORDER BY first_name, last_name
    """
    
    rows = execute_query(query, fetch_all=True)
    
    if not rows:
        return []
    
    return [dict(row) for row in rows]


def get_team_supervisors(team_id: int) -> List[Dict]:
    """Obtiene la lista de supervisores de un equipo."""
    query = """
        SELECT tm.user_id, u.first_name, u.last_name, u.email
        FROM team_members tm
        INNER JOIN users u ON tm.user_id = u.id
        WHERE tm.team_id = %s AND tm.is_supervisor = TRUE
        ORDER BY u.first_name, u.last_name
    """
    
    rows = execute_query(query, (team_id,), fetch_all=True)
    
    if not rows:
        return []
    
    return [dict(row) for row in rows]


def set_team_supervisors(team_id: int, supervisor_ids: List[int]) -> bool:
    """Establece los supervisores de un equipo."""
    if not supervisor_ids or len(supervisor_ids) == 0:
        raise ValueError("At least one supervisor is required")
    
    # Verificar que todos los supervisores existen y son válidos
    for supervisor_id in supervisor_ids:
        supervisor = execute_query(
            "SELECT id FROM users WHERE id = %s AND (role = 0 OR role = 1) AND state = TRUE",
            (supervisor_id,),
            fetch_one=True
        )
        if not supervisor:
            raise ValueError(f"Invalid supervisor ID: {supervisor_id}")
    
    # Primero, remover el flag is_supervisor de todos los miembros actuales
    execute_query(
        "UPDATE team_members SET is_supervisor = FALSE WHERE team_id = %s",
        (team_id,)
    )
    
    # Agregar o actualizar cada supervisor
    for supervisor_id in supervisor_ids:
        # Verificar si ya es miembro
        existing_member = execute_query(
            "SELECT id FROM team_members WHERE team_id = %s AND user_id = %s",
            (team_id, supervisor_id),
            fetch_one=True
        )
        
        if existing_member:
            # Ya es miembro, solo actualizar el flag
            execute_query(
                "UPDATE team_members SET is_supervisor = TRUE WHERE team_id = %s AND user_id = %s",
                (team_id, supervisor_id)
            )
        else:
            # No es miembro, agregarlo con el flag
            execute_query(
                "INSERT INTO team_members (team_id, user_id, is_supervisor) VALUES (%s, %s, TRUE)",
                (team_id, supervisor_id)
            )
    
    logger.info(f"Supervisors updated for team {team_id}: {supervisor_ids}")
    return True


def list_teams_with_supervisors(requester_role: int, requester_id: int, include_inactive: bool = False, only_inactive: bool = False) -> List[Dict]:
    """
    Obtiene la lista de equipos con el supervisor asignado en teams.supervisor_id (fk_teams_supervisor).
    El supervisor mostrado es el definido en la tabla teams, no los usuarios con role=1.
    """
    base_query = """
        SELECT t.id, t.name, t.description, t.parent_team_id, t.supervisor_id, t.created_at, t.status,
               pt.name as parent_team_name,
               sup.first_name as first_name,
               sup.last_name as last_name,
               sup.email as email
        FROM teams t
        LEFT JOIN teams pt ON t.parent_team_id = pt.id
        LEFT JOIN users sup ON t.supervisor_id = sup.id
    """
    
    if requester_role == 0:
        # Admin ve todos los equipos
        query = base_query
        where_clauses = []
        params = []
        
        if only_inactive:
            where_clauses.append("t.status = FALSE")
        elif not include_inactive:
            where_clauses.append("t.status = TRUE")
        
        if where_clauses:
            query += " WHERE " + " AND ".join(where_clauses)
        
        query += " ORDER BY t.created_at DESC"
        
        rows = execute_query(query, tuple(params) if params else None, fetch_all=True)
    else:
        # Supervisores y usuarios ven equipos donde son miembros
        query = base_query + """
            INNER JOIN team_members tm_check ON t.id = tm_check.team_id
            WHERE tm_check.user_id = %s
        """
        params = [requester_id]
        
        if only_inactive:
            query += " AND t.status = FALSE"
        elif not include_inactive:
            query += " AND t.status = TRUE"
        
        query += " ORDER BY t.created_at DESC"
        
        rows = execute_query(query, tuple(params), fetch_all=True)
    
    if not rows:
        return []
    
    # Serializar y agregar supervisor_names como array para compatibilidad con frontend
    result = []
    for row in rows:
        team = _serialize_team(row)
        # Agregar supervisor_names como array con el supervisor de teams.supervisor_id
        if row.get('first_name') and row.get('last_name'):
            team['supervisor_names'] = [f"{row['first_name']} {row['last_name']}"]
        else:
            team['supervisor_names'] = []
        result.append(team)
    
    return result


def get_user_team_ids(user_id: int) -> List[int]:
    """
    Obtiene los IDs de todos los equipos de los que un usuario es miembro.
    """
    if not user_id:
        return []
    
    query = """
        SELECT DISTINCT team_id
        FROM team_members
        WHERE user_id = %s
        ORDER BY team_id
    """
    
    rows = execute_query(query, (user_id,), fetch_all=True)
    
    if not rows:
        return []
    
    return [row['team_id'] for row in rows]


def get_team_ids_by_supervisor(user_id: int) -> List[int]:
    """
    Obtiene los IDs de todos los equipos donde el usuario es supervisor.
    Usa UNICAMENTE el campo teams.supervisor_id (fk_teams_supervisor).
    """
    if not user_id:
        return []
    
    # Buscar equipos donde el usuario es supervisor_id (fk_teams_supervisor)
    query = """
        SELECT t.id
        FROM teams t
        WHERE t.status = TRUE AND t.supervisor_id = %s
        ORDER BY t.id
    """
    
    rows = execute_query(query, (user_id,), fetch_all=True)
    
    if not rows:
        return []
    
    return [row['id'] for row in rows]


def get_all_descendant_team_ids(team_id: int) -> List[int]:
    """
    Obtiene recursivamente todos los IDs de equipos descendientes (hijos, nietos, etc.)
    de un equipo dado.
    
    Args:
        team_id: ID del equipo padre
        
    Returns:
        Lista de IDs de todos los equipos descendientes (incluyendo el equipo original)
    """
    try:
        # Usar WITH RECURSIVE para obtener toda la jerarquía descendente
        query = """
            WITH RECURSIVE team_hierarchy AS (
                -- Caso base: el equipo inicial
                SELECT id, parent_team_id
                FROM teams
                WHERE id = %s AND status = TRUE
                
                UNION ALL
                
                -- Caso recursivo: equipos hijos
                SELECT t.id, t.parent_team_id
                FROM teams t
                INNER JOIN team_hierarchy th ON t.parent_team_id = th.id
                WHERE t.status = TRUE
            )
            SELECT id FROM team_hierarchy
            ORDER BY id
        """
        results = execute_query(query, (team_id,), fetch_all=True)
        
        if not results:
            return []
        
        return [row['id'] for row in results]
        
    except Exception as exc:
        logger.error(f"Error al obtener equipos descendientes de {team_id}: {exc}")
        return []


def get_all_supervised_team_ids_with_descendants(user_id: int) -> List[int]:
    """
    Obtiene todos los IDs de equipos supervisados por un usuario,
    incluyendo todos sus equipos descendientes (herencia hacia abajo).
    
    Esta función implementa la lógica jerárquica donde un supervisor
    de equipo padre tiene acceso a todas las grabaciones de equipos hijos.
    
    Args:
        user_id: ID del usuario supervisor
        
    Returns:
        Lista de IDs de equipos (supervisados directamente + todos sus descendientes)
    """
    try:
        # Obtener equipos directamente supervisados
        supervised_teams = get_team_ids_by_supervisor(user_id)
        
        if not supervised_teams:
            return []
        
        # Obtener todos los descendientes de cada equipo supervisado
        all_team_ids = set()
        for team_id in supervised_teams:
            descendants = get_all_descendant_team_ids(team_id)
            all_team_ids.update(descendants)
        
        return sorted(list(all_team_ids))
        
    except Exception as exc:
        logger.error(f"Error al obtener equipos con descendientes para supervisor {user_id}: {exc}")
        return []


def get_parent_team_ids(team_id: int) -> List[int]:
    """
    Obtiene recursivamente todos los IDs de equipos padres/ancestros de un equipo.
    
    Args:
        team_id: ID del equipo hijo
        
    Returns:
        Lista de IDs de todos los equipos padres (sin incluir el equipo original)
    """
    try:
        query = """
            WITH RECURSIVE team_ancestors AS (
                -- Caso base: el equipo inicial
                SELECT id, parent_team_id
                FROM teams
                WHERE id = %s
                
                UNION ALL
                
                -- Caso recursivo: equipos padres
                SELECT t.id, t.parent_team_id
                FROM teams t
                INNER JOIN team_ancestors ta ON t.id = ta.parent_team_id
                WHERE t.status = TRUE
            )
            SELECT id FROM team_ancestors
            WHERE id != %s
            ORDER BY id
        """
        results = execute_query(query, (team_id, team_id), fetch_all=True)
        
        if not results:
            return []
        
        return [row['id'] for row in results]
        
    except Exception as exc:
        logger.error(f"Error al obtener equipos padres de {team_id}: {exc}")
        return []