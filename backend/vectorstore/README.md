# Módulo Pinecone - AudioSummarizer

Vector Database para búsqueda semántica de transcripciones de audio.

## Descripción

Este módulo proporciona integración con Pinecone para:
- Almacenar transcripciones como vectores (embeddings)
- Búsqueda semántica por contenido
- Búsquedas filtradas por usuario (control de acceso)
- Búsquedas cross-reuniones para supervisores

## Estructura de Archivos

```
backend/vectorstore/
├── __init__.py                    # Exports del módulo
├── pinecone_service.py            # Servicio principal
├── config.py                      # Configuración centralizada
├── init_index.py                  # Script de inicialización
├── test_pinecone.py               # Suite de pruebas
└── README.md                      # Este archivo
```

## Instalación

### 1. Instalar dependencias

```bash
pip install -r ../../requirements.txt
```

Dependencias principales:
- `pinecone-client>=5.0.0` - Cliente de Pinecone
- `openai>=1.0.0` - Para embeddings (recomendado)

### 2. Configurar variables de entorno

Crear archivo `backend/.env` con:

```bash
# Pinecone (REQUERIDO)
PINECONE_API_KEY=your_pinecone_api_key_here
PINECONE_INDEX_NAME=audio-summarizer-index

# OpenAI (RECOMENDADO para embeddings)
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_EMBEDDING_MODEL=text-embedding-3-small

# Configuración de embeddings
EMBEDDING_PROVIDER=auto  # auto, openai
EMBEDDING_DIMENSION=1536  # 1536 para OpenAI
```

### 3. Inicializar el índice

```bash
cd backend/vectorstore
python init_index.py
```

Este script:
- Valida la configuración
- Crea el índice de Pinecone
- Muestra estadísticas
- Proporciona instrucciones de uso

## Uso Rápido

### Importar el módulo

```python
from backend.pinecone import (
    almacenar_transcripcion,
    buscar_similares,
    buscar_por_usuario,
    construir_metadata
)
```

### Almacenar una transcripción

```python
from datetime import datetime

# 1. Construir metadata
metadata = construir_metadata(
    id_audio="audio_123",
    id_reunion="reunion_456",
    id_usuarios=["user_1", "user_2"],
    fecha=datetime.now().strftime("%Y-%m-%d"),
    hora=datetime.now().strftime("%H:%M:%S"),
    transcripcion="Texto completo de la transcripción...",
    resumen="Resumen de la reunión",
    duracion_segundos=1800,
    num_hablantes=2,
    idioma="es",
    keywords=["presupuesto", "proyecto"],
    tipo_reunion="interna"
)

# 2. Almacenar en Pinecone
exito = almacenar_transcripcion(
    id_audio="audio_123",
    transcripcion="Texto completo...",
    metadata=metadata,
    namespace="transcripciones"
)
```

### Búsqueda semántica general

```python
resultados = buscar_similares(
    query="¿Qué se discutió sobre presupuesto?",
    top_k=5,
    namespace="transcripciones"
)

for resultado in resultados:
    print(f"Score: {resultado['score']:.4f}")
    print(f"Reunión: {resultado['metadata']['id_reunion']}")
    print(f"Resumen: {resultado['metadata']['resumen']}")
```

### Búsqueda por usuario (control de acceso)

```python
# Solo retorna reuniones donde participó el usuario
resultados = buscar_por_usuario(
    query="proyecto de marketing",
    user_id="user_123",
    top_k=5
)
```

### Búsqueda cross-reuniones (supervisores)

```python
resultado = buscar_cross_reuniones(
    query="presupuesto",
    fecha_inicio="2024-01-01",
    fecha_fin="2024-12-31",
    top_k=10
)

print(f"Total reuniones: {resultado['total_reuniones']}")

for reunion in resultado['reuniones']:
    print(f"Reunión: {reunion['id_reunion']}")
    print(f"Fecha: {reunion['fecha']}")
    print(f"Relevancia: {reunion['relevancia_promedio']:.4f}")
    print(f"Fragmentos: {reunion['num_fragmentos']}")
```

## Estructura de Metadata

Campos almacenados para cada transcripción:

```python
metadata = {
    # Identificadores
    "id_audio": str,           # ID único del audio
    "id_reunion": str,         # ID de la reunión
    "id_usuarios": [str],      # Lista de IDs de participantes
    
    # Temporal
    "fecha": str,              # YYYY-MM-DD
    "hora": str,               # HH:MM:SS
    "timestamp": int,          # Unix timestamp
    "dia_semana": str,         # lunes, martes, etc.
    
    # Contenido
    "transcripcion_completa": str,  # Primeros 3000 chars
    "resumen": str,                 # Primeros 1000 chars
    
    # Audio
    "duracion_segundos": int,
    "num_hablantes": int,
    "idioma": str,
    
    # Opcionales
    "keywords": [str],
    "tipo_reunion": str,
    "departamento": str,
    "proyecto": str,
    "s3_url": str,
    # ... más campos personalizados
}
```

