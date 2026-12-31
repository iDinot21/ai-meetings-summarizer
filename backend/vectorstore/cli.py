"""
CLI interactivo para probar búsquedas en Pinecone según el rol del usuario.

Uso:
    python -m backend.vectorstore.cli

El script reutiliza los servicios existentes de autenticación, permisos y
vectorstore. Solicita credenciales corporativas, determina el rol y expone
un menú con acciones permitidas (consultas por usuario, equipos o globales).
"""

from __future__ import annotations

import getpass
import json
import logging
import os
import sys
from pathlib import Path
from textwrap import shorten
from typing import Any, Dict, List, Optional

# Asegurar que el path del proyecto esté disponible para los imports
PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"

for path in (PROJECT_ROOT, BACKEND_ROOT):
    path_str = str(path)
    if path_str not in sys.path:
        sys.path.append(path_str)

from auth_service import authenticate_user  # noqa: E402
from permission_service import (  # noqa: E402
    ROLE_ADMIN,
    ROLE_SUPERVISOR,
    ROLE_USER,
)
from team_service import (  # noqa: E402
    get_team_ids_by_supervisor,
    get_all_supervised_team_ids_with_descendants,
    get_user_team_ids,
)
from vectorstore import (  # noqa: E402
    DEFAULT_NAMESPACE,
    DEFAULT_TOP_K,
    eliminar_por_filtro,
    obtener_estadisticas_indice,
    validar_configuracion,
)

from backend.rag import perform_rag_chat


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("vectorstore-cli")


def _prompt_credentials() -> Dict[str, str]:
    email = input("Email corporativo: ").strip().lower()
    password = getpass.getpass("Contraseña: ")
    return {"email": email, "password": password}


def _login(max_attempts: int = 3) -> Optional[Dict[str, Any]]:
    for attempt in range(1, max_attempts + 1):
        creds = _prompt_credentials()
        user = authenticate_user(creds["email"], creds["password"])
        if user:
            print(f"\nBienvenido {user['first_name']} {user['last_name']} (rol {user['role']})\n")
            return user
        print(f"Credenciales inválidas (Intento {attempt}/{max_attempts})\n")
    return None


def _print_config_status() -> None:
    status = validar_configuracion()
    if not status["valido"]:
        print("⚠️  Configuración incompleta:")
        for err in status["errores"]:
            print(f"  - {err}")
        print()
    if status["warnings"]:
        print("Información:")
        for warning in status["warnings"]:
            print(f"  - {warning}")
        print()


def _ask_query(default_top_k: int = DEFAULT_TOP_K) -> Optional[Dict[str, Any]]:
    query = input("Texto a buscar: ").strip()
    if not query:
        print("La consulta no puede estar vacía.\n")
        return None
    try:
        top_k = input(f"Número de resultados [default {default_top_k}]: ").strip()
        top_k = int(top_k) if top_k else default_top_k
    except ValueError:
        print("Valor de top_k inválido.\n")
        return None
    return {"query": query, "top_k": max(1, top_k)}


def _safe_to_dict(obj: Any, _visited: Optional[set[int]] = None) -> Any:
    """Convierte objetos arbitrarios en estructuras serializables evitando referencias circulares."""
    if _visited is None:
        _visited = set()

    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj

    obj_id = id(obj)
    if obj_id in _visited:
        return f"<circular-ref {type(obj).__name__}>"

    if isinstance(obj, dict):
        _visited.add(obj_id)
        try:
            return {str(k): _safe_to_dict(v, _visited) for k, v in obj.items()}
        finally:
            _visited.remove(obj_id)

    if isinstance(obj, (list, tuple, set)):
        _visited.add(obj_id)
        try:
            return [_safe_to_dict(v, _visited) for v in obj]
        finally:
            _visited.remove(obj_id)

    if hasattr(obj, "__dict__"):
        _visited.add(obj_id)
        try:
            return _safe_to_dict(obj.__dict__, _visited)
        finally:
            _visited.remove(obj_id)

    return str(obj)


def _get_team_filters(user_id: int, include_owned: bool = False) -> Optional[Dict[str, Any]]:
    """
    Helper para obtener filtros de equipos de un usuario.
    Implementa herencia jerárquica: incluye equipos supervisados y todos sus descendientes.
    """
    try:
        owned_teams = get_user_team_ids(user_id) or []
        # Usar función con jerarquía para incluir equipos descendientes
        managed_teams = get_all_supervised_team_ids_with_descendants(user_id) or []
        team_ids = set(str(t) for t in (managed_teams + (owned_teams if include_owned else [])) if t)
    except Exception as exc:
        logger.error("No se pudieron obtener los equipos: %s", exc)
        return None

    if not team_ids:
        # Si no hay equipos, retornamos None para indicar que no hay filtro de equipos aplicable
        return None

    return {"team_ids": {"$in": list(team_ids)}}


def _show_stats() -> None:
    stats = obtener_estadisticas_indice()
    safe_stats = _safe_to_dict(stats)
    print(json.dumps(safe_stats, indent=2, ensure_ascii=False))
    print()


def _prompt_namespace(default: str = DEFAULT_NAMESPACE) -> str:
    ns = input(f"Namespace objetivo [{default}]: ").strip()
    return ns or default


