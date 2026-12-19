"""Carga de prompts versionados desde prompts/*.yaml."""

import os
from functools import lru_cache
from pathlib import Path

import yaml

from src.config import PROMPTS_DIR


@lru_cache
def cargar(nombre: str) -> dict:
    """Devuelve el YAML de `prompts/<nombre>.yaml` (claves: version, sistema).

    PROMPTS_EXPERIMENTO apunta a una carpeta cuyos archivos reemplazan a los de `prompts/`: sirve para
    probar una variante con el gate sin tocar la versión aprobada.
    """
    ruta = PROMPTS_DIR / f"{nombre}.yaml"
    if experimento := os.getenv("PROMPTS_EXPERIMENTO"):
        if not Path(experimento).is_dir():
            raise ValueError(f"PROMPTS_EXPERIMENTO no es una carpeta: {experimento}")
        alternativa = Path(experimento) / ruta.name
        ruta = alternativa if alternativa.exists() else ruta
    datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    if not {"version", "sistema"} <= set(datos):
        raise ValueError(f"prompts/{nombre}.yaml necesita las claves version y sistema")
    return datos
