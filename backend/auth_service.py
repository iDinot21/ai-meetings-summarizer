"""
Servicio de autenticacion de usuarios con Supabase
Usa bcrypt para hash seguro de contrasenas
"""

import hashlib
import logging
import bcrypt
from database import execute_query

logger = logging.getLogger(__name__)


def hash_password(password):
    """
    Genera un hash bcrypt seguro de la contrasena.
    
    Args:
        password (str): Contrasena en texto plano
        
    Returns:
        str: Hash bcrypt de la contrasena
    """
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def verify_password(password, hashed_password):
    """
    Verifica si una contrasena coincide con su hash.
    Soporta bcrypt (nuevo) y SHA-256 (legacy para migracion).
    
    Args:
        password (str): Contrasena en texto plano
        hashed_password (str): Hash almacenado
        
    Returns:
        tuple: (es_valido: bool, necesita_actualizacion: bool)
    """
    # Intentar verificar con bcrypt primero (formato: $2b$...)
    if hashed_password.startswith('$2'):
        try:
            is_valid = bcrypt.checkpw(password.encode('utf-8'), hashed_password.encode('utf-8'))
            return (is_valid, False)  # No necesita actualizacion
        except Exception:
            return (False, False)
    
    # Fallback a SHA-256 (legacy) - 64 caracteres hex
    if len(hashed_password) == 64:
        legacy_hash = hashlib.sha256(password.encode()).hexdigest()
        if legacy_hash == hashed_password:
            return (True, True)  # Valido pero necesita actualizacion a bcrypt
    
    return (False, False)


def _upgrade_password_hash(user_id, new_hash):
    """
    Actualiza el hash de contrasena de un usuario a bcrypt.
    Uso interno para migracion de SHA-256 a bcrypt.
    """
    try:
        query = "UPDATE users SET password = %s WHERE id = %s"
        execute_query(query, (new_hash, user_id))
        logger.info(f"Password hash upgraded to bcrypt for user {user_id}")
    except Exception as e:
        logger.error(f"Error upgrading password hash: {e}")

def authenticate_user(email, password):
    """
    Autentica un usuario verificando sus credenciales en la base de datos.
    Soporta bcrypt (nuevo) y SHA-256 (legacy) con migracion automatica.
    
    Args:
        email (str): Email del usuario
        password (str): Contrasena del usuario
        
    Returns:
        dict: Informacion del usuario si la autenticacion es exitosa, None en caso contrario
    """
    try:
        # Normalizar el email a minusculas
        email = email.lower().strip()
        
        # Buscar el usuario en la base de datos (incluir password para verificar)
        query = """
            SELECT id, first_name, last_name, email, role, created_at, state, password
            FROM users
            WHERE LOWER(email) = %s AND state = TRUE
        """
        
        user = execute_query(query, (email,), fetch_one=True)
        
        if not user:
            logger.warning(f"Login attempt for non-existent user")
            return None
        
        # Verificar contrasena (soporta bcrypt y SHA-256 legacy)
        is_valid, needs_upgrade = verify_password(password, user['password'])
        
        if not is_valid:
            logger.warning(f"Invalid password attempt")
            return None
        
        # Si la contrasena era SHA-256, migrar a bcrypt
        if needs_upgrade:
            new_hash = hash_password(password)
            _upgrade_password_hash(user['id'], new_hash)
        
        # Remover password del resultado antes de retornar
        user_dict = dict(user)
        del user_dict['password']
        
        logger.info(f"User authenticated successfully")
        return user_dict
            
    except Exception as e:
        logger.error(f"Error authenticating user: {e}")
        return None

def get_user_by_id(user_id):
    """
    Obtiene la información de un usuario por su ID
    
    Args:
        user_id (int): ID del usuario
        
    Returns:
        dict: Información del usuario o None si no existe
    """
    try:
        query = """
            SELECT id, first_name, last_name, email, role, created_at, state
            FROM users
            WHERE id = %s
        """
        
        user = execute_query(query, (user_id,), fetch_one=True)
        
        if user:
            return dict(user)
        else:
            return None
            
    except Exception as e:
        logger.error(f"Error al obtener usuario: {e}")
        return None

def get_user_by_email(email):
    """
    Obtiene la información de un usuario por su email
    
    Args:
        email (str): Email del usuario
        
    Returns:
        dict: Información del usuario o None si no existe
    """
    try:
        # Normalizar el email a minúsculas
        email = email.lower().strip()
        
        query = """
            SELECT id, first_name, last_name, email, role, created_at, state
            FROM users
            WHERE LOWER(email) = %s
        """
        
        user = execute_query(query, (email,), fetch_one=True)
        
        if user:
            return dict(user)
        else:
            return None
            
    except Exception as e:
        logger.error(f"Error al obtener usuario: {e}")
        return None

def create_user(first_name, last_name, email, password, role=1):
    """
    Crea un nuevo usuario en la base de datos.
    Usa bcrypt para hashear la contrasena de forma segura.
    
    Args:
        first_name (str): Nombre del usuario
        last_name (str): Apellido del usuario
        email (str): Email del usuario
        password (str): Contrasena del usuario
        role (int): Rol del usuario (por defecto 1)
        
    Returns:
        dict: Informacion del usuario creado o None si falla
    """
    try:
        # Normalizar el email a minusculas
        email = email.lower().strip()
        
        # Verificar si el usuario ya existe
        existing_user = get_user_by_email(email)
        if existing_user:
            logger.warning("User creation failed: user already exists")
            return None
        
        # Hashear la contrasena con bcrypt
        password_hash = hash_password(password)
        
        # Insertar el nuevo usuario
        query = """
            INSERT INTO users (first_name, last_name, email, password, role)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, first_name, last_name, email, role, created_at
        """
        
        user = execute_query(
            query,
            (first_name, last_name, email, password_hash, role),
            fetch_one=True
        )
        
        if user:
            logger.info("User created successfully")
            return dict(user)
        else:
            return None
            
    except Exception as e:
        logger.error(f"Error creating user: {e}")
        return None

def change_password(email, current_password, new_password):
    """
    Cambia la contrasena de un usuario
    
    Args:
        email (str): Email del usuario
        current_password (str): Contrasena actual
        new_password (str): Nueva contrasena
        
    Returns:
        bool: True si se cambio correctamente, False en caso contrario
    """
    try:
        # Normalizar el email
        email = email.lower().strip()
        
        # Verificar que la contrasena actual es correcta
        user = authenticate_user(email, current_password)
        if not user:
            logger.warning("Password change failed: invalid current password")
            return False
        
        # Hashear la nueva contrasena con bcrypt
        new_password_hash = hash_password(new_password)
        
        # Actualizar la contrasena
        query = """
            UPDATE users 
            SET password = %s
            WHERE LOWER(email) = %s
        """
        
        rows_affected = execute_query(query, (new_password_hash, email))
        
        if rows_affected and rows_affected > 0:
            logger.info("Password changed successfully")
            return True
        else:
            logger.error("Password change failed: could not update")
            return False
            
    except Exception as e:
        logger.error(f"Error changing password: {e}")
        return False
