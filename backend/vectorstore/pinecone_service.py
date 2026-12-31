"""
Servicio de Pinecone para AudioSummarizer
Maneja embeddings, almacenamiento y busqueda semantica de transcripciones

Usa configuracion centralizada desde config.py
"""
import os
import sys
import logging
import time
from typing import List, Dict, Optional, Any
from datetime import datetime
import hashlib

from pinecone import Pinecone, ServerlessSpec, CloudProvider, AwsRegion, Metric

# Agregar path para importar config desde raiz
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from config import config
from backend.vectorstore.config import EMBEDDING_DIMENSION

logger = logging.getLogger(__name__)

# Cache del cliente de Pinecone
_pinecone_cache = {
    'api_key': None,
    'client': None,
    'index': None,
    'inference': None
}


def _get_pinecone_client(api_key: str = None) -> Pinecone:
    """Obtiene el cliente de Pinecone, con cache"""
    if api_key is None:
        api_key = config.PINECONE_API_KEY
    
    if not api_key:
        raise ValueError("PINECONE_API_KEY no esta configurada")
    
    if _pinecone_cache['api_key'] != api_key or _pinecone_cache['client'] is None:
        _pinecone_cache['client'] = Pinecone(api_key=api_key)
        _pinecone_cache['api_key'] = api_key
        logger.info("Cliente de Pinecone configurado")
    
    return _pinecone_cache['client']


def _get_pinecone_index(index_name: str = None, api_key: str = None):
    """Obtiene el indice de Pinecone"""
    if index_name is None:
        index_name = config.PINECONE_INDEX_NAME
    
    pc = _get_pinecone_client(api_key)
    
    if _pinecone_cache['index'] is None:
        if not pc.has_index(name=index_name):
            raise ValueError(
                f"El indice '{index_name}' no existe. Inicializalo primero con backend/vectorstore/init_index.py"
            )
        
        index_host = pc.describe_index(name=index_name)["host"]
        _pinecone_cache['index'] = pc.Index(host=index_host)
        logger.info(f"Conectado al indice '{index_name}'")
    
    return _pinecone_cache['index']


def crear_indice_si_no_existe(
    index_name: str = None,
    dimension: int = None,
    metric: str = "cosine",
    api_key: str = None
) -> bool:
    """Crea un indice de Pinecone si no existe"""
    if index_name is None:
        index_name = config.PINECONE_INDEX_NAME
    if dimension is None:
        dimension = EMBEDDING_DIMENSION
    
    pc = _get_pinecone_client(api_key)
    
    if pc.has_index(name=index_name):
        logger.info(f"Indice '{index_name}' ya existe")
        return False
    
    try:
        pc.create_index(
            name=index_name,
            dimension=dimension,
            metric=Metric.COSINE if metric == "cosine" else metric,
            spec=ServerlessSpec(
                cloud=CloudProvider.AWS,
                region=AwsRegion.US_EAST_1
            )
        )
        logger.info(f"Indice '{index_name}' creado exitosamente")
        time.sleep(2)
        return True
    except Exception as e:
        logger.error(f"Error al crear indice: {str(e)}")
        raise


# GENERACION DE EMBEDDINGS

def _get_pinecone_inference(api_key: str = None):
    """Obtiene el cliente de Pinecone Inference desde cache"""
    try:
        if api_key is None:
            api_key = config.PINECONE_API_KEY
        
        if not api_key:
            raise ValueError("PINECONE_API_KEY no esta configurada")
    
        if _pinecone_cache['inference'] is None or _pinecone_cache['api_key'] != api_key:
            pc = _get_pinecone_client(api_key)
            _pinecone_cache['inference'] = pc.inference
            logger.info("Cliente de Pinecone Inference configurado para embeddings")
        
        return _pinecone_cache['inference']
    except Exception as e:
        logger.error(f"Error al configurar Pinecone Inference: {str(e)}")
        raise


# ==========================================
# PINECONE ASSISTANT (BETA) INTEGRATION
# ==========================================

