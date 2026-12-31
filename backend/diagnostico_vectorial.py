"""
Script de diagnóstico para el flujo vectorial y RAG.
Verifica configuración, conectividad y consistencia de datos.
"""

import os
import sys
import logging
from typing import Dict, Any, List

# Agregar backend al path
sys.path.append(os.path.dirname(__file__))

from vectorstore.config import validar_configuracion, obtener_resumen_config
from vectorstore.pinecone_service import (
    _get_pinecone_client,
    _get_pinecone_index,
    obtener_estadisticas_indice
)

logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)


def verificar_configuracion() -> Dict[str, Any]:
    """Verifica la configuración de Pinecone."""
    logger.info("Verificando configuración...")
    
    try:
        validacion = validar_configuracion()
        config = obtener_resumen_config()
        
        return {
            "status": "ok" if validacion["valido"] else "error",
            "validacion": validacion,
            "config": config
        }
    except Exception as e:
        return {
            "status": "error",
            "error": str(e)
        }


def verificar_conectividad() -> Dict[str, Any]:
    """Verifica la conectividad con Pinecone."""
    logger.info("Verificando conectividad con Pinecone...")
    
    try:
        # Intentar obtener cliente
        pc = _get_pinecone_client()
        
        # Intentar obtener índice
        index = _get_pinecone_index()
        
        # Obtener estadísticas
        stats = obtener_estadisticas_indice()
        
        return {
            "status": "ok",
            "connected": True,
            "stats": stats
        }
    except Exception as e:
        return {
            "status": "error",
            "connected": False,
            "error": str(e)
        }


def verificar_metadata_vectores() -> Dict[str, Any]:
    """Verifica la consistencia de metadata en vectores existentes."""
    logger.info("Verificando metadata de vectores...")
    
    try:
        from vectorstore.pinecone_service import _get_pinecone_index
        from vectorstore.config import DEFAULT_NAMESPACE
        
        index = _get_pinecone_index()
        
        # Realizar una búsqueda de prueba para obtener samples
        # Usamos un vector dummy para fetch
        import random
        dummy_vector = [random.random() for _ in range(1024)]
        
        results = index.query(
            vector=dummy_vector,
            top_k=10,
            namespace=DEFAULT_NAMESPACE,
            include_metadata=True
        )
        
        issues = []
        samples = []
        
        for match in results.get("matches", []):
            metadata = match.get("metadata", {})
            sample_info = {
                "id": match["id"],
                "score": match["score"],
                "has_team_ids": "team_ids" in metadata,
                "team_ids_type": type(metadata.get("team_ids")).__name__,
                "team_ids_value": metadata.get("team_ids", [])
            }
            samples.append(sample_info)
            
            # Verificar campos requeridos
            required_fields = ["recording_id", "user_id", "text"]
            for field in required_fields:
                if field not in metadata:
                    issues.append({
                        "vector_id": match["id"],
                        "issue": f"Missing required field: {field}"
                    })
            
            # Verificar tipo de team_ids
            team_ids = metadata.get("team_ids")
            if team_ids is not None and not isinstance(team_ids, list):
                issues.append({
                    "vector_id": match["id"],
                    "issue": f"team_ids is not a list: {type(team_ids).__name__}"
                })
            
            # Verificar valores en team_ids
            if isinstance(team_ids, list):
                for tid in team_ids:
                    if tid is None or tid == '' or tid == 'None':
                        issues.append({
                            "vector_id": match["id"],
                            "issue": f"Invalid team_id value: {tid}"
                        })
        
        return {
            "status": "ok" if len(issues) == 0 else "warning",
            "samples_checked": len(samples),
            "issues_found": len(issues),
            "issues": issues[:5],  # Primeros 5
            "samples": samples[:3]  # Primeros 3
        }
    except Exception as e:
        return {
            "status": "error",
            "error": str(e)
        }


def verificar_servicios() -> Dict[str, Any]:
    """Verifica que los servicios dependientes estén disponibles."""
    logger.info("Verificando servicios dependientes...")
    
    servicios = {}
    
    # Verificar base de datos
    try:
        from database import execute_query
        result = execute_query("SELECT 1")
        servicios["database"] = {"status": "ok", "connected": True}
    except Exception as e:
        servicios["database"] = {"status": "error", "error": str(e)}
    
    # Verificar OpenAI API
    try:
        openai_key = os.getenv("OPENAI_API_KEY")
        if openai_key:
            servicios["openai"] = {"status": "ok", "configured": True}
        else:
            servicios["openai"] = {"status": "warning", "configured": False, "message": "API key not set"}
    except Exception as e:
        servicios["openai"] = {"status": "error", "error": str(e)}
    
    # Verificar imports críticos
    try:
        from rag import perform_rag_chat
        from recording_service import get_recording_by_id
        from team_service import get_user_team_ids
        servicios["imports"] = {"status": "ok", "all_imported": True}
    except Exception as e:
        servicios["imports"] = {"status": "error", "error": str(e)}
    
    return servicios


def generar_reporte_completo() -> None:
    """Genera un reporte completo de diagnóstico."""
    print("\n" + "="*70)
    print("   DIAGNÓSTICO DEL FLUJO VECTORIAL Y RAG")
    print("="*70 + "\n")
    
    # 1. Configuración
    print("1. CONFIGURACIÓN")
    print("-" * 70)
    config_result = verificar_configuracion()
    if config_result["status"] == "ok":
        print("✅ Configuración válida")
        validacion = config_result["validacion"]
        if validacion.get("warnings"):
            for warning in validacion["warnings"]:
                print(f"   ⚠️  {warning}")
    else:
        print(f"❌ Error en configuración: {config_result.get('error')}")
    print()
    
    # 2. Conectividad
    print("2. CONECTIVIDAD CON PINECONE")
    print("-" * 70)
    conn_result = verificar_conectividad()
    if conn_result["status"] == "ok":
        print("✅ Conectado a Pinecone")
        stats = conn_result.get("stats", {})
        total_vectors = stats.get("total_vector_count", 0)
        print(f"   📊 Total de vectores: {total_vectors:,}")
        
        namespaces = stats.get("namespaces", {})
        for ns, ns_stats in namespaces.items():
            vector_count = ns_stats.get("vector_count", 0)
            print(f"   📁 Namespace '{ns}': {vector_count:,} vectores")
    else:
        print(f"❌ Error de conectividad: {conn_result.get('error')}")
    print()
    
    # 3. Metadata de vectores
    print("3. CONSISTENCIA DE METADATA")
    print("-" * 70)
    metadata_result = verificar_metadata_vectores()
    if metadata_result["status"] == "ok":
        print("✅ Metadata consistente")
        print(f"   🔍 Vectores verificados: {metadata_result.get('samples_checked', 0)}")
    elif metadata_result["status"] == "warning":
        print(f"⚠️  Issues encontrados: {metadata_result.get('issues_found', 0)}")
        issues = metadata_result.get("issues", [])
        for issue in issues[:3]:
            print(f"   • Vector {issue['vector_id']}: {issue['issue']}")
        if len(issues) > 3:
            print(f"   • ... y {len(issues) - 3} más")
    else:
        print(f"❌ Error verificando metadata: {metadata_result.get('error')}")
    print()
    
    # 4. Servicios
    print("4. SERVICIOS DEPENDIENTES")
    print("-" * 70)
    servicios_result = verificar_servicios()
    for servicio, resultado in servicios_result.items():
        status_icon = "✅" if resultado["status"] == "ok" else ("⚠️" if resultado["status"] == "warning" else "❌")
        print(f"{status_icon} {servicio.capitalize()}: {resultado['status']}")
        if resultado.get("error"):
            print(f"   Error: {resultado['error']}")
        if resultado.get("message"):
            print(f"   {resultado['message']}")
    print()
    
    # Resumen
    print("="*70)
    print("RESUMEN")
    print("="*70)
    
    all_ok = (
        config_result["status"] == "ok" and
        conn_result["status"] == "ok" and
        metadata_result["status"] in ["ok", "warning"] and
        all(s["status"] in ["ok", "warning"] for s in servicios_result.values())
    )
    
    if all_ok:
        print("✅ Sistema operativo. Flujo vectorial y RAG funcionando correctamente.")
    else:
        print("⚠️  Se encontraron algunos problemas. Revisar detalles arriba.")
    
    print("\n" + "="*70 + "\n")


def main():
    """Función principal."""
    try:
        generar_reporte_completo()
    except KeyboardInterrupt:
        print("\n\nDiagnóstico interrumpido por el usuario.")
    except Exception as e:
        logger.error(f"Error en diagnóstico: {e}", exc_info=True)
        print(f"\n❌ Error fatal en diagnóstico: {e}")


if __name__ == "__main__":
    main()





