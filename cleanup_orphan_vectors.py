"""
Limpia vectores huerfanos de Pinecone (vectores cuyos recordings ya no existen en la BD).
"""
import sys
sys.path.insert(0, '.')
sys.path.insert(0, 'backend')

from backend.vectorstore.pinecone_service import buscar_similares, _get_pinecone_index, eliminar_vectores_por_filtro
from backend.database import execute_query

def get_existing_recording_ids():
    """Obtiene los IDs de recordings que existen en la BD."""
    result = execute_query('SELECT id FROM recordings', fetch_all=True)
    return {r['id'] for r in result}

def get_pinecone_recording_ids():
    """Obtiene los recording_ids que hay en Pinecone."""
    results = buscar_similares(
        query="test",
        top_k=100,
        namespace='transcripciones',
        include_metadata=True
    )
    
    recording_ids = set()
    if results:
        for r in results:
            rec_id = r.get('metadata', {}).get('recording_id')
            if rec_id:
                try:
                    recording_ids.add(int(rec_id))
                except:
                    pass
    return recording_ids

def cleanup_orphan_vectors():
    """Elimina vectores de recordings que ya no existen."""
    print("=== Limpieza de Vectores Huerfanos ===\n")
    
    db_ids = get_existing_recording_ids()
    pinecone_ids = get_pinecone_recording_ids()
    
    print(f"Recording IDs en BD: {sorted(db_ids)}")
    print(f"Recording IDs en Pinecone: {sorted(pinecone_ids)}")
    
    orphans = pinecone_ids - db_ids
    
    if not orphans:
        print("\n[OK] No hay vectores huerfanos")
        return
    
    print(f"\nVectores huerfanos a eliminar: {sorted(orphans)}")
    
    # Confirmar
    confirm = input("\nEliminar estos vectores? (y/n): ").strip().lower()
    if confirm != 'y':
        print("Cancelado")
        return
    
    # Eliminar
    for rec_id in orphans:
        print(f"Eliminando vectores de recording {rec_id}...")
        try:
            result = eliminar_vectores_por_filtro(
                filtro={'recording_id': {'$eq': rec_id}},
                namespace='transcripciones'
            )
            print(f"  Resultado: {result}")
        except Exception as e:
            print(f"  Error: {e}")
    
    print("\n[OK] Limpieza completada")

if __name__ == "__main__":
    cleanup_orphan_vectors()




