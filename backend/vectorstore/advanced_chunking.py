"""
Estrategias avanzadas de Chunking/Slicing para mejorar la recuperación
de información en búsquedas vectoriales.

Técnicas implementadas:
1. Multi-Scale Chunking (diferentes granularidades)
2. Sliding Window con overlap semántico
3. Sentence-Aware Chunking
4. Hierarchical Chunking
5. Query Expansion para búsquedas
"""

import re
import logging
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ChunkMetadata:
    """Metadata enriquecida para cada chunk"""
    chunk_id: str
    level: str  # 'micro', 'standard', 'macro'
    start_idx: int
    end_idx: int
    overlap_prev: int
    overlap_next: int
    parent_chunk_id: Optional[str] = None
    sentence_count: int = 0
    word_count: int = 0


# ═══════════════════════════════════════════════════════════════════════════════
# 1. SENTENCE-AWARE CHUNKING (Respeta límites de oraciones)
# ═══════════════════════════════════════════════════════════════════════════════

def split_into_sentences(text: str) -> List[str]:
    """
    Divide texto en oraciones respetando puntuación.
    Maneja casos especiales como abreviaciones y números.
    """
    if not text:
        return []
    
    # Lista de abreviaciones comunes que NO terminan oración
    abbreviations = {
        'dr', 'sr', 'sra', 'lic', 'ing', 'etc', 'vs', 'mr', 'mrs', 'ms', 
        'jr', 'prof', 'inc', 'ltd', 'corp', 'co', 'no', 'vol', 'ref',
        'fig', 'p', 'pp', 'ed', 'eds', 'e.g', 'i.e', 'a.m', 'p.m'
    }
    
    # Primero, proteger abreviaciones reemplazándolas temporalmente
    protected_text = text
    placeholder_map = {}
    
    for i, abbr in enumerate(abbreviations):
        # Buscar abreviación seguida de punto (case insensitive)
        import re as regex_module
        pattern = regex_module.compile(rf'\b({abbr})\.', regex_module.IGNORECASE)
        placeholder = f"__ABBR_{i}__"
        
        def replacer(match):
            placeholder_map[placeholder] = match.group(0)
            return match.group(1) + placeholder
        
        protected_text = pattern.sub(replacer, protected_text)
    
    # Ahora dividir por puntuación de fin de oración
    # Patrón simple: punto, interrogación o exclamación seguido de espacio
    sentences_raw = re.split(r'(?<=[.!?])\s+', protected_text)
    
    # Restaurar abreviaciones
    sentences = []
    for sent in sentences_raw:
        restored = sent
        for placeholder, original in placeholder_map.items():
            restored = restored.replace(placeholder, '.')
        if restored.strip():
            sentences.append(restored.strip())
    
    return sentences


