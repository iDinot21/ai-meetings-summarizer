# Meetings Summarizer (Audio Summarizer)

Sistema para transcribir, resumir y analizar reuniones en audio/video. Incluye autenticacion, equipos, almacenamiento en la nube, procesamiento en segundo plano y busqueda semantica.

## Caracteristicas

- **Transcripcion**: Speechmatics con diarizacion de hablantes
- **Resumenes y chat**: OpenAI sobre transcripciones
- **Fuentes de audio**: subida de archivos, video (extraccion de audio), grabacion desde el navegador
- **Usuarios y equipos**: login JWT, roles, grabaciones compartidas
- **Almacenamiento**: AWS S3 para grabaciones
- **Colas de trabajo**: Redis + RQ para transcripciones largas sin bloquear la API
- **Busqueda semantica**: Pinecone (RAG) sobre transcripciones indexadas
- **Documentos**: exportacion de resumenes (Word, PDF, TXT)
- **Frontend**: HTML/CSS/JS sin frameworks

## Requisitos previos

Para el checklist completo de produccion (EC2, Nginx, systemd, secrets de GitHub, etc.), ver [`DESPLIEGUE.md`](DESPLIEGUE.md).

### Software

| Componente | Desarrollo local | Produccion |
|------------|------------------|--------------|
| Python | 3.8+ | 3.8+ |
| PostgreSQL | Recomendado (Supabase u otro) | Requerido |
| Redis | Opcional (hay fallback) | Recomendado |
| Nginx + gunicorn | No | Si |

### APIs y servicios externos

| Servicio | Uso | Obligatorio |
|----------|-----|-------------|
| Speechmatics | Transcripcion | Si |
| OpenAI | Resumen, chat, agentes | Si |
| PostgreSQL | Usuarios, grabaciones, metadatos | Produccion |
| AWS S3 | Archivos de audio | Produccion |
| Redis | Colas RQ | Produccion (recomendado) |
| Pinecone | Busqueda vectorial | Opcional |

### Dependencias del sistema

**Windows**

```bash
# Python desde https://www.python.org
# Visual C++ Build Tools si compilas paquetes nativos
```

**Linux/Ubuntu**

```bash
sudo apt update
sudo apt install python3 python3-pip python3-venv redis-server portaudio19-dev
```

**macOS**

```bash
brew install python redis portaudio
```

## Instalacion

### 1. Clonar el repositorio

```bash
git clone <url-del-repositorio>
cd ai-meetings-summarizer
```

### 2. Entorno virtual

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/macOS
source venv/bin/activate
```

### 3. Dependencias Python

```bash
pip install -r requirements.txt
```

### 4. Variables de entorno

Crea `backend/.env` (no se versiona en git) con al menos:

```env
SPEECHMATICS_API_KEY=tu_clave
OPENAI_API_KEY=tu_clave
JWT_SECRET_KEY=genera_un_secreto_largo_y_aleatorio
DATABASE_URL=postgresql://usuario:password@host:5432/db
```

Listado completo por entorno (desarrollo y produccion): **`DESPLIEGUE.md`** (seccion Variables de entorno). Referencia tecnica: `config.py`.

Verificar configuracion (sin mostrar secretos):

```bash
python config.py
```

### 5. Base de datos

Crea la base PostgreSQL y ejecuta el esquema:

```bash
psql "$DATABASE_URL" -f backend/schema.sql
```

Documentacion detallada: `ARQUITECTURA_BASES_DE_DATOS.md`.

### 6. Pinecone (opcional)

Si usas busqueda semantica, configura `PINECONE_*` en `.env` e inicializa el indice segun `backend/vectorstore/README.md`.

### 7. S3 (produccion)

Guia paso a paso: `backend/storage/S3_ACCOUNT_GUIDE.md`.

## Uso en desarrollo

### Servidor web

```bash
python app.py
```

URLs habituales:

- Login: http://localhost:5000/
- App: http://localhost:5000/index.html
- API: http://localhost:5000/api
- Health: http://localhost:5000/api/health

### Worker de colas (opcional)

Con Redis configurado y `REDIS_URL` en `.env`:

```bash
python worker.py
```

Sin Redis, la app puede usar procesamiento en hilos si `RQ_FALLBACK_TO_SYNC=true` (ver `SistemadeColasRQ+Redis.md`).

## Despliegue en produccion

Guia completa (infraestructura, `.env`, Nginx, systemd, CI/CD, checklist): **[`DESPLIEGUE.md`](DESPLIEGUE.md)**.

Resumen:

```
Usuario -> Nginx (HTTPS) -> gunicorn (app:app) -> PostgreSQL
                              |
                              +-> Redis -> worker.py (RQ)
                              +-> S3
                              +-> Speechmatics / OpenAI / Pinecone (opcional)