## Funciones Disponibles

### Gestión de Índice

- `crear_indice_si_no_existe()` - Crea el índice de Pinecone
- `obtener_estadisticas_indice()` - Obtiene stats del índice

### Embeddings

- `generar_embedding(texto)` - Genera un embedding
- `generar_embeddings_batch(textos)` - Batch de embeddings

### Almacenamiento

- `construir_metadata(...)` - Construye metadata estructurada
- `almacenar_transcripcion(...)` - Almacena una transcripción
- `almacenar_transcripciones_batch(...)` - Batch de transcripciones

### Búsqueda

- `buscar_similares(query, ...)` - Búsqueda semántica general
- `buscar_por_usuario(query, user_id, ...)` - Filtrada por usuario
- `buscar_cross_reuniones(query, ...)` - Cross-reuniones con agregación

### Eliminación

- `eliminar_transcripcion(vector_id)` - Elimina por ID
- `eliminar_por_filtro(filtros)` - Elimina por metadata

## Testing

Ejecutar la suite de pruebas completa:

```bash
cd backend/vectorstore
python diagnostics.py
```

Tests incluidos:
1. ✅ Validación de configuración
2. ✅ Creación de índice
3. ✅ Generación de embeddings
4. ✅ Almacenamiento de transcripciones
5. ✅ Búsqueda semántica
6. ✅ Búsqueda por usuario
7. ✅ Búsqueda cross-reuniones
8. ✅ Estadísticas del índice

## Arquitectura

### Flujo de Datos

```
Audio → Transcripción → Embedding → Pinecone
                     ↓
                  Metadata
                     ↓
              Base de Datos
```

### Proveedores de Embeddings

| Proveedor | Dimensión | Costo | Recomendación |
|-----------|-----------|-------|---------------|
| OpenAI text-embedding-3-small | 1536 | $0.02/1M tokens | ✅ Recomendado |

### Namespaces

- `transcripciones` - Transcripciones completas (default)
- `resumenes` - Solo resúmenes
- `chunks` - Transcripciones fragmentadas
- `test_namespace` - Para pruebas

## Roles y Permisos

### Usuario Regular
```python
# Solo ve sus reuniones
filtros = {"id_usuarios": {"$in": [user_id]}}
```

### Supervisor
```python
# Ve todas las reuniones, puede buscar cross-reuniones
# Sin filtros por usuario
```

### Administrador
```python
# Acceso total + capacidad de eliminar
eliminar_por_filtro({"tipo_reunion": "test"})
```

## Optimizaciones

### Chunking (para transcripciones largas)

Si la transcripción excede 8000 caracteres:

```python
# Dividir en chunks con overlap
chunks = dividir_en_chunks(
    texto=transcripcion,
    chunk_size=1000,
    overlap=200
)

# Almacenar cada chunk
for i, chunk in enumerate(chunks):
    metadata['chunk_index'] = i
    almacenar_transcripcion(...)
```

### Batch Processing

Para múltiples transcripciones:

```python
transcripciones = [
    {"id_audio": "...", "transcripcion": "...", "metadata": {...}},
    {"id_audio": "...", "transcripcion": "...", "metadata": {...}},
    # ...
]

resultado = almacenar_transcripciones_batch(
    transcripciones=transcripciones,
    batch_size=100
)

print(f"Éxitos: {resultado['success']}")
print(f"Fallos: {resultado['failed']}")
```

## Troubleshooting

### Error: "PINECONE_API_KEY no está configurada"

Solución: Crear `backend/.env` con tu API key de Pinecone.

### Error: "No hay proveedor de embeddings disponible"

Solución: Configurar `OPENAI_API_KEY`.

### Error: "El índice no existe"

Solución: Ejecutar `python backend/vectorstore/init_index.py` para crear el índice.

### Embeddings lentos

Solución: Usar batch processing con `generar_embeddings_batch()`.

### Metadata demasiado grande

Solución: Los campos se truncan automáticamente según `METADATA_LIMITS` en `config.py`.

## Próximos Pasos (Fases Siguientes)

- [ ] FASE 2: Integrar con `/api/process`
- [ ] FASE 3: Sistema de autenticación
- [ ] FASE 4: Nuevos endpoints de búsqueda
- [ ] FASE 5: RAG mejorado para chat
- [ ] FASE 6: Integración con S3

## Recursos

- [Documentación Pinecone](https://docs.pinecone.io/)
- [OpenAI Embeddings](https://platform.openai.com/docs/guides/embeddings)

## Soporte

Para issues o preguntas sobre este módulo:
1. Revisar este README
2. Ejecutar `python test_pinecone.py`
3. Revisar logs en los archivos de servicio


