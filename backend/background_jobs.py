"""
Ejecucion de trabajos en background con soporte para RQ (Redis Queue).

Este modulo proporciona una API unificada para procesamiento en segundo plano:
- Si Redis esta disponible: usa RQ con persistencia, reintentos y escalabilidad
- Si no hay Redis: fallback a ThreadPoolExecutor (modo legacy)

Uso desde endpoints (API compatible con version anterior):
    from backend.background_jobs import get_background_job_manager
    
    manager = get_background_job_manager()
    accepted = manager.try_submit(fn=mi_funcion, job_name="mi_tarea")

Uso recomendado con tareas definidas:
    from backend.queue_service import enqueue_task
    from backend.tasks import process_audio_task
    
    job_id = enqueue_task(process_audio_task, file_id='abc', recording_id=42)
"""

from __future__ import annotations

import atexit
import logging
import signal
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional, Union

from config import config

logger = logging.getLogger(__name__)


class BackgroundJobManager:
    """
    Administra trabajos en segundo plano usando RQ o ThreadPoolExecutor.
    
    Esta clase mantiene compatibilidad con el codigo existente mientras
    agrega soporte para RQ cuando Redis esta disponible.
    
    Atributos:
        - max_workers: cantidad maxima de trabajos ejecutandose en paralelo
        - max_pending: cantidad maxima adicional permitida en cola
        - use_rq: indica si se esta usando RQ (True) o fallback (False)
    """

    def __init__(self, max_workers: int, max_pending: int):
        max_workers = int(max_workers) if max_workers and int(max_workers) > 0 else 1
        max_pending = int(max_pending) if max_pending and int(max_pending) >= 0 else 0

        self._max_workers = max_workers
        self._max_pending = max_pending
        
        # Intentar inicializar RQ
        self._rq_available = False
        self._queue_service = None
        self._initialize_queue_service()
        
        # Fallback a ThreadPoolExecutor si no hay RQ
        self._executor = None
        self._capacity = None
        if not self._rq_available:
            self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="bgjob")
            self._capacity = threading.BoundedSemaphore(value=max_workers + max_pending)
            logger.info("BackgroundJobManager usando ThreadPoolExecutor (fallback)")

    def _initialize_queue_service(self):
        """Intenta inicializar el servicio de colas RQ."""
        try:
            from backend.queue_service import get_queue_service
            
            self._queue_service = get_queue_service()
            self._rq_available = self._queue_service.is_rq_available
            
            if self._rq_available:
                logger.info("BackgroundJobManager usando RQ (Redis Queue)")
                
        except ImportError as e:
            logger.debug(f"queue_service no disponible: {e}")
        except Exception as e:
            logger.warning(f"Error inicializando queue_service: {e}")

    @property
    def limits(self) -> dict:
        """Retorna los limites configurados."""
        return {
            "max_workers": self._max_workers,
            "max_pending": self._max_pending,
            "backend": "rq" if self._rq_available else "threadpool",
        }
    
    @property
    def use_rq(self) -> bool:
        """Indica si se esta usando RQ."""
        return self._rq_available

    def try_submit(
        self,
        fn: Callable[[], None],
        job_name: Optional[str] = None,
        queue: str = None,
    ) -> Union[bool, str]:
        """
        Intenta encolar un trabajo para ejecucion en segundo plano.
        
        Args:
            fn: Funcion a ejecutar (sin argumentos, closure)
            job_name: Nombre identificador del trabajo
            queue: Cola a usar (solo para RQ: 'critical', 'high', 'default', 'low')
            
        Returns:
            - Si usa RQ: str con el job_id, o False si falla
            - Si usa fallback: True si se encolo, False si esta lleno
        """
        name = job_name or getattr(fn, "__name__", "background_job")
        
        # Usar RQ si esta disponible
        if self._rq_available and self._queue_service:
            return self._submit_to_rq(fn, name, queue)
        
        # Fallback a ThreadPoolExecutor
        return self._submit_to_threadpool(fn, name)
    
    def _submit_to_rq(
        self,
        fn: Callable,
        job_name: str,
        queue: str = None,
    ) -> Union[str, bool]:
        """Encola trabajo usando RQ."""
        try:
            # Para funciones closure (sin argumentos), las envolvemos
            # en una tarea que RQ pueda serializar
            from backend.tasks import _execute_closure_task
            
            # Generar ID unico
            job_id = f"{job_name}:{uuid.uuid4().hex[:8]}"
            
            # Nota: RQ no puede serializar closures directamente.
            # Para funciones closure usamos el fallback.
            # Para tareas definidas en tasks.py, se deben usar enqueue_task directamente.
            
            # Verificar si es una funcion serializable (definida en modulo)
            if hasattr(fn, '__module__') and fn.__module__ != '__main__':
                try:
                    result = self._queue_service.enqueue(
                        fn,
                        queue=queue or config.RQ_DEFAULT_QUEUE,
                        job_id=job_id,
                    )
                    if result:
                        logger.info(f"Job encolado en RQ: {job_name} -> {result}")
                        return result
                except Exception as e:
                    logger.warning(f"No se pudo encolar en RQ ({e}), usando fallback")
            
            # Si no se puede serializar, usar fallback
            if self._executor is None:
                self._executor = ThreadPoolExecutor(max_workers=self._max_workers, thread_name_prefix="bgjob")
                self._capacity = threading.BoundedSemaphore(value=self._max_workers + self._max_pending)
            
            return self._submit_to_threadpool(fn, job_name)
            
        except Exception as e:
            logger.error(f"Error en _submit_to_rq: {e}", exc_info=True)
            return False
    
    def _submit_to_threadpool(self, fn: Callable, job_name: str) -> bool:
        """Encola trabajo usando ThreadPoolExecutor (fallback)."""
        if self._executor is None or self._capacity is None:
            logger.error("ThreadPoolExecutor no inicializado")
            return False
        
        acquired = self._capacity.acquire(blocking=False)
        if not acquired:
            logger.warning(f"Sistema lleno, job rechazado: {job_name}")
            return False

        def _wrapped():
            try:
                fn()
            except Exception as exc:
                logger.error("Background job '%s' failed: %s", job_name, exc, exc_info=True)
            finally:
                try:
                    self._capacity.release()
                except Exception:
                    logger.error("Failed releasing capacity token for job '%s'", job_name, exc_info=True)

        try:
            self._executor.submit(_wrapped)
            logger.info(f"Job encolado en ThreadPool: {job_name}")
            return True
        except Exception:
            try:
                self._capacity.release()
            except Exception:
                pass
            logger.error("Failed submitting background job '%s'", job_name, exc_info=True)
            return False

    def get_job_status(self, job_id: str) -> Optional[dict]:
        """
        Obtiene el estado de un job (solo para RQ).
        
        Args:
            job_id: ID del job
            
        Returns:
            dict con estado o None si no existe
        """
        if self._rq_available and self._queue_service:
            status = self._queue_service.get_job_status(job_id)
            if status:
                return status.to_dict()
        return None
    
    def get_queue_stats(self) -> dict:
        """
        Obtiene estadisticas de las colas.
        
        Returns:
            dict con estadisticas
        """
        if self._rq_available and self._queue_service:
            return self._queue_service.get_queue_stats()
        
        return {
            'backend': 'threadpool',
            'max_workers': self._max_workers,
            'max_pending': self._max_pending,
        }

    def shutdown(self, wait: bool = False) -> None:
        """
        Cierra el executor y libera recursos.
        
        Args:
            wait: Si True, espera a que terminen los trabajos en curso.
                  Si False, cancela trabajos pendientes inmediatamente.
        """
        logger.info("Shutting down BackgroundJobManager (wait=%s)", wait)
        
        if self._executor:
            try:
                self._executor.shutdown(wait=wait, cancel_futures=not wait)
            except Exception as exc:
                logger.error("Error during executor shutdown: %s", exc)


