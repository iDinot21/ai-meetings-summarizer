"""
Servicio de colas para procesamiento en segundo plano.

Este modulo proporciona una abstraccion sobre RQ (Redis Queue) con:
- Fallback automatico a ThreadPoolExecutor si Redis no esta disponible
- Gestion de colas con prioridades
- Reintentos configurables
- Monitoreo de estado de jobs

Uso:
    from backend.queue_service import enqueue_task, get_job_status
    from backend.tasks import process_audio_task
    
    # Encolar tarea
    job_id = enqueue_task(
        process_audio_task,
        file_id='abc123',
        recording_id=42,
        queue='default'
    )
    
    # Consultar estado
    status = get_job_status(job_id)
"""

from __future__ import annotations

import atexit
import logging
import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Union

# Asegurar path del proyecto
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from config import config

logger = logging.getLogger(__name__)


class JobStatus(str, Enum):
    """Estados posibles de un job."""
    QUEUED = "queued"
    STARTED = "started"
    FINISHED = "finished"
    FAILED = "failed"
    DEFERRED = "deferred"
    CANCELED = "canceled"
    UNKNOWN = "unknown"


@dataclass
class JobInfo:
    """Informacion de un job."""
    id: str
    status: JobStatus
    created_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    result: Any = None
    error: Optional[str] = None
    queue: Optional[str] = None
    func_name: Optional[str] = None
    retries_left: int = 0
    
    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'status': self.status.value,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'ended_at': self.ended_at.isoformat() if self.ended_at else None,
            'result': self.result,
            'error': self.error,
            'queue': self.queue,
            'func_name': self.func_name,
            'retries_left': self.retries_left,
        }


