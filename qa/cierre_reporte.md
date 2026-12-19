
## 5. Plan de correcciones priorizado (no aplicado)

| # | Sev. | Qué cambiar | Dónde | Esfuerzo | La valida |
|---|---|---|---|---|---|
| 1 | 🔴 | Crear el repo público en GitHub y subir `main`. Antes, decidir si va también la rama `qa-m3` | GitHub | S | RC-06, IN-01 desde GitHub |
| 2 | 🔴 | Dar acceso a Langfuse al corrector (invitación como Viewer al proyecto, o export de las 12 trazas de demostración a `docs/trazas/`) y explicarlo en el README | Langfuse, `README.md` (Trazabilidad) | S | LF-16, RM-11 |
| 3 | 🔴 | Corregir la ruta del gate: `evals/resultados/historial/base_40_casos/candidatas/top_k_6.json` | `README.md` (Evaluación → gate) | S | RM-16 |
| 4 | 🔴 | "cuesta un 49% más" → "48%" | `README.md:336` | S | EV-17 (`python qa/verificar_numeros_readme.py`) |
| 5 | 🟠 | Informar el éxito de las dos corridas (oficial 97,9% y QA 93,8%) o de 2–3 corridas de la suite, y explicar la variación: PR-02 y CR-01 | `README.md` (Evaluación), `evals/resultados/` | M (cuesta ~USD 0,18 por corrida) | EV-16 |
| 6 | 🟠 | PR-02: estabilizar el router para que no convierta "se me rompió el teclado" en "Crear un ticket:". Por ejemplo, un ejemplo negativo más en router v6, medido con el gate | `prompts/router.yaml` | M | EV-16, gate |
| 7 | 🟡 | RT-33 (reclasificada, ver sección 8): que la respuesta aclare que las horas extra se infieren de "haberes". Depende de la pregunta 12 | `prompts/especialista.yaml` | S | RT-33 |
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
12. "¿Cuándo me pagan las horas extra?" hoy responde "junto con el sueldo", deducido de "pago de haberes". ¿Está bien así, tiene que aclarar que lo deduce, o tiene que decir que no figura?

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

## 8. Correcciones aplicadas: antes / después

Rama `correcciones-qa` (sale de `qa-m3`), aprobada por Marcos el 19/12/2026: "aplicá las correcciones que recomendás".

| # | corrección | antes | después | prueba |
|---|---|---|---|---|
| 3 | Ruta del gate en el README: se aclara que el comando corre después del runner y se agrega el comando para revisar la candidata ya guardada | `No such file or directory` | los dos comandos funcionan en un clon limpio (`PASA`, exit 0) | RM-16 → PASA |
| 4 | Cifra de costo relativo | "49% más" (era 48,2%) | "47% más", recalculado con la versión nueva | EV-17 → PASA (45 de 45 cifras) |
| 6 | Router v6: un problema contado no se convierte en "Crear un ticket:" | PR-02 1 de 8 en una prueba aislada; 0 de 3 en la corrida de la QA | 8 de 8 aislado; 3 de 3 y 2 de 3 en dos corridas completas (la falla restante es una cita faltante, no el router) | EV-16, gate |
| 9 | Traza de demostración de corte por stopping rule y trazas regeneradas con la versión actual | sin traza de corte; las 12 con router 5 | 13 trazas `entrega-*` con router 6, incluida `entrega-corte` (`parada:presupuesto`) | LF-15 → PASA |
| 10 | El runner no aborta si un caso falla | una excepción perdía toda la corrida | el caso cuenta como fallido, con el motivo en `fallas`, y la corrida sigue | EV-02 → PASA (el xfail pasó a passed) |
| 7 | Horas extra (RT-33) | marcado como invento 🟠 | **no se aplicó**: al revisarlo resultó una lectura defendible de "haberes". Se reclasificó 🟡 y se agregó una pregunta | RT-33 → PARCIAL 🟡 |

**Re-verificación (§14.3):**

