# Guia de Configuracion: Sistema de Colas RQ + Redis

Esta guia explica como configurar el sistema de procesamiento en segundo plano para Audio Summarizer.

## Tabla de Contenidos

- [Resumen del Sistema](#resumen-del-sistema)
- [Funcionamiento sin Redis (Fallback)](#funcionamiento-sin-redis-fallback)
- [Instalacion de Redis](#instalacion-de-redis)
- [Configuracion de Variables de Entorno](#configuracion-de-variables-de-entorno)
- [Iniciar Workers](#iniciar-workers)
- [Configuracion en Produccion (Systemd)](#configuracion-en-produccion-systemd)
- [Endpoints de la API](#endpoints-de-la-api)
- [Monitoreo y Dashboard](#monitoreo-y-dashboard)
- [Troubleshooting](#troubleshooting)

---

## Resumen del Sistema

El sistema usa **RQ (Redis Queue)** para procesar tareas en segundo plano:

- Transcripciones de audio (Speechmatics)
- Generacion de resumenes (OpenAI)
- Indexacion vectorial (Pinecone)

### Arquitectura

```
┌─────────────────────────────────────────────────────────────┐
│                      TU SERVIDOR                             │
│                                                              │
│   Flask App ────► Redis (Cola) ────► Worker(s)              │
│   (app.py)         (mensajes)        (worker.py)            │
│                                                              │
│   Usuario sube     Guarda job       Ejecuta tareas          │
│   archivo          en cola          (Speechmatics,          │
│   Responde 202                       OpenAI, etc)           │
└─────────────────────────────────────────────────────────────┘
```

### Beneficios

| Caracteristica | Descripcion |
|----------------|-------------|
| Persistencia | Jobs sobreviven reinicios del servidor |
| Reintentos | Reintentos automaticos si falla (configurable) |
| Escalabilidad | Multiples workers en paralelo |
| Monitoreo | API y dashboard para ver estado de jobs |
| Prioridades | Colas con diferentes prioridades |

---

## Funcionamiento sin Redis (Fallback)

**El sistema funciona SIN Redis.** Si Redis no esta disponible, usa automaticamente ThreadPoolExecutor.

### Comparacion

| Aspecto | Con Redis | Sin Redis (Fallback) |
|---------|-----------|---------------------|
| Funciona? | Si | Si |
| Procesamiento | Workers separados | Hilos en mismo proceso |
| Jobs sobreviven reinicio | Si | No |
| Reintentos automaticos | Si | No |
| Monitoreo de jobs | Completo | Basico |
| Configuracion necesaria | Redis URL | Ninguna |

### Verificar modo actual

```bash
curl http://localhost:5000/api/health
```

Respuesta:
```json
{
  "status": "healthy",
  "queue_backend": "fallback",
  "queue_status": "fallback_mode"
}
```

---

## Instalacion de Redis

### Opcion 1: Redis en el Servidor (Recomendado para produccion)

**Ubuntu/Debian:**
```bash
sudo apt update
sudo apt install redis-server -y
sudo systemctl enable redis-server
sudo systemctl start redis-server

# Verificar
redis-cli ping
# Respuesta: PONG
```

**Amazon Linux/CentOS:**
```bash
sudo yum install redis -y
sudo systemctl enable redis
sudo systemctl start redis
```

**macOS:**
```bash
brew install redis
brew services start redis
```

### Opcion 2: Redis Cloud (Gratis para empezar)

1. Ir a [https://redis.com/try-free/](https://redis.com/try-free/)
2. Crear cuenta gratuita (30MB gratis)
3. Crear base de datos
4. Copiar URL de conexion

### Opcion 3: Docker

```bash
docker run -d --name redis -p 6379:6379 redis:alpine
```

### Configuracion de Seguridad (Opcional)

Editar `/etc/redis/redis.conf`:

```conf
# Solo escuchar en localhost
bind 127.0.0.1

# Habilitar persistencia
appendonly yes

# Password (recomendado)
requirepass tu_password_seguro
```

Reiniciar:
```bash
sudo systemctl restart redis-server
```

---

## Configuracion de Variables de Entorno

Agregar a `backend/.env`:

```env
# ==================================================
# REDIS Y COLAS (RQ)
# ==================================================

# URL de conexion a Redis
# Sin password:
REDIS_URL=redis://localhost:6379/0

# Con password:
# REDIS_URL=redis://:tu_password@localhost:6379/0

# Redis Cloud (SSL):
# REDIS_URL=rediss://default:password@host:port

# --------------------------------------------------
# Colas de prioridad (de mayor a menor)
RQ_QUEUES=critical,high,default,low
RQ_DEFAULT_QUEUE=default

# --------------------------------------------------
# Timeout para jobs (segundos)
# 30 minutos para transcripciones largas
RQ_JOB_TIMEOUT=1800

# Tiempo que se guardan resultados (24 horas)
RQ_RESULT_TTL=86400

# --------------------------------------------------
# Reintentos automaticos
RQ_MAX_RETRIES=3
# Delays entre reintentos: 1min, 5min, 15min
RQ_RETRY_DELAYS=60,300,900

# --------------------------------------------------
# Fallback a ThreadPool si Redis no disponible
# true = funciona sin Redis (desarrollo)
# false = falla si no hay Redis (produccion estricta)
RQ_FALLBACK_TO_SYNC=true
```

---

## Iniciar Workers

### Desarrollo (Manual)

```bash
# Worker basico
python worker.py

# Worker con colas especificas
python worker.py --queues critical,high,default,low

# Ver estado de colas
python worker.py --status

# Modo burst (procesar pendientes y salir)
python worker.py --burst
```

### Produccion (Background)

```bash
# Iniciar en background con nohup
nohup python worker.py > /var/log/rq-worker.log 2>&1 &

# O usar screen/tmux
screen -S rq-worker
python worker.py
# Ctrl+A, D para desconectar
```

---

## Configuracion en Produccion (Systemd)

### Crear servicio

```bash
sudo nano /etc/systemd/system/rq-worker.service
```

Contenido:

```ini
[Unit]
Description=RQ Worker - Audio Summarizer
After=network.target redis-server.service
Requires=redis-server.service

[Service]
Type=simple
User=www-data
Group=www-data
WorkingDirectory=/ruta/a/ai-meetings-summarizer
Environment="PATH=/ruta/a/venv/bin"
ExecStart=/ruta/a/venv/bin/python worker.py --queues critical,high,default,low
Restart=always
RestartSec=10
StandardOutput=append:/var/log/rq-worker.log
StandardError=append:/var/log/rq-worker-error.log

[Install]
WantedBy=multi-user.target
```

### Activar servicio

```bash
# Recargar systemd
sudo systemctl daemon-reload

# Habilitar inicio automatico
sudo systemctl enable rq-worker

# Iniciar
sudo systemctl start rq-worker

# Verificar estado
sudo systemctl status rq-worker
```

### Comandos utiles

```bash
sudo systemctl start rq-worker     # Iniciar
sudo systemctl stop rq-worker      # Detener
sudo systemctl restart rq-worker   # Reiniciar
sudo journalctl -u rq-worker -f    # Ver logs en vivo
```

### Multiples Workers

Para mas capacidad, crear servicios adicionales:

```bash
sudo cp /etc/systemd/system/rq-worker.service /etc/systemd/system/rq-worker-2.service
sudo systemctl enable rq-worker-2
sudo systemctl start rq-worker-2
```

---

## Endpoints de la API

### Procesar Audio

```http
POST /api/process
Content-Type: application/json

{
    "file_id": "abc123.flac",
    "recording_id": 42,
    "language": "es",
    "queue": "default"
}
```

Respuesta:
```json
{
    "success": true,
    "message": "Processing started in background",
    "recording_id": 42,
    "job_id": "abc123-uuid-xyz",
    "queue_backend": "rq"
}
```

### Consultar Estado de Job

```http
GET /api/jobs/{job_id}
```

Respuesta:
```json
{
    "success": true,
    "job": {
        "id": "abc123-uuid-xyz",
        "status": "started",
        "created_at": "2025-12-30T10:00:00",
        "started_at": "2025-12-30T10:00:05",
        "func_name": "process_audio_task",
        "queue": "default"
    }
}
```

Estados posibles: `queued`, `started`, `finished`, `failed`, `deferred`, `canceled`

### Estadisticas de Colas

```http
GET /api/queues/stats
```

Respuesta:
```json
{
    "success": true,
    "stats": {
        "backend": "rq",
        "queues": {
            "critical": {"count": 0, "failed_count": 0},
            "high": {"count": 2, "failed_count": 0},
            "default": {"count": 5, "failed_count": 1},
            "low": {"count": 10, "failed_count": 0}
        }
    }
}
```

### Jobs Fallidos

```http
GET /api/queues/failed?queue=default&limit=10
```

### Reintentar Job Fallido

```http
POST /api/jobs/{job_id}/retry
```

### Cancelar Job Pendiente

```http
POST /api/jobs/{job_id}/cancel
```

### Health Check

```http
GET /api/health
```

Respuesta:
```json
{
    "status": "healthy",
    "database_connected": true,
    "queue_backend": "rq",
    "queue_status": "connected"
}
```

---

## Monitoreo y Dashboard

### Opcion 1: RQ Dashboard (Interfaz Web)

```bash
# Iniciar dashboard
rq-dashboard --redis-url redis://localhost:6379/0 --port 9181
```

Acceder en: `http://tu-servidor:9181`

### Opcion 2: Linea de Comandos

```bash
# Ver estado de colas y workers
python worker.py --status
```

### Opcion 3: API

```bash
# Stats de colas
curl http://localhost:5000/api/queues/stats

# Jobs fallidos
curl http://localhost:5000/api/queues/failed
```

---

## Troubleshooting

### Error: "No se puede conectar a Redis"

```bash
# Verificar que Redis esta corriendo
sudo systemctl status redis-server

# Probar conexion
redis-cli ping

# Verificar URL en .env
grep REDIS_URL backend/.env
```

### Error: "Jobs no se procesan"

```bash
# Verificar que hay workers corriendo
python worker.py --status

# Ver logs del worker
sudo journalctl -u rq-worker -f

# Iniciar worker manualmente para ver errores
python worker.py
```

### Error: "Jobs fallan repetidamente"

```bash
# Ver jobs fallidos
curl http://localhost:5000/api/queues/failed

# Ver logs detallados
LOG_LEVEL=DEBUG python worker.py

# Verificar API keys
grep SPEECHMATICS_API_KEY backend/.env
grep OPENAI_API_KEY backend/.env
```

### El fallback se activa cuando no deberia

```bash
# Verificar conexion a Redis
python -c "from config import config; r = config.get_redis_connection(); print('OK' if r and r.ping() else 'FAIL')"

# Verificar REDIS_URL
python -c "from config import config; print(config.REDIS_URL)"
```

---

## Arquitectura de Archivos

```
ai-meetings-summarizer/
├── worker.py              # Script para iniciar workers
├── config.py              # Configuracion (incluye Redis)
├── backend/
│   ├── tasks.py           # Definicion de tareas RQ
│   ├── queue_service.py   # Servicio de colas (abstraccion)
│   └── background_jobs.py # Manager compatible con codigo existente
└── endpoints/
    └── media_endpoints.py # Endpoints de API (incluye monitoreo)
```

---

## Uso Programatico

### Forma Recomendada (Tareas Definidas)

```python
from backend.queue_service import enqueue_task
from backend.tasks import process_audio_task

job_id = enqueue_task(
    process_audio_task,
    file_id='abc123.flac',
    recording_id=42,
    language='es',
    queue='high'  # prioridad
)

print(f"Job encolado: {job_id}")
```

### Forma Compatible (Closures)

```python
from backend.background_jobs import get_background_job_manager

def mi_tarea():
    # ... logica de procesamiento ...
    pass

manager = get_background_job_manager()
result = manager.try_submit(mi_tarea, job_name="mi_tarea")

if result:
    print("Job encolado")
else:
    print("Sistema ocupado")
```

---

## Resumen Rapido

| Necesito Redis? | No, funciona con fallback |
|-----------------|---------------------------|
| Como instalo Redis? | `sudo apt install redis-server` |
| Como inicio workers? | `python worker.py` |
| Como veo el estado? | `python worker.py --status` |
| Como monitoreo? | `GET /api/queues/stats` |

