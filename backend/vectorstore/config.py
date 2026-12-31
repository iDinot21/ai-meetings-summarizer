"""
Configuracion centralizada para Pinecone

Usa configuracion desde config.py en la raiz del proyecto,
y extiende con opciones especificas de vectorstore.
"""

import os
import sys

# Agregar path para importar config desde raiz
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from config import config as root_config

# ============================================================================
# CONFIGURACION DE PINECONE (desde config raiz)
# ============================================================================
PINECONE_API_KEY = root_config.PINECONE_API_KEY
PINECONE_INDEX_NAME = root_config.PINECONE_INDEX_NAME
PINECONE_ENVIRONMENT = root_config.PINECONE_ENVIRONMENT
PINECONE_EMBEDDING_MODEL = root_config.PINECONE_EMBEDDING_MODEL
EMBEDDING_DIMENSION = root_config.EMBEDDING_DIMENSION

# ============================================================================
# CONFIGURACION DE CHUNKING (desde config raiz)
# ============================================================================
MAX_TEXT_LENGTH = root_config.MAX_TEXT_LENGTH
CHUNK_OVERLAP = root_config.CHUNK_OVERLAP
CHUNK_SIZE = root_config.CHUNK_SIZE
DEFAULT_CHUNKING_STRATEGY = root_config.DEFAULT_CHUNKING_STRATEGY

# ============================================================================
# CONFIGURACION DE BUSQUEDA (desde config raiz)
# ============================================================================
DEFAULT_TOP_K = root_config.DEFAULT_TOP_K
MIN_SIMILARITY_THRESHOLD = root_config.MIN_SIMILARITY_THRESHOLD

# ============================================================================
# CONFIGURACION DE NAMESPACES
# ============================================================================
NAMESPACES = {
    "transcripciones": "transcripciones",  # Transcripciones completas
    "resumenes": "resumenes",  # Solo resumenes
    "chunks": "chunks",  # Transcripciones fragmentadas
}

DEFAULT_NAMESPACE = os.getenv("PINECONE_NAMESPACE", "transcripciones")

# ============================================================================
# CONFIGURACION DE CHUNKING CONTEXTUAL (TOON)
# ============================================================================
CONTEXT_WINDOW_SIZE = int(os.getenv("CONTEXT_WINDOW_SIZE", "3"))
MIN_CHUNK_DIALOGUES = int(os.getenv("MIN_CHUNK_DIALOGUES", "2"))
MAX_CHUNK_DIALOGUES = int(os.getenv("MAX_CHUNK_DIALOGUES", "8"))
MAX_CHUNK_CHARS = int(os.getenv("MAX_CHUNK_CHARS", "2000"))

# ============================================================================
# CONFIGURACION DE CHUNKING AVANZADO
# ============================================================================
MULTI_SCALE_SIZES = {
    "micro": int(os.getenv("CHUNK_SIZE_MICRO", "500")),
    "standard": int(os.getenv("CHUNK_SIZE_STANDARD", "1500")),
    "macro": int(os.getenv("CHUNK_SIZE_MACRO", "4000")),
}

PARENT_CHUNK_SIZE = int(os.getenv("PARENT_CHUNK_SIZE", "3000"))
CHILD_CHUNK_SIZE = int(os.getenv("CHILD_CHUNK_SIZE", "500"))
CHILD_CHUNK_OVERLAP = int(os.getenv("CHILD_CHUNK_OVERLAP", "100"))

DIALOGUE_WINDOW_SIZE = int(os.getenv("DIALOGUE_WINDOW_SIZE", "5"))
DIALOGUE_STEP_SIZE = int(os.getenv("DIALOGUE_STEP_SIZE", "3"))

SENTENCE_OVERLAP_COUNT = int(os.getenv("SENTENCE_OVERLAP_COUNT", "2"))
MIN_SENTENCE_CHUNK_SIZE = int(os.getenv("MIN_SENTENCE_CHUNK_SIZE", "200"))

MIN_CHUNK_QUALITY = float(os.getenv("MIN_CHUNK_QUALITY", "0.4"))
MIN_CHUNK_WORDS = int(os.getenv("MIN_CHUNK_WORDS", "10"))

# Query Expansion settings
ENABLE_QUERY_EXPANSION = os.getenv("ENABLE_QUERY_EXPANSION", "true").lower() == "true"
QUERY_EXPANSION_VARIATIONS = os.getenv("QUERY_EXPANSION_VARIATIONS", "true").lower() == "true"
QUERY_EXPANSION_CONTEXT_HINTS = os.getenv("QUERY_EXPANSION_CONTEXT_HINTS", "true").lower() == "true"
QUERY_ORIGINAL_WEIGHT = float(os.getenv("QUERY_ORIGINAL_WEIGHT", "0.6"))

# ============================================================================
# CONFIGURACION DE METADATA
# ============================================================================
METADATA_LIMITS = {
    "transcripcion_completa": 3000,
    "resumen": 1000,
    "descripcion": 500,
    "titulo_reunion": 200,
}

# ============================================================================
# CONFIGURACION DE BATCH PROCESSING
# ============================================================================
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "100"))
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "100"))


# ============================================================================
# VALIDACION DE CONFIGURACION
# ============================================================================

def validar_configuracion() -> dict:
    """
    Valida que la configuracion este completa
    
    Returns:
        dict: Estado de validacion con warnings y errores
    """
    errores = []
    warnings = []
    
    if not PINECONE_API_KEY:
        errores.append("PINECONE_API_KEY no esta configurada. Obten una en: https://app.pinecone.io/")
    else:
        warnings.append("Usando Pinecone Inference para embeddings (100% GRATIS, incluido con tu cuenta)")
    
    if not PINECONE_INDEX_NAME:
        errores.append("PINECONE_INDEX_NAME no esta configurado")
    
    return {
        "valido": len(errores) == 0,
        "errores": errores,
        "warnings": warnings
    }


def obtener_resumen_config() -> dict:
    """
    Obtiene un resumen de la configuracion actual
    
    Returns:
        dict: Resumen de configuracion
    """
    return {
        "pinecone": {
            "index_name": PINECONE_INDEX_NAME,
            "environment": PINECONE_ENVIRONMENT,
            "api_key_configurada": bool(PINECONE_API_KEY),
        },
        "embeddings": {
            "modelo": PINECONE_EMBEDDING_MODEL,
            "dimension": EMBEDDING_DIMENSION,
            "proveedor": "Pinecone Inference (GRATIS)",
        },
        "namespaces": NAMESPACES,
        "busqueda": {
            "top_k_default": DEFAULT_TOP_K,
            "similarity_threshold": MIN_SIMILARITY_THRESHOLD,
            "query_expansion": ENABLE_QUERY_EXPANSION,
        },
        "batch": {
            "upsert_size": BATCH_SIZE,
            "embedding_size": EMBEDDING_BATCH_SIZE
        },
        "chunking_avanzado": {
            "estrategia_default": DEFAULT_CHUNKING_STRATEGY,
            "multi_scale_sizes": MULTI_SCALE_SIZES,
            "hierarchical": {
                "parent_size": PARENT_CHUNK_SIZE,
                "child_size": CHILD_CHUNK_SIZE,
                "child_overlap": CHILD_CHUNK_OVERLAP,
            },
            "dialogue_window": {
                "window_size": DIALOGUE_WINDOW_SIZE,
                "step_size": DIALOGUE_STEP_SIZE,
            },
            "sentence_aware": {
                "overlap_sentences": SENTENCE_OVERLAP_COUNT,
                "min_chunk_size": MIN_SENTENCE_CHUNK_SIZE,
            },
            "quality": {
                "min_quality": MIN_CHUNK_QUALITY,
                "min_words": MIN_CHUNK_WORDS,
            }
        }
    }


if __name__ == "__main__":
    import json
    
    print("=== Configuracion de Pinecone ===\n")
    
    validacion = validar_configuracion()
    
    if not validacion["valido"]:
        print("ERRORES:")
        for error in validacion["errores"]:
            print(f"  - {error}")
        print()
    
    if validacion["warnings"]:
        print("WARNINGS:")
        for warning in validacion["warnings"]:
            print(f"  - {warning}")
        print()
    
    print("RESUMEN DE CONFIGURACION:")
    print(json.dumps(obtener_resumen_config(), indent=2))
