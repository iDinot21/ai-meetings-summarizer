"""
Script de pruebas para el servicio de Pinecone
Valida la configuración y prueba las funcionalidades básicas
"""

import os
import sys
import time
import logging
from datetime import datetime
from dotenv import load_dotenv

# Configurar path para importar módulos locales desde el mismo directorio
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Importar desde los módulos locales
from pinecone_service import (
    crear_indice_si_no_existe,
    generar_embedding,
    construir_metadata,
    almacenar_transcripcion,
    buscar_similares,
    buscar_por_usuario,
    buscar_cross_reuniones,
    obtener_estadisticas_indice,
    eliminar_transcripcion,
    eliminar_por_filtro,
)
from config import (
    validar_configuracion,
    obtener_resumen_config,
    DEFAULT_NAMESPACE,
)

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def test_configuracion():

    print("TEST 1: Validación de Configuración")

    validacion = validar_configuracion()
    
    print("\nEstado:", "VÁLIDO" if validacion["valido"] else "INVÁLIDO")
    
    if validacion["errores"]:
        print("\nERRORES:")
        for error in validacion["errores"]:
            print(f" {error}")
    
    if validacion["warnings"]:
        print("\nWARNINGS:")
        for warning in validacion["warnings"]:
            print(f"{warning}")
    
    print("\nResumen de configuración:")
    resumen = obtener_resumen_config()
    for seccion, datos in resumen.items():
        print(f"\n{seccion.upper()}:")
        for key, value in datos.items():
            print(f"  - {key}: {value}")
    
    return validacion["valido"]


def test_crear_indice():
    print("TEST 2: Creación de Índice")

    try:
        # Intentar crear índice
        creado = crear_indice_si_no_existe(
            dimension=1024,
            metric="cosine"
        )
        
        if creado:
            print("Índice creado exitosamente")
            print("Esperando a que el índice esté listo...")
            time.sleep(5)
        else:
            print("ℹÍndice ya existe")
        
        return True
    except Exception as e:
        print(f"Error al crear índice: {str(e)}")
        return False


def test_embeddings():
    print("TEST 3: Generación de Embeddings")

    textos_prueba = [
        "Esta es una reunión sobre el presupuesto del proyecto",
        "Discutimos las estrategias de marketing para el Q4",
        "Reunión de seguimiento con el cliente para revisar avances"
    ]
    
    resultados = []
    
    for i, texto in enumerate(textos_prueba, 1):
        print(f"\nTexto {i}: {texto[:50]}...")
        
        try:
            embedding = generar_embedding(texto)
            
            if embedding:
                print(f"Embedding generado - Dimensión: {len(embedding)}")
                print(f"   Primeros 5 valores: {embedding[:5]}")
                resultados.append(True)
            else:
                print("No se pudo generar embedding")
                resultados.append(False)
        except Exception as e:
            print(f"Error: {str(e)}")
            resultados.append(False)
    
    exitos = sum(resultados)
    print(f"\nResultado: {exitos}/{len(textos_prueba)} embeddings generados")
    
    return exitos == len(textos_prueba)


