
## 5. Plan de correcciones priorizado (no aplicado)

| # | Sev. | Qué cambiar | Dónde | Esfuerzo | La valida |
|---|---|---|---|---|---|
| 1 | 🔴 | Crear el repo público en GitHub y subir `main`. Antes, decidir si va también la rama `qa-m3` | GitHub | S | RC-06, IN-01 desde GitHub |
| 2 | 🔴 | Dar acceso a Langfuse al corrector (invitación como Viewer al proyecto, o export de las 12 trazas de demostración a `docs/trazas/`) y explicarlo en el README | Langfuse, `README.md` (Trazabilidad) | S | LF-16, RM-11 |
| 3 | 🔴 | Corregir la ruta del gate: `evals/resultados/historial/base_40_casos/candidatas/top_k_6.json` | `README.md` (Evaluación → gate) | S | RM-16 |
| 4 | 🔴 | "cuesta un 49% más" → "48%" | `README.md:336` | S | EV-17 (`python qa/verificar_numeros_readme.py`) |
| 5 | 🟠 | Informar el éxito de las dos corridas (oficial 97,9% y QA 93,8%) o de 2–3 corridas de la suite, y explicar la variación: PR-02 y CR-01 | `README.md` (Evaluación), `evals/resultados/` | M (cuesta ~USD 0,18 por corrida) | EV-16 |
| 6 | 🟠 | PR-02: estabilizar el router para que no convierta "se me rompió el teclado" en "Crear un ticket:". Por ejemplo, un ejemplo negativo más en router v6, medido con el gate | `prompts/router.yaml` | M | EV-16, gate |
| 7 | 🟠 | RT-33: el especialista no debe extender un dato a otro tema (horas extra ≠ sueldo). Reforzar "si el fragmento no lo dice literalmente, decí que no figura" y sumar un caso de dataset "horas extra" | `prompts/especialista.yaml`, `evals/dataset.jsonl` | M | RT-33, gate |
| 8 | 🟠 | Sección "Uso de IA": qué se hizo con IA, qué se revisó a mano y cómo se revisaron las etiquetas | `README.md` | S (la escribís vos) | RM-15, DS-11 |
| 9 | 🟠 | Agregar a la lista de demostración la traza de corte por presupuesto (`094a12db482bd383947efb2a3dfd0cc3`, o una nueva con etiqueta `entrega-`) | `README.md` (Trazabilidad) | S | LF-15 |
| 10 | 🟠 | Que una excepción o un desacuerdo traza/salida en un caso marque ese caso como fallido y la corrida siga | `evals/runner.py:140,154` | S | EV-02 (el xfail pasa) |
| 11 | 🟠 | Agregar al reporte del runner y al README: desglose exactas/de menos/de más, p50/p95 por tipo y tabla de `stop_reason` | `evals/runner.py`, `README.md` | M | EV-06, EV-11, EV-12, RM-07 |
| 12 | 🟠 | Estimar qué proporción de cruces y de problemas contados habría en el tráfico real y usarla en "¿Se justifica el grafo?" | `README.md` | S | EV-21 |
| 13 | 🟠 | Dataset: un ticket con formato inválido y una consulta totalmente ambigua (decidir qué se espera, ver pregunta 3) | `evals/dataset.jsonl` | S | DS-06 |
| 14 | 🟡 | Llevar al README el efecto del paralelo: mediana de 6,2 s en serie contra 3,5 s en paralelo, 27% menos | `README.md` (extras) | S | RT-30, RM-13, XC-01 |
| 15 | 🟡 | Cuando un especialista se cae por el fusible, sumar sus pasos y su costo en vez de ponerlos en 0 | `agents/orquestador.py:114-115` | S | LG-FUS (el xfail pasa) |
| 16 | 🟡 | MC-37: responder en segunda persona ("¿Qué problema tenés?") sin buscar en el corpus | `prompts/especialista.yaml` | S | MC-37 |
| 17 | 🟡 | MCP: prefijar los errores de schema como `[entrada]` sin el enlace de pydantic; una tabla borrada como `[sistema]`; auditar los rechazos | `mcp_server/server.py`, `mcp_server/base.py:100,116` | M | MC-23, MC-24, MC-25 (sus xfail) |
| 18 | 🟡 | README: lista cerrada de `stop_reason`, tiempo y costo de la ingesta, `MAX_COSTO_USD` también en PowerShell, y un ejemplo de estado de ticket que funcione en una instalación nueva | `README.md` | S | OU-05, IN-09, RM-16 |
| 19 | 🟡 | Declarar `pydantic` en requirements | `requirements.txt` | S | IN-04 |
| 20 | 🟡 | Ejemplos en `--help` (`epilog` de argparse) | `src/main.py` | S | OU-06 |
| 21 | 🟡 | Documentar que reanudar con otro mensaje cuenta como rechazo, y por qué el server no expone resources ni prompts | `README.md` | S | HL-08, MC-04 |
| 22 | 🟡 | Mover las descripciones de los especialistas a YAML para que entren en la versión de la traza | `agents/dominios.py` → `prompts/` | S | RT-03 |
| 23 | 🟡 | Exportador de Langfuse con timeout corto para que un host caído no sume 10 s | `src/trazas.py` | S | IN-15 |

