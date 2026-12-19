"""Configuración leída de variables de entorno (.env). Un único lugar para defaults y límites."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
CORPUS_DIR = ROOT / "data" / "corpus"
PROMPTS_DIR = ROOT / "prompts"
LOGS_DIR = ROOT / "logs"
STRATEGIES = ("fixed", "structure")


@dataclass(frozen=True)
class Settings:
    """Valores ya validados. Los límites son por consulta salvo que el nombre diga otra cosa."""

    embedding_provider: str
    embedding_model: str
    llm_model: str
    chroma_dir: Path
    strategy: str
    top_k: int
    tickets_db: Path
    checkpoints_db: Path
    max_pasos_consulta: int
    max_pasos_agente: int
    max_costo_usd: float
    max_segundos: float


def _ruta(valor: str) -> Path:
    """Ruta absoluta; si es relativa, se toma desde la raíz del repo."""
    p = Path(valor)
    return p if p.is_absolute() else ROOT / p


def _numero(nombre: str, defecto: str, tipo=float):
    """Lee un número positivo del entorno; falla con un mensaje claro si no lo es."""
    crudo = os.getenv(nombre) or defecto
    try:
        valor = tipo(crudo)
    except ValueError as e:
        raise ValueError(f"{nombre} tiene que ser un número: {crudo!r}") from e
    if not valor > 0:
        raise ValueError(f"{nombre} tiene que ser mayor que 0: {crudo!r}")
    return valor


def get_settings() -> Settings:
    """Lee la configuración del entorno, cargando `.env` si existe."""
    load_dotenv(ROOT / ".env")
    strategy = os.getenv("STRATEGY") or "structure"
    if strategy not in STRATEGIES:
        raise ValueError(f"STRATEGY={strategy!r} inválida; opciones: {', '.join(STRATEGIES)}")
    return Settings(
        embedding_provider=os.getenv("EMBEDDING_PROVIDER") or "openai",
        embedding_model=os.getenv("EMBEDDING_MODEL") or "text-embedding-3-small",
        llm_model=os.getenv("LLM_MODEL") or "gpt-4.1-mini",
        chroma_dir=_ruta(os.getenv("CHROMA_DIR") or "data/chroma"),
        strategy=strategy,
        top_k=_numero("TOP_K", "3", int),
        tickets_db=_ruta(os.getenv("TICKETS_DB") or "data/tickets.db"),
        checkpoints_db=_ruta(os.getenv("CHECKPOINTS_DB") or "data/checkpoints.db"),
        max_pasos_consulta=_numero("MAX_PASOS_CONSULTA", "14", int),
        max_pasos_agente=_numero("MAX_PASOS_AGENTE", "5", int),
        max_costo_usd=_numero("MAX_COSTO_USD", "0.02"),
        max_segundos=_numero("MAX_SEGUNDOS", "60"),
    )