```

Arranque tipico con gunicorn:

```bash
gunicorn -w 2 -b 127.0.0.1:5000 app:app
```

El repositorio incluye despliegue automatico a **AWS EC2** en push a `main` (`.github/workflows/deploy.yml`). Requiere secrets `EC2_HOST`, `EC2_USER`, `EC2_KEY` y servicios ya configurados en el servidor (`mi_app`, Nginx, `.env`).

## Estructura del proyecto

```
ai-meetings-summarizer/
├── DESPLIEGUE.md             # Guia de despliegue en produccion
├── README.md
├── app.py                    # Servidor Flask
├── config.py                 # Configuracion centralizada (.env)
├── worker.py                 # Worker RQ
├── requirements.txt
├── backend/
│   ├── .env                  # Secretos locales (crear manualmente, no en git)
│   ├── schema.sql            # Esquema PostgreSQL
│   ├── database.py
│   ├── transcription_service.py
│   ├── summary_service.py
│   ├── queue_service.py
│   ├── tasks.py
│   ├── agents/
│   ├── rag/
│   ├── storage/              # S3
│   └── vectorstore/          # Pinecone
├── endpoints/                # Blueprints REST
├── frontend/                 # UI estatica
├── uploads/                  # Temporales locales
└── .github/workflows/deploy.yml
```

## Documentacion adicional

| Archivo | Contenido |
|---------|-----------|
| **`DESPLIEGUE.md`** | **Requisitos y pasos de despliegue en produccion** |
| `ARQUITECTURA_BASES_DE_DATOS.md` | PostgreSQL + Pinecone |
| `SistemadeColasRQ+Redis.md` | Redis, workers, systemd |
| `backend/storage/S3_ACCOUNT_GUIDE.md` | Bucket y credenciales AWS |
| `backend/vectorstore/README.md` | Indice vectorial |
| `backend/SERVICIOS_USO.md` | Uso interno de servicios |

## Solucion de problemas

### `SPEECHMATICS_API_KEY` o `OPENAI_API_KEY` no configuradas

- Confirma que existe `backend/.env` (ver variables en `DESPLIEGUE.md`).
- Reinicia `app.py` y el worker tras cambiar variables.

### Error de base de datos

- Verifica `DATABASE_URL`.
- Ejecuta `backend/schema.sql` si las tablas no existen.

### Colas en modo fallback

```bash
curl http://localhost:5000/api/health
```

Si `queue_backend` es `fallback`, Redis no esta disponible o `REDIS_URL` es incorrecta. En produccion configura Redis y ejecuta `python worker.py`.

### Subidas grandes rechazadas

- Ajusta `MAX_UPLOAD_MB` en `.env`.
- En Nginx, aumenta `client_max_body_size`.

### Video sin audio

- Comprueba que `moviepy` esta instalado y que el archivo tiene pista de audio.

## Caracteristicas tecnicas

- **Backend**: Flask 3, gunicorn, JWT, flask-limiter
- **BD**: PostgreSQL (psycopg2)
- **Colas**: RQ + Redis
- **Storage**: boto3 / S3
- **Vectores**: Pinecone
- **IA**: Speechmatics, OpenAI
- **Frontend**: JavaScript vanilla

## Contribuir

1. Fork del proyecto
2. Rama para tu feature
3. Commit y push
4. Pull Request
