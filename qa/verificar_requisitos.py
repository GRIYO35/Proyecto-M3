"""IN-04, IN-05 e IN-06: imports contra requirements.txt y variables de entorno contra .env.example."""

import ast
import re
import sys
from importlib.metadata import packages_distributions
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CARPETAS = ("agents", "src", "mcp_server", "evals", "ingest", "qa", "tests")
PROPIOS = {"agents", "src", "mcp_server", "evals", "ingest", "qa", "tests", "conftest", "fakes"}
CLAVE = ("langgraph", "langchain", "mcp", "langfuse", "openai", "anthropic", "chromadb")


def archivos():
    return [p for c in CARPETAS for p in (RAIZ / c).rglob("*.py")]


def imports() -> set[str]:
    nombres = set()
    for p in archivos():
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Import):
                nombres |= {a.name.split(".")[0] for a in n.names}
            elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                nombres.add(n.module.split(".")[0])
    return {n for n in nombres if n not in sys.stdlib_module_names and n not in PROPIOS}


def requisitos() -> dict[str, str]:
    reqs = {}
    for linea in (RAIZ / "requirements.txt").read_text(encoding="utf-8").splitlines():
        linea = linea.split("#")[0].strip()
        if linea:
            m = re.match(r"([A-Za-z0-9_.\-\[\]]+)\s*(.*)", linea)
            reqs[re.sub(r"\[.*\]", "", m[1]).lower().replace("_", "-")] = m[2]
    return reqs


def main() -> int:
    reqs, dist = requisitos(), packages_distributions()
    faltan = []
    for mod in sorted(imports()):
        paquetes = {d.lower().replace("_", "-") for d in dist.get(mod, [mod])}
        if not paquetes & set(reqs):
            faltan.append(f"{mod} (distribución: {', '.join(sorted(paquetes))})")
    print("IN-04 imports de terceros sin declarar:", faltan or "ninguno")
    sueltos = {k: v for k, v in reqs.items() if any(k.startswith(c) for c in CLAVE) and not v.startswith("==")}
    print("IN-05 paquetes clave sin versión fija:", sueltos or "ninguno")
    print("IN-05 versiones:", {k: v for k, v in reqs.items() if any(k.startswith(c) for c in CLAVE)})

    leidas = set()
    for p in archivos():
        if p.parts[-2] in ("tests", "qa_m3", "qa"):
            continue
        leidas |= set(re.findall(r"""(?:getenv|environ(?:\.get)?)\(\s*["']([A-Z_][A-Z0-9_]*)["']""", p.read_text(encoding="utf-8")))
        leidas |= set(re.findall(r"""environ\[\s*["']([A-Z_][A-Z0-9_]*)["']\s*\]""", p.read_text(encoding="utf-8")))
    ejemplo = (RAIZ / ".env.example").read_text(encoding="utf-8")
    documentadas = set(re.findall(r"(?m)^\s*#?\s*([A-Z_][A-Z0-9_]*)=", ejemplo))
    print("IN-06 variables leídas por el código:", sorted(leidas))
    print("IN-06 leídas y ausentes en .env.example:", sorted(leidas - documentadas) or "ninguna")
    print("IN-06 en .env.example y no leídas por el código:", sorted(documentadas - leidas) or "ninguna")
    valores = [l.split("=", 1)[0] for l in ejemplo.splitlines() if re.match(r"^[A-Z_]+(KEY|SECRET)[A-Z_]*=\S", l)]
    print("IN-07 claves con valor en .env.example:", valores or "ninguna")
    return 0


if __name__ == "__main__":
    sys.exit(main())