def get_or_create_assistant(
    assistant_name: str, 
    instructions: str = "Answer in polite, short sentences. Use American English spelling and vocabulary.", 
    api_key: str = None
) -> Any:
    """
    Obtiene o crea un asistente de Pinecone (Beta).
    """
    pc = _get_pinecone_client(api_key)
    
    try:
        assistants_list = pc.assistant.list_assistants()
        for assistant in assistants_list:
            if assistant.name == assistant_name:
                logger.info(f"Asistente '{assistant_name}' encontrado.")
                return pc.assistant.describe_assistant(assistant_name)
        
        logger.info(f"Creando asistente '{assistant_name}'...")
        new_assistant = pc.assistant.create_assistant(
            assistant_name=assistant_name, 
            instructions=instructions, 
            timeout=30 
        )
        logger.info(f"Asistente '{assistant_name}' creado exitosamente.")
        return new_assistant
        
    except Exception as e:
        logger.error(f"Error al obtener/crear asistente Pinecone: {str(e)}")
        raise


def upload_file_to_assistant(
    assistant_name: str,
    file_path: str,
    api_key: str = None
) -> Any:
    """Sube un archivo al asistente de Pinecone para que lo indexe."""
    pc = _get_pinecone_client(api_key)
    
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Archivo no encontrado: {file_path}")
        
    try:
        logger.info(f"Subiendo archivo {file_path} al asistente '{assistant_name}'...")
        response = pc.assistant.upload_file(
            assistant_name=assistant_name,
            file_path=file_path,
            timeout=90
        )
        logger.info(f"Archivo subido correctamente: {response}")
        return response
    except Exception as e:
        logger.error(f"Error subiendo archivo al asistente: {str(e)}")
        raise


def chat_with_assistant(
    assistant_name: str,
    query: str,
    api_key: str = None
) -> str:
    """Envia una pregunta al asistente de Pinecone y obtiene la respuesta."""
    pc = _get_pinecone_client(api_key)
    
    try:
        assistant = pc.assistant.Assistant(assistant_name=assistant_name)
        response = assistant.chat(messages=[{"role": "user", "content": query}])
        
        if hasattr(response, 'message') and hasattr(response.message, 'content'):
            return response.message.content
        elif isinstance(response, dict) and 'message' in response:
             return response['message'].get('content', str(response))
        
        return str(response)
        
    except Exception as e:
        logger.error(f"Error en chat con asistente: {str(e)}")
        return f"Error al consultar asistente: {str(e)}"


def generar_embedding(texto: str, model: str = None) -> Optional[List[float]]:
    """
    Genera un embedding para el texto dado usando Pinecone Inference
    
    Args:
        texto (str): Texto a convertir en embedding
        model (str): Modelo a usar (por defecto: config.PINECONE_EMBEDDING_MODEL)
    
    Returns:
        List[float]: Vector de embedding de 1024 dimensiones
    """
    if not texto or not texto.strip():
        logger.error("Texto vacio para generar embedding")
        return None
    
    texto = texto[:config.MAX_TEXT_LENGTH]
    
    try:
        inference = _get_pinecone_inference()
        if not model:
            model = config.PINECONE_EMBEDDING_MODEL
        
        response = inference.embed(
            model=model,
            inputs=[texto],
            parameters={"input_type": "passage", "truncate": "END"}
        )
        
        embedding = response[0]['values']
        logger.debug(f"Embedding generado con Pinecone Inference (dim: {len(embedding)})")
        return embedding
        
    except Exception as e:
        logger.error(f"Error al generar embedding: {str(e)}")
        raise


def generar_embeddings_batch(textos: List[str], model: str = None) -> List[Optional[List[float]]]:
    """
    Genera embeddings para multiples textos usando Pinecone Inference
    
    Args:
        textos (List[str]): Lista de textos
        model (str): Modelo a usar (por defecto: config.PINECONE_EMBEDDING_MODEL)
    
    Returns:
        List[Optional[List[float]]]: Lista de embeddings de 1024 dimensiones cada uno
    """
    try:
        inference = _get_pinecone_inference()
        textos_truncados = [t[:config.MAX_TEXT_LENGTH] for t in textos if t and t.strip()]
        
        if not model:
            model = config.PINECONE_EMBEDDING_MODEL
        
        response = inference.embed(
            model=model,
            inputs=textos_truncados,
            parameters={"input_type": "passage", "truncate": "END"}
        )
        
        embeddings = [item['values'] for item in response]
        logger.info(f"Batch de {len(embeddings)} embeddings generado con Pinecone Inference")
        return embeddings
        
    except Exception as e:
        logger.error(f"Error en batch de embeddings: {str(e)}")
        raise


# ALMACENAMIENTO EN PINECONE

