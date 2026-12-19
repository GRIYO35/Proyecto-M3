"""Versión del sistema: viaja en cada traza para poder comparar despliegues."""

from src.config import get_settings
from src.prompts import cargar

VERSION_CODIGO = "1.1"  # subirla cuando cambia el comportamiento sin cambiar un prompt


def version_sistema(modelo: str, prompts: tuple[str, ...] = ("router", "especialista", "sintesis", "cierre")) -> str:
    """Código, modelo, fragmentos por búsqueda y prompts. Ej.: "1.1/gpt-4.1-mini/k3/router4-especialista3-sintesis3-cierre1"."""
    return f"{VERSION_CODIGO}/{modelo}/k{get_settings().top_k}/" + "-".join(f"{p}{cargar(p)['version']}" for p in prompts)