class QueueService:
    """
    Servicio de colas con soporte para RQ y fallback a threads.
    
    Intenta usar Redis/RQ primero. Si no esta disponible y
    RQ_FALLBACK_TO_SYNC esta habilitado, usa ThreadPoolExecutor.
    """
    
    _instance: Optional['QueueService'] = None
    _redis_conn = None
    _rq_available: Optional[bool] = None
    _fallback_executor: Optional[ThreadPoolExecutor] = None
    _fallback_jobs: Dict[str, JobInfo] = {}
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialize()
        return cls._instance
    
    def _initialize(self):
        """Inicializa la conexion a Redis y verifica disponibilidad de RQ."""
        self._check_rq_availability()
        
        if not self._rq_available and config.RQ_FALLBACK_TO_SYNC:
            self._setup_fallback_executor()
        
        # Registrar shutdown
        atexit.register(self._shutdown)
    
    def _check_rq_availability(self) -> bool:
        """Verifica si Redis/RQ esta disponible."""
        if self._rq_available is not None:
            return self._rq_available
        
        try:
            from redis import Redis
            from rq import Queue
            
            self._redis_conn = Redis.from_url(
                config.REDIS_URL,
                decode_responses=False,
                socket_connect_timeout=5,
                socket_timeout=5,
            )
            
            # Verificar conexion
            self._redis_conn.ping()
            
            self._rq_available = True
            logger.info(f"RQ conectado a Redis: {config.REDIS_URL.split('@')[-1] if '@' in config.REDIS_URL else config.REDIS_URL}")
            
        except ImportError:
            logger.warning("RQ no esta instalado. Instalar con: pip install rq redis")
            self._rq_available = False
            
        except Exception as e:
            logger.warning(f"No se pudo conectar a Redis: {e}. Usando fallback.")
            self._rq_available = False
        
        return self._rq_available
    
    def _setup_fallback_executor(self):
        """Configura el ThreadPoolExecutor de fallback."""
        if self._fallback_executor is None:
            self._fallback_executor = ThreadPoolExecutor(
                max_workers=config.BACKGROUND_MAX_WORKERS,
                thread_name_prefix="queue_fallback"
            )
            logger.info(f"Fallback ThreadPoolExecutor iniciado con {config.BACKGROUND_MAX_WORKERS} workers")
    
    def _shutdown(self):
        """Cierra conexiones y executor."""
        if self._fallback_executor:
            self._fallback_executor.shutdown(wait=False)
            self._fallback_executor = None
        
        if self._redis_conn:
            try:
                self._redis_conn.close()
            except Exception:
                pass
            self._redis_conn = None
    
    def _get_queue(self, queue_name: str = None):
        """Obtiene una cola de RQ."""
        if not self._rq_available:
            return None
        
        from rq import Queue
        
        queue_name = queue_name or config.RQ_DEFAULT_QUEUE
        return Queue(
            name=queue_name,
            connection=self._redis_conn,
            default_timeout=config.RQ_JOB_TIMEOUT,
        )
    
    def enqueue(
        self,
        func: Callable,
        *args,
        queue: str = None,
        job_id: str = None,
        timeout: int = None,
        result_ttl: int = None,
        retry: int = None,
        retry_delays: List[int] = None,
        **kwargs
    ) -> Optional[str]:
        """
        Encola una tarea para ejecucion en segundo plano.
        
        Args:
            func: Funcion a ejecutar (debe estar en backend/tasks.py)
            *args: Argumentos posicionales para la funcion
            queue: Nombre de la cola ('critical', 'high', 'default', 'low')
            job_id: ID personalizado para el job (opcional)
            timeout: Timeout en segundos (default: config.RQ_JOB_TIMEOUT)
            result_ttl: Tiempo de vida del resultado (default: config.RQ_RESULT_TTL)
            retry: Numero de reintentos (default: config.RQ_MAX_RETRIES)
            retry_delays: Lista de delays entre reintentos en segundos
            **kwargs: Argumentos con nombre para la funcion
            
        Returns:
            ID del job o None si falla
        """
        job_id = job_id or str(uuid.uuid4())
        queue_name = queue or config.RQ_DEFAULT_QUEUE
        timeout = timeout or config.RQ_JOB_TIMEOUT
        result_ttl = result_ttl or config.RQ_RESULT_TTL
        
        # Intentar RQ primero
        if self._rq_available:
            return self._enqueue_rq(
                func, args, kwargs,
                queue_name=queue_name,
                job_id=job_id,
                timeout=timeout,
                result_ttl=result_ttl,
                retry=retry,
                retry_delays=retry_delays,
            )
        
        # Fallback a ThreadPool
        if config.RQ_FALLBACK_TO_SYNC and self._fallback_executor:
            return self._enqueue_fallback(func, args, kwargs, job_id)
        
        logger.error("No hay sistema de colas disponible")
        return None
    
    def _enqueue_rq(
        self,
        func: Callable,
        args: tuple,
        kwargs: dict,
        queue_name: str,
        job_id: str,
        timeout: int,
        result_ttl: int,
        retry: int = None,
        retry_delays: List[int] = None,
    ) -> Optional[str]:
        """Encola usando RQ."""
        try:
            from rq import Retry
            
            queue = self._get_queue(queue_name)
            
            # Configurar reintentos
            retry_config = None
            if retry is None:
                retry = config.RQ_MAX_RETRIES
            
            if retry > 0:
                delays = retry_delays or config.RQ_RETRY_DELAYS
                retry_config = Retry(max=retry, interval=delays)
            
            job = queue.enqueue(
                func,
                *args,
                **kwargs,
                job_id=job_id,
                job_timeout=timeout,
                result_ttl=result_ttl,
                retry=retry_config,
            )
            
            logger.info(f"Job encolado en RQ: id={job.id}, queue={queue_name}, func={func.__name__}")
            return job.id
            
        except Exception as e:
            logger.error(f"Error encolando en RQ: {e}", exc_info=True)
            
            # Intentar fallback si esta habilitado
            if config.RQ_FALLBACK_TO_SYNC and self._fallback_executor:
                logger.info("Intentando fallback a ThreadPool...")
                return self._enqueue_fallback(func, args, kwargs, job_id)
            
            return None
    
    def _enqueue_fallback(
        self,
        func: Callable,
        args: tuple,
        kwargs: dict,
        job_id: str,
    ) -> Optional[str]:
        """Encola usando ThreadPoolExecutor (fallback)."""
        try:
            # Crear info del job
            job_info = JobInfo(
                id=job_id,
                status=JobStatus.QUEUED,
                created_at=datetime.utcnow(),
                queue='fallback',
                func_name=func.__name__,
            )
            self._fallback_jobs[job_id] = job_info
            
            def _wrapper():
                job_info.status = JobStatus.STARTED
                job_info.started_at = datetime.utcnow()
                
                try:
                    result = func(*args, **kwargs)
                    job_info.status = JobStatus.FINISHED
                    job_info.result = result
                except Exception as e:
                    job_info.status = JobStatus.FAILED
                    job_info.error = str(e)
                    logger.error(f"Job fallback fallido: {job_id}, error={e}", exc_info=True)
                finally:
                    job_info.ended_at = datetime.utcnow()
            
            self._fallback_executor.submit(_wrapper)
            logger.info(f"Job encolado en fallback: id={job_id}, func={func.__name__}")
            return job_id
            
        except Exception as e:
            logger.error(f"Error en fallback: {e}", exc_info=True)
            return None
    
    def get_job_status(self, job_id: str) -> Optional[JobInfo]:
        """
        Obtiene el estado de un job.
        
        Args:
            job_id: ID del job
            
        Returns:
            JobInfo con el estado del job
        """
        # Buscar en RQ
        if self._rq_available:
            try:
                from rq.job import Job
                
                job = Job.fetch(job_id, connection=self._redis_conn)
                
                status_map = {
                    'queued': JobStatus.QUEUED,
                    'started': JobStatus.STARTED,
                    'finished': JobStatus.FINISHED,
                    'failed': JobStatus.FAILED,
                    'deferred': JobStatus.DEFERRED,
                    'canceled': JobStatus.CANCELED,
                }
                
                return JobInfo(
                    id=job.id,
                    status=status_map.get(job.get_status(), JobStatus.UNKNOWN),
                    created_at=job.created_at,
                    started_at=job.started_at,
                    ended_at=job.ended_at,
                    result=job.result if job.get_status() == 'finished' else None,
                    error=str(job.exc_info) if job.exc_info else None,
                    queue=job.origin,
                    func_name=job.func_name,
                    retries_left=job.retries_left if hasattr(job, 'retries_left') else 0,
                )
                
            except Exception as e:
                logger.debug(f"Job no encontrado en RQ: {job_id}")
        
        # Buscar en fallback
        if job_id in self._fallback_jobs:
            return self._fallback_jobs[job_id]
        
        return None
    
    def cancel_job(self, job_id: str) -> bool:
        """
        Cancela un job pendiente.
        
        Args:
            job_id: ID del job
            
        Returns:
            True si se cancelo correctamente
        """
        if self._rq_available:
            try:
                from rq.job import Job
                
                job = Job.fetch(job_id, connection=self._redis_conn)
                job.cancel()
                logger.info(f"Job cancelado: {job_id}")
                return True
                
            except Exception as e:
                logger.warning(f"No se pudo cancelar job {job_id}: {e}")
        
        if job_id in self._fallback_jobs:
            self._fallback_jobs[job_id].status = JobStatus.CANCELED
            return True
        
        return False
    
    def get_queue_stats(self, queue_name: str = None) -> dict:
        """
        Obtiene estadisticas de una cola.
        
        Args:
            queue_name: Nombre de la cola (default: todas)
            
        Returns:
            dict con estadisticas
        """
        stats = {
            'backend': 'rq' if self._rq_available else 'fallback',
            'queues': {},
        }
        
        if self._rq_available:
            try:
                from rq import Queue
                
                queues_to_check = [queue_name] if queue_name else config.RQ_QUEUES
                
                for qname in queues_to_check:
                    q = Queue(name=qname, connection=self._redis_conn)
                    stats['queues'][qname] = {
                        'count': q.count,
                        'failed_count': q.failed_job_registry.count,
                        'scheduled_count': q.scheduled_job_registry.count,
                    }
                    
            except Exception as e:
                logger.error(f"Error obteniendo stats de RQ: {e}")
        else:
            # Stats de fallback
            queued = sum(1 for j in self._fallback_jobs.values() if j.status == JobStatus.QUEUED)
            running = sum(1 for j in self._fallback_jobs.values() if j.status == JobStatus.STARTED)
            failed = sum(1 for j in self._fallback_jobs.values() if j.status == JobStatus.FAILED)
            
            stats['queues']['fallback'] = {
                'count': queued,
                'running': running,
                'failed_count': failed,
            }
        
        return stats
    
    def get_failed_jobs(self, queue_name: str = None, limit: int = 100) -> List[JobInfo]:
        """
        Obtiene los jobs fallidos.
        
        Args:
            queue_name: Nombre de la cola
            limit: Maximo de jobs a retornar
            
        Returns:
            Lista de JobInfo de jobs fallidos
        """
        failed_jobs = []
        
        if self._rq_available:
            try:
                from rq import Queue
                from rq.job import Job
                
                queue_name = queue_name or config.RQ_DEFAULT_QUEUE
                q = Queue(name=queue_name, connection=self._redis_conn)
                
                for job_id in q.failed_job_registry.get_job_ids()[:limit]:
                    try:
                        job = Job.fetch(job_id, connection=self._redis_conn)
                        failed_jobs.append(JobInfo(
                            id=job.id,
                            status=JobStatus.FAILED,
                            created_at=job.created_at,
                            ended_at=job.ended_at,
                            error=str(job.exc_info) if job.exc_info else None,
                            queue=job.origin,
                            func_name=job.func_name,
                        ))
                    except Exception:
                        pass
                        
            except Exception as e:
                logger.error(f"Error obteniendo jobs fallidos: {e}")
        else:
            failed_jobs = [
                j for j in self._fallback_jobs.values()
                if j.status == JobStatus.FAILED
            ][:limit]
        
        return failed_jobs
    
    def retry_failed_job(self, job_id: str) -> bool:
        """
        Reintenta un job fallido.
        
        Args:
            job_id: ID del job
            
        Returns:
            True si se reencolo correctamente
        """
        if self._rq_available:
            try:
                from rq.job import Job
                
                job = Job.fetch(job_id, connection=self._redis_conn)
                job.requeue()
                logger.info(f"Job reencolado: {job_id}")
                return True
                
            except Exception as e:
                logger.error(f"Error reencolando job {job_id}: {e}")
        
        return False
    
    @property
    def is_rq_available(self) -> bool:
        """Indica si RQ esta disponible."""
        return self._rq_available or False


# Instancia singleton
_queue_service: Optional[QueueService] = None


def get_queue_service() -> QueueService:
    """Obtiene la instancia del servicio de colas."""
    global _queue_service
    if _queue_service is None:
        _queue_service = QueueService()
    return _queue_service


def enqueue_task(
    func: Callable,
    *args,
    queue: str = None,
    job_id: str = None,
    **kwargs
) -> Optional[str]:
    """
    Funcion de conveniencia para encolar una tarea.
    
    Args:
        func: Funcion a ejecutar
        *args: Argumentos posicionales
        queue: Nombre de la cola
        job_id: ID del job (opcional)
        **kwargs: Argumentos con nombre
        
    Returns:
        ID del job
    """
    service = get_queue_service()
    return service.enqueue(func, *args, queue=queue, job_id=job_id, **kwargs)


def get_job_status(job_id: str) -> Optional[JobInfo]:
    """
    Funcion de conveniencia para obtener estado de un job.
    
    Args:
        job_id: ID del job
        
    Returns:
        JobInfo o None
    """
    service = get_queue_service()
    return service.get_job_status(job_id)