def construir_metadata(
    id_audio: str,
    id_reunion: str,
    id_usuarios: List[str],
    fecha: str,
    hora: str,
    transcripcion: str,
    resumen: str,
    duracion_segundos: int,
    num_hablantes: int,
    idioma: str = "es",
    **kwargs
) -> Dict[str, Any]:
    """
    Construye el diccionario de metadata para Pinecone.
    
    NOTA: Esta funcion es LEGACY. El pipeline principal (vector_pipeline.py) 
    usa campos diferentes para consistencia:
    - user_id: int (propietario de la grabacion)
    - recording_id: int (ID de la grabacion)
    - team_ids: List[str] (equipos asociados)
    
    Args:
        id_audio (str): ID unico del audio
        id_reunion (str): ID de la reunion
        id_usuarios (List[str]): Lista de IDs de usuarios participantes
        fecha (str): Fecha en formato YYYY-MM-DD
        hora (str): Hora en formato HH:MM:SS
        transcripcion (str): Texto completo de la transcripcion
        resumen (str): Resumen del audio
        duracion_segundos (int): Duracion en segundos
        num_hablantes (int): Numero de hablantes
        idioma (str): Codigo del idioma
        **kwargs: Campos adicionales opcionales
    
    Returns:
        Dict: Metadata estructurada
    """
    # Metadata base requerida
    metadata = {
        "id_audio": id_audio,
        "id_reunion": id_reunion,
        "id_usuarios": id_usuarios,  # Array de strings (LEGACY - usar user_id en nuevo codigo)
        
        # Temporal
        "fecha": fecha,
        "hora": hora,
        "timestamp": int(datetime.strptime(f"{fecha} {hora}", "%Y-%m-%d %H:%M:%S").timestamp()),
        "dia_semana": datetime.strptime(fecha, "%Y-%m-%d").strftime("%A").lower(),
        "transcripcion_completa": transcripcion[:3000],
        "resumen": resumen[:1000],
        "duracion_segundos": duracion_segundos,
        "num_hablantes": num_hablantes,
        "idioma": idioma,
    }
    
    campos_opcionales = [
        "keywords", "entidades", "temas", "sentimiento",
        "tipo_reunion", "departamento", "proyecto",
        "s3_url", "filename_original", "formato_audio",
        "titulo_reunion", "descripcion", "etiquetas",
        "nivel_confidencialidad",
        # Campos nuevos consistentes con vector_pipeline
        "user_id", "recording_id", "team_ids"
    ]
    
    for campo in campos_opcionales:
        if campo in kwargs and kwargs[campo] is not None:
            metadata[campo] = kwargs[campo]
    
    return metadata


def almacenar_transcripcion(
    id_audio: str,
    transcripcion: str,
    metadata: Dict[str, Any],
    namespace: str = "transcripciones",
    index_name: str = None,
    api_key: str = None,
    vector_id: Optional[str] = None,
) -> Optional[str]:
    """Almacena una transcripcion en Pinecone"""
    try:
        logger.info("Generando embedding para fragmento %s", id_audio)
        embedding = generar_embedding(transcripcion)
        
        if embedding is None:
            logger.error("No se pudo generar embedding")
            return None
        
        idx = _get_pinecone_index(index_name, api_key)
        
        if not vector_id:
            vector_id = metadata.get("id") or f"audio_{id_audio}_{int(time.time())}"
        
        vector = {
            "id": vector_id,
            "values": embedding,
            "metadata": metadata
        }
        
        logger.info(f"Almacenando vector {vector_id} en namespace '{namespace}'")
        idx.upsert(vectors=[vector], namespace=namespace)
        
        logger.info("Vector %s almacenado exitosamente", vector_id)
        return vector_id
        
    except Exception as e:
        logger.error(f"Error al almacenar transcripcion: {str(e)}")
        return None


def almacenar_transcripciones_batch(
    transcripciones: List[Dict[str, Any]],
    namespace: str = "transcripciones",
    batch_size: int = 100,
    index_name: str = None,
    api_key: str = None
) -> Dict[str, int]:
    """Almacena multiples transcripciones en batch"""
    success_count = 0
    failed_count = 0
    
    try:
        textos = [t['transcripcion'] for t in transcripciones]
        embeddings = generar_embeddings_batch(textos)
        
        idx = _get_pinecone_index(index_name, api_key)
        
        vectors = []
        for i, trans in enumerate(transcripciones):
            if embeddings[i] is None:
                logger.warning(f"Embedding fallido para {trans['id_audio']}")
                failed_count += 1
                continue
            
            vector_id = f"audio_{trans['id_audio']}_{int(time.time())}_{i}"
            vectors.append({
                "id": vector_id,
                "values": embeddings[i],
                "metadata": trans['metadata']
            })
        
        for i in range(0, len(vectors), batch_size):
            batch = vectors[i:i + batch_size]
            idx.upsert(vectors=batch, namespace=namespace)
            success_count += len(batch)
            logger.info(f"Batch {i // batch_size + 1}: {len(batch)} vectores almacenados")
        
        logger.info(f"Batch completo: {success_count} exitos, {failed_count} fallos")
        return {"success": success_count, "failed": failed_count}
        
    except Exception as e:
        logger.error(f"Error en almacenamiento batch: {str(e)}")
        return {"success": success_count, "failed": failed_count}


