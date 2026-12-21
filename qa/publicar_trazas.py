"""Hace públicas en Langfuse las trazas de demostración del README (se ven con el enlace, sin cuenta).

    python qa/publicar_trazas.py              # todas las de la tabla del README
    python qa/publicar_trazas.py <trace_id>   # una sola

Agrega a cada traza una observación hija de la raíz, "compartir", que sólo marca la traza como pública. Se fecha
dentro de la ventana original de la traza para no cambiar su duración.
"""

import datetime as dt
import re
import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values

RAIZ = Path(__file__).resolve().parents[1]
ENV = dotenv_values(RAIZ / ".env")
AUTH = (ENV["LANGFUSE_PUBLIC_KEY"], ENV["LANGFUSE_SECRET_KEY"])
URL = ENV["LANGFUSE_BASE_URL"].rstrip("/")


def raiz_de(trace_id: str) -> dict:
    desde = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cursor = None
    while True:
        q = {"fields": "core,basic", "limit": 100, "traceId": trace_id, "fromStartTime": desde}
        if cursor:
            q["cursor"] = cursor
        r = httpx.get(f"{URL}/api/public/v2/observations", params=q, auth=AUTH, timeout=60)
        r.raise_for_status()
        datos = r.json()
        for o in datos["data"]:
            if o["traceId"] == trace_id and not o.get("parentObservationId"):
                return o
        cursor = (datos.get("meta") or {}).get("cursor")
        if not cursor:
            raise LookupError(f"sin raíz para {trace_id}")


def main() -> int:
    from langfuse import Langfuse
    from opentelemetry import trace as otel

    ids = sys.argv[1:] or re.findall(r"^\| entrega-[\w-]+ \| .+? \| `([0-9a-f]{32})` \|",
                                     (RAIZ / "README.md").read_text(encoding="utf-8"), re.M)
    proyecto = httpx.get(f"{URL}/api/public/projects", auth=AUTH, timeout=30).json()["data"][0]["id"]
    lf = Langfuse(public_key=AUTH[0], secret_key=AUTH[1], host=URL)
    for t in ids:
        raiz = raiz_de(t)
        fin = int(dt.datetime.fromisoformat(raiz["endTime"].replace("Z", "+00:00")).timestamp() * 1e9)
        padre = otel.set_span_in_context(lf._create_remote_parent_span(trace_id=t, parent_span_id=raiz["id"]))
        span = lf._otel_tracer.start_span("compartir", context=padre, start_time=fin - 1_000_000)
        span.set_attribute("langfuse.trace.public", True)
        span.end(end_time=fin - 1_000_000)
        print(f"{URL}/project/{proyecto}/traces/{t}")
    lf.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