def sentence_aware_chunking(
    text: str,
    max_chunk_size: int = 1500,
    min_chunk_size: int = 200,
    overlap_sentences: int = 2
) -> List[Dict[str, Any]]:
    """
    Crea chunks que NUNCA cortan oraciones a la mitad.
    
    Ventajas:
    - Preserva contexto semántico completo
    - Mejor coherencia en embeddings
    - Overlap basado en oraciones, no caracteres
    
    Args:
        text: Texto a dividir
        max_chunk_size: Tamaño máximo en caracteres
        min_chunk_size: Tamaño mínimo en caracteres
        overlap_sentences: Número de oraciones de overlap
    
    Returns:
        Lista de chunks con metadata
    """
    sentences = split_into_sentences(text)
    
    if not sentences:
        return []
    
    chunks = []
    current_chunk = []
    current_size = 0
    chunk_idx = 0
    
    for i, sentence in enumerate(sentences):
        sentence_size = len(sentence)
        
        # Si agregar esta oración excede el máximo y ya tenemos contenido
        if current_size + sentence_size > max_chunk_size and current_chunk:
            # Guardar chunk actual
            chunk_text = ' '.join(current_chunk)
            chunks.append({
                'text': chunk_text,
                'index': chunk_idx,
                'sentence_start': i - len(current_chunk),
                'sentence_end': i - 1,
                'char_count': len(chunk_text),
                'sentence_count': len(current_chunk),
                'level': 'standard'
            })
            chunk_idx += 1
            
            # Iniciar nuevo chunk con overlap de oraciones
            overlap_start = max(0, len(current_chunk) - overlap_sentences)
            current_chunk = current_chunk[overlap_start:] + [sentence]
            current_size = sum(len(s) for s in current_chunk) + len(current_chunk) - 1
        else:
            current_chunk.append(sentence)
            current_size += sentence_size + 1  # +1 por el espacio
    
    # Guardar último chunk si tiene contenido suficiente
    if current_chunk and current_size >= min_chunk_size:
        chunk_text = ' '.join(current_chunk)
        chunks.append({
            'text': chunk_text,
            'index': chunk_idx,
            'sentence_start': len(sentences) - len(current_chunk),
            'sentence_end': len(sentences) - 1,
            'char_count': len(chunk_text),
            'sentence_count': len(current_chunk),
            'level': 'standard'
        })
    elif current_chunk and chunks:
        # Si es muy pequeño, agregarlo al chunk anterior
        chunks[-1]['text'] += ' ' + ' '.join(current_chunk)
        chunks[-1]['sentence_end'] = len(sentences) - 1
        chunks[-1]['char_count'] = len(chunks[-1]['text'])
        chunks[-1]['sentence_count'] += len(current_chunk)
    
    return chunks


# ═══════════════════════════════════════════════════════════════════════════════
# 2. MULTI-SCALE CHUNKING (Múltiples granularidades)
# ═══════════════════════════════════════════════════════════════════════════════

def multi_scale_chunking(
    text: str,
    scales: Dict[str, int] = None
) -> List[Dict[str, Any]]:
    """
    Crea chunks en MÚLTIPLES escalas para capturar diferentes niveles de contexto.
    
    Estrategia:
    - MICRO (500 chars): Detalles específicos, datos puntuales
    - STANDARD (1500 chars): Contexto normal de conversación
    - MACRO (4000 chars): Contexto amplio, temas generales
    
    Esto permite:
    - Queries específicas → Match con chunks micro
    - Queries generales → Match con chunks macro
    - Queries normales → Match con chunks standard
    
    Args:
        text: Texto completo a dividir
        scales: Dict con escalas personalizadas
    
    Returns:
        Lista de chunks etiquetados por escala
    """
    if scales is None:
        scales = {
            'micro': 500,
            'standard': 1500,
            'macro': 4000
        }
    
    all_chunks = []
    
    for scale_name, chunk_size in scales.items():
        # Overlap proporcional al tamaño
        overlap = int(chunk_size * 0.2)  # 20% de overlap
        
        chunks = sliding_window_chunk(text, chunk_size, overlap)
        
        for i, chunk in enumerate(chunks):
            all_chunks.append({
                'text': chunk,
                'index': i,
                'level': scale_name,
                'chunk_size': chunk_size,
                'char_count': len(chunk),
                'scale_id': f"{scale_name}_{i}"
            })
    
    return all_chunks


def sliding_window_chunk(text: str, window_size: int, step_size: int) -> List[str]:
    """
    Chunking con ventana deslizante clásico.
    
    Args:
        text: Texto a dividir
        window_size: Tamaño de la ventana
        step_size: Paso entre ventanas (window_size - overlap)
    
    Returns:
        Lista de chunks
    """
    if not text:
        return []
    
    chunks = []
    start = 0
    
    while start < len(text):
        end = min(start + window_size, len(text))
        chunk = text[start:end].strip()
        
        if chunk:
            chunks.append(chunk)
        
        # Si llegamos al final, terminar
        if end >= len(text):
            break
        
        start += step_size
    
    return chunks


