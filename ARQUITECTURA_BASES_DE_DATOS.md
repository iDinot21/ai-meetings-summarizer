# 📊 Arquitectura de Bases de Datos - MeetingsSummarizer

Este documento describe la lógica completa detrás de las bases de datos utilizadas en el proyecto MeetingsSummarizer: una base de datos relacional (PostgreSQL/Supabase) y una base de datos vectorial (Pinecone).

---

## 📑 Índice

1. [Base de Datos Relacional (PostgreSQL/Supabase)](#1-base-de-datos-relacional-postgresqlsupabase)
2. [Base de Datos Vectorial (Pinecone)](#2-base-de-datos-vectorial-pinecone)
3. [Sincronización entre Bases de Datos](#3-sincronización-bd-relacional--vdb)
4. [Flujo Completo del Sistema](#4-flujo-completo-del-sistema)

---

## 1. Base de Datos Relacional (PostgreSQL/Supabase)

### 📁 Arquitectura de Conexión

**Archivo principal:** `backend/database.py`

```python
# Conexión usando psycopg2 con Supabase
connection = psycopg2.connect(
    database_url,  # Desde DATABASE_URL en .env
    cursor_factory=RealDictCursor  # Retorna resultados como diccionarios
)
```

**Funciones principales:**

| Función | Descripción |
|---------|-------------|
| `get_db_connection()` | Crea conexiones individuales a la BD |
| `test_connection()` | Prueba la conexión y retorna estado |
| `execute_query()` | Ejecuta consultas con manejo automático de commits, rollback y cierre |

**Características de `execute_query()`:**
- Commits automáticos para INSERT/UPDATE/DELETE
- Rollback automático en caso de error
- Cierre automático de cursores y conexiones
- Soporte para `fetch_one` y `fetch_all`

---

### 📋 Esquema de Tablas

**Archivo:** `backend/schema.sql`

#### Tabla: `users`
```sql
CREATE TABLE users (
    id BIGSERIAL PRIMARY KEY,
    first_name VARCHAR(255),
    last_name VARCHAR(255),
    email VARCHAR(255) UNIQUE NOT NULL,
    password VARCHAR(255) NOT NULL,
    role SMALLINT DEFAULT 1,  -- 0=Admin, 1=Supervisor, 2=User
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

#### Tabla: `agents`
```sql
CREATE TABLE agents (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    provider VARCHAR(50) NOT NULL CHECK (provider IN ('openai')),
    prompt_template TEXT NOT NULL,
    model_name VARCHAR(100),
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);
```

#### Tabla: `recordings`
```sql
CREATE TABLE recordings (
    id BIGSERIAL PRIMARY KEY,
    upload_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename VARCHAR NOT NULL,
    original_filename VARCHAR NOT NULL,
    file_path VARCHAR NOT NULL,
    file_size BIGINT NOT NULL,
    duration REAL,
    status VARCHAR NOT NULL,
    mimetype VARCHAR NOT NULL,
    team_id BIGINT REFERENCES teams(id)  -- NULL = grabación personal
);
```

#### Tabla: `teams`
```sql
CREATE TABLE teams (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    supervisor_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    description TEXT,
    parent_team_id BIGINT REFERENCES teams(id),  -- Jerarquía
    status BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### Tabla: `team_members`
```sql
CREATE TABLE team_members (
    id BIGSERIAL PRIMARY KEY,
    team_id BIGINT NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(team_id, user_id)
);
```

#### Tabla: `recording_participants`
```sql
CREATE TABLE recording_participants (
    id BIGSERIAL PRIMARY KEY,
    recording_id BIGINT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    is_internal BOOLEAN DEFAULT TRUE,
    participant_name VARCHAR(255),
    speaker_label VARCHAR(32),  -- Mapeo a speakers de Speechmatics (S1, S2...)
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### Tabla: `transcriptions`
```sql
CREATE TABLE transcriptions (
    id BIGSERIAL PRIMARY KEY,
    recording_id BIGINT NOT NULL UNIQUE REFERENCES recordings(id) ON DELETE CASCADE,
    transcription_text TEXT NOT NULL,
    dialogues JSONB,  -- Estructura con speakers y timestamps
    language VARCHAR,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### Tabla: `summaries`
```sql
CREATE TABLE summaries (
    id BIGSERIAL PRIMARY KEY,
    recording_id BIGINT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    summary TEXT NOT NULL,
    keywords TEXT,
    summary_type VARCHAR(32) NOT NULL DEFAULT 'baseline',
    agent_id BIGINT REFERENCES agents(id) ON DELETE SET NULL,
    provider VARCHAR(50),
    model_name VARCHAR(100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT summaries_recording_agent_unique UNIQUE (recording_id, agent_id)
);
```

#### Tabla: `pinecone_vectors`
```sql
CREATE TABLE pinecone_vectors (
    id BIGSERIAL PRIMARY KEY,
    recording_id BIGINT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    vector_id VARCHAR NOT NULL UNIQUE,  -- ID del vector en Pinecone
    chunk_index INT,
    speaker VARCHAR(128),
    metadata JSONB,
    indexed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

---

### 🔗 Diagrama de Relaciones

```
users (1) ──────┬──── (*) recordings ──── (1) transcriptions
                │           │
                │           ├──── (*) summaries ◄── agents
                │           │
                │           ├──── (*) recording_participants
                │           │
                │           └──── (*) pinecone_vectors (referencia a VDB)
                │
                ├──── (*) teams ──── (*) team_members
                │           │
                │           └──── (?) parent_team (jerarquía)
                │
                └──── (*) agents
```

---

### 📝 Operaciones CRUD Principales

**Archivo:** `backend/recording_service.py`

#### CREATE
```python
def create_recording(user_id, filename, original_filename, file_path, 
                     file_size, duration=None, mimetype=None, status='uploaded', team_id=None):
    """Crea un nuevo registro de grabación en la base de datos"""
```

#### READ
```python
# Por usuario
def get_user_recordings(user_id, limit=100, offset=0, status=None)

# Por supervisor (incluye equipos supervisados + descendientes)
def get_supervisor_team_recordings(supervisor_id, limit=100, offset=0, status=None)

# Todas las grabaciones (Admin)
def get_all_recordings(limit=100, offset=0, status=None)

# Por equipo específico
def get_team_recordings(team_id, limit=100, offset=0, status=None)

# Grabaciones personales (sin equipo)
def get_personal_recordings(limit=100, offset=0, status=None)

# Búsqueda por nombre (fuzzy search)
def search_recordings_by_name(search_term, user_id=None, team_ids=None, limit=10)
```

#### UPDATE
```python
def update_recording_status(recording_id, status)
def update_recording_team(recording_id, team_id)
def update_recording_name(recording_id, new_name)
def update_recording_duration(recording_id, duration)
```

#### DELETE
```python
def hard_delete_recording(recording_id):
    """
    Elimina permanentemente una grabación y todos sus datos relacionados:
    1. Vectores de Pinecone
    2. Metadata de vectores (pinecone_vectors)
    3. Participantes
    4. Resúmenes
    5. Transcripción
    6. Archivo de S3
    7. Registro de grabación
    """
```

---

### 🔐 Sistema de Permisos (Roles)

**Archivo:** `backend/permission_service.py`

```python
ROLE_ADMIN = 0      # Ve todo el sistema
ROLE_SUPERVISOR = 1 # Ve su equipo + descendientes jerárquicos
ROLE_USER = 2       # Solo sus grabaciones
```

**Lógica de acceso jerárquico:**

```python
def user_has_access_to_recording(user_id, user_role, recording_id):
    """
    Verifica si un usuario tiene acceso a una grabación:
    
    1. Admin (role=0) → Acceso total
    2. Propietario → Acceso total
    3. Participante de la grabación → Acceso
    4. Miembro del equipo de la grabación → Acceso
    5. Supervisor de equipo padre → Acceso (herencia hacia abajo)
    
    NOTA: Supervisor de equipo hijo NO puede ver grabaciones de equipos padres
    """
```

**Funciones de permisos:**
```python
def is_admin(role)           # role == 0
def is_supervisor(role)      # role == 1
def can_create_user(role)    # Solo admin
def can_edit_user(requester_id, requester_role, target_id)
def can_delete_user(role)    # Solo admin
def can_access_recording(user_id, role, recording_id)
```

---

## 2. Base de Datos Vectorial (Pinecone)

### 📁 Arquitectura de Archivos

| Archivo | Propósito |
|---------|-----------|
| `backend/vectorstore/config.py` | Configuración centralizada |
| `backend/vectorstore/pinecone_service.py` | Servicio principal de Pinecone |
| `backend/vector_pipeline.py` | Pipeline de indexación |
| `backend/rag/rag_service.py` | Servicio RAG |

---

### ⚙️ Configuración

**Archivo:** `backend/vectorstore/config.py`

```python
# Pinecone
PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")
PINECONE_INDEX_NAME = os.getenv("PINECONE_INDEX_NAME", "audio-summarizer-index")
PINECONE_ENVIRONMENT = os.getenv("PINECONE_ENVIRONMENT", "us-east-1")

# Embeddings (Pinecone Inference - GRATIS)
PINECONE_EMBEDDING_MODEL = "multilingual-e5-large"
EMBEDDING_DIMENSION = 1024

# Namespaces para organización
NAMESPACES = {
    "transcripciones": "transcripciones",  # Chunks de diálogos
    "resumenes": "resumenes",              # Resúmenes completos
    "chunks": "chunks"                     # Fragmentos por caracteres
}

# Configuración de Chunking
MAX_TEXT_LENGTH = 8000      # Máximo antes de chunking
CHUNK_SIZE = 1500           # Caracteres por chunk
CHUNK_OVERLAP = 300         # Solapamiento entre chunks

# Chunking Contextual (TOON)
CONTEXT_WINDOW_SIZE = 3     # Diálogos de contexto antes/después
MIN_CHUNK_DIALOGUES = 2     # Mínimo diálogos por chunk
MAX_CHUNK_DIALOGUES = 8     # Máximo diálogos por chunk
MAX_CHUNK_CHARS = 2000      # Máximo caracteres por chunk

# Búsqueda
DEFAULT_TOP_K = 5
MIN_SIMILARITY_THRESHOLD = 0.7

# Batch Processing
BATCH_SIZE = 100
EMBEDDING_BATCH_SIZE = 100
```

---

### 🔄 Pipeline de Vectorización

**Archivo:** `backend/vector_pipeline.py`

```
Grabación procesada
        │
        ▼
┌───────────────────────────────────────────┐
│  1. CHUNKING CONTEXTUAL (TOON)            │
│  ─────────────────────────────────────    │
│  • Agrupa diálogos relacionados           │
│  • Preserva contexto conversacional       │
│  • Mapea speakers (S1, S2) a nombres      │
│  • Mantiene overlap para continuidad      │
└───────────────────────────────────────────┘
        │
        ▼
┌───────────────────────────────────────────┐
│  2. GENERACIÓN DE EMBEDDINGS              │
│  ─────────────────────────────────────    │
│  • Pinecone Inference API (GRATIS)        │
│  • Modelo: multilingual-e5-large          │
│  • Dimensión: 1024 floats                 │
│  • Truncado automático a 8000 chars       │
└───────────────────────────────────────────┘
        │
        ▼
┌───────────────────────────────────────────┐
│  3. CONSTRUCCIÓN DE METADATA              │
│  ─────────────────────────────────────    │
│  • Identificadores: user_id, recording_id │
│  • Permisos: team_ids                     │
│  • Contexto: speaker_names, participants  │
│  • Continuidad: context_before, has_cont  │
│  • Búsqueda: keywords, datetime           │
└───────────────────────────────────────────┘
        │
        ▼
┌───────────────────────────────────────────┐
│  4. UPSERT A PINECONE                     │
│  ─────────────────────────────────────    │
│  • Namespace: "transcripciones"           │
│  • Vector ID: rec_{id}_chunk_{idx}        │
│  • Métrica: cosine similarity             │
└───────────────────────────────────────────┘
        │
        ▼
┌───────────────────────────────────────────┐
│  5. PERSISTIR REFERENCIA EN BD            │
│  ─────────────────────────────────────    │
│  • Tabla: pinecone_vectors                │
│  • Sincronización bidireccional           │
│  • Metadata JSON para auditoría           │
└───────────────────────────────────────────┘
```

---

### 📊 Estructura de un Vector en Pinecone

```python
{
    "id": "rec_123_chunk_0",
    "values": [0.023, -0.045, 0.112, ...],  # 1024 dimensiones
    "metadata": {
        # ═══════════════════════════════════
        # IDENTIFICADORES
        # ═══════════════════════════════════
        "id": "rec_123_chunk_0",
        "user_id": 5,
        "recording_id": 123,
        "chunk_index": 0,
        
        # ═══════════════════════════════════
        # CONTENIDO PRINCIPAL
        # ═══════════════════════════════════
        "text": "[Juan García]: Hola equipo, empecemos...\n[María López]: Buenos días...",
        "summary_snippet": "Resumen breve del fragmento...",
        
        # ═══════════════════════════════════
        # CONTEXTO TOON (Token-Oriented Object Notation)
        # ═══════════════════════════════════
        "speakers_involved": ["S1", "S2"],
        "speaker_names": "{\"S1\": \"Juan García\", \"S2\": \"María López\"}",
        "context_before": "Contexto previo: S1: reunión de planificación...",
        "has_continuation": true,
        "dialogue_start_idx": 0,
        "dialogue_end_idx": 4,
        "dialogue_count": 5,
        
        # ═══════════════════════════════════
        # INFORMACIÓN DE PARTICIPANTES
        # ═══════════════════════════════════
        "participant_names": ["Juan García", "María López", "Pedro Sánchez"],
        
        # ═══════════════════════════════════
        # PERMISOS Y FILTRADO
        # ═══════════════════════════════════
        "team_ids": ["42"],
        
        # ═══════════════════════════════════
        # METADATA DE GRABACIÓN
        # ═══════════════════════════════════
        "recording_title": "Reunión Ventas Q4.mp3",
        "datetime": "2024-12-08T10:30:00+00:00",
        "keywords": ["ventas", "objetivos", "Q4", "presupuesto"],
        "language": "es",
        
        # ═══════════════════════════════════
        # SPEAKER PRINCIPAL (para filtrado)
        # ═══════════════════════════════════
        "speaker": "S1"
    }
}
```

---

### 🔍 Funciones de Búsqueda Semántica

**Archivo:** `backend/vectorstore/pinecone_service.py`

#### Búsqueda General
```python
def buscar_similares(
    query: str,              # Texto de búsqueda
    top_k: int = 5,          # Número de resultados
    filtros: Dict = None,    # Filtros de metadata
    namespace: str = "transcripciones",
    include_metadata: bool = True
) -> List[Dict]:
    """
    1. Genera embedding de la query
    2. Busca vectores similares en Pinecone
    3. Aplica filtros de metadata
    4. Retorna matches con scores y metadata
    """
```

#### Búsqueda por Usuario
```python
def buscar_por_usuario(query: str, user_id: str, top_k: int = 5) -> List[Dict]:
    """Busca transcripciones donde participó un usuario específico"""
    filtros = {"id_usuarios": {"$in": [user_id]}}
    return buscar_similares(query, top_k, filtros)
```

#### Búsqueda Cross-Reuniones
```python
def buscar_cross_reuniones(
    query: str,
    fecha_inicio: str = None,
    fecha_fin: str = None,
    top_k: int = 10
) -> Dict:
    """
    Búsqueda para supervisores que agrupa resultados por reunión.
    
    Retorna:
    {
        "total_reuniones": 5,
        "reuniones": [
            {
                "id_reunion": "123",
                "fecha": "2024-12-08",
                "relevancia_promedio": 0.89,
                "num_fragmentos": 3,
                "fragmentos": [...]
            }
        ]
    }
    """
```

---

### 🤖 Servicio RAG (Retrieval-Augmented Generation)

**Archivo:** `backend/rag/rag_service.py`

```python
def perform_rag_chat(
    query: str,
    user: Dict,
    target_team_id: Optional[int] = None,
    openai_api_key: str = None
) -> Dict:
    """
    Flujo RAG completo:
    
    1. VALIDACIÓN
       - Verificar query no vacía
       - Verificar API key de OpenAI
       - Validar filtro específico (no "All Recordings")
    
    2. CONFIGURACIÓN DE FILTROS DE SEGURIDAD
       ┌─────────────────────────────────────────────────┐
       │ ADMIN (role=0)                                  │
       │ ├─ Personal: sin filtro de equipo              │
       │ └─ Equipo: filtrar por team_id específico      │
       ├─────────────────────────────────────────────────┤
       │ SUPERVISOR (role=1)                             │
       │ ├─ Personal: filtrar por user_id propio        │
       │ └─ Equipo: validar acceso + filtrar por team   │
       ├─────────────────────────────────────────────────┤
       │ USER (role=2)                                   │
       │ ├─ Personal: filtrar por user_id propio        │
       │ └─ Equipo: validar membresía + filtrar         │
       └─────────────────────────────────────────────────┘
    
    3. DETECCIÓN DE GRABACIÓN POR NOMBRE
       - Patrones regex para detectar referencias
       - Búsqueda fuzzy en BD relacional
       - Agregar filtro por recording_id si encuentra
    
    4. BÚSQUEDA EN PINECONE
       - Query semántica con filtros
       - top_k: 20-30 resultados
    
    5. POST-FILTRADO
       - Verificar team_ids en metadata
       - Filtrar grabaciones personales (team_ids vacío)
    
    6. CONSTRUCCIÓN DE CONTEXTO
       - Formato enriquecido con TOON
       - Incluir nombres de participantes
       - Agregar contexto previo si existe
    
    7. GENERACIÓN CON OPENAI
       - System prompt desde SystemPrompt.xml
       - Contexto completo + instrucciones de rol
       - Respuesta basada en evidencia
    """
```

---

### 📤 Funciones de Almacenamiento

```python
def almacenar_transcripcion(
    id_audio: str,
    transcripcion: str,
    metadata: Dict,
    namespace: str = "transcripciones",
    vector_id: str = None
) -> Optional[str]:
    """Almacena un fragmento de transcripción en Pinecone"""

def almacenar_transcripciones_batch(
    transcripciones: List[Dict],
    namespace: str = "transcripciones",
    batch_size: int = 100
) -> Dict[str, int]:
    """Almacena múltiples transcripciones en batch"""
    # Retorna: {"success": 95, "failed": 5}
```

### 🗑️ Funciones de Eliminación

```python
def eliminar_transcripcion(vector_id: str, namespace: str = "transcripciones") -> bool:
    """Elimina un vector específico por ID"""

def eliminar_por_filtro(filtros: Dict, namespace: str = "transcripciones") -> bool:
    """Elimina vectores que coincidan con filtros de metadata"""
    # Ejemplo: eliminar_por_filtro({"recording_id": 123})
```

---

## 3. Sincronización BD Relacional ↔ VDB

### 🔄 Tabla Puente: `pinecone_vectors`

Esta tabla mantiene la sincronización entre la base de datos relacional y Pinecone:

```sql
CREATE TABLE pinecone_vectors (
    id BIGSERIAL PRIMARY KEY,
    recording_id BIGINT REFERENCES recordings(id) ON DELETE CASCADE,
    vector_id VARCHAR NOT NULL UNIQUE,  -- ID exacto en Pinecone
    chunk_index INT,                     -- Índice del chunk
    speaker VARCHAR(128),                -- Speaker principal
    metadata JSONB,                      -- Copia de metadata
    indexed_at TIMESTAMPTZ DEFAULT NOW()
);
```

### 📝 Operaciones de Sincronización

#### Al Indexar Nueva Grabación
```python
# vector_pipeline.py
def index_recording_chunks(recording, dialogues, transcription_text, ...):
    for idx, chunk in enumerate(chunks):
        # 1. Almacenar en Pinecone
        stored_vector_id = almacenar_transcripcion(...)
        
        # 2. Guardar referencia en BD relacional
        if stored_vector_id:
            save_vector_reference(
                recording_id=recording_id,
                vector_id=stored_vector_id,
                chunk_index=idx,
                speaker=metadata["speaker"],
                metadata=metadata
            )
```

#### Al Eliminar Grabación
```python
# recording_service.py
def hard_delete_recording(recording_id):
    # 1. Obtener vector_ids de la tabla puente
    query_vectors = "SELECT vector_id FROM pinecone_vectors WHERE recording_id = %s"
    vector_records = execute_query(query_vectors, (recording_id,))
    
    # 2. Eliminar de Pinecone
    eliminar_por_filtro({'recording_id': recording_id}, namespace='transcripciones')
    
    # 3. Eliminar registros de tabla puente
    "DELETE FROM pinecone_vectors WHERE recording_id = %s"
    
    # 4. El CASCADE de recordings elimina el resto
    "DELETE FROM recordings WHERE id = %s"
```

#### Al Actualizar Speaker Mappings
```python
# vector_pipeline.py
def reindex_recording_with_updated_speakers(recording_id):
    # 1. Obtener datos actualizados de la grabación
    recording = get_recording_by_id(recording_id)
    transcription = get_transcription_by_recording(recording_id)
    
    # 2. Eliminar vectores antiguos de Pinecone
    eliminar_por_filtro({"recording_id": recording_id}, namespace=DEFAULT_NAMESPACE)
    
    # 3. Re-generar chunks con nuevos nombres de speakers
    # 4. Re-indexar en Pinecone
    index_recording_chunks(recording, dialogues, ...)
    
    # 5. Las referencias en pinecone_vectors se actualizan automáticamente
```

---

## 4. Flujo Completo del Sistema

```
                         ┌─────────────────┐
                         │   UPLOAD AUDIO  │
                         │   (Frontend)    │
                         └────────┬────────┘
                                  │
                                  ▼
                    ┌─────────────────────────┐
                    │     media_endpoints     │
                    │   POST /api/upload      │
                    └─────────────┬───────────┘
                                  │
         ┌────────────────────────┼────────────────────────┐
         │                        │                        │
         ▼                        ▼                        ▼
   ┌───────────┐          ┌───────────────┐         ┌──────────────┐
   │    S3     │          │  recordings   │         │ Speechmatics │
   │  Storage  │          │    (tabla)    │         │     API      │
   │ (archivo) │          │  (metadata)   │         │(transcripción)│
   └───────────┘          └───────────────┘         └──────┬───────┘
                                                           │
                          ┌────────────────────────────────┤
                          │                                │
                          ▼                                ▼
                   ┌──────────────┐               ┌──────────────┐
                   │transcriptions│               │   summaries  │
                   │   (tabla)    │               │   (tabla)    │
                   │ texto+JSONB  │               │ resúmenes IA │
                   └──────┬───────┘               └──────────────┘
                          │
                          ▼
                 ┌────────────────────┐
                 │   vector_pipeline  │
                 │                    │
                 │ 1. Chunking TOON   │
                 │ 2. Gen. Embeddings │
                 │ 3. Build Metadata  │
                 └─────────┬──────────┘
                           │
          ┌────────────────┼────────────────┐
          │                │                │
          ▼                ▼                ▼
   ┌────────────┐   ┌────────────┐   ┌──────────────┐
   │  Pinecone  │◄──│pinecone_   │   │ recording_   │
   │    VDB     │   │ vectors    │   │ participants │
   │ (vectores) │   │  (tabla)   │   │   (tabla)    │
   └─────┬──────┘   └────────────┘   └──────────────┘
         │
         │
         ▼
┌─────────────────────────────────────────────────────────┐
│                    RAG CHAT FLOW                        │
│  ─────────────────────────────────────────────────────  │
│                                                         │
│   Usuario pregunta                                      │
│         │                                               │
│         ▼                                               │
│   ┌───────────────┐                                     │
│   │ rag_service   │                                     │
│   │ • Valida rol  │                                     │
│   │ • Aplica      │                                     │
│   │   filtros     │                                     │
│   └───────┬───────┘                                     │
│           │                                             │
│           ▼                                             │
│   ┌───────────────┐     ┌───────────────┐              │
│   │   Pinecone    │────▶│   Contexto    │              │
│   │   (búsqueda)  │     │  enriquecido  │              │
│   └───────────────┘     └───────┬───────┘              │
│                                 │                       │
│                                 ▼                       │
│                         ┌───────────────┐              │
│                         │    OpenAI     │              │
│                         │  (respuesta)  │              │
│                         └───────────────┘              │
│                                                         │
└─────────────────────────────────────────────────────────┘
```

---

## 📚 Referencias de Archivos

| Componente | Archivo Principal |
|------------|-------------------|
| Conexión BD | `backend/database.py` |
| Esquema SQL | `backend/schema.sql` |
| Servicio Recordings | `backend/recording_service.py` |
| Servicio Teams | `backend/team_service.py` |
| Servicio Usuarios | `backend/users_service.py` |
| Permisos | `backend/permission_service.py` |
| Config Pinecone | `backend/vectorstore/config.py` |
| Servicio Pinecone | `backend/vectorstore/pinecone_service.py` |
| Pipeline Vectores | `backend/vector_pipeline.py` |
| Servicio RAG | `backend/rag/rag_service.py` |
| Endpoints DB | `endpoints/db_endpoints.py` |
| Endpoints Búsqueda | `endpoints/search_endpoints.py` |

---

## 🔧 Variables de Entorno Requeridas

```env
# Base de Datos (Supabase)
DATABASE_URL=postgresql://user:pass@host:5432/dbname

# Pinecone
PINECONE_API_KEY=your-pinecone-api-key
PINECONE_INDEX_NAME=audio-summarizer-index
PINECONE_ENVIRONMENT=us-east-1

# APIs de IA
OPENAI_API_KEY=your-openai-api-key
SPEECHMATICS_API_KEY=your-speechmatics-api-key

# S3 Storage (Opcional)
AWS_ACCESS_KEY_ID=your-aws-key
AWS_SECRET_ACCESS_KEY=your-aws-secret
S3_BUCKET_NAME=your-bucket
```

---

*Documento generado el 8 de Diciembre de 2025*

