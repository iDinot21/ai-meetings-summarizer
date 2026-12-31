"""
Servicio de agentes personalizados para generación de resúmenes con IA
Soporta: OpenAI
"""

import logging
import os
from database import execute_query

# Servicio de proveedor (OpenAI)
from .openai_service import generate_with_openai

logger = logging.getLogger(__name__)

SYSTEM_PROMPT_PATH = os.path.join(os.path.dirname(__file__), "SystemPrompt.xml")
_SYSTEM_PROMPT_CACHE = None


def _get_system_prompt():
    """
    Lee y cachea el prompt principal desde SystemPrompt.xml
    
    Returns:
        str: Contenido del prompt del sistema
    
    Raises:
        FileNotFoundError: Si el archivo XML no existe
    """
    global _SYSTEM_PROMPT_CACHE

    if _SYSTEM_PROMPT_CACHE is None:
        with open(SYSTEM_PROMPT_PATH, "r", encoding="utf-8") as prompt_file:
            _SYSTEM_PROMPT_CACHE = prompt_file.read().strip()
        logger.info("SystemPrompt.xml cargado correctamente para agentes")

    return _SYSTEM_PROMPT_CACHE

def generate_with_agent(agent_config, transcription, openai_api_key=None):
    """
    Genera resumen usando un agente personalizado
    
    Args:
        agent_config (dict): Configuración del agente (de la base de datos)
        transcription (str): Texto de la transcripción
        openai_api_key (str): API key de OpenAI (opcional)
        
    Returns:
        str: Resumen generado por el agente
    """
    try:
        # Provider se mantiene en la BD por compatibilidad, pero el motor es OpenAI.
        # El prompt_template aquí son las "Reglas del Usuario"
        user_rules = (agent_config.get('prompt_template', '')).strip()
        model_name = agent_config.get('model_name')
        if not user_rules:
            user_rules = "<rule>No se proporcionaron instrucciones personalizadas.</rule>"

        system_prompt = _get_system_prompt()

        # Construir el Prompt Estructurado en XML (solo para la sección del usuario)
        user_prompt = f"""
<user_rules>
{user_rules}
</user_rules>

<transcription>
{transcription}
</transcription>
""".strip()
        
        return generate_with_openai(
            prompt=user_prompt,
            system_prompt=system_prompt,
            model_name=model_name,
            api_key=openai_api_key,
        )
    
    except Exception as e:
        logger.error(f"Error generando con agente: {str(e)}")
        return f"Error: {str(e)}"


# CRUD de Agentes en Base de Datos
def create_agent(user_id, name, description, provider, prompt_template, 
                model_name=None):
    """
    Crea un nuevo agente personalizado
    
    Args:
        user_id (int): ID del usuario propietario
        name (str): Nombre del agente
        description (str): Descripción del agente
        provider (str): Proveedor de IA ('openai')
        prompt_template (str): Reglas personalizadas del usuario (texto/Markdown)
        model_name (str): Nombre del modelo específico (opcional)
        
    Returns:
        dict: Agente creado o None si falla
    """
    try:
        # Validar proveedor (OpenAI único)
        if str(provider).lower() != 'openai':
            logger.error(f"Proveedor inválido: {provider}")
            return None
        if not prompt_template.strip():
            logger.warning("El template está vacío")
        
        # Primero insertar el agente
        insert_query = """
            INSERT INTO agents (user_id, name, description, provider, prompt_template, 
                              model_name)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
        """
        
        result = execute_query(
            insert_query,
            (user_id, name, description, provider.lower(), prompt_template, model_name),
            fetch_one=True
        )
        
        if not result:
            return None
        
        agent_id = result['id']
        
        # Luego obtener el agente completo con información del usuario
        select_query = """
            SELECT a.id, a.user_id, a.name, a.description, a.provider, a.prompt_template,
                   a.model_name, a.is_active, a.created_at, a.updated_at,
                   u.first_name, u.last_name, u.email
            FROM agents a
            LEFT JOIN users u ON u.id = a.user_id
            WHERE a.id = %s
        """
        
        agent = execute_query(select_query, (agent_id,), fetch_one=True)
        
        if agent:
            logger.info(f"Agente creado: {name} (ID: {agent['id']})")
            return dict(agent)
        else:
            return None
    
    except Exception as e:
        logger.error(f"Error al crear agente: {str(e)}")
        return None