# ═══════════════════════════════════════════════════════════════════════════════
# 3. HIERARCHICAL CHUNKING (Padre-Hijo)
# ═══════════════════════════════════════════════════════════════════════════════

def hierarchical_chunking(
    text: str,
    parent_size: int = 3000,
    child_size: int = 500,
    child_overlap: int = 100
) -> Tuple[List[Dict], List[Dict]]:
    """
    Crea una estructura jerárquica de chunks: PADRES y HIJOS.
    
    Estrategia:
    1. Los PADRES contienen el contexto amplio
    2. Los HIJOS son sub-chunks para búsqueda precisa
    3. Al encontrar un hijo, se puede recuperar el padre para más contexto
    
    Flujo de búsqueda:
    Query → Match con HIJO (precisión) → Recuperar PADRE (contexto)
    
    Returns:
        Tuple: (parent_chunks, child_chunks)
    """
    # Crear chunks padre
    parents = []
    children = []
    parent_idx = 0
    
    for i in range(0, len(text), parent_size):
        parent_text = text[i:i + parent_size].strip()
        
        if not parent_text:
            continue
        
        parent_id = f"parent_{parent_idx}"
        
        parents.append({
            'id': parent_id,
            'text': parent_text,
            'index': parent_idx,
            'level': 'parent',
            'char_start': i,
            'char_end': min(i + parent_size, len(text)),
            'child_count': 0  # Se actualiza después
        })
        
        # Crear hijos dentro de este padre
        child_idx = 0
        for j in range(0, len(parent_text), child_size - child_overlap):
            child_text = parent_text[j:j + child_size].strip()
            
            if not child_text or len(child_text) < 50:
                continue
            
            children.append({
                'id': f"child_{parent_idx}_{child_idx}",
                'text': child_text,
                'index': child_idx,
                'level': 'child',
                'parent_id': parent_id,
                'parent_index': parent_idx,
                'relative_start': j,
                'relative_end': min(j + child_size, len(parent_text))
            })
            child_idx += 1
        
        # Actualizar conteo de hijos
        parents[-1]['child_count'] = child_idx
        parent_idx += 1
    
    return parents, children


# ═══════════════════════════════════════════════════════════════════════════════
# 4. CONTEXTUAL WINDOW CHUNKING (Ventana con contexto)
# ═══════════════════════════════════════════════════════════════════════════════

def contextual_window_chunking(
    dialogues: List[Dict[str, Any]],
    window_size: int = 5,
    step_size: int = 3,
    include_summary: bool = True
) -> List[Dict[str, Any]]:
    """
    Crea chunks de diálogos con ventana deslizante Y contexto previo resumido.
    
    Cada chunk incluye:
    - Diálogos principales (window_size)
    - Resumen del contexto anterior
    - Indicador de continuidad
    
    Esto permite:
    - Búsquedas que encuentren conversaciones específicas
    - Mantener el hilo de la conversación
    - No perder referencias a lo dicho antes
    
    Args:
        dialogues: Lista de diálogos [{speaker, text, timestamp}, ...]
        window_size: Número de diálogos por ventana
        step_size: Paso entre ventanas
        include_summary: Incluir resumen del contexto previo
    """
    if not dialogues:
        return []
    
    chunks = []
    chunk_idx = 0
    
    for i in range(0, len(dialogues), step_size):
        # Diálogos de la ventana actual
        window_dialogues = dialogues[i:i + window_size]
        
        if not window_dialogues:
            break
        
        # Construir texto principal
        main_text_parts = []
        speakers_in_chunk = set()
        
        for d in window_dialogues:
            speaker = d.get('speaker', 'Unknown')
            text = d.get('text', '')
            speakers_in_chunk.add(speaker)
            main_text_parts.append(f"[{speaker}]: {text}")
        
        main_text = '\n'.join(main_text_parts)
        
        # Contexto previo (resumen de diálogos anteriores)
        context_summary = ""
        if include_summary and i > 0:
            prev_dialogues = dialogues[max(0, i - 3):i]  # Últimos 3 diálogos previos
            if prev_dialogues:
                prev_texts = [f"{d.get('speaker', '?')}: {d.get('text', '')[:50]}..." 
                             for d in prev_dialogues]
                context_summary = "CONTEXTO PREVIO: " + " | ".join(prev_texts)
        
        # Indicador de continuidad
        has_prev = i > 0
        has_next = i + window_size < len(dialogues)
        
        chunks.append({
            'text': main_text,
            'index': chunk_idx,
            'context_summary': context_summary,
            'dialogue_start_idx': i,
            'dialogue_end_idx': min(i + window_size - 1, len(dialogues) - 1),
            'dialogue_count': len(window_dialogues),
            'speakers': list(speakers_in_chunk),
            'has_previous': has_prev,
            'has_next': has_next,
            'level': 'dialogue_window'
        })
        
        chunk_idx += 1
        
        # Si llegamos al final, terminar
        if i + window_size >= len(dialogues):
            break
    
    return chunks