def test_almacenamiento():
    print("TEST 4: Almacenamiento de Transcripciones")
  
    # Datos de prueba
    transcripciones_prueba = [
        {
            "id_audio": "test_audio_001",
            "id_reunion": "test_reunion_001",
            "id_usuarios": ["user_test_1", "user_test_2"],
            "transcripcion": "Esta es una reunión de prueba sobre el presupuesto del proyecto X. Discutimos los costos y tiempos de entrega.",
            "resumen": "Reunión sobre presupuesto del proyecto X",
            "duracion_segundos": 300,
            "num_hablantes": 2,
        },
        {
            "id_audio": "test_audio_002",
            "id_reunion": "test_reunion_002",
            "id_usuarios": ["user_test_1", "user_test_3"],
            "transcripcion": "Reunión de marketing para planificar la campaña del Q4. Definimos estrategias y presupuestos.",
            "resumen": "Planificación de campaña Q4",
            "duracion_segundos": 450,
            "num_hablantes": 2,
        },
        {
            "id_audio": "test_audio_003",
            "id_reunion": "test_reunion_001",
            "id_usuarios": ["user_test_1", "user_test_2"],
            "transcripcion": "Seguimiento del proyecto X. Revisamos avances y próximos pasos. El presupuesto se mantiene.",
            "resumen": "Seguimiento proyecto X",
            "duracion_segundos": 200,
            "num_hablantes": 2,
        }
    ]
    
    resultados = []
    
    for i, trans in enumerate(transcripciones_prueba, 1):
        print(f"\nAlmacenando transcripción {i}/{len(transcripciones_prueba)}")
        print(f"ID Audio: {trans['id_audio']}")
        print(f"ID Reunión: {trans['id_reunion']}")
        
        try:
            # Construir metadata
            fecha_actual = datetime.now()
            metadata = construir_metadata(
                id_audio=trans["id_audio"],
                id_reunion=trans["id_reunion"],
                id_usuarios=trans["id_usuarios"],
                fecha=fecha_actual.strftime("%Y-%m-%d"),
                hora=fecha_actual.strftime("%H:%M:%S"),
                transcripcion=trans["transcripcion"],
                resumen=trans["resumen"],
                duracion_segundos=trans["duracion_segundos"],
                num_hablantes=trans["num_hablantes"],
                idioma="es",
                keywords=["prueba", "test"],
                tipo_reunion="test"
            )
            
            # Almacenar
            exito = almacenar_transcripcion(
                id_audio=trans["id_audio"],
                transcripcion=trans["transcripcion"],
                metadata=metadata,
                namespace="test_namespace"
            )
            
            if exito:
                print("Almacenado exitosamente")
                resultados.append(True)
            else:
                print("Error al almacenar")
                resultados.append(False)
            
            # Pequeña pausa entre inserts
            time.sleep(1)
            
        except Exception as e:
            print(f"Error: {str(e)}")
            resultados.append(False)
    
    exitos = sum(resultados)
    print(f"\nResultado: {exitos}/{len(transcripciones_prueba)} transcripciones almacenadas")
    
    # Esperar a que Pinecone indexe
    if exitos > 0:
        print("\nEsperando indexación...")
        time.sleep(3)
    
    return exitos == len(transcripciones_prueba)


def test_busqueda():
    print("TEST 5: Búsqueda Semántica")

    
    queries = [
        "presupuesto del proyecto",
        "campaña de marketing",
        "seguimiento de avances"
    ]
    
    for query in queries:
        print(f"\nQuery: '{query}'")
        
        try:
            resultados = buscar_similares(
                query=query,
                top_k=3,
                namespace="test_namespace"
            )
            
            if resultados:
                print(f"   Encontrados {len(resultados)} resultados:")
                for i, res in enumerate(resultados, 1):
                    print(f"\n   Resultado {i}:")
                    print(f"   - ID: {res['id']}")
                    print(f"   - Score: {res['score']:.4f}")
                    print(f"   - Reunión: {res['metadata'].get('id_reunion', 'N/A')}")
                    print(f"   - Resumen: {res['metadata'].get('resumen', 'N/A')[:50]}...")
            else:
                print("No se encontraron resultados")
        
        except Exception as e:
            print(f"Error: {str(e)}")
    
    return True


def test_busqueda_por_usuario():
    """Test 6: Búsqueda filtrada por usuario"""
    print("\n" + "="*70)
    print("TEST 6: Búsqueda Filtrada por Usuario")
    print("="*70)
    
    usuarios = ["user_test_1", "user_test_2", "user_test_3"]
    
    for user_id in usuarios:
        print(f"\nUsuario: {user_id}")
        
        try:
            resultados = buscar_por_usuario(
                query="proyecto presupuesto reunión",
                user_id=user_id,
                top_k=5,
                namespace="test_namespace"
            )
            
            print(f"   Encontradas {len(resultados)} reuniones donde participó")
            
            for i, res in enumerate(resultados, 1):
                print(f"\n   Reunión {i}:")
                print(f"   - ID Reunión: {res['metadata'].get('id_reunion', 'N/A')}")
                print(f"   - Score: {res['score']:.4f}")
                print(f"   - Participantes: {res['metadata'].get('id_usuarios', [])}")
        
        except Exception as e:
            print(f"Error: {str(e)}")
    
    return True


