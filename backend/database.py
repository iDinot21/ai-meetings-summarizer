"""
Modulo para manejar la conexion con la base de datos Supabase
Implementa connection pooling para mejor rendimiento

Usa configuracion centralizada desde config.py
"""

import psycopg2
from psycopg2 import pool
from psycopg2.pool import PoolError
from psycopg2.extras import RealDictCursor
import os
import sys
import logging
import atexit

# Agregar path para importar config desde raiz
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from config import config

logger = logging.getLogger(__name__)

# Pool de conexiones global
db_pool = None


def init_pool(minconn=None, maxconn=None):
    """
    Inicializa el pool de conexiones a la base de datos
    
    Args:
        minconn (int): Numero minimo de conexiones en el pool (default: config.DB_POOL_MIN_CONN)
        maxconn (int): Numero maximo de conexiones en el pool (default: config.DB_POOL_MAX_CONN)
    
    Returns:
        bool: True si se inicializo correctamente, False en caso contrario
    """
    global db_pool
    
    # Usar valores de config si no se especifican
    minconn = minconn if minconn is not None else config.DB_POOL_MIN_CONN
    maxconn = maxconn if maxconn is not None else config.DB_POOL_MAX_CONN
    
    try:
        database_url = config.DATABASE_URL
        
        if not database_url:
            logger.error("DATABASE_URL no esta configurada. Verifica el archivo .env")
            return False
        
        db_pool = pool.ThreadedConnectionPool(
            minconn=minconn,
            maxconn=maxconn,
            dsn=database_url
        )
        
        logger.info(f"Pool de conexiones inicializado (min={minconn}, max={maxconn})")
        return True
        
    except Exception as e:
        logger.error(f"Error al inicializar el pool de conexiones: {e}")
        return False


def close_pool():
    """
    Cierra el pool de conexiones
    """
    global db_pool
    
    if db_pool is not None:
        try:
            db_pool.closeall()
            logger.info("Pool de conexiones cerrado")
        except Exception as e:
            logger.error(f"Error al cerrar el pool de conexiones: {e}")
        finally:
            db_pool = None


# Registrar cierre del pool al terminar la aplicacion
atexit.register(close_pool)


def get_db_connection():
    """
    Obtiene una conexion del pool de conexiones.
    Si el pool no esta inicializado, lo inicializa automaticamente.
    
    Returns:
        connection: Objeto de conexion psycopg2 o None si falla
    """
    global db_pool
    
    try:
        # Inicializar pool si no existe
        if db_pool is None:
            if not init_pool():
                return None
        
        # Obtener conexion del pool
        connection = db_pool.getconn()
        
        # Configurar cursor factory para esta conexion
        connection.cursor_factory = RealDictCursor
        
        return connection
        
    except Exception as e:
        logger.error(f"Error al obtener conexion del pool: {e}")
        return None


def return_connection(connection):
    """
    Devuelve una conexion al pool
    
    Args:
        connection: Conexion a devolver al pool
    """
    global db_pool
    
    if db_pool is not None and connection is not None:
        try:
            db_pool.putconn(connection)
        except PoolError as e:
            # Esto ocurre cuando la conexión no pertenece al pool actual
            # (ej. recarga en caliente que re-inicializa el pool).
            logger.warning(f"Conexion fuera de pool activo, se cierra: {e}")
            try:
                connection.close()
            except Exception:
                pass
        except Exception as e:
            logger.error(f"Error al devolver conexion al pool: {e}")


def test_connection():
    """
    Prueba la conexion a la base de datos
    
    Returns:
        bool: True si la conexion es exitosa, False en caso contrario
    """
    connection = None
    
    try:
        connection = get_db_connection()
        
        if connection is None:
            return False
        
        cursor = connection.cursor()
        cursor.execute("SELECT NOW();")
        result = cursor.fetchone()
        
        cursor.close()
        
        logger.info(f"Conexion exitosa. Hora del servidor: {result['now']}")
        return True
        
    except Exception as e:
        logger.error(f"Error al probar la conexion: {e}")
        return False
        
    finally:
        if connection:
            return_connection(connection)


def execute_query(query, params=None, fetch_one=False, fetch_all=False):
    """
    Ejecuta una consulta SQL en la base de datos
    
    Args:
        query (str): Consulta SQL a ejecutar
        params (tuple): Parametros para la consulta
        fetch_one (bool): Si True, retorna un solo resultado
        fetch_all (bool): Si True, retorna todos los resultados
    
    Returns:
        result: Resultado de la consulta o None si falla
    """
    connection = None
    cursor = None
    
    try:
        connection = get_db_connection()
        
        if connection is None:
            return None
        
        cursor = connection.cursor()
        if params is None:
            cursor.execute(query)
        else:
            cursor.execute(query, params)
        
        # Determinar si la query modifica datos (INSERT, UPDATE, DELETE)
        query_upper = query.strip().upper()
        is_modification = any(query_upper.startswith(cmd) for cmd in ['INSERT', 'UPDATE', 'DELETE'])
        
        if fetch_one:
            result = cursor.fetchone()
            # Hacer commit si es una query de modificacion (ej: INSERT ... RETURNING)
            if is_modification:
                connection.commit()
        elif fetch_all:
            result = cursor.fetchall()
            # Hacer commit si es una query de modificacion
            if is_modification:
                connection.commit()
        else:
            connection.commit()
            result = cursor.rowcount
        
        return result
        
    except Exception as e:
        logger.error(f"Error al ejecutar consulta: {e}")
        if connection:
            connection.rollback()
        return None
        
    finally:
        if cursor:
            cursor.close()
        if connection:
            return_connection(connection)
