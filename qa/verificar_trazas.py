"""Fase 8 de la QA: verifica por API que las trazas de Langfuse estén completas.

    python qa/verificar_trazas.py                 # trazas de qa/evidencia/reales.json + prueba de flush por CLI

Lee la API pública v2 (GET /api/public/v2/observations): Langfuse Cloud retiró el endpoint de trazas
v1. No imprime claves. Guarda qa/evidencia/trazas.json.
"""

import datetime as dt
import json
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

import httpx
from dotenv import dotenv_values

RAIZ = Path(__file__).resolve().parents[1]
EVIDENCIA = RAIZ / "qa" / "evidencia"
ENV = dotenv_values(RAIZ / ".env")
AUTH = (ENV.get("LANGFUSE_PUBLIC_KEY") or "", ENV.get("LANGFUSE_SECRET_KEY") or "")
URL = (ENV.get("LANGFUSE_BASE_URL") or "https://cloud.langfuse.com").rstrip("/")


def _fmt(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def observaciones(desde: dt.datetime, campos: str = "core,basic,usage,model,io") -> list[dict]:
    """Todas las observaciones del proyecto desde `desde`, paginando."""
    obs, cursor = [], None
    while True:
        q = {"fields": campos, "limit": 100, "fromStartTime": _fmt(desde),
             "toStartTime": _fmt(dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=2))}
        if cursor:
            q["cursor"] = cursor
        r = httpx.get(f"{URL}/api/public/v2/observations", params=q, auth=AUTH, timeout=60)
        r.raise_for_status()
        datos = r.json()
        obs += datos["data"]
        cursor = (datos.get("meta") or {}).get("cursor")
        if not cursor or not datos["data"]:
            return obs


def scores(trace_ids: set[str]) -> list[dict]:
    r = httpx.get(f"{URL}/api/public/v3/scores", params={"limit": 100}, auth=AUTH, timeout=60)
    if r.status_code != 200:
        return []
    return [s for s in r.json()["data"] if (s.get("traceId") or "") in trace_ids]


def profundidad(o: dict, por_id: dict) -> int:
    n = 0
    while o.get("parentObservationId"):
        o, n = por_id[o["parentObservationId"]], n + 1
    return n


def revisar(trace_id: str, obs: list[dict]) -> dict:
    """Los chequeos LF-04..LF-08, LF-10 y LF-13 sobre una traza."""
    por_id = {o["id"]: o for o in obs}
    raiz = next((o for o in obs if not o.get("parentObservationId")), {})
    gens = [o for o in obs if o["type"] == "GENERATION"]
    tools = [o for o in obs if o["type"] == "TOOL"]
    agentes = [o for o in obs if o["type"] == "AGENT" and o.get("parentObservationId")]
    texto = json.dumps(obs, ensure_ascii=False)
    return {
        "observaciones": len(obs),
        "profundidad_max": max((profundidad(o, por_id) for o in obs), default=0),
        "generations": len(gens),
        "generations_sin_modelo": sum(not o.get("model") for o in gens),
        "generations_sin_tokens": sum(not (o.get("usageDetails") or {}).get("input") for o in gens),
        "generations_sin_costo": sum(not (o.get("totalCost") or (o.get("costDetails") or {}).get("total")) for o in gens),
        "costo_langfuse": round(sum(o.get("totalCost") or 0 for o in gens), 6),
        "tools": [o["name"] for o in tools],
        "tools_sin_input_o_output": sum(o.get("input") in (None, "") or o.get("output") in (None, "") for o in tools),
        "agentes_con_generations_adentro": sum(any(g for g in gens if _desciende(g, a["id"], por_id)) for a in agentes),
        "agentes": [a["name"] for a in agentes],
        "session_id": raiz.get("sessionId"), "user_id": raiz.get("userId"), "version": raiz.get("version"),
        "niveles": sorted({o["level"] for o in obs if o.get("level") not in (None, "DEFAULT")}),
        "mensajes_de_estado": sorted({o["statusMessage"][:90] for o in obs if o.get("statusMessage")}),
        "contiene_email": "@nubbix.com" in texto,
        "contiene_email_ana": "ana.gomez" in texto,
    }