def _purge_namespace() -> None:
    namespace = _prompt_namespace()
    print(f"\nEsto eliminará TODOS los vectores en el namespace '{namespace}'.")
    confirm = input("Escribe 'ELIMINAR' para confirmar: ").strip().upper()
    if confirm != "ELIMINAR":
        print("Operación cancelada.\n")
        return

    try:
        success = eliminar_por_filtro(filtros={}, namespace=namespace)
        if success:
            print(f"Namespace '{namespace}' vaciado correctamente.\n")
        else:
            print(f"No se pudieron eliminar los vectores de '{namespace}'. Revisa los logs.\n")
    except Exception as exc:
        logger.error("Error eliminando namespace %s: %s", namespace, exc)
        print(f"Falló la eliminación: {exc}\n")


def _rag_chat_menu(user: Dict[str, Any]) -> None:
    """Chat interactivo usando el índice de Pinecone existente (RAG) con permisos estrictos."""
    
    print("\n--- Chat con tu Base de Conocimiento (RAG) ---")
    print(f"Modo: {['Admin', 'Supervisor', 'Usuario'][user['role']]}")
    
    openai_key = os.getenv("OPENAI_API_KEY")
    if not openai_key:
        print("Advertencia: OPENAI_API_KEY no encontrada en variables de entorno.")
        openai_key = input("Ingresa tu OPENAI_API_KEY temporal: ").strip()

    target_team_id = None
    
    # Pre-configuración interactiva según rol (similar a filtros anteriores)
    if user["role"] == ROLE_ADMIN:
        print("Tienes acceso a TODAS las reuniones.")
        print("Opciones de alcance:")
        print("1) Búsqueda Global (Todas las reuniones)")
        print("2) Filtrar por un equipo específico")
        print("0) Volver")
        
        scope = input("Selecciona alcance: ").strip()
        if scope == "0": return
        
        if scope == "2":
            target_team_id = input("Ingresa ID del Team: ").strip()
            if not target_team_id.isdigit():
                 print("ID inválido.")
                 return
            target_team_id = int(target_team_id)

    elif user["role"] == ROLE_SUPERVISOR:
        print("Tienes acceso a las reuniones de TUS equipos y las tuyas.")
        # Aquí simplificamos para el CLI: o busca en todo su scope (None) o podría filtrar
        # Por ahora lo dejamos en global de su scope
        print("Buscando en tus grabaciones y equipos supervisados.")

    print("Entrando al chat. Escribe 'exit' para volver al menú.")
    
    while True:
        query = input("\nPregunta: ").strip()
        if query.lower() in ("exit", "quit"):
            break
        if not query:
            continue
        
        try:
            print("Procesando pregunta...")
            
            result = perform_rag_chat(
                query=query,
                user=user,
                target_team_id=target_team_id,
                openai_api_key=openai_key
            )
            
            if result.get("success"):
                 print(f"\nRespuesta:\n{result['answer']}\n")
            else:
                 print(f"\nError: {result.get('error')}\n")
            
        except Exception as e:
            logger.error(f"Error en RAG: {e}")
            print(f"Ocurrió un error al procesar tu pregunta: {e}")


def _user_menu(user: Dict[str, Any]) -> None:
    while True:
        print("=== Menú Usuario ===")
        print("1) Chat con mi conocimiento (RAG con Índice)")
        print("2) Ver estadísticas básicas")
        print("0) Cerrar sesión")
        choice = input("Selecciona una opción: ").strip()
        if choice == "1":
            _rag_chat_menu(user)
        elif choice == "2":
            _show_stats()
        elif choice == "0":
            break
        else:
            print("Opción inválida.\n")


def _supervisor_menu(user: Dict[str, Any]) -> None:
    while True:
        print("=== Menú Supervisor ===")
        print("1) Chat con conocimiento (RAG con Índice)")
        print("2) Ver estadísticas")
        print("0) Cerrar sesión")
        choice = input("Selecciona una opción: ").strip()

        if choice == "1":
            _rag_chat_menu(user)
        elif choice == "2":
            _show_stats()
        elif choice == "0":
            break
        else:
            print("Opción inválida.\n")


def _admin_menu(user: Dict[str, Any]) -> None:
    while True:
        print("=== Menú Administrador ===")
        print("1) Chat Global con Base de Conocimiento (RAG)")
        print("2) Ver estadísticas")
        print("3) Vaciar namespace")
        print("0) Cerrar sesión")
        choice = input("Selecciona una opción: ").strip()

        if choice == "1":
            _rag_chat_menu(user)
        elif choice == "2":
            _show_stats()
        elif choice == "3":
            _purge_namespace()
        elif choice == "0":
            break
        else:
            print("Opción inválida.\n")


def main() -> None:
    print("=== CLI de pruebas para vectorstore / Pinecone ===\n")
    _print_config_status()
    user = _login()
    if not user:
        print("No se pudo iniciar sesión. Abortando.")
        return

    role = user.get("role")
    if role == ROLE_ADMIN:
        _admin_menu(user)
    elif role == ROLE_SUPERVISOR:
        _supervisor_menu(user)
    else:
        _user_menu(user)

    print("Sesión finalizada. Hasta luego.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrumpido por el usuario.")