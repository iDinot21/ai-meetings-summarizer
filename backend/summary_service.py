"""
Servicio de generacion de resumenes
Adaptado de generar_resumen.py para uso como servicio

Usa configuracion centralizada desde config.py
Prompts cargados desde SummarySystemPrompt.xml
"""

from datetime import datetime
import logging
import os
import sys
import xml.etree.ElementTree as ET

# Agregar path para importar config desde raiz
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from config import config
from backend.agents.openai_service import chat_messages_with_openai

logger = logging.getLogger(__name__)

# ============================================================================
# CARGA DE PROMPTS DESDE XML
# ============================================================================

SUMMARY_PROMPT_PATH = os.path.join(os.path.dirname(__file__), "SummarySystemPrompt.xml")
_PROMPT_CACHE = {}


def _load_prompts_from_xml():
    """
    Carga y cachea todos los prompts desde SummarySystemPrompt.xml
    Returns:
        dict: Diccionario con los prompts parseados
    Raises:
        FileNotFoundError: Si el archivo XML no existe
        ET.ParseError: Si el XML esta malformado
    """
    global _PROMPT_CACHE
    
    if _PROMPT_CACHE:
        return _PROMPT_CACHE
    
    tree = ET.parse(SUMMARY_PROMPT_PATH)
    root = tree.getroot()
    
    # Parsear EditSummaryPrompt
    edit_prompt = root.find("EditSummaryPrompt")
    if edit_prompt is not None:
        _PROMPT_CACHE["edit_summary"] = _build_prompt_from_element(edit_prompt)
    
    # Parsear ChatPrompt
    chat_prompt = root.find("ChatPrompt")
    if chat_prompt is not None:
        _PROMPT_CACHE["chat"] = _build_prompt_from_element(chat_prompt)
    
    # Parsear RawContextPrompt
    raw_prompt = root.find("RawContextPrompt")
    if raw_prompt is not None:
        _PROMPT_CACHE["raw_context"] = _build_prompt_from_element(raw_prompt)
    
    logger.info("Prompts cargados correctamente desde SummarySystemPrompt.xml")
    
    return _PROMPT_CACHE


def _build_prompt_from_element(element):
    """
    Construye un string de prompt a partir de un elemento XML
    """
    parts = []
    
    # Context
    context = element.find("context")
    if context is not None and context.text:
        parts.append(context.text.strip())
    
    # Objectives
    objectives = element.find("objectives")
    if objectives is not None:
        obj_texts = [obj.text.strip() for obj in objectives.findall("objective") if obj.text]
        if obj_texts:
            parts.append("Objectives: " + " ".join(obj_texts))
    
    # Rules
    rules = element.find("rules")
    if rules is not None:
        rule_texts = [rule.text.strip() for rule in rules.findall("rule") if rule.text]
        if rule_texts:
            parts.append("Rules: " + " ".join(rule_texts))
    
    # Format guidelines
    guidelines = element.find("format_guidelines")
    if guidelines is not None:
        guide_texts = [g.text.strip() for g in guidelines.findall("guideline") if g.text]
        if guide_texts:
            parts.append("Format: " + " ".join(guide_texts))
    
    return " ".join(parts)


def get_prompt(prompt_type):
    """
    Obtiene un prompt especifico del cache
    
    Args:
        prompt_type (str): Tipo de prompt ('edit_summary', 'chat', 'raw_context')
    
    Returns:
        str: El prompt solicitado
    """
    prompts = _load_prompts_from_xml()
    return prompts.get(prompt_type, "")


def generar_resumen_basico(texto):
    """
    Genera un resumen basico del texto transcrito
    
    Args:
        texto (str): Texto de la transcripcion
    
    Returns:
        dict: Resumen basico con fecha
    """
    return {
        'fecha': datetime.now().strftime('%Y-%m-%d %H:%M')
    }


def extraer_informacion_hablantes(json_transcripcion):
    """
    Extrae informacion sobre los hablantes de la transcripcion JSON completa
    
    Args:
        json_transcripcion (dict): JSON completo de Speechmatics
    
    Returns:
        dict: Informacion de cada hablante (vacio ya que no se necesitan estadisticas)
    """
    return {}