# ═══════════════════════════════════════════════════════════════════════════════
# 5. QUERY EXPANSION (Expandir queries para mejor match)
# ═══════════════════════════════════════════════════════════════════════════════

def expand_query_for_search(
    query: str,
    add_variations: bool = True,
    add_context_hints: bool = True
) -> List[str]:
    """
    Expande una query en múltiples variaciones para mejorar el recall.
    
    Estrategia:
    - Query original
    - Variación con sinónimos/reformulación
    - Variación con contexto añadido
    
    En búsqueda vectorial, se pueden:
    1. Hacer múltiples queries y combinar resultados
    2. Promediar embeddings de las queries
    3. Usar la query expandida como concatenación
    
    Args:
        query: Query original del usuario
        add_variations: Añadir variaciones gramaticales
        add_context_hints: Añadir hints de contexto
    
    Returns:
        Lista de queries expandidas
    """
    queries = [query]
    
    if add_variations:
        # Añadir forma interrogativa si no la tiene
        if not query.strip().endswith('?'):
            queries.append(f"¿{query}?")
        
        # Añadir prefijos comunes de búsqueda
        prefixes = [
            "Información sobre",
            "Detalles de",
            "Contexto de",
            "¿Qué se dijo sobre"
        ]
        
        for prefix in prefixes:
            if not query.lower().startswith(prefix.lower()):
                queries.append(f"{prefix} {query}")
    
    if add_context_hints:
        # Añadir hints de contexto de reunión
        context_hints = [
            "En la reunión se mencionó",
            "Durante la conversación sobre",
            "Los participantes hablaron de"
        ]
        
        for hint in context_hints:
            queries.append(f"{hint} {query}")
    
    return queries


def create_hybrid_query_embedding(
    queries: List[str],
    embed_function,
    weight_original: float = 0.6
) -> List[float]:
    """
    Crea un embedding híbrido combinando múltiples queries.
    
    Estrategia: Weighted Average
    - Query original tiene mayor peso (60%)
    - Variaciones comparten el resto del peso
    
    Args:
        queries: Lista de queries (original + variaciones)
        embed_function: Función que genera embeddings
        weight_original: Peso del embedding original
    
    Returns:
        Embedding combinado
    """
    if not queries:
        return []
    
    embeddings = []
    weights = []
    
    # Embedding original
    original_emb = embed_function(queries[0])
    embeddings.append(original_emb)
    weights.append(weight_original)
    
    # Embeddings de variaciones
    if len(queries) > 1:
        remaining_weight = 1.0 - weight_original
        variation_weight = remaining_weight / (len(queries) - 1)
        
        for q in queries[1:]:
            emb = embed_function(q)
            embeddings.append(emb)
            weights.append(variation_weight)
    
    # Calcular promedio ponderado
    if not embeddings:
        return []
    
    dimension = len(embeddings[0])
    combined = [0.0] * dimension
    
    for emb, weight in zip(embeddings, weights):
        for i in range(dimension):
            combined[i] += emb[i] * weight
    
    return combined


