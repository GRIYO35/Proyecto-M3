"""QA M3 · Fase 10: el runner de evals, sin red ni modelo real."""

import pytest

from evals import runner


def _fila(caso: dict, repeticion: int, sesion: str, exito: bool = True) -> dict:
    return {"id": caso["id"], "repeticion": repeticion, "sesion": f"{sesion}-{repeticion}", "particion": caso["particion"],
            "tipo": caso["tipo"], "query": caso["query"], "ruta_esperada": caso["expected_route"], "ruta": caso["expected_route"],
            "ruteo": "exacta", "exito": exito, "fallas": [] if exito else ["excepción"], "herramientas": [], "pasos": 3,
            "costo_usd": 0.001, "segundos": 1.0, "parada": "respuesta", "en_presupuesto": True, "pedidos_sensibles": 0,
            "pedidos_esperados": 0, "errores": 0, "tickets": [], "respuesta": "", "trace_id": "t"}


@pytest.fixture
def runner_sin_red(monkeypatch):
    """El runner con el modelo y la base de conocimiento reemplazados: `correr_caso` lo define cada test."""

    class ModeloFalso:
        modelo = "falso"

    monkeypatch.setattr(runner, "ClienteOpenAI", ModeloFalso)
    monkeypatch.setattr(runner, "Conocimiento", lambda: None)
    return monkeypatch


def test_ev03_subconjunto_por_ids_y_particion():
    assert [c["id"] for c in runner.cargar_dataset(ids=["HR-01", "PR-08"])] == ["HR-01", "PR-08"]
    assert {c["particion"] for c in runner.cargar_dataset("holdout")} == {"holdout"}
    with pytest.raises(ValueError, match="desconocidos"):
        runner.cargar_dataset(ids=["NO-EXISTE"])


def test_ev04_el_reporte_guarda_version_y_fecha(runner_sin_red):
    runner_sin_red.setattr(runner, "correr_caso", lambda caso, arq, llm, con, cfg, carpeta, rep, sesion: _fila(caso, rep, sesion))
    reporte = runner.correr(runner.cargar_dataset(ids=["HR-01", "HR-02"]), "orquestador", 1, 2)
    assert {"fecha", "modelo", "prompts", "repeticiones", "top_k"} <= set(reporte)
    assert reporte["prompts"]["router"] and reporte["total"]["casos"] == 2


@pytest.mark.xfail(strict=True, reason="hallazgo EV-02: una excepción en un caso aborta toda la corrida "
                                       "(evals/runner.py, correr: list(pool.map(...)) propaga la excepción)")
def test_ev02_una_excepcion_no_aborta_la_corrida(runner_sin_red):
    def correr_caso(caso, arquitectura, llm, conocimiento, cfg, carpeta, repeticion, sesion):
        if caso["id"] == "HR-02":
            raise RuntimeError("el server MCP no arrancó")
        return _fila(caso, repeticion, sesion)

    runner_sin_red.setattr(runner, "correr_caso", correr_caso)
    reporte = runner.correr(runner.cargar_dataset(ids=["HR-01", "HR-02", "HR-03"]), "orquestador", 1, 2)
    fallida = next(f for f in reporte["casos"] if f["id"] == "HR-02")
    assert reporte["total"]["casos"] == 3 and not fallida["exito"]
