"""Triage de errores: qué se reintenta, qué vuelve al modelo y qué corta la ejecución.

| decisión           | errores                                  | quién se entera               |
|--------------------|------------------------------------------|-------------------------------|
| reintentar         | transitorios (timeout, base ocupada)     | nadie: reintenta el código    |
| informar_al_modelo | de entrada (formato, argumento faltante) | el modelo, como observación   |
| abortar            | duros y desconocidos                     | el empleado, con derivación   |
"""

import time
from dataclasses import dataclass, field
from typing import Callable

REINTENTAR = "reintentar"
INFORMAR_AL_MODELO = "informar_al_modelo"
ABORTAR = "abortar"

MAX_REINTENTOS = 2
ESPERA_BASE_S = 0.2


class ErrorTransitorio(Exception):
    """La misma llamada, un rato después, probablemente funcione."""


class ErrorDeEntrada(Exception):
    """Argumentos inválidos: reintentar igual no sirve, el modelo puede corregirlos."""


class ErrorDuro(Exception):
    """No hay forma segura de seguir."""


class ErrorDePermisos(ErrorDuro):
    """Operación no permitida. El detalle no vuelve nunca al modelo."""


class ErrorDelSistema(ErrorDuro):
    """Sistema caído, o un transitorio que no se recuperó."""


@dataclass
class ResultadoHerramienta:
    """Lo que produjo una herramienta después del triage."""

    ok: bool
    contenido: dict
    decision: str | None = None
    errores: list[str] = field(default_factory=list)
    intentos: int = 1
    error_duro: Exception | None = None


def clasificar_error(e: Exception) -> str:
    """Decide por tipo de error. Lo desconocido aborta (fallar cerrado)."""
    if isinstance(e, ErrorTransitorio):
        return REINTENTAR
    if isinstance(e, ErrorDeEntrada):
        return INFORMAR_AL_MODELO
    return ABORTAR


def ejecutar_con_triage(
    fn: Callable[[], dict],
    max_reintentos: int = MAX_REINTENTOS,
    dormir: Callable[[float], None] = time.sleep,
) -> ResultadoHerramienta:
    """Ejecuta `fn` y aplica el triage. Nunca lanza: siempre hay una observación para el historial."""
    errores: list[str] = []
    for intento in range(1, max_reintentos + 2):
        try:
            contenido = fn()
            return ResultadoHerramienta(True, contenido, REINTENTAR if errores else None, errores, intento)
        except Exception as e:  # noqa: BLE001 - el triage decide qué hacer con cualquier error
            decision = clasificar_error(e)
            errores.append(f"{type(e).__name__}: {e}")
            if decision == REINTENTAR and intento <= max_reintentos:
                dormir(ESPERA_BASE_S * 2 ** (intento - 1))
                continue
            if decision == INFORMAR_AL_MODELO:
                return ResultadoHerramienta(False, {"error": str(e), "tipo": "entrada"}, decision, errores, intento)
            duro = e if decision == ABORTAR else ErrorDelSistema(f"sin respuesta tras {intento} intentos")
            return ResultadoHerramienta(
                False, {"error": "No se pudo completar la operación."}, ABORTAR, errores, intento, duro
            )
    raise AssertionError("inalcanzable")