# ═══════════════════════════════════════════════════════════════════════════════
# 6. LATE CHUNKING (Chunking después de embedding - experimental)
# ═══════════════════════════════════════════════════════════════════════════════

def late_chunking_strategy(
    text: str,
    embed_function,
    chunk_size: int = 1000,
    pooling: str = 'mean'
) -> List[Dict[str, Any]]:
    """
    LATE CHUNKING: Genera embedding del texto COMPLETO y luego lo divide.
    
    Concepto:
    1. El modelo procesa TODO el texto (contexto completo)
    2. Se extraen los token embeddings correspondientes a cada chunk
    3. Cada chunk tiene un embedding "informado" por el contexto global
    
    Ventaja: Los chunks conocen el contexto completo
    Desventaja: Requiere acceso a token-level embeddings
    
    NOTA: Esta es una implementación simplificada.
    La versión completa requiere modelos que expongan token embeddings.
    
    Args:
        text: Texto completo
        embed_function: Función de embedding (idealmente con token output)
        chunk_size: Tamaño de chunks
        pooling: Estrategia de pooling ('mean', 'max', 'first')
    
    Returns:
        Chunks con embeddings contextualizados
    """
    # Dividir en chunks primero (para referencia)
    chunks = sliding_window_chunk(text, chunk_size, chunk_size - 200)
    
    # En una implementación real:
    # 1. Tokenizar texto completo
    # 2. Pasar por modelo para obtener token embeddings
    # 3. Mapear tokens a chunks
    # 4. Aplicar pooling a tokens de cada chunk
    
    # Implementación simplificada: embedding por chunk con contexto
    result = []
    
    for i, chunk in enumerate(chunks):
        # Añadir contexto al embedding
        context_prefix = ""
        if i > 0:
            # Incluir final del chunk anterior para contexto
            prev_chunk = chunks[i-1]
            context_prefix = prev_chunk[-200:] + " ... "
        
        context_suffix = ""
        if i < len(chunks) - 1:
            # Incluir inicio del chunk siguiente para contexto
            next_chunk = chunks[i+1]
            context_suffix = " ... " + next_chunk[:200]
        
        # El texto para embedding incluye contexto
        embedding_text = context_prefix + chunk + context_suffix
        
        result.append({
            'text': chunk,  # Solo el chunk para mostrar
            'embedding_text': embedding_text,  # Texto completo para embedding
            'index': i,
            'has_context': bool(context_prefix or context_suffix),
            'level': 'late_chunk'
        })
    
    return result


# ═══════════════════════════════════════════════════════════════════════════════
# 7. OVERLAP STRATEGIES (Diferentes estrategias de overlap)
# ═══════════════════════════════════════════════════════════════════════════════

class OverlapStrategy:
    """Estrategias de overlap para diferentes casos de uso"""
    
    @staticmethod
    def fixed_overlap(chunk_size: int, overlap_chars: int) -> int:
        """Overlap fijo en caracteres"""
        return overlap_chars
    
    @staticmethod
    def percentage_overlap(chunk_size: int, percentage: float = 0.2) -> int:
        """Overlap como porcentaje del chunk"""
        return int(chunk_size * percentage)
    
    @staticmethod
    def sentence_boundary_overlap(text: str, chunk_end: int, target_overlap: int) -> int:
        """
        Ajusta overlap para terminar en límite de oración.
        Busca el punto más cercano al overlap deseado.
        """
        # Buscar hacia atrás desde chunk_end - target_overlap
        search_start = max(0, chunk_end - target_overlap - 100)
        search_end = chunk_end - target_overlap + 100
        
        search_text = text[search_start:min(search_end, len(text))]
        
        # Buscar último punto, ?, ! en el rango
        last_sentence_end = -1
        for punct in ['. ', '? ', '! ']:
            pos = search_text.rfind(punct)
            if pos > last_sentence_end:
                last_sentence_end = pos
        
        if last_sentence_end > 0:
            return chunk_end - (search_start + last_sentence_end + 2)
        
        return target_overlap  # Fallback a overlap original


