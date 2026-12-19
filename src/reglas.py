"""Stopping rules: las define el código y se evalúan antes de cada llamada al LLM."""

from collections import Counter
from dataclasses import dataclass

RESPUESTA = "respuesta"
ERROR_DURO = "error_duro"
MAX_PASOS = "max_pasos"
LLAMADA_REPETIDA = "llamada_repetida"
PRESUPUESTO = "presupuesto"
TIEMPO = "tiempo"


@dataclass(frozen=True)
class Reglas:
    """Límites de una ejecución.

    `max_repeticiones` es cuántas veces puede aparecer la misma firma (herramienta + argumentos
    normalizados) antes de cortar: con 2, la segunda llamada idéntica ya corta.
    """

    max_pasos: int = 5
    max_repeticiones: int = 2
    max_costo_usd: float = 0.02
    max_segundos: float = 60.0

    def evaluar(self, pasos: int, firmas: list[str], costo_usd: float, segundos: float) -> str | None:
        """Motivo de parada, o None si se puede seguir. Primero la regla más específica."""
        if firmas and max(Counter(firmas).values()) >= self.max_repeticiones:
            return LLAMADA_REPETIDA
        if costo_usd >= self.max_costo_usd:
            return PRESUPUESTO
        if segundos >= self.max_segundos:
            return TIEMPO
        if pasos >= self.max_pasos:
            return MAX_PASOS
        return None
