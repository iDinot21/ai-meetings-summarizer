#!/usr/bin/env python
"""
Worker de RQ para procesamiento de tareas en segundo plano.

Este script inicia un worker de RQ que escucha las colas configuradas
y ejecuta las tareas pendientes.

Uso:
    # Desarrollo (una instancia)
    python worker.py
    
    # Produccion (con opciones)
    python worker.py --queues critical,high,default,low --workers 2
    
    # Con supervisor/systemd (recomendado para produccion)
    # Ver documentacion para configuracion de servicio

Requisitos:
    - Redis debe estar corriendo y accesible via REDIS_URL
    - Las dependencias del proyecto deben estar instaladas
"""

import argparse
import logging
import os
import sys

# Asegurar que el directorio del proyecto este en el path
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Importar configuracion
from config import config

# Configurar logging
log_level = getattr(logging, config.LOG_LEVEL, logging.INFO)
logging.basicConfig(
    level=log_level,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def check_redis_connection():
    """Verifica la conexion a Redis antes de iniciar el worker."""
    try:
        from redis import Redis
        
        conn = Redis.from_url(
            config.REDIS_URL,
            socket_connect_timeout=5,
            socket_timeout=5,
        )
        conn.ping()
        logger.info(f"Conexion a Redis exitosa: {config.REDIS_URL.split('@')[-1] if '@' in config.REDIS_URL else config.REDIS_URL}")
        return conn
    except Exception as e:
        logger.error(f"No se puede conectar a Redis: {e}")
        logger.error("Verifica que REDIS_URL este configurado correctamente en .env")
        return None


def start_worker(queues: list, burst: bool = False, name: str = None):
    """
    Inicia un worker de RQ.
    
    Args:
        queues: Lista de colas a escuchar (en orden de prioridad)
        burst: Si True, procesa los jobs pendientes y termina
        name: Nombre del worker (opcional)
    """
    try:
        from rq import Worker, Queue, Connection
        from redis import Redis
        
        conn = check_redis_connection()
        if not conn:
            sys.exit(1)
        
        # Crear colas
        queue_objects = [Queue(name, connection=conn) for name in queues]
        
        logger.info(f"Iniciando worker para colas: {queues}")
        logger.info(f"Modo burst: {burst}")
        
        # Iniciar worker
        worker = Worker(
            queue_objects,
            connection=conn,
            name=name,
            default_worker_ttl=420,  # 7 minutos
            job_monitoring_interval=5,
        )
        
        worker.work(burst=burst, with_scheduler=False)
        
    except ImportError as e:
        logger.error(f"RQ no esta instalado: {e}")
        logger.error("Instalar con: pip install rq redis")
        sys.exit(1)
    except KeyboardInterrupt:
        logger.info("Worker interrumpido por el usuario")
    except Exception as e:
        logger.error(f"Error en worker: {e}", exc_info=True)
        sys.exit(1)


def start_scheduler():
    """
    Inicia el scheduler de RQ para tareas programadas.
    
    El scheduler permite ejecutar tareas en horarios especificos
    o con intervalos regulares (ej: limpieza diaria de archivos).
    """
    try:
        from rq_scheduler import Scheduler
        from redis import Redis
        
        conn = check_redis_connection()
        if not conn:
            sys.exit(1)
        
        logger.info("Iniciando RQ Scheduler...")
        
        scheduler = Scheduler(connection=conn)
        scheduler.run()
        
    except ImportError:
        logger.error("rq-scheduler no esta instalado")
        logger.error("Instalar con: pip install rq-scheduler")
        sys.exit(1)
    except KeyboardInterrupt:
        logger.info("Scheduler interrumpido por el usuario")
    except Exception as e:
        logger.error(f"Error en scheduler: {e}", exc_info=True)
        sys.exit(1)


def show_status():
    """Muestra el estado de las colas y workers."""
    try:
        from rq import Queue, Worker
        from redis import Redis
        
        conn = check_redis_connection()
        if not conn:
            sys.exit(1)
        
        print("\n" + "=" * 60)
        print("  Estado de RQ - Audio Summarizer")
        print("=" * 60)
        
        # Mostrar colas
        print("\nColas:")
        print("-" * 40)
        for queue_name in config.RQ_QUEUES:
            queue = Queue(queue_name, connection=conn)
            print(f"  {queue_name:15} | Jobs: {queue.count:5} | Failed: {queue.failed_job_registry.count}")
        
        # Mostrar workers
        print("\nWorkers:")
        print("-" * 40)
        workers = Worker.all(connection=conn)
        if workers:
            for w in workers:
                status = "busy" if w.get_state() == "busy" else "idle"
                current_job = w.get_current_job()
                job_info = f" -> {current_job.func_name}" if current_job else ""
                print(f"  {w.name:20} | {status:5}{job_info}")
        else:
            print("  No hay workers activos")
        
        print("\n" + "=" * 60 + "\n")
        
    except ImportError:
        logger.error("RQ no esta instalado")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Error obteniendo estado: {e}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Worker de RQ para Audio Summarizer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python worker.py                    # Worker con colas por defecto
  python worker.py -q high,default    # Solo colas high y default
  python worker.py --burst            # Procesar y salir
  python worker.py --status           # Ver estado de colas
  python worker.py --scheduler        # Iniciar scheduler
        """
    )
    
    parser.add_argument(
        "-q", "--queues",
        type=str,
        default=",".join(config.RQ_QUEUES),
        help=f"Colas a escuchar separadas por coma (default: {','.join(config.RQ_QUEUES)})"
    )
    
    parser.add_argument(
        "-n", "--name",
        type=str,
        default=None,
        help="Nombre del worker (default: auto-generado)"
    )
    
    parser.add_argument(
        "--burst",
        action="store_true",
        help="Modo burst: procesar jobs pendientes y terminar"
    )
    
    parser.add_argument(
        "--status",
        action="store_true",
        help="Mostrar estado de colas y workers"
    )
    
    parser.add_argument(
        "--scheduler",
        action="store_true",
        help="Iniciar el scheduler en lugar de un worker"
    )
    
    args = parser.parse_args()
    
    # Mostrar banner
    print("""
    ╔═══════════════════════════════════════════════════════════╗
    ║           Audio Summarizer - RQ Worker                    ║
    ╚═══════════════════════════════════════════════════════════╝
    """)
    
    if args.status:
        show_status()
        return
    
    if args.scheduler:
        start_scheduler()
        return
    
    # Parsear colas
    queues = [q.strip() for q in args.queues.split(",") if q.strip()]
    
    if not queues:
        logger.error("No se especificaron colas")
        sys.exit(1)
    
    # Iniciar worker
    start_worker(queues=queues, burst=args.burst, name=args.name)


if __name__ == "__main__":
    main()