def get_agent_by_id(agent_id, user_id=None):
    """
    Obtiene un agente por su ID
    
    Args:
        agent_id (int): ID del agente
        user_id (int): ID del usuario (opcional, para verificar propiedad)
        
    Returns:
        dict: Agente o None si no existe
    """
    try:
        if user_id:
            query = """
                SELECT a.id, a.user_id, a.name, a.description, a.provider, a.prompt_template,
                       a.model_name, a.is_active, a.created_at, a.updated_at,
                       u.first_name, u.last_name, u.email
                FROM agents a
                LEFT JOIN users u ON u.id = a.user_id
                WHERE a.id = %s AND a.user_id = %s
            """
            agent = execute_query(query, (agent_id, user_id), fetch_one=True)
        else:
            query = """
                SELECT a.id, a.user_id, a.name, a.description, a.provider, a.prompt_template,
                       a.model_name, a.is_active, a.created_at, a.updated_at,
                       u.first_name, u.last_name, u.email
                FROM agents a
                LEFT JOIN users u ON u.id = a.user_id
                WHERE a.id = %s
            """
            agent = execute_query(query, (agent_id,), fetch_one=True)
        
        if agent:
            return dict(agent)
        else:
            return None
    
    except Exception as e:
        logger.error(f"Error al obtener agente: {str(e)}")
        return None


def get_agents_by_user(user_id, only_active=True):
    """
    Obtiene agentes filtrados por usuario.
    
    Args:
        user_id (int|None): ID del usuario o None para obtener todos.
        only_active (bool): Si True, solo devuelve agentes activos.
        
    Returns:
        list: Lista de agentes
    """
    try:
        base_query = """
            SELECT a.id, a.user_id, a.name, a.description, a.provider, a.prompt_template,
                   a.model_name, a.is_active, a.created_at, a.updated_at,
                   u.first_name, u.last_name, u.email
            FROM agents a
            LEFT JOIN users u ON u.id = a.user_id
        """
        conditions = []
        params = []
        
        if user_id is not None:
            conditions.append("a.user_id = %s")
            params.append(user_id)
        
        if only_active:
            conditions.append("a.is_active = TRUE")
        
        if conditions:
            base_query += " WHERE " + " AND ".join(conditions)
        
        base_query += " ORDER BY a.created_at DESC"
        
        agents = execute_query(
            base_query,
            tuple(params) if params else None,
            fetch_all=True
        )
        
        if agents:
            return [dict(agent) for agent in agents]
        return []
    
    except Exception as e:
        logger.error(f"Error al obtener agentes del usuario: {str(e)}")
        return []


def get_agents_by_owner_role(owner_role, only_active=True):
    """
    Obtiene agentes filtrados por el rol del propietario.
    
    Args:
        owner_role (int): Rol del propietario (0=Admin, etc.)
        only_active (bool): Si True, solo devuelve agentes activos.
    
    Returns:
        list: Lista de agentes
    """
    try:
        query = """
            SELECT a.id, a.user_id, a.name, a.description, a.provider,
                   a.prompt_template, a.model_name, a.is_active,
                   a.created_at, a.updated_at,
                   u.first_name, u.last_name, u.email
            FROM agents a
            JOIN users u ON u.id = a.user_id
            WHERE u.role = %s
        """
        params = [owner_role]
        
        if only_active:
            query += " AND a.is_active = TRUE"
        
        query += " ORDER BY a.created_at DESC"
        
        agents = execute_query(query, tuple(params), fetch_all=True)
        
        if agents:
            return [dict(agent) for agent in agents]
        return []
    
    except Exception as e:
        logger.error(f"Error al obtener agentes por rol {owner_role}: {str(e)}")
        return []