_manager: Optional[BackgroundJobManager] = None
_shutdown_registered: bool = False


def _shutdown_handler(*args) -> None:
    """Handler para cerrar el manager al terminar el proceso."""
    global _manager
    if _manager is not None:
        _manager.shutdown(wait=False)
        _manager = None
    # Si viene de una senal, terminar el proceso
    if args:
        sys.exit(0)


def get_background_job_manager() -> BackgroundJobManager:
    """
    Obtiene la instancia singleton del BackgroundJobManager.
    
    Returns:
        BackgroundJobManager configurado y listo para usar
    """
    global _manager, _shutdown_registered
    if _manager is None:
        _manager = BackgroundJobManager(
            max_workers=config.BACKGROUND_MAX_WORKERS,
            max_pending=config.BACKGROUND_MAX_PENDING,
        )
        logger.info("BackgroundJobManager initialized: %s", _manager.limits)
        
        # Registrar handlers de shutdown solo una vez
        if not _shutdown_registered:
            atexit.register(_shutdown_handler)
            # Registrar handlers de senales para Windows y Unix
            try:
                signal.signal(signal.SIGINT, _shutdown_handler)
                signal.signal(signal.SIGTERM, _shutdown_handler)
            except (ValueError, OSError):
                # En algunos contextos (threads) no se pueden registrar senales
                pass
            _shutdown_registered = True
    return _manager