def test_busqueda_cross_reuniones():
    print("TEST 7: Búsqueda Cross-Reuniones (Supervisor)")

    query = "presupuesto"
    
    print(f"Buscando '{query}' en todas las reuniones...")
    
    try:
        resultado = buscar_cross_reuniones(
            query=query,
            top_k=10,
            namespace="test_namespace"
        )
        
        print(f"\nTotal de reuniones encontradas: {resultado['total_reuniones']}")
        
        if resultado['reuniones']:
            print("\nDetalle de reuniones:")
            for i, reunion in enumerate(resultado['reuniones'], 1):
                print(f"\n{i}. Reunión ID: {reunion['id_reunion']}")
                print(f"   - Fecha: {reunion['fecha']}")
                print(f"   - Relevancia promedio: {reunion['relevancia_promedio']:.4f}")
                print(f"   - Fragmentos encontrados: {reunion['num_fragmentos']}")
        else:
            print("ℹNo se encontraron reuniones")
        
        return True
    
    except Exception as e:
        print(f"Error: {str(e)}")
        return False


def test_estadisticas():
    print("TEST 8: Estadísticas del Índice")

    
    try:
        stats = obtener_estadisticas_indice(namespace="test_namespace")
        
        print("\nEstadísticas:")
        for key, value in stats.items():
            print(f"   - {key}: {value}")
        
        return True
    
    except Exception as e:
        print(f"  Error: {str(e)}")
        return False


def limpiar_datos_prueba():
    """Limpia los datos de prueba del namespace"""
    print("\n" + "="*70)
    print("LIMPIEZA: Eliminando Datos de Prueba")
    print("="*70)
    
    respuesta = input("\n¿Deseas eliminar los datos de prueba del namespace 'test_namespace'? (s/n): ")
    
    if respuesta.lower() == 's':
        try:
            exito = eliminar_por_filtro(
                filtros={"tipo_reunion": "test"},
                namespace="test_namespace"
            )
            
            if exito:
                print("Datos de prueba eliminados")
            else:
                print("Error al eliminar datos")
        
        except Exception as e:
            print(f"Error: {str(e)}")
    else:
        print("ℹDatos de prueba conservados")


def main():
    """Ejecuta todos los tests"""
    print("\n" + "="*70)
    print("SUITE DE PRUEBAS - PINECONE SERVICE")
    print("="*70)
    print(f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Cargar variables de entorno
    load_dotenv()
    
    tests = [
        ("Configuración", test_configuracion),
        ("Creación de Índice", test_crear_indice),
        ("Generación de Embeddings", test_embeddings),
        ("Almacenamiento", test_almacenamiento),
        ("Búsqueda Semántica", test_busqueda),
        ("Búsqueda por Usuario", test_busqueda_por_usuario),
        ("Búsqueda Cross-Reuniones", test_busqueda_cross_reuniones),
        ("Estadísticas", test_estadisticas),
    ]
    
    resultados = []
    
    for nombre, test_func in tests:
        try:
            resultado = test_func()
            resultados.append((nombre, resultado))
        except Exception as e:
            logger.error(f"Error en test '{nombre}': {str(e)}")
            resultados.append((nombre, False))
    
    # Resumen final
    print("\n" + "="*70)
    print("RESUMEN DE PRUEBAS")
    print("="*70)
    
    for nombre, resultado in resultados:
        estado = "  PASS" if resultado else "FAIL"
        print(f"{estado} - {nombre}")
    
    exitos = sum(1 for _, r in resultados if r)
    total = len(resultados)
    porcentaje = (exitos / total * 100) if total > 0 else 0
    
    print(f"\nResultado Final: {exitos}/{total} tests pasados ({porcentaje:.1f}%)")
    
    # Opción de limpieza
    if exitos > 0:
        print()
        limpiar_datos_prueba()
    
    print("\n" + "="*70)
    print("FIN DE PRUEBAS")
    print("="*70 + "\n")


if __name__ == "__main__":
    main()