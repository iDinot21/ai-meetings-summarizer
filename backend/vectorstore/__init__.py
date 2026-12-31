"""
Módulo de Pinecone para AudioSummarizer
Proporciona funcionalidades de vector database para búsqueda semántica
"""

from .pinecone_service import (
    # Gestion de indice
    crear_indice_si_no_existe,
    obtener_estadisticas_indice,
    
    # Embeddings
    generar_embedding,
    generar_embeddings_batch,
    
    # Almacenamiento
    construir_metadata,
    almacenar_transcripcion,
    almacenar_transcripciones_batch,
    
    # Batch Indexing (OPTIMIZADO)
    index_chunks_batch,
    
    # Busqueda
    buscar_similares,
    buscar_por_usuario,
    buscar_cross_reuniones,
    
    # Eliminacion
    eliminar_transcripcion,
    eliminar_por_filtro,
    
    # Assistant (Beta)
    get_or_create_assistant,
    upload_file_to_assistant,
    chat_with_assistant,
)

from .config import (
    PINECONE_INDEX_NAME,
    DEFAULT_NAMESPACE,
    DEFAULT_TOP_K,
    NAMESPACES,
    validar_configuracion,
    obtener_resumen_config,
    # Advanced chunking config
    DEFAULT_CHUNKING_STRATEGY,
    MULTI_SCALE_SIZES,
    ENABLE_QUERY_EXPANSION,
)

from .advanced_chunking import (
    # Estrategias de chunking
    sentence_aware_chunking,
    multi_scale_chunking,
    hierarchical_chunking,
    contextual_window_chunking,
    sliding_window_chunk,
    create_comprehensive_chunks,
    
    # Query Expansion
    expand_query_for_search,
    create_hybrid_query_embedding,
    
    # Utilidades
    split_into_sentences,
    calculate_chunk_quality,
    filter_low_quality_chunks,
    
    # Late chunking
    late_chunking_strategy,
    
    # Metadata
    ChunkMetadata,
    OverlapStrategy,
)

__version__ = "1.1.0"
__author__ = "AudioSummarizer Team"

__all__ = [
    # Indice
    "crear_indice_si_no_existe",
    "obtener_estadisticas_indice",
    
    # Embeddings
    "generar_embedding",
    "generar_embeddings_batch",
    
    # Almacenamiento
    "construir_metadata",
    "almacenar_transcripcion",
    "almacenar_transcripciones_batch",
    
    # Batch Indexing (OPTIMIZADO)
    "index_chunks_batch",
    
    # Busqueda
    "buscar_similares",
    "buscar_por_usuario",
    "buscar_cross_reuniones",
    
    # Eliminacion
    "eliminar_transcripcion",
    "eliminar_por_filtro",
    
    # Assistant (Beta)
    "get_or_create_assistant",
    "upload_file_to_assistant",
    "chat_with_assistant",
    
    # Config
    "PINECONE_INDEX_NAME",
    "DEFAULT_NAMESPACE",
    "DEFAULT_TOP_K",
    "NAMESPACES",
    "validar_configuracion",
    "obtener_resumen_config",
    "DEFAULT_CHUNKING_STRATEGY",
    "MULTI_SCALE_SIZES",
    "ENABLE_QUERY_EXPANSION",
    
    # Advanced Chunking Strategies
    "sentence_aware_chunking",
    "multi_scale_chunking",
    "hierarchical_chunking",
    "contextual_window_chunking",
    "sliding_window_chunk",
    "create_comprehensive_chunks",
    
    # Query Expansion
    "expand_query_for_search",
    "create_hybrid_query_embedding",
    
    # Chunking Utilities
    "split_into_sentences",
    "calculate_chunk_quality",
    "filter_low_quality_chunks",
    "late_chunking_strategy",
    "ChunkMetadata",
    "OverlapStrategy",
]