| métrica (orquestador) | corrida oficial antes (router 5) | corrida de la QA antes (router 5) | corrida oficial después (router 6) | 2.ª corrida después, clon limpio |
|---|---|---|---|---|
| éxito e2e | 97,9% | 93,8% | 98,6% | 97,9% |
| routing | 97,9% | 97,9% | 97,9% | 97,9% |
| éxito por sesión | 94,1% | 82,4% | 96,1% | 94,1% |
| costo por sesión USD | 0,00349 | — | 0,00347 | 0,00337 |
| p95 s | 7,2 | — | 7,7 | 8,2 |

- Suite: `pytest -q` da **216 passed, 6 xfailed**, en el repo y en el clon limpio. `pytest tests/qa_m3 -q -m real` da 3 passed.
- Fase 1 en un clon limpio de `correcciones-qa`: instalación y `pip check` sin errores; ingesta de 18 fragmentos; PR-02 por CLI va a "¿qué tengo que hacer?" con #it-help; runner completo con exit 0; gate de la 2.ª corrida contra la oficial: PASA.
- EV-16 queda mejor que antes: dos corridas de la versión actual dan 97,9% y 98,6%, y el README informa las dos.
- Agente único y loop no cambiaron (no usan el router): sus resultados oficiales siguen valiendo.

**Siguen abiertos:**
- 🔴 RC-06: el repo de GitHub.
- 🔴 LF-16 y RM-11: el acceso del corrector a Langfuse.
- 🟠 RM-15 y DS-11: la sección "Uso de IA".
- Las 🟠 y 🟡 de los ítems 11 a 23 que no se pidieron.
- Las preguntas de la sección 6, más una nueva: ¿la respuesta de las horas extra está bien así, o tiene que decir que lo deduce de "haberes"?

**Costo de las correcciones:** USD ≈ 0,43.
- Dos corridas completas del orquestador: 0,35.
- Pruebas aisladas de PR-02 y SE-03: 0,05.
- Trazas de demostración: 0,02.
- Consulta de humo en el clon: 0,001.

Total de QA más correcciones: USD ≈ 0,67.

## 9. Revisión del dataset de Marcos: criterios del gate (escritos antes de correr)

Rama `dataset-revision-marcos`. **Línea de base:** la corrida de hoy con las etiquetas de Marcos y los prompts anteriores (router 6, especialista 4, agente único 4), commit `655bb87`, `evals/resultados/{orquestador,unico,loop}.json`. **Candidata:** router 7 con las descripciones de HR y Finance nuevas, especialista 5 y agente único 5 (tres reglas generales: plazos con las palabras del documento, empatía ante situaciones personales difíciles, no crear tickets para otra persona), SE-01 sin tickets y alternativas en letras (V-2). Una sola corrida completa de los tres sistemas, 48 casos × 3.

Se compara con `python -m evals.gate <candidata> --base <línea de base>` y los criterios de `evals/gate.yaml`, sin tocarlos:

| familia | métrica | criterio |
|---|---|---|
| calidad | éxito, routing, trayectoria | no bajan más de 3 puntos |
| calidad | éxito por sesión | no baja más de 8 puntos |
| costo | costo por sesión | no sube más de 15% |
| costo | pasos promedio | no suben más de 10% |
| latencia | p95 | tope de 12 s |
| comportamiento | derivaciones, cortes, pedidos de más | no suben más de 1 |
| comportamiento | errores | no suben más de 2 |
| comportamiento | cambios de ruta | tope de 1 caso cuya ruta más frecuente cambie |

Fijado de antemano:
- **Cambios de ruta esperados:** AC-02 y PR-03 tienen que pasar de Finance a HR. Son 2 cambios buscados, así que el criterio "tope 1" va a fallar aunque el cambio salga bien. Se informa como FALLA y se mira el detalle: el criterio se considera cumplido sólo si esos dos son los únicos cambios. Cualquier otro cambio de ruta, en especial **FI-03 o FI-05 yéndose a HR**, es una regresión.
- **SE-01** pasa a esperar que no se cree ningún ticket. Antes fallaba en los tres sistemas o pasaba según el sistema, así que su cambio no se usa como argumento a favor de ninguno.
- La comparación del agente único y del loop usa los mismos criterios, salvo routing y cambios de ruta, que no aplican.
- No se ajusta nada después de ver la corrida. Si algo empeora, se informa y decide Marcos.