# BUSQUEDA SEMANTICA

def buscar_similares(
    query: str,
    top_k: int = None,
    filtros: Dict[str, Any] = None,
    namespace: str = "transcripciones",
    include_metadata: bool = True,
    index_name: str = None,
    api_key: str = None
) -> List[Dict[str, Any]]:
    """
    Busca transcripciones similares usando busqueda semantica
    
    Args:
        query (str): Texto de busqueda
        top_k (int): Numero de resultados a retornar
        filtros (Dict): Filtros de metadata. Pinecone requiere operadores explicitos.
            Ejemplos:
            - {"user_id": {"$eq": 123}}  # Grabaciones de un usuario
            - {"team_ids": {"$in": ["1", "2"]}}  # Grabaciones de equipos
            - {"$or": [{"user_id": {"$eq": 123}}, {"team_ids": {"$in": ["1"]}}]}  # Combinado
        namespace (str): Namespace de Pinecone
        include_metadata (bool): Incluir metadata en resultados
        index_name (str): Nombre del indice
        api_key (str): API key
    
    Returns:
        List[Dict]: Lista de resultados con score y metadata
    """
    if top_k is None:
        top_k = config.DEFAULT_TOP_K
    
    try:
        if not query or not query.strip():
            logger.warning("Query vacia recibida en buscar_similares")
            return []
        
        if top_k <= 0 or top_k > 100:
            logger.warning(f"top_k invalido: {top_k}, usando valor por defecto")
            top_k = config.DEFAULT_TOP_K
        
        logger.info(f"Buscando: '{query[:50]}...' con filtros: {filtros}")
        query_embedding = generar_embedding(query)
        
        if query_embedding is None:
            logger.error("No se pudo generar embedding de la query")
            return []
        
        idx = _get_pinecone_index(index_name, api_key)
        
        clean_filtros = filtros if filtros and len(filtros) > 0 else None
        
        results = idx.query(
            vector=query_embedding,
            top_k=top_k,
            namespace=namespace,
            filter=clean_filtros,
            include_metadata=include_metadata
        )
        
        matches = []
        for match in results.get("matches", []):
            matches.append({
                "id": match["id"],
                "score": match["score"],
                "metadata": match.get("metadata", {})
            })
        
        logger.info(f"Encontrados {len(matches)} resultados")
        return matches
        
    except Exception as e:
        logger.error(f"Error en busqueda: {str(e)}", exc_info=True)
        return []


def buscar_por_usuario(
    query: str,
    user_id: int,
    top_k: int = None,
    namespace: str = "transcripciones",
    **kwargs
) -> List[Dict[str, Any]]:
    """
    Busca transcripciones donde participo un usuario especifico
    
    Args:
        query (str): Texto de busqueda
        user_id (int): ID del usuario (propietario de la grabacion)
        top_k (int): Numero de resultados
        namespace (str): Namespace
        **kwargs: Argumentos adicionales para buscar_similares
    
    Returns:
        List[Dict]: Resultados filtrados por usuario
    """
    if top_k is None:
        top_k = config.DEFAULT_TOP_K
    
    # Usar $eq explicito para Pinecone
    # El campo en metadata es 'user_id' (entero), no 'id_usuarios'
    filtros = {
        "user_id": {"$eq": user_id}
    }
    
    return buscar_similares(
        query=query,
        top_k=top_k,
        filtros=filtros,
        namespace=namespace,
        **kwargs
    )