# ═══════════════════════════════════════════════════════════════════════════════
# 8. CHUNK QUALITY METRICS (Métricas de calidad)
# ═══════════════════════════════════════════════════════════════════════════════

def calculate_chunk_quality(chunk: str) -> Dict[str, float]:
    """
    Calcula métricas de calidad de un chunk para filtrar chunks pobres.
    
    Returns:
        Dict con métricas de calidad
    """
    if not chunk:
        return {'quality_score': 0.0}
    
    # Métricas básicas
    word_count = len(chunk.split())
    char_count = len(chunk)
    sentence_count = len(split_into_sentences(chunk))
    
    # Densidad de información
    # Menos palabras de función = más información
    function_words = {'el', 'la', 'los', 'las', 'de', 'en', 'y', 'a', 'que', 
                      'es', 'un', 'una', 'por', 'con', 'para', 'del', 'al',
                      'the', 'a', 'an', 'in', 'on', 'at', 'to', 'for', 'of'}
    
    words = chunk.lower().split()
    content_words = [w for w in words if w not in function_words and len(w) > 2]
    info_density = len(content_words) / max(len(words), 1)
    
    # Completitud (termina en puntuación)
    ends_complete = chunk.strip()[-1] in '.!?' if chunk.strip() else False
    
    # Coherencia (proporción de oraciones completas)
    complete_sentences = sum(1 for s in split_into_sentences(chunk) 
                            if len(s.split()) > 3)
    coherence = complete_sentences / max(sentence_count, 1)
    
    # Score compuesto
    quality_score = (
        info_density * 0.3 +
        coherence * 0.3 +
        (1.0 if ends_complete else 0.5) * 0.2 +
        min(word_count / 100, 1.0) * 0.2  # Penalizar chunks muy cortos
    )
    
    return {
        'quality_score': round(quality_score, 3),
        'word_count': word_count,
        'char_count': char_count,
        'sentence_count': sentence_count,
        'info_density': round(info_density, 3),
        'coherence': round(coherence, 3),
        'ends_complete': ends_complete
    }


def filter_low_quality_chunks(
    chunks: List[Dict[str, Any]],
    min_quality: float = 0.4,
    min_words: int = 10
) -> List[Dict[str, Any]]:
    """
    Filtra chunks de baja calidad antes de indexar.
    
    Args:
        chunks: Lista de chunks
        min_quality: Score mínimo de calidad
        min_words: Mínimo de palabras
    
    Returns:
        Chunks filtrados con métricas añadidas
    """
    filtered = []
    
    for chunk in chunks:
        text = chunk.get('text', '')
        metrics = calculate_chunk_quality(text)
        
        if (metrics['quality_score'] >= min_quality and 
            metrics['word_count'] >= min_words):
            chunk['quality_metrics'] = metrics
            filtered.append(chunk)
        else:
            logger.debug(f"Chunk filtrado por baja calidad: {metrics}")
    
    logger.info(f"Chunks filtrados: {len(chunks)} → {len(filtered)}")
    return filtered


# ═══════════════════════════════════════════════════════════════════════════════
# EJEMPLO DE USO INTEGRADO
# ═══════════════════════════════════════════════════════════════════════════════