def update_agent(agent_id, user_id, **kwargs):
    """
    Actualiza un agente existente
    
    Args:
        agent_id (int): ID del agente
        user_id (int): ID del usuario (para verificar propiedad)
        **kwargs: Campos a actualizar (name, description, prompt_template, etc.)
        
    Returns:
        dict: Agente actualizado o None si falla
    """
    try:
        # Verificar que el agente pertenece al usuario
        agent = get_agent_by_id(agent_id, user_id)
        if not agent:
            logger.error(f"Agente {agent_id} no encontrado o no pertenece al usuario {user_id}")
            return None
        
        # Construir query dinámica
        allowed_fields = ['name', 'description', 'provider', 'prompt_template', 
                         'model_name', 'is_active']
        
        updates = []
        values = []
        
        for field, value in kwargs.items():
            if field in allowed_fields:
                updates.append(f"{field} = %s")
                values.append(value)
        
        if not updates:
            logger.warning("No hay campos para actualizar")
            return agent
        
        values.extend([agent_id, user_id])
        
        update_query = f"""
            UPDATE agents
            SET {', '.join(updates)}
            WHERE id = %s AND user_id = %s
            RETURNING id
        """
        
        result = execute_query(update_query, tuple(values), fetch_one=True)
        
        if not result:
            return None
        
        # Obtener el agente actualizado con información del usuario
        select_query = """
            SELECT a.id, a.user_id, a.name, a.description, a.provider, a.prompt_template,
                   a.model_name, a.is_active, a.created_at, a.updated_at,
                   u.first_name, u.last_name, u.email
            FROM agents a
            LEFT JOIN users u ON u.id = a.user_id
            WHERE a.id = %s
        """
        
        updated_agent = execute_query(select_query, (agent_id,), fetch_one=True)
        
        if updated_agent:
            logger.info(f"Agente actualizado: {agent_id}")
            return dict(updated_agent)
        else:
            return None
    
    except Exception as e:
        logger.error(f"Error al actualizar agente: {str(e)}")
        return None


def delete_agent(agent_id, user_id):
    """
    Elimina un agente (soft delete - marca como inactivo)
    
    Args:
        agent_id (int): ID del agente
        user_id (int): ID del usuario (para verificar propiedad)
        
    Returns:
        bool: True si se eliminó correctamente, False si no
    """
    try:
        query = """
            UPDATE agents
            SET is_active = FALSE
            WHERE id = %s AND user_id = %s
        """
        
        rows_affected = execute_query(query, (agent_id, user_id))
        
        if rows_affected and rows_affected > 0:
            logger.info(f"Agente eliminado: {agent_id}")
            return True
        else:
            logger.error(f"No se pudo eliminar agente {agent_id}")
            return False
    
    except Exception as e:
        logger.error(f"Error al eliminar agente: {str(e)}")
        return False


def hard_delete_agent(agent_id, user_id):
    """
    Elimina permanentemente un agente de la base de datos
    
    Args:
        agent_id (int): ID del agente
        user_id (int): ID del usuario (para verificar propiedad)
        
    Returns:
        bool: True si se eliminó correctamente, False si no
    """
    try:
        query = """
            DELETE FROM agents
            WHERE id = %s AND user_id = %s
        """
        
        rows_affected = execute_query(query, (agent_id, user_id))
        
        if rows_affected and rows_affected > 0:
            logger.info(f"Agente eliminado permanentemente: {agent_id}")
            return True
        else:
            logger.error(f"No se pudo eliminar agente {agent_id}")
            return False
    
    except Exception as e:
        logger.error(f"Error al eliminar agente permanentemente: {str(e)}")
        return False