"""
Script de inicialización del índice de Pinecone para AudioSummarizer

Función principal del script:
  1. Valida la configuración de variables de entorno
  2. Crea el índice de Pinecone si no existe
  3. Muestra estadísticas del índice
"""

import os
import sys
import time
import logging
from dotenv import load_dotenv

# Configurar path para importar módulos locales desde el mismo directorio
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pinecone_service import (
    crear_indice_si_no_existe,
    obtener_estadisticas_indice,
)
from config import (
    validar_configuracion,
    obtener_resumen_config,
    PINECONE_INDEX_NAME,
    DEFAULT_NAMESPACE,
)

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def mostrar_configuracion():
    print("CONFIGURACIÓN DE PINECONE")
    
    resumen = obtener_resumen_config()
    
    print("\nPinecone:")
    for key, value in resumen['pinecone'].items():
        print(f"  - {key}: {value}")
    
    print("\nEmbeddings:")
    for key, value in resumen['embeddings'].items():
        print(f"  - {key}: {value}")
    
    print("\nNamespaces disponibles:")
    for name, desc in resumen['namespaces'].items():
        print(f"  - {name}: {desc}")


def validar_variables_entorno():
    print("VALIDACIÓN DE VARIABLES DE ENTORNO")

    
    validacion = validar_configuracion()
    
    if validacion["errores"]:
        print("\nERRORES CRÍTICOS:")
        for error in validacion["errores"]:
            print(f"{error}")
        print("\nConfigura las variables de entorno en el archivo .env")
        return False
    
    if validacion["warnings"]:
        print("\nWARNINGS:")
        for warning in validacion["warnings"]:
            print(f"{warning}")
    
    print("\nConfiguración válida")
    return True


def inicializar_indice():
    print("INICIALIZACIÓN DEL ÍNDICE")
    
    try:
        print(f"\nÍndice: {PINECONE_INDEX_NAME}")
        print("Dimensión: 1024 (Pinecone Inference multilingual-e5-large)")
        print("Métrica: cosine")
        print("Región: AWS us-east-1 (serverless)")
        
        print("\nVerificando índice...")
        
        creado = crear_indice_si_no_existe(
            dimension=1024,
            metric="cosine"
        )
        
        if creado:
            print(f"Índice '{PINECONE_INDEX_NAME}' creado exitosamente")
            print("Esperando a que el índice esté completamente listo...")
            time.sleep(5)
        else:
            print(f"\nEl índice '{PINECONE_INDEX_NAME}' ya existe")
        
        return True
        
    except Exception as e:
        print(f"\nError al inicializar índice: {str(e)}")
        return False


def mostrar_estadisticas():
    print("ESTADÍSTICAS DEL ÍNDICE")

    try:
        stats = obtener_estadisticas_indice()
        
        if not stats:
            print("\nNo se pudieron obtener estadísticas")
            return
        
        print(f"\nTotal de vectores: {stats.get('total_vector_count', 0)}")
        
        namespaces = stats.get('namespaces', {})
        if namespaces:
            print("\nVectores por namespace:")
            for ns, info in namespaces.items():
                count = info.get('vector_count', 0)
                print(f"  - {ns}: {count} vectores")
        else:
            print("\nℹNo hay vectores almacenados aún")
        
    except Exception as e:
        print(f"\nError al obtener estadísticas: {str(e)}")


def mostrar_instrucciones():
    print("PRÓXIMOS PASOS")
    
    print("\n1. El índice está listo para usar")
    print(f"   Nombre del índice: {PINECONE_INDEX_NAME}")
    print(f"   Namespace por defecto: {DEFAULT_NAMESPACE}")
    
    print("\n2. Para probar el servicio completo, ejecuta:")
    print("   python backend/pinecone/test_pinecone.py")
    
    print("\n3. Para integrar con la aplicación:")
    print("   - Importa el módulo: from backend.pinecone import *")
    print("   - Usa almacenar_transcripcion() después de transcribir")
    print("   - Usa buscar_similares() para búsqueda semántica")
    
    print("\n4. Consulta la documentación:")
    print("   - backend/pinecone/pinecone_service.py - Funciones disponibles")
    print("   - backend/pinecone/config.py - Configuración")



def main():
    print("AUDIO SUMMARIZER - INICIALIZACIÓN DE PINECONE")
    
    # 1. Cargar variables de entorno
    load_dotenv()
    
    # 2. Validar configuración
    if not validar_variables_entorno():
        print("\nNo se puede continuar sin configuración válida")
        sys.exit(1)
    
    # 3. Mostrar configuración
    mostrar_configuracion()
    
    # 4. Inicializar índice
    if not inicializar_indice():
        print("\nError al inicializar el índice")
        sys.exit(1)
    
    # 5. Mostrar estadísticas
    mostrar_estadisticas()
    
    # 6. Mostrar instrucciones
    mostrar_instrucciones()
    
    print("\nInicialización completada exitosamente\n")


if __name__ == "__main__":
    main()