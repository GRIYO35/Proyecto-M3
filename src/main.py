"""CLI de Nubbix Desk.

    python -m src.main "¿Hasta qué día puedo cargar una rendición?"
    python -m src.main "Creame un ticket: no me anda la VPN" --decision aprobar
    python -m src.main --reanudar THREAD_ID --decision rechazar
"""

import argparse
import json
import logging
import os
import sys

from src import trazas
from src.config import get_settings
from src.conocimiento import Conocimiento
from src.embeddings import EmbeddingConfigError
from src.errores import ErrorDuro
from src.llm import ClienteOpenAI, LLMConfigError
from src.mcp_cliente import ClienteMCP
from src.servicio import MesaDeAyuda, abrir_checkpointer


def preguntar(pedido: dict) -> str | None:
    """Pide la confirmación por terminal. Sin una terminal, deja la consulta en pausa."""
    if not sys.stdin.isatty():
        return None
    for a in pedido["acciones"]:
        print(f"\nSe va a crear un ticket de {a['argumentos'].get('category')}: "
              f"«{a['argumentos'].get('description')}»", file=sys.stderr)
    print("¿Confirmás? [s/N] ", end="", file=sys.stderr, flush=True)
    try:
        return "aprobar" if input().strip().lower() in ("s", "si", "sí") else "rechazar"
    except EOFError:  # en Windows, NUL dice ser una terminal
        return None


def main(argv: list[str] | None = None) -> int:
    """Responde una consulta e imprime el JSON de salida. Devuelve 0, o 1 si hay un error de uso o configuración."""
    for flujo in (sys.stdout, sys.stderr):
        flujo.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Mesa de ayuda multi-agente de Nubbix.")
    p.add_argument("consulta", nargs="?", help="la consulta del empleado")
    p.add_argument("--email", help="empleado de la sesión (por defecto EMPLEADO_EMAIL)")
    p.add_argument("--decision", choices=["aprobar", "rechazar"], help="responde la confirmación sin preguntar")
    p.add_argument("--reanudar", metavar="THREAD_ID", help="retoma una consulta en pausa (requiere --decision)")
    p.add_argument("--sesion", help="nombre de la conversación: agrupa las trazas de varias consultas")
    p.add_argument("--traza", action="store_true", help="muestra el árbol de la traza")
    args = p.parse_args(argv)
    if bool(args.consulta) == bool(args.reanudar):
        p.error("pasá una consulta o --reanudar THREAD_ID")
    if args.reanudar and not args.decision:
        p.error("--reanudar necesita --decision")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s", stream=sys.stderr)

    try:
        cfg = get_settings()
        email = args.email or os.getenv("EMPLEADO_EMAIL") or "ana.gomez@nubbix.com"
        llm = ClienteOpenAI()
        with ClienteMCP(email) as mcp:
            mesa = MesaDeAyuda(llm, Conocimiento(), mcp, abrir_checkpointer(cfg.checkpoints_db), cfg)
            if args.reanudar:
                salida = mesa.reanudar(args.reanudar, args.decision)
            else:
                salida = mesa.responder(args.consulta, (lambda _: args.decision) if args.decision else preguntar,
                                        sesion=args.sesion)
    except (ValueError, LLMConfigError, EmbeddingConfigError, ErrorDuro) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    finally:
        trazas.vaciar()
    print(json.dumps(salida, ensure_ascii=False, indent=2))
    if args.traza:
        print("\n" + trazas.arbol(salida["trace_id"]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