def _desciende(o: dict, ancestro: str, por_id: dict) -> bool:
    while o.get("parentObservationId"):
        if o["parentObservationId"] == ancestro:
            return True
        o = por_id.get(o["parentObservationId"], {})
    return False


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if not all(AUTH):
        print("Sin claves de Langfuse en el .env: la Fase 8 queda BLOQUEADA.")
        return 1
    reales = json.loads((EVIDENCIA / "reales.json").read_text(encoding="utf-8"))
    ids = {k: v["salida"]["trace_id"] for k, v in reales.items() if isinstance(v.get("salida"), dict) and "trace_id" in v["salida"]}
    ids |= {f"{k}·reanudacion": v["reanudacion"]["salida"]["trace_id"] for k, v in reales.items()
            if isinstance(v.get("reanudacion"), dict) and "salida" in v["reanudacion"]}
    if isinstance(reales.get("HL-04/07", {}).get("salida"), dict):
        ids["HL-04/07"] = reales["HL-04/07"]["salida"]["trace_id"]

    # LF-12 y LF-02: una consulta por CLI y verificación inmediata, sin esperar.
    t0 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=5)
    p = subprocess.run([sys.executable, "-m", "src.main", "¿Cada cuántos años se renueva la notebook?", "--sesion", "qa-flush"],
                       capture_output=True, text=True, encoding="utf-8", cwd=RAIZ)
    cli = json.loads(p.stdout)
    ids["LF-12"] = cli["trace_id"]
    locales = len(json.loads((RAIZ / "logs" / "trazas" / f"{cli['trace_id']}.json").read_text(encoding="utf-8")))
    llegadas, fin_cli = [], time.monotonic()
    for espera in (0, 5, 10, 20, 40):
        time.sleep(espera)
        ventana = [o for o in observaciones(t0, "core") if (o.get("sessionId") or "").endswith(":qa-flush")]
        llegadas.append((round(time.monotonic() - fin_cli), sum(o["traceId"] == cli["trace_id"] for o in ventana),
                         len({o["traceId"] for o in ventana})))
        if llegadas[-1][1] >= locales:
            break

    desde = dt.datetime.fromtimestamp((EVIDENCIA / "reales.json").stat().st_mtime, dt.timezone.utc) - dt.timedelta(hours=2)
    por_traza = defaultdict(list)
    for o in observaciones(desde):
        por_traza[o["traceId"]].append(o)
    informe = {"LF-12": {"observaciones_locales": locales, "llegadas (segundos, observaciones, trazas de la sesión)": llegadas},
               "LF-03": {k: (t in por_traza) for k, t in ids.items()},
               "detalle": {k: revisar(t, por_traza[t]) for k, t in ids.items() if t in por_traza},
               "LF-14_scores": scores(set(por_traza))}
    locales_por_id = {}
    for k, t in ids.items():
        ruta = RAIZ / "logs" / "trazas" / f"{t}.json"
        if ruta.exists():
            obs = json.loads(ruta.read_text(encoding="utf-8"))
            locales_por_id[k] = {"observaciones": len(obs), "costo": round(sum(o["costo_usd"] for o in obs if o["tipo"] == "generation"), 6),
                                 "etiquetas": obs[0]["metadata"].get("etiquetas")}
    informe["locales"] = locales_por_id
    (EVIDENCIA / "trazas.json").write_text(json.dumps(informe, ensure_ascii=False, indent=1), encoding="utf-8")

    print("LF-12 flush:", informe["LF-12"])
    print("LF-03 trazas encontradas:", sum(informe["LF-03"].values()), "de", len(ids), [k for k, v in informe["LF-03"].items() if not v])
    print(f"{'prueba':12} obs(local) prof gen sinMod sinTok sinCosto costoLF/local tools sinIO agentesOK niveles email")
    for k, d in informe["detalle"].items():
        loc = locales_por_id.get(k, {})
        print(f"{k:12} {d['observaciones']}({loc.get('observaciones')}) {d['profundidad_max']} {d['generations']} "
              f"{d['generations_sin_modelo']} {d['generations_sin_tokens']} {d['generations_sin_costo']} "
              f"{d['costo_langfuse']}/{loc.get('costo')} {len(d['tools'])} {d['tools_sin_input_o_output']} "
              f"{d['agentes_con_generations_adentro']}/{len(d['agentes'])} {d['niveles']} {d['contiene_email']}")
    sesiones = {informe["detalle"][f"LF-09.{i}"]["session_id"] for i in (1, 2, 3) if f"LF-09.{i}" in informe["detalle"]}
    print("LF-09 sesiones de las 3 consultas:", sesiones)
    d = informe["detalle"].get("RT-21", {})
    print("LF-08 atributos (RT-21):", {k: d.get(k) for k in ("session_id", "user_id", "version")}, "etiquetas:", locales_por_id.get("RT-21", {}).get("etiquetas"))
    print("LF-11 etiquetas del corte:", locales_por_id.get("LF-11", {}).get("etiquetas"))
    print("LF-10 MC-30a:", informe["detalle"].get("MC-30a", {}).get("niveles"), informe["detalle"].get("MC-30a", {}).get("mensajes_de_estado"))
    print("LF-10 MC-30b:", informe["detalle"].get("MC-30b", {}).get("niveles"), informe["detalle"].get("MC-30b", {}).get("mensajes_de_estado"))
    print("LF-14 scores de estas trazas:", len(informe["LF-14_scores"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