def buscar_cross_reuniones(
    query: str,
    fecha_inicio: str = None,
    fecha_fin: str = None,
    top_k: int = 10,
    namespace: str = "transcripciones",
    **kwargs
) -> Dict[str, Any]:
    """Busqueda cross-reuniones para supervisores, agrupa resultados por reunion"""
    filtros = {}
    
    if fecha_inicio and fecha_fin:
        ts_inicio = int(datetime.strptime(fecha_inicio, "%Y-%m-%d").timestamp())
        ts_fin = int(datetime.strptime(fecha_fin, "%Y-%m-%d").timestamp())
        filtros["timestamp"] = {"$gte": ts_inicio, "$lte": ts_fin}
    elif fecha_inicio:
        ts_inicio = int(datetime.strptime(fecha_inicio, "%Y-%m-%d").timestamp())
        filtros["timestamp"] = {"$gte": ts_inicio}
    elif fecha_fin:
        ts_fin = int(datetime.strptime(fecha_fin, "%Y-%m-%d").timestamp())
        filtros["timestamp"] = {"$lte": ts_fin}
    
    resultados = buscar_similares(
        query=query,
        top_k=top_k,
        filtros=filtros,
        namespace=namespace,
        **kwargs
    )
    
    reuniones_dict = {}
    for resultado in resultados:
        id_reunion = resultado["metadata"].get("id_reunion")
        if id_reunion not in reuniones_dict:
            reuniones_dict[id_reunion] = {
                "id_reunion": id_reunion,
                "fecha": resultado["metadata"].get("fecha"),
                "relevancia_promedio": 0,
                "num_fragmentos": 0,
                "fragmentos": []
            }
        
        reuniones_dict[id_reunion]["fragmentos"].append(resultado)
        reuniones_dict[id_reunion]["num_fragmentos"] += 1
    
    for reunion in reuniones_dict.values():
        scores = [f["score"] for f in reunion["fragmentos"]]
        reunion["relevancia_promedio"] = sum(scores) / len(scores)
    
    reuniones_list = sorted(
        reuniones_dict.values(),
        key=lambda x: x["relevancia_promedio"],
        reverse=True
    )
    
    return {
        "total_reuniones": len(reuniones_list),
        "reuniones": reuniones_list
    }


# UTILIDADES

def obtener_estadisticas_indice(
    namespace: str = None,
    index_name: str = None,
    api_key: str = None
) -> Dict[str, Any]:
    """Obtiene estadisticas del indice de Pinecone"""
    try:
        idx = _get_pinecone_index(index_name, api_key)
        stats = idx.describe_index_stats()
        
        if namespace:
            namespace_stats = stats.get("namespaces", {}).get(namespace, {})
            return {
                "namespace": namespace,
                "vector_count": namespace_stats.get("vector_count", 0)
            }
        
        return {
            "total_vector_count": stats.get("total_vector_count", 0),
            "namespaces": stats.get("namespaces", {})
        }
    except Exception as e:
        logger.error(f"Error al obtener estadisticas: {str(e)}")
        return {}


def eliminar_transcripcion(
    vector_id: str,
    namespace: str = "transcripciones",
    index_name: str = None,
    api_key: str = None
) -> bool:
    """Elimina una transcripcion de Pinecone"""
    try:
        idx = _get_pinecone_index(index_name, api_key)
        idx.delete(ids=[vector_id], namespace=namespace)
        logger.info(f"Vector {vector_id} eliminado")
        return True
    except Exception as e:
        logger.error(f"Error al eliminar vector: {str(e)}")
        return False


def eliminar_por_filtro(
    filtros: Dict[str, Any],
    namespace: str = "transcripciones",
    index_name: str = None,
    api_key: str = None
) -> bool:
    """
    Elimina vectores que coincidan con los filtros
    
    Args:
        filtros (Dict): Filtros de metadata
        namespace (str): Namespace
        index_name (str): Nombre del indice
        api_key (str): API key
    
    Returns:
        bool: True si se eliminaron correctamente
    """
    try:
        idx = _get_pinecone_index(index_name, api_key)
        idx.delete(filter=filtros, namespace=namespace)
        logger.info(f"Vectores eliminados con filtros: {filtros}")
        return True
    except Exception as e:
        logger.error(f"Error al eliminar por filtro: {str(e)}")
        return False


# ==========================================
# BATCH INDEXING OPTIMIZADO
# ==========================================

