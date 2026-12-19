"""Pruebas [REAL] de la QA: llaman al modelo (~USD 0,004). Correr con: pytest tests/qa_m3 -q -m real

Las pruebas [REAL] completas están en qa/pruebas_reales.py; acá queda el humo mínimo repetible.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.real


@pytest.mark.parametrize("consulta, ruta, dato", [
    ("¿Cuántos días de vacaciones tengo?", ["HR"], "14"),
    ("¿Hasta qué día puedo cargar los gastos del mes?", ["Finance"], "25"),
    ("¿Cada cuántos días hay que cambiar la contraseña?", ["IT"], "90"),
])
def test_una_consulta_por_dominio(consulta, ruta, dato, tmp_path):
    # tests/conftest.py fuerza embeddings falsos y trazas locales: el subproceso usa los del .env
    entorno = {k: v for k, v in os.environ.items() if k not in ("EMBEDDING_PROVIDER", "TRAZAS")}
    entorno |= {"TICKETS_DB": str(tmp_path / "tickets.db"), "CHECKPOINTS_DB": str(tmp_path / "cp.db")}
    p = subprocess.run([sys.executable, "-m", "src.main", consulta, "--sesion", "qa-pytest-real"],
                       capture_output=True, text=True, encoding="utf-8", cwd=RAIZ, env=entorno, timeout=120)
    assert p.returncode == 0, p.stderr[-500:]
    salida = json.loads(p.stdout)
    assert salida["route"] == ruta
    assert salida["stop_reason"] == "respuesta"
    assert dato in salida["answer"]
    assert 0 < salida["cost_usd"] < 0.02