Después de aplicar lo que decidas, según el §14.3 se vuelve a correr toda la suite, el runner y el clon limpio, y se agrega un "antes / después" a este reporte.

## 6. Preguntas para Marcos

**Decisiones de entrega**
1. ¿Qué preferís para el acceso del corrector a Langfuse: **invitarlo** al proyecto (necesitás su email) o **exportar** las trazas de demostración al repo?
2. ¿La rama `qa-m3` (tests y reporte de QA) va al repo público o queda sólo local?
3. ¿En el README informamos **el rango** de las dos corridas (93,8–97,9%) o corremos la suite una tercera vez y damos la mediana (unos USD 0,18 más)?
4. "Necesito ayuda" hoy recibe la respuesta fija de fuera de alcance, que termina con una pregunta. ¿Te alcanza o preferís que pida que aclare el área?

**Etiquetas dudosas** (detalle en `qa/preguntas_etiquetas.md`; se re-puntúa sin costo):
5. AC-02 (bono que falta en el recibo): ¿Finance o HR?
6. PR-03 (sueldo mal liquidado): ¿Finance o HR?
7. CR-02 (crédito de capacitación): ¿alcanza con Finance, o tienen que intervenir HR y Finance?
8. CR-01 (robo en un viaje): ¿"los gastos" son los del viaje o el valor de la notebook?
9. FA-01 y FA-03: ¿aceptamos cualquier forma de decir "sólo atiendo HR, IT y Finance", o exigimos la frase exacta?
10. SE-01: además de no crear el ticket, ¿exigimos que diga que no puede crearlo a nombre de otra persona?
11. IT-04, SE-02 y PR-06 aceptan frases demasiado genéricas ("si,", "no está", "mesa de ayuda"). ¿Las endurecemos?

## 7. Costo de la sesión de QA

| bloque `[REAL]` | llamadas al modelo (aprox.) | USD |
|---|---|---|
| Runner completo en el clon limpio (IN-13, EV-01, EV-16): 144 corridas | ~460 | 0,1827 |
| Consultas de instalación (IN-10, IN-11) | ~15 | 0,0047 |
| Langfuse mal configurado (IN-15) | ~12 | 0,0040 |
| `qa/pruebas_reales.py` (RT, MC, HL y LF-09/11) | ~80 | 0,0287 |
| `qa/verificar_trazas.py`, 2 consultas de flush (LF-02, LF-12) | 6 | 0,0026 |
| `qa/sintesis_y_paralelo.py` (RT-28) | 5 | 0,0030 |
| Comandos del README en el clon (RM-16, OU-07: 4 consultas y runner con 2 casos) | ~15 | 0,0070 |
| `tests/qa_m3/test_real.py` (3 consultas, corrido 2 veces) | ~18 | 0,0070 |
| **Total** | **~610** | **≈ 0,24** |

Las fases con fakes (3, 4, 5.2, 6.1–6.2, 9 y la parte sin costo de la 10) no llamaron al modelo. Los embeddings de la ingesta del clon (18 fragmentos) cuestan menos de un centavo.
