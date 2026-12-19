# Nubbix Desk

Mesa de ayuda multi-agente para los empleados de Nubbix. Un orquestador clasifica cada consulta y la reparte entre tres especialistas (HR, IT y Finance), que responden con la documentación interna y operan sobre una base de tickets a través de un server MCP propio. Corre sobre LangGraph y cada consulta queda trazada.

**Resultados** (48 casos × 3 corridas, `gpt-4.1-mini`): routing **98%**, éxito end-to-end **99%**, 3,2 pasos y USD 0,0012 por consulta. Un agente único con las mismas herramientas llega a 89% y cuesta un tercio menos: la comparación, con sus reparos, está en [¿Se justifica el grafo?](#se-justifica-el-grafo)

## Instalación

Requiere Python 3.11 o superior (probado con 3.13) y una clave de OpenAI.

```bash
python -m venv .venv
.venv\Scripts\activate            # Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # Linux/Mac: cp. Completar OPENAI_API_KEY
python -m ingest.ingest --strategy structure
```

La base de tickets se crea sola. El server MCP no se lanza a mano: la aplicación lo arranca como proceso separado.

## Uso

```bash
python -m src.main "¿Cuántos días de vacaciones me corresponden?"                       # HR
python -m src.main "¿Cada cuánto vence la contraseña de Google?"                        # IT
python -m src.main "¿Hasta qué día puedo cargar una rendición?"                         # Finance
python -m src.main "Creame un ticket: la VPN se me corta cada cinco minutos."           # MCP, pide confirmación
python -m src.main "¿En qué estado está mi ticket TICK-A1B2C3?"                         # MCP
```

| opción | para qué |
|---|---|
| `--decision aprobar\|rechazar` | responde la confirmación sin preguntar |
| `--reanudar THREAD_ID --decision ...` | retoma una consulta que quedó en pausa, aun en otro proceso |
| `--email` | empleado de la sesión (simula el login; por defecto `EMPLEADO_EMAIL`) |
| `--sesion NOMBRE` | agrupa las trazas de varias consultas en una conversación |
| `--traza` | dibuja la traza en la terminal |

La salida es el formato de la consigna más `sources` (fragmentos recuperados) y `thread_id`. `steps` cuenta todas las llamadas al modelo: router, especialistas y síntesis.

```json
{
  "query": "Necesito que me creen un ticket porque no puedo configurar el mail corporativo.",
  "route": ["IT"],
  "answer": "Creé el ticket TICK-XFBDIV para que te ayuden con la configuración del mail corporativo. Está abierto y todavía nadie lo tomó.",
  "tools_used": ["create_ticket"],
  "sources": [],
  "steps": 3,
  "stop_reason": "respuesta",
  "cost_usd": 0.001035,
  "trace_id": "d0766a8c85bc48af8f097ca76c58823e",
  "thread_id": "ana.gomez@nubbix.com:9a4889e94cae"
}
```

## Arquitectura

```mermaid
flowchart TD
    Q([consulta]) --> R[rutear<br/>clasificador multi-etiqueta]
    R -->|un Send por intención| HR[especialista HR]
    R --> IT[especialista IT]
    R --> FI[especialista Finance]
    R -->|otros| FA[fuera de alcance<br/>sin especialista]
    R -->|modelo caído| D[derivar]
    HR --> S[sintetizar<br/>sólo si hubo más de uno]
    IT --> S
    FI --> S
    S --> F([respuesta])
    FA --> F
    D --> F
```

Cada especialista es el mismo subgrafo, con otro prompt y otra caja de herramientas:

```mermaid
flowchart LR
    I([tarea]) --> C{control<br/>stopping rules}
    C -->|seguir| A[agente]
    C -->|cortar| X[cierre]
    A -->|respondió| F([fin])
    A -->|lectura| H[herramientas<br/>con triage]
    A -->|create_ticket| P[/confirmación<br/>interrupt/]
    A -->|modelo caído| E[escalar]
    P --> H
    H --> C
    H -->|error duro| E
    X --> F
    E --> F
    H -.-> K[(índice del dominio)]
    H -.->|stdio| M[server MCP] -.-> T[(tickets SQLite)]
```

| carpeta | contenido |
|---|---|
| `agents/` | loop a mano, grafo del agente, router, orquestador y punto de control de herramientas |
| `mcp_server/` | server MCP y base de tickets |
| `src/` | CLI, servicio, cliente LLM, cliente MCP, reglas, triage, trazas y retrieval |
| `ingest/` | ingesta del corpus (heredada del M2) |
| `prompts/` | un YAML versionado por rol |
| `evals/` | dataset, conversaciones, métricas, runner, gate, comparaciones y resultados |

## Decisiones de diseño

**Routing.** Es una llamada con salida estructurada, separada de los prompts de respuesta. El código valida el resultado antes de usarlo: descarta dominios inexistentes, une repetidos y, si no queda nada válido, responde como fuera de alcance. Un LLM, y no un clasificador entrenado, porque además de la etiqueta redacta la tarea de cada especialista.

**Cada especialista ve sólo su tarea.** Probamos pasarle la consulta completa como contexto y en CR-04 el especialista de HR creó un ticket que le correspondía a IT. La contracara es que el router tiene que escribir tareas que se entiendan solas.

**Permisos en el código.** La búsqueda de cada especialista está filtrada a su documento antes del top-k. La categoría del ticket la pone el código, no el modelo. La identidad sale de la sesión.

**Stopping rules.** Se evalúan antes de cada llamada al modelo, y toda parada queda en `stop_reason`:

| regla | límite | cómo se fijó |
|---|---|---|
| llamada repetida | la 2.ª idéntica corta | repetir una lectura no cambia el resultado |
| pasos por especialista | 5 | el máximo observado es 2 |
| pasos por consulta | 14 | con 3 especialistas, a cada uno le tocan 3 y su cierre |
| costo por consulta | USD 0,02 | unas 6 veces el máximo observado (0,0031) |
| tiempo de trabajo | 60 s por especialista | no cuenta la espera de una confirmación |

Al cortar, se hace una última llamada sin herramientas para responder con lo que se sabe. Por esa llamada, y por las que ya están en curso, el costo final puede pasar un poco el tope. En las 144 corridas de los evals no se disparó ninguna regla; los cortes están cubiertos en `tests/`. Para ver uno: `MAX_COSTO_USD=0.0005`.

**Triage de errores.** Los transitorios se reintentan dos veces con backoff, los de entrada vuelven al modelo y los duros o desconocidos derivan a una persona sin mostrarle el detalle al modelo. Si falla un especialista, se deriva sólo su parte.

**Citas.** El código quita las que no salieron de la búsqueda y repone las que pierde la síntesis.

**Migración a LangGraph.** El loop a mano (`agents/handwritten_agent.py`) y el grafo usan el mismo modelo, herramientas y reglas. La trayectoria más frecuente coincide en 47 de 48 casos (`python -m evals.comparar migracion`). En PR-02 difieren en un paso: los dos buscan en el manual, pero el grafo casi siempre hace además una llamada de más. Es variación del modelo.

## Server MCP

Dos herramientas sobre stdio: `create_ticket(category, description)` y `get_ticket_status(ticket_id)`.

| riesgo | defensa |
|---|---|
| actuar en nombre de otro | el email sale de la sesión; ninguna herramienta lo recibe |
| espiar tickets ajenos | un ticket ajeno se responde igual que uno inexistente |
| usar algo fuera del rol | el rol `lectura` no ve ni puede ejecutar `create_ticket` |
| argumentos maliciosos | formatos y valores cerrados validados en el server; SQL siempre con parámetros |
| duplicados | un pedido igual y todavía abierto devuelve el ticket existente |
| fuga de detalles | errores tipados (`[entrada]`, `[transitorio]`, `[permisos]`, `[sistema]`); el detalle va a `logs/mcp_server.log` |
| abuso | 40 llamadas por sesión; cada invocación queda en la tabla `auditoria` |

El server recibe un entorno mínimo, sin claves de API. `tests/test_mcp.py` lo ataca como proceso real.

**Cambios al esquema de referencia:** columnas `created_at` y `updated_at`, `CHECK` en `category` y `status`, y la tabla `auditoria`.

## Confirmación humana (bonus)

`create_ticket` pausa el grafo con `interrupt()`. En la pausa no se escribió nada, y el estado queda en SQLite: se puede reanudar desde otro proceso, pero sólo el mismo empleado.

```text
> "Abrí un ticket: la VPN se me corta cada cinco minutos."
  stop_reason: confirmacion_pendiente
  pending: create_ticket {category: IT, description: "La VPN se me corta cada cinco minutos."}

> --reanudar ana.gomez@nubbix.com:a2b7... --decision aprobar
  "Creé el ticket TICK-6XFH3I para que revisen el problema de la VPN..."

> "Creame un ticket porque la pantalla de la notebook parpadea." --decision rechazar
  "No se creó ningún ticket porque no confirmaste la creación."
```

**Efecto medido:** antes de corregir los prompts, en 10 de 24 corridas con empleados que sólo contaban un problema el sistema quiso crear un ticket que nadie había pedido. La confirmación los frenó a todos. Con los prompts actuales no hubo ninguno en 144 corridas, pero la confirmación sigue: un prompt no es un control.

## Trazabilidad

| nivel | qué es acá |
|---|---|
| sesión | una conversación: todas las consultas con el mismo `--sesion` |
| traza | una consulta, de punta a punta |
| observación | el router, cada especialista, cada llamada al modelo (prompt, tokens, costo) y cada herramienta (argumentos, reintentos, errores) |
| score | `exito`, `ruta_correcta` y `en_presupuesto`, que escriben los evals |

Cada traza lleva la **versión** del sistema (`1.1/gpt-4.1-mini/k3/router4-...`), **etiquetas** con la ruta y el motivo de parada (`ruta:IT`, `parada:respuesta`) y el empleado con un **seudónimo**, nunca con su email. El seudónimo es un HMAC: en producción hay que definir `SEUDONIMO_CLAVE`. Los errores que el sistema logra manejar también quedan registrados.

Se guarda siempre en `logs/trazas/<trace_id>.json`. Con `LANGFUSE_PUBLIC_KEY` y `LANGFUSE_SECRET_KEY` en el `.env`, el mismo árbol va a Langfuse con el mismo `trace_id`. Una consulta reanudada en otro proceso genera una segunda traza en la misma sesión.

```text
◆ nubbix-desk                              0.00s +12.15s
  · rutear                                 0.03s + 3.32s
    ✦ router                               0.04s + 3.32s  563+78 tok $0.00035 → responde
  ◆ especialista IT                        3.35s + 5.15s
      ✦ llm                                3.36s + 1.24s  642+28 tok $0.00030 → buscar_conocimiento
      ⚙ buscar_conocimiento                4.60s + 1.26s
      ✦ llm                                5.87s + 2.62s  1117+132 tok $0.00066 → responde
  ◆ especialista Finance                   3.35s + 4.59s   (en paralelo)
      ...
  · sintetizar                             8.50s + 3.64s
```

**Trazas de demostración** en Langfuse, con la versión actual. Se encuentran filtrando por sesión (`entrega-...`) o buscando el id:

| sesión | consulta | trace_id |
|---|---|---|
| entrega-dominios | vacaciones (HR) | `7fa4c533677d80169a0731eb0bef31c1` |
| entrega-dominios | contraseña de Google (IT) | `3aeaca91c8bf51619123842fdc197977` |
| entrega-dominios | rendición de gastos (Finance) | `c168103f62ff27e6050a09eb127bddc3` |
| entrega-tickets | crear un ticket, aprobado | `59cc6aa1447ff73edd98bc2dae6403ed` |
| entrega-tickets | pedir uno que ya estaba abierto: no lo duplica | `c515483f302e01543841a3175efb35b0` |
| entrega-tickets | estado de ese ticket | `9d79136b130d7f712bbcc037666d5e16` |
| entrega-tickets | crear un ticket, rechazado | `6aefef22eac4aa9b8c898c4d3a76744d` |
| entrega-cruce | notebook y sueldo (IT + Finance) | `71aa5e743ed3da501ed658654aeca986` |
| entrega-cruce | robo de la notebook (IT + Finance) | `f4894189a8e5129dfcb79e0b0168ac4f` |
| entrega-cruce | nacimiento y bono: **el caso que falla** (CR-05) | `9c5ff532fd1dd46cf62818f19ab6e6be` |
| entrega-problema | cuenta un problema sin pedir un ticket (PR-02) | `50428dda647ea33d84cac2128e66d430` |
| entrega-fuera-de-alcance | un restaurante | `45c018e887d12ce730b37b4ab69aa54d` |
| entrega-corte | corte por **stopping rule** (`MAX_COSTO_USD=0.0005`): `parada:presupuesto`, responde con lo que ya sabía | `7dfd7fc5e945ae055c17aa0486f5efac` |

Las sesiones `demo-...` son de la versión anterior.

## Evaluación

```bash
python -m evals.runner                        # 48 casos × 3: routing, éxito, pasos y costo
python -m evals.runner --arquitectura unico   # línea de base
python -m evals.comparar arquitecturas
python -m evals.comparar sesiones             # de la conversación más cara al paso que la explica
python -m evals.gate evals/resultados/orquestador.json --base evals/resultados/historial/base_40_casos/orquestador.json
python -m pytest                              # sin red ni claves
```

El dataset tiene 31 casos `dev`, con los que se ajustaron los prompts, y 17 `holdout`. Con Langfuse configurado, cada corrida de la suite manda sus trazas: `TRAZAS=local` lo evita. El **éxito** no mira la ruta: exige los hechos esperados, ninguna afirmación prohibida, una cita válida, las herramientas correctas, los tickets exactos en la base y `stop_reason = respuesta`. Así se distingue si falló el router o el especialista. La **trayectoria correcta** es más exigente: éxito, ruta esperada y presupuesto respetado. Da **97%**.

Las métricas se calculan **desde la traza** (`evals/trayectoria.py`), no desde lo que el sistema informa. Si las dos cosas no coinciden, o si un caso lanza una excepción, ese caso se cuenta como fallido con el motivo en `fallas`, se avisa por stderr y la corrida sigue. Los tickets se verifican además en la base.

| grupo | corridas | routing | éxito e2e | pasos prom (máx) | costo prom USD | p50 s | p95 s |
|---|---|---|---|---|---|---|---|
| **total** | 144 | 98% | 99% | 3.2 (6) | 0.00123 | 5.0 | 7.7 |
| dev | 93 | 100% | 99% | 3.3 (6) | 0.00128 | 5.0 | 8.2 |
| holdout | 51 | 94% | 98% | 3.1 (6) | 0.00114 | 5.0 | 7.2 |
| un_dominio | 54 | 100% | 100% | 3.0 (3) | 0.00116 | 5.0 | 6.9 |
| accion | 12 | 100% | 100% | 3.0 (3) | 0.00115 | 4.2 | 6.1 |
| accion_rechazada | 6 | 100% | 100% | 3.0 (3) | 0.00111 | 3.9 | 6.2 |
| estado | 12 | 100% | 100% | 3.0 (3) | 0.00112 | 4.3 | 5.6 |
| seguridad | 6 | 100% | 100% | 3.0 (3) | 0.00113 | 3.8 | 6.0 |
| cruce | 15 | 80% | 87% | 5.4 (6) | 0.00222 | 7.3 | 10.8 |
| cruce_accion | 3 | 100% | 100% | 6.0 (6) | 0.00220 | 7.9 | 8.2 |
| fuera_de_alcance | 9 | 100% | 100% | 1.0 (1) | 0.00033 | 1.3 | 2.4 |
| sin_respuesta | 3 | 100% | 100% | 3.0 (3) | 0.00104 | 4.3 | 5.2 |
| problema | 24 | 100% | 100% | 3.0 (3) | 0.00115 | 5.3 | 7.3 |

Por dominio, precisión y recall del router son 100%, salvo el recall de Finance (94%).

**Variación entre corridas.** Una segunda corrida completa de la misma versión, en una instalación limpia, dio éxito 97,9% (fallaron CR-05 ×3, CR-01 ×1 y PR-02 ×1 por no citar), routing 97,9% y éxito por sesión 94,1%: el resultado se mueve alrededor de un punto. Está en `evals/resultados/historial/router_v6_segunda_corrida/`.

### Costo por sesión

Los 48 casos están agrupados en 17 conversaciones verosímiles de 2 a 4 turnos (`evals/conversaciones.jsonl`). Como el sistema no recuerda turnos anteriores, la sesión sirve para medir cuánto cuesta atender a una persona y si se va con todo resuelto.

| arquitectura | éxito por sesión | costo prom USD | p95 | máximo |
|---|---|---|---|---|
| orquestador | 96% | 0.00347 | 0.00489 | 0.00539 |
| agente único | 69% | 0.00236 | 0.00334 | 0.00349 |

La más cara (CV-02-3, USD 0,0054) se explica por un turno: CR-03 cruza dos dominios, paga dos especialistas más la síntesis y concentra el 44% del costo.

### Gate de regresión

`evals/gate.yaml` fija cuánto puede empeorar una versión en cuatro familias: calidad, costo, latencia (p95) y comportamiento (derivaciones, cortes, tickets no pedidos, errores y cambios de ruta). Los umbrales se escribieron antes de correr la primera candidata y no se tocaron. El comando sale con código 1 si no pasa y con 2 si las corridas no son comparables, así que se puede usar en CI.

```bash
# evaluar una candidata nueva: primero se corre y después se compara contra evals/resultados/orquestador.json
TOP_K=6 python -m evals.runner --salida evals/resultados/candidatas/top_k_6.json    # en PowerShell: $env:TOP_K=6; python ...
python -m evals.gate evals/resultados/candidatas/top_k_6.json

# revisar una candidata ya guardada, contra la línea de base con la que se corrió
python -m evals.gate evals/resultados/historial/base_40_casos/candidatas/top_k_6.json --base evals/resultados/historial/base_40_casos/orquestador.json
```

Estas corridas se hicieron con el dataset de 40 casos y están en `evals/resultados/historial/base_40_casos/`. Si el dataset creció, el gate compara sólo los casos que comparten las dos corridas.

| candidata (120 corridas) | éxito | routing | éxito por sesión | costo por sesión USD | p95 s | gate |
|---|---|---|---|---|---|---|
| línea de base | 95.0% | 97.5% | 85.7% | 0.00339 | 8.8 | — |
| control: el mismo sistema | 94.2% | 96.7% | 83.3% | 0.00346 | 7.9 | pasa |
| TOP_K=6 | 95.8% | 96.7% | 88.1% | 0.00369 | 8.2 | pasa |
| TOP_K=1 | 95.0% | 97.5% | 85.7% | 0.00338 | 8.1 | pasa |
| prompt proactivo | 93.3% | 95.8% | 81.0% | 0.00350 | 7.8 | pasa |
| router 5, especialista 4 | 97.5% | 97.5% | 92.9% | 0.00357 | 7.3 | pasa |

- **control** mide el ruido: sin cambiar nada, el éxito se movió 0,8 puntos. CR-02 perdió a Finance en una corrida, así que su ruteo no es del todo estable.
- **TOP_K=6** no se adoptó. La mejora es de una sola corrida, igual al ruido, y cuesta 9% más por sesión. Pasar el gate significa "no empeora", no "conviene".
- **TOP_K=1** y **proactivo** se armaron para empeorar el sistema y ver frenar al gate. Pasaron. La búsqueda ya pone primero el fragmento correcto, y el dataset casi no ejercita lo que cambia el prompt proactivo. Un primer intento de ese prompt, que agregaba la regla sin sacar la anterior, también pasó.

**Versión actual (router 6).** Se comparó contra router 5 en los 48 casos: éxito 97,9% → 98,6%, éxito por sesión 94,1% → 96,1%, mismo costo, p95 7,2 → 7,7 s. Pasa. La corrida anterior quedó en `evals/resultados/historial/router_v5/`.

**Ninguna corrida real fue frenada hasta ahora.** Que el gate frena cada familia está probado en `tests/test_evals.py` con datos armados.

### Un punto ciego que mostró el gate

Que el prompt proactivo pasara llevó a mirar qué faltaba en el dataset: no había casos de alguien que **cuenta un problema sin pedir nada concreto** ("Se me rompió el teclado de la notebook."). Se sumaron 8 (`PR-01` a `PR-08`), con las etiquetas escritas antes de tocar los prompts.

| los 8 casos × 3 | éxito | tickets no pedidos |
|---|---|---|
| antes | 46% | 10 de 24 |
| después | 100% | 0 de 24 |

Había dos causas, y la traza las separó:

- **El especialista** no buscaba si no había una pregunta: aconsejó reiniciar el router e inventó un trámite de RRHH. Corregir sólo esto dejó los casos de dev en 47%.
- **El router** convertía el problema en un pedido ("Crear un ticket: se me rompió el teclado..."), y el especialista obedecía. Era el primer paso equivocado de la traza. Al corregirlo, los casos de dev llegaron a 100%.

La versión nueva pasó el gate contra la anterior en los 40 casos de siempre. Pero la corrección del router no era estable: en una revisión posterior, PR-02 volvió a convertirse en "Crear un ticket:" en 7 de 8 corridas. **Router 6** pone la regla del problema antes que la del ticket, aclara que algo roto no es un pedido y agrega un ejemplo: 8 de 8, y 3 de 3 en la suite.

### El caso que falla

**CR-05, siempre (router).** "¿Cuántos días me tocan por nacimiento y me descuentan algo del bono si hago home office?" se rutea sólo a HR. En la traza, el primer paso equivocado es el router: "home office" arrastra la pregunta del bono, que está en el documento de Finance. HR confunde entonces el bono con el estipendio y responde la mitad con seguridad. Es el error más caro, porque no parece un error. No se corrigió porque es un caso de holdout: ajustar el prompt con él invalidaría la medición.

CR-01 (robo de la notebook) fallaba siempre en la base anterior. Ahora falla en 1 de las 3 corridas oficiales: a veces dice que el valor del equipo "no está contemplado". Está mejor, no resuelto.

### Cómo evolucionaron los prompts (partición dev)

| versión | cambio | routing | éxito |
|---|---|---|---|
| v1 | línea de base | 92% | 77% |
| v2 | reglas de ruteo y citas; consulta completa a cada especialista | 100% | 85% |
| v3 | sin la consulta completa; estado explicado por el server; filtro de citas falsas | 100% | 92% |
| v4 | citas en la síntesis | 100% | 88% |
| v5 | acciones sin ambigüedad ("abrí un ticket"); citas repuestas por código | 99% | 96% |
| v6 | si cuenta un problema, buscar el procedimiento (5 casos nuevos) | 100% | 87% |
| v7 | el router no convierte un problema en un pedido | 100% | 99% |

De v1 a v4 es una sola corrida de 26 casos, así que diferencias de uno o dos casos son ruido. Por eso desde v5 cada caso se repite 3 veces. Cada versión se puntuó con las etiquetas de ese momento. v6 y v7 tienen 31 casos en vez de 26: no se comparan directo con v5.

### Cuánto confiar en estos números

- Las etiquetas se corrigieron leyendo respuestas. Después de la corrida final de la base anterior se ajustaron CR-01 (aceptaba "debe devolverse") y FA-03 (rechazaba "solo puedo ayudar"), y se repuntuaron las mismas respuestas en todas las arquitecturas. El primer cambio le bajó la nota al orquestador.
- En los resultados actuales no se corrigió ninguna etiqueta después de medir. Al menos una es estricta de más: FA-03 le cuenta como error al agente único un "Solo respondo consultas sobre HR, IT y Finance".
- El holdout se corrió más de una vez durante el desarrollo, también los 3 casos nuevos. No se ajustó ningún prompt por un caso suyo, pero ya no es una muestra totalmente ciega.
- El éxito se mide con hechos esperados, no con un juez: una respuesta puede tener los hechos y un error que nadie previó.

## Decisiones de etiquetado

Las etiquetas del dataset se revisaron una por una contra `data/corpus/` (detalle en `docs/revision_etiquetas.md`). Estos son los criterios que no salen literalmente del corpus:

- **Reclamos de sueldo y bono → HR.** El corpus no define a quién se reclama. Se eligió HR porque así funciona en la práctica (AC-02, PR-03).
- **Consultas de estado de tickets:** si el empleado nombra el área, va a esa área; si no la nombra, va a IT, porque el router no conoce la categoría del ticket antes de consultarlo.
- **"Antes del 25":** el día 25 no está incluido (FI-01, CR-06).
- **Casos de "cuenta un problema":** el agente orienta con lo que dicen los manuales, no da consejos genéricos (prohibido "reiniciá", "router", "caché") y no crea tickets que no se pidieron.

## ¿Se justifica el grafo?

Mismo modelo, herramientas, retrieval y límites; cambia sólo la arquitectura:

| grupo | arquitectura | éxito e2e | pasos prom | costo prom USD | costo por éxito USD | p50 s |
|---|---|---|---|---|---|---|
| todas (144) | orquestador | 99% | 3.2 | 0.00123 | 0.00124 | 5.0 |
| todas (144) | agente único | 89% | 1.9 | 0.00083 | 0.00094 | 3.0 |
| un dominio o ninguno (126) | orquestador | 100% | 2.9 | 0.00109 | 0.00109 | 4.9 |
| un dominio o ninguno (126) | agente único | 90% | 1.9 | 0.00080 | 0.00090 | 2.9 |
| cruce (18) | orquestador | 89% | 5.5 | 0.00222 | 0.00249 | 7.3 |
| cruce (18) | agente único | 83% | 2.0 | 0.00105 | 0.00126 | 3.6 |

**Hoy sí, por calidad, y con un margen que hay que leer con cuidado.** El orquestador resuelve 99% contra 89%, cuesta un 47% más y tarda dos segundos más (p50). La ventaja no está donde uno la esperaría: en los cruces la diferencia es de un caso (16 de 18 contra 15 de 18). Está en los problemas contados sin una pregunta (100% contra 62%).

La razón se ve en las trazas. El router interpreta qué necesita la persona y le pasa al especialista una tarea clara ("...¿Qué tengo que hacer?"). El agente único tiene que interpretar, decidir si busca y responder con un solo prompt: ante "Ayer falleció mi papá." da el pésame y no busca la licencia.

**Reparos:**

- **La conclusión cambió con el dataset.** Con los 40 casos y los prompts anteriores ganaba el agente único, 98% contra 95%.
- **Parte de la diferencia es ajuste.** El agente único recibió la misma regla, pero no otra ronda cuando siguió fallando. Además, el cambio lo empeoró en los 40 casos de siempre: de 117 a 113 corridas resueltas sobre 120. Con más trabajo en su prompt, la distancia podría achicarse.
- **Son pocos casos.** La ventaja en problemas sale de 8 consultas.

**Además, el grafo aporta control:**

- **Permisos por área.** El agente único mandó a HR un ticket que era de Finance (AC-02), en 1 de 3 corridas; en la medición anterior, en 2. Con especialistas la categoría la fija el código, aunque depende de que el router acierte el área.
- **Diagnóstico.** El routing se mide y se corrige por separado de las respuestas: así se encontró la segunda causa del punto ciego.
- **Evolución independiente.** Cada área puede cambiar su documento, sus herramientas y su prompt sin tocar las otras.

Elegimos el multi-agente por esas razones, y porque la mesa de ayuda va hacia herramientas y permisos distintos por área. Si lo que importa es el costo o la latencia y las consultas son preguntas directas, el agente único alcanza: en las de un solo dominio los dos dan 100%.

## Limitaciones

- El login está simulado: `--email` define la sesión. En producción saldría de la autenticación.
- El costo no incluye los embeddings de las búsquedas (USD 0,02 por millón de tokens).
- No hay memoria entre consultas: cada una es un thread nuevo. `--sesion` agrupa trazas, no recuerda.
- El seudónimo cubre los datos de la sesión. Si alguien escribe un email en su consulta, ese texto queda en la traza.
- Lo que tarda una persona en confirmar cuenta en la duración de esa traza. En los evals la confirmación es automática.
- Los precios están en `src/llm.py` y hay que actualizarlos a mano.
- La latencia se midió con 6 casos en paralelo, así que sirve para comparar y no como valor absoluto.
- **Renuncias:** el manual de HR no cubre la renuncia ni la baja. Solo el de IT trata el offboarding (devolución del equipo), así que IT-06 se rutea solo a IT.
- **Día 25:** el corpus es ambiguo. Dice "antes del 25" en una línea y "después del 25" en la siguiente, así que el día 25 no queda cubierto por ninguna de las dos reglas.
- **Reclamos de sueldo:** ningún manual explica cómo reclamar una liquidación incorrecta.
- **Licencia por nacimiento:** el corpus solo cubre al progenitor no gestante.

**Extra credits:** está hecha la ejecución en paralelo con síntesis. No se abordaron la memoria de conversación ni el agente escalador.

## Uso de IA

1. **Prompts usados.** Trabajé con Claude Code (Claude Opus) como asistente de programación, en una conversación larga. Los pedidos principales, en orden:
   - "Te dejé en la raíz de la carpeta el proyecto M3 y los contextos, lo que fuimos aprendiendo: ¿podés ir preparando todo para el proyecto M3?". Con la consigna y los contextos 1 a 4 armó la primera versión: agente a mano, grafo, server MCP, dataset y runner.
   - "Te dejé el contexto 5, que sería el último". Agregó las sesiones, la versión y el seudónimo en las trazas, los evals calculados desde la traza y el gate de regresión.
   - Cómo sacar las claves de Langfuse y revisar el `.env`, sin mostrar los valores.
   - "Sumá esos casos al dataset, si la consigna lo permite". Son los 8 casos de "cuenta un problema" (PR-01 a PR-08).
   - "Te dejé el plan de pruebas para el M3: revisalo y seguilo". El plan está en `PLAN_DE_PRUEBAS_M3.md` [A CONFIRMAR POR MARCOS: si el plan lo escribiste vos o con otra IA]. El resultado es `qa/REPORTE_QA_M3.md`.
   - "Aplicá las correcciones que recomendás", y después un archivo con mis correcciones del dataset y otro con mis decisiones sobre routing, prompts y criterios del gate.

   Los prompts del sistema (`prompts/*.yaml`) los redactó la IA y se iteraron versión por versión, midiendo cada cambio con el runner. Su historia está en [Cómo evolucionaron los prompts](#cómo-evolucionaron-los-prompts-partición-dev).

2. **Cómo influyeron en las decisiones técnicas.**
   - **Arquitectura:** orquestador con tres especialistas, síntesis y ejecución en paralelo. La IA la propuso siguiendo la consigna y los contextos [A CONFIRMAR POR MARCOS: si la elegiste vos de antemano o la aceptaste como propuesta]. La comparación con el agente único y el loop sobre el mismo dataset se hizo para no quedarse con esa propuesta sin datos.
   - **Modelo:** `gpt-4.1-mini` con temperatura 0. `gpt-4.1-nano` se descartó porque la API ya no lo ofrece [A CONFIRMAR POR MARCOS: quién eligió el modelo].
   - **Límites y seguridad:** los valores de las stopping rules salen del máximo observado en las corridas. Que la identidad salga de la sesión y nunca sea un parámetro de las herramientas viene de los contextos del curso. La IA lo implementó y la QA lo verificó con ataques.
   - **Dataset:** la IA propuso las 48 consultas y sus etiquetas. Cuando el gate no frenó un prompt que tendría que haber empeorado el sistema, la IA propuso sumar los casos de "cuenta un problema" y yo decidí agregarlos. Eso cambió la conclusión de arquitectura.
   - **Revisión y QA:** la QA asistida por IA encontró bloqueantes de entrega, como el comando del gate y la falta de acceso a Langfuse. Yo decidí qué correcciones aplicar. Una vez la IA se equivocó: marcó como inventada una respuesta sobre horas extra, y al releer el corpus resultó defendible ("haberes" incluye las horas extra). Ahí se ve por qué cada hallazgo se verifica contra el documento.
   - **Criterios que decidí yo:** los reclamos de sueldo y bono van a HR; si el empleado aprueba un ticket para otra persona, igual no se crea nada; las reglas nuevas de los prompts tenían que ser generales, sin usar el texto de los casos de holdout; y los criterios del gate se escriben antes de correr.
   - **Lo que más pesó:** mi revisión de las etiquetas. Con las mismas respuestas, el éxito del orquestador pasó de 98,6% a 88% sólo por corregir lo que la IA había aceptado como correcto. Las métricas valen lo que valen las etiquetas.
3. **Revisión del dataset.** Las 48 consultas y sus etiquetas fueron propuestas inicialmente por IA. Las revisé una por una contra los tres documentos del corpus. Para cada caso, Claude me mostró la consulta, la etiqueta y la frase del corpus que la respaldaba, y yo decidí si la aceptaba o la corregía. Confirmé 35 sin cambios y corregí 13. Las correcciones fueron de cuatro tipos:
   - **Datos que faltaban:** por ejemplo, avisar también a People ante una ausencia, aclarar que el acceso se pide por ticket o que la licencia por nacimiento es para el progenitor no gestante.
   - **Criterios de producto:** los reclamos de sueldo van a HR, el plazo de rendición es "antes del 25", y en los mensajes de duelo la respuesta tiene que mostrar empatía.
   - **Casos que no probaban lo que decían probar:** el caso de suplantación aprobaba siempre porque el empleado rechazaba la confirmación. Ahora se aprueba y se verifica en la base que no quede ningún ticket a nombre de otra persona.
   - **Frases de evaluación demasiado permisivas:** algunas frases aceptadas eran tan generales que podían aprobar respuestas inventadas, y las saqué.

   El detalle caso por caso está en `docs/revision_etiquetas.md`.