# ============================================================================
# API SIMPLIFICADA PARA TAREAS DEFINIDAS
# ============================================================================

def enqueue_processing_task(
    file_id: str,
    recording_id: int = None,
    api_key: str = None,
    language: str = None,
    participants_data: list = None,
    queue: str = None,
) -> Optional[str]:
    """
    Encola una tarea de procesamiento de audio.
    
    Esta es la forma recomendada de encolar tareas de procesamiento.
    Usa RQ si esta disponible, con reintentos y persistencia.
    
    Args:
        file_id: Identificador del archivo
        recording_id: ID de la grabacion en BD
        api_key: API key de Speechmatics (opcional)
        language: Idioma para transcripcion
        participants_data: Lista de participantes
        queue: Cola a usar ('critical', 'high', 'default', 'low')
        
    Returns:
        job_id si se encolo correctamente, None si fallo
    """
    try:
        from backend.queue_service import enqueue_task
        from backend.tasks import process_audio_task
        
        job_id = enqueue_task(
            process_audio_task,
            file_id=file_id,
            recording_id=recording_id,
            api_key=api_key,
            language=language,
            participants_data=participants_data,
            queue=queue or config.RQ_DEFAULT_QUEUE,
        )
        
        return job_id
        
    except Exception as e:
        logger.error(f"Error encolando tarea de procesamiento: {e}", exc_info=True)
        return None


def enqueue_processing_with_agent_task(
    file_id: str,
    recording_id: int = None,
    agent_id: int = None,
    api_key: str = None,
    language: str = None,
    participants_data: list = None,
    queue: str = None,
) -> Optional[str]:
    """
    Encola una tarea de procesamiento con agente personalizado.
    
    Args:
        file_id: Identificador del archivo
        recording_id: ID de la grabacion en BD
        agent_id: ID del agente a usar
        api_key: API key de Speechmatics
        language: Idioma para transcripcion
        participants_data: Lista de participantes
        queue: Cola a usar
        
    Returns:
        job_id si se encolo correctamente, None si fallo
    """
    try:
        from backend.queue_service import enqueue_task
        from backend.tasks import process_audio_with_agent_task
        
        job_id = enqueue_task(
            process_audio_with_agent_task,
            file_id=file_id,
            recording_id=recording_id,
            agent_id=agent_id,
            api_key=api_key,
            language=language,
            participants_data=participants_data,
            queue=queue or config.RQ_DEFAULT_QUEUE,
        )
        
        return job_id
        
    except Exception as e:
        logger.error(f"Error encolando tarea con agente: {e}", exc_info=True)
        return None