def create_comprehensive_chunks(
    text: str,
    dialogues: List[Dict] = None,
    strategy: str = 'multi_scale'
) -> List[Dict[str, Any]]:
    """
    Función principal que combina múltiples estrategias de chunking.
    
    Estrategias disponibles:
    - 'sentence_aware': Respeta límites de oraciones
    - 'multi_scale': Múltiples granularidades
    - 'hierarchical': Estructura padre-hijo
    - 'dialogue_window': Para conversaciones
    - 'combined': Combina sentence_aware + multi_scale
    
    Args:
        text: Texto a procesar
        dialogues: Diálogos estructurados (opcional)
        strategy: Estrategia a usar
    
    Returns:
        Lista de chunks procesados y filtrados
    """
    chunks = []
    
    if strategy == 'sentence_aware':
        chunks = sentence_aware_chunking(text)
        
    elif strategy == 'multi_scale':
        chunks = multi_scale_chunking(text)
        
    elif strategy == 'hierarchical':
        parents, children = hierarchical_chunking(text)
        # Indexar ambos pero marcar la relación
        chunks = parents + children
        
    elif strategy == 'dialogue_window' and dialogues:
        chunks = contextual_window_chunking(dialogues)
        
    elif strategy == 'combined':
        # Combinar sentence-aware con escalas
        base_chunks = sentence_aware_chunking(text, max_chunk_size=1500)
        
        # Añadir chunks macro para contexto amplio
        macro_chunks = sentence_aware_chunking(text, max_chunk_size=4000)
        for c in macro_chunks:
            c['level'] = 'macro'
        
        chunks = base_chunks + macro_chunks
    
    else:
        # Default: sentence-aware
        chunks = sentence_aware_chunking(text)
    
    # Filtrar chunks de baja calidad
    chunks = filter_low_quality_chunks(chunks)
    
    return chunks


# ═══════════════════════════════════════════════════════════════════════════════
# DOCUMENTACIÓN DE ESTRATEGIAS
# ═══════════════════════════════════════════════════════════════════════════════

STRATEGY_DOCS = """
╔═══════════════════════════════════════════════════════════════════════════════╗
║                    GUÍA DE ESTRATEGIAS DE CHUNKING                            ║
╠═══════════════════════════════════════════════════════════════════════════════╣
║                                                                               ║
║  1. SENTENCE-AWARE CHUNKING                                                   ║
║     ─────────────────────────────────────────────────────────────────────     ║
║     Cuándo usar: Textos narrativos, documentos, transcripciones planas        ║
║     Ventaja: Nunca corta ideas a la mitad                                     ║
║     Desventaja: Chunks de tamaño variable                                     ║
║                                                                               ║
║  2. MULTI-SCALE CHUNKING                                                      ║
║     ─────────────────────────────────────────────────────────────────────     ║
║     Cuándo usar: Cuando las queries pueden ser de diferente especificidad     ║
║     Ventaja: Captura información a diferentes niveles                         ║
║     Desventaja: Más vectores = más costo de almacenamiento                    ║
║                                                                               ║
║  3. HIERARCHICAL CHUNKING                                                     ║
║     ─────────────────────────────────────────────────────────────────────     ║
║     Cuándo usar: Documentos largos donde se necesita contexto amplio          ║
║     Ventaja: Match preciso + contexto disponible                              ║
║     Desventaja: Requiere lógica adicional en búsqueda                         ║
║                                                                               ║
║  4. DIALOGUE WINDOW CHUNKING                                                  ║
║     ─────────────────────────────────────────────────────────────────────     ║
║     Cuándo usar: Conversaciones, reuniones, entrevistas                       ║
║     Ventaja: Preserva flujo conversacional                                    ║
║     Desventaja: Específico para contenido dialogado                           ║
║                                                                               ║
║  5. LATE CHUNKING                                                             ║
║     ─────────────────────────────────────────────────────────────────────     ║
║     Cuándo usar: Cuando el contexto global es crítico                         ║
║     Ventaja: Embeddings informados por todo el documento                      ║
║     Desventaja: Requiere modelos especiales / más procesamiento               ║
║                                                                               ║
╚═══════════════════════════════════════════════════════════════════════════════╝
"""

if __name__ == "__main__":
    print(STRATEGY_DOCS)