def generar_resumen_completo(texto_transcrito, json_transcripcion):
    """
    Genera un resumen completo
    
    Args:
        texto_transcrito (str): Texto limpio de la transcripcion
        json_transcripcion (dict): JSON completo de Speechmatics con metadatos
    
    Returns:
        dict: Resumen completo
    """
    resumen_basico = generar_resumen_basico(texto_transcrito)
    
    resumen_completo = {
        'resumen_basico': {
            'fecha': resumen_basico['fecha']
        },
        'texto_completo': texto_transcrito
    }
    
    return resumen_completo


def editar_resumen_con_openai(instruccion, resumen_actual, contexto_transcripcion, api_key=None, model_name=None):
    """
    Edita o regenera el resumen basandose en instrucciones del usuario usando OpenAI.
    Prompt cargado desde SummarySystemPrompt.xml
    """
    api_key = api_key or config.OPENAI_API_KEY
    if not api_key:
        logger.warning("No se proporciono API key de OpenAI para editar resumen")
        return "Error: OPENAI_API_KEY no configurada"

    max_context = config.MAX_TEXT_LENGTH
    system_msg = get_prompt("edit_summary")
    
    user_msg = (
        "ORIGINAL TRANSCRIPTION:\n"
        f"{(contexto_transcripcion or '')[:max_context]}\n\n"
        "CURRENT SUMMARY:\n"
        f"{resumen_actual or ''}\n\n"
        "USER INSTRUCTION:\n"
        f"{instruccion or ''}\n\n"
        "EDITED SUMMARY:"
    )

    return chat_messages_with_openai(
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ],
        model_name=model_name,
        api_key=api_key,
    )


def chat_con_openai(mensaje, contexto_transcripcion, api_key=None, historial_chat=None, use_raw_context=False, model_name=None):
    """
    Chat sobre una transcripcion usando OpenAI.
    Prompts cargados desde SummarySystemPrompt.xml
    """
    api_key = api_key or config.OPENAI_API_KEY
    if not api_key:
        logger.warning("No se proporciono API key de OpenAI para chat")
        return "Error: OPENAI_API_KEY no configurada"

    max_context = config.MAX_TEXT_LENGTH

    if use_raw_context:
        system_msg = get_prompt("raw_context")
        user_msg = (
            f"{contexto_transcripcion or ''}\n\n"
            "USER QUESTION:\n"
            f"{mensaje or ''}\n\n"
            "Answer:"
        )
    else:
        system_msg = get_prompt("chat")
        user_msg = (
            "TRANSCRIPTION CONTEXT:\n"
            f"{(contexto_transcripcion or '')[:max_context]}\n\n"
            "USER QUESTION:\n"
            f"{mensaje or ''}\n\n"
            "Answer:"
        )

    messages = [{"role": "system", "content": system_msg}]
    # historial_chat se ignora por ahora para mantener compatibilidad y simplicidad.
    messages.append({"role": "user", "content": user_msg})

    return chat_messages_with_openai(messages=messages, model_name=model_name, api_key=api_key)


def generar_resumen_con_agente(transcription, agent_config, openai_api_key=None):
    """
    Genera un resumen usando un agente personalizado
    
    Args:
        transcription (str): Texto de la transcripcion
        agent_config (dict): Configuracion del agente personalizado
        openai_api_key (str): API key de OpenAI (opcional)
    
    Returns:
        str: Resumen generado por el agente
    """
    # Usar API keys de config si no se proporcionan
    if not openai_api_key:
        openai_api_key = config.OPENAI_API_KEY
    
    try:
        from backend.agents.agents_service import generate_with_agent
        
        return generate_with_agent(
            agent_config=agent_config,
            transcription=transcription,
            openai_api_key=openai_api_key
        )
    
    except ImportError:
        logger.error("agents.agents_service no esta disponible")
        return "Error: Servicio de agentes no disponible"
    except Exception as e:
        logger.error(f"Error al generar resumen con agente: {str(e)}")
        return f"Error: {str(e)}"


        