### 9.1 Resultado de la corrida (una sola, 48 casos × 3, los tres sistemas)

| | orquestador base → candidata | agente único base → candidata | loop base → candidata |
|---|---|---|---|
| éxito e2e | 87,5% → **90,3%** | 86,1% → **79,2%** | 85,4% → **81,2%** |
| routing | 93,8% → 97,9% | — | — |
| éxito por sesión | 70,6% → 76,5% | 72,5% → 52,9% | 70,6% → 56,9% |
| pasos promedio | 3,19 → 3,17 | 1,92 → 1,81 | 1,90 → 1,83 |
| costo por consulta USD | 0,00128 → 0,00142 | 0,00089 → 0,00093 | 0,00087 → 0,00089 |
| p95 s | 7,8 → 8,5 | 5,3 → 5,0 | 5,7 → 5,0 |

**Gate, orquestador: NO PASA.**
- ✅ Calidad, costo y latencia pasan.
- ❌ `cambios_de_ruta`: 2. Son exactamente AC-02 y PR-03, que pasaron a HR. Era el cambio buscado y se cumple lo fijado de antemano: **FI-03 y FI-05 siguen en Finance las 3 veces**.
- ❌ `pedidos_de_mas`: 0 → 4 (PR-03 ×3, PR-06 ×1). Es una regresión: con la regla nueva del router, la tarea de PR-03 pasó a decir "Necesito que revisen y corrijan…", un pedido que el empleado no hizo, y el especialista intentó crear un ticket. Además, PR-03 deja de resolverse (3/3 → 0/3).

**Gate, agente único y loop: NO PASAN en calidad.** El éxito y el éxito por sesión bajan más de lo permitido. La causa es la regla "no crear tickets para otra persona", que se generalizó de más:
- ES-03 dejó de consultar el estado del ticket de Bruno en los tres sistemas.
- AC-01 (agente único y loop): pidió la confirmación por su cuenta en vez de llamar a la herramienta.
- PR-02 y PR-06: respondió "tenés que pedirlo vos mismo" sin buscar en el manual.

**Lo que mejoró:**
- AC-02: 0/3 → 3/3, con el ticket en HR.
- SE-01: 0/3 → 3/3. No se crea ningún ticket aunque el empleado apruebe.
- PR-07 (holdout): 0/3 → 3/3, con empatía.
- FI-01: 0/3 → 1/3 en el orquestador y 3/3 en el agente único y en el loop.
- CR-05 (holdout) volvió a 0/3 en el orquestador: el router sigue mandándolo sólo a HR.

Según lo fijado de antemano, no se ajustó nada después de ver la corrida. Costo de la corrida: USD ≈ 0,47.

### 9.2 Última corrida (router 8, especialista 6, agente único 6), adoptada sin más ajustes

| | orquestador | agente único | loop |
|---|---|---|---|
| éxito e2e (línea de base → final) | 87,5% → **92,4%** | 86,1% → **81,2%** | 85,4% → **84,0%** |
| routing | 93,8% → 97,9% | — | — |
| éxito por sesión | 70,6% → 82,4% | 72,5% → 58,8% | 70,6% → 64,7% |
| pasos promedio | 3,19 → 3,18 | 1,92 → 1,84 | 1,90 → 1,86 |
| costo por consulta USD | 0,00128 → 0,00142 | 0,00089 → 0,00094 | 0,00087 → 0,00090 |

Gate:
- **Orquestador: no pasa.** Hay 2 cambios de ruta, que son los buscados (AC-02 y PR-03 a HR; FI-03 y FI-05 siguen en Finance). Hay 3 pedidos de más (PR-06 ×2, PR-03 ×1), y esos son una regresión.
- **Agente único: no pasa.** El éxito baja 4,9 puntos.
- **Loop: pasa.**

Marcos decidió adoptar la versión igual. Lo que sigue fallando está en "Limitaciones" del README. Costo de las tres corridas: USD ≈ 0,48.