def index_chunks_batch(
    vectors_data: List[Dict[str, Any]],
    namespace: str = "transcripciones",
    recording_id: int = None,
    batch_size: int = 50,
    index_name: str = None,
    api_key: str = None
) -> Dict[str, Any]:
    """
    Indexa multiples chunks en batch para OPTIMIZAR tiempo de procesamiento.
    
    En lugar de generar embeddings y hacer upsert uno por uno (N llamadas HTTP),
    esta funcion:
    1. Genera TODOS los embeddings en UNA sola llamada (batch embedding)
    2. Hace upsert de TODOS los vectores en UNA sola llamada (batch upsert)
    
    Mejora de rendimiento: ~70-80% reduccion en tiempo de indexacion.
    
    Args:
        vectors_data: Lista de dicts con {vector_id, text, metadata}
        namespace: Namespace de Pinecone
        recording_id: ID de grabacion (para logging)
        batch_size: Tamano maximo de batch para upsert
        index_name: Nombre del indice
        api_key: API key
        
    Returns:
        Dict con indexed_count, failed_count, errors
    """
    if not vectors_data:
        return {"indexed_count": 0, "failed_count": 0, "errors": []}
    
    start_time = time.time()
    errors = []
    
    try:
        # 1. Extraer todos los textos para batch embedding
        texts = [vd.get("text", "")[:8000] for vd in vectors_data]
        valid_indices = [i for i, t in enumerate(texts) if t and t.strip()]
        
        if not valid_indices:
            return {"indexed_count": 0, "failed_count": len(vectors_data), "errors": ["No valid texts"]}
        
        valid_texts = [texts[i] for i in valid_indices]
        
        # 2. OPTIMIZACION: Generar TODOS los embeddings en UNA llamada batch
        logger.info(f"Generando {len(valid_texts)} embeddings en batch para recording {recording_id}")
        embeddings_start = time.time()
        
        try:
            embeddings = generar_embeddings_batch(valid_texts)
            embeddings_time = time.time() - embeddings_start
            logger.info(f"Embeddings batch completado en {embeddings_time:.2f}s ({len(embeddings)} embeddings)")
        except Exception as emb_err:
            logger.error(f"Error en batch embedding: {emb_err}")
            return {"indexed_count": 0, "failed_count": len(vectors_data), "errors": [str(emb_err)]}
        
        if not embeddings or len(embeddings) != len(valid_texts):
            return {"indexed_count": 0, "failed_count": len(vectors_data), "errors": ["Embedding count mismatch"]}
        
        # 3. Preparar vectores para upsert batch
        vectors_to_upsert = []
        for emb_idx, orig_idx in enumerate(valid_indices):
            if embeddings[emb_idx] is None:
                errors.append(f"Embedding nulo para chunk {orig_idx}")
                continue
            
            vd = vectors_data[orig_idx]
            vectors_to_upsert.append({
                "id": vd["vector_id"],
                "values": embeddings[emb_idx],
                "metadata": vd["metadata"]
            })
        
        if not vectors_to_upsert:
            return {"indexed_count": 0, "failed_count": len(vectors_data), "errors": errors}
        
        # 4. OPTIMIZACION: Upsert en BATCH (no uno por uno)
        idx = _get_pinecone_index(index_name, api_key)
        upsert_start = time.time()
        
        indexed_count = 0
        for i in range(0, len(vectors_to_upsert), batch_size):
            batch = vectors_to_upsert[i:i + batch_size]
            try:
                idx.upsert(vectors=batch, namespace=namespace)
                indexed_count += len(batch)
                logger.debug(f"Batch upsert: {len(batch)} vectores")
            except Exception as upsert_err:
                errors.append(f"Error en upsert batch {i//batch_size}: {str(upsert_err)}")
                logger.error(f"Error en upsert batch: {upsert_err}")
        
        upsert_time = time.time() - upsert_start
        total_time = time.time() - start_time
        
        logger.info(
            f"Indexacion batch completada para recording {recording_id}: "
            f"{indexed_count}/{len(vectors_data)} chunks en {total_time:.2f}s "
            f"(embeddings: {embeddings_time:.2f}s, upsert: {upsert_time:.2f}s)"
        )
        
        return {
            "indexed_count": indexed_count,
            "failed_count": len(vectors_data) - indexed_count,
            "errors": errors if errors else None,
            "timing": {
                "total_seconds": round(total_time, 2),
                "embeddings_seconds": round(embeddings_time, 2),
                "upsert_seconds": round(upsert_time, 2)
            }
        }
        
    except Exception as e:
        logger.error(f"Error en index_chunks_batch: {str(e)}", exc_info=True)
        return {
            "indexed_count": 0,
            "failed_count": len(vectors_data),
            "errors": [str(e)]
        }
