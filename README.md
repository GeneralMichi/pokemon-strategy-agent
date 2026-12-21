# Pokémon Strategy Agent · Enacment AI Engineer Challenge

Agente asesor de estrategia competitiva Pokémon que combina datos verificados en tiempo real de **[PokeAPI v2](https://pokeapi.co/api/v2)** con razonamiento generativo en **Gemini** orquestado mediante **Google ADK**.

---

## Elección del Framework (Google ADK)

Elegí **Google ADK (`google-adk` en Python)** porque encaja de forma nativa con el ecosistema Gemini para orquestar *function calling* tipado, sesiones con memoria (`InMemorySessionService`) y captura directa de metadatos de consumo de tokens en cada evento del `Runner`. Además, Python permite construir una capa asíncrona limpia con `httpx` + `asyncio.Semaphore` para evaluar cientos de especies de PokeAPI concurrentemente y exponer el mismo agente tanto en nuestro CLI interactivo como en la interfaz visual `adk web` sin duplicar código.

---

## Arquitectura de la Solución

El sistema sigue el principio de **separación entre cálculo determinista y razonamiento generativo**: Python calcula con exactitud matemática las efectividades de tipos duales (`0x` a `4x`), estadísticas base (BST), roles e índices de presión, mientras que Gemini interpreta esos indicadores para construir recomendaciones tácticas explicadas y críticas.

```text
pokemon-strategy-agent/
├── pokemon_agent/
│   ├── __init__.py          # Punto de descubrimiento para `adk web` / `adk run`
│   ├── agent.py             # Definición de `root_agent`, System Prompt y sesión con Runner
│   ├── config.py            # Configuración centralizada vía variables de entorno (.env)
│   ├── models.py            # Modelos inmutables (BaseStats, TypeRelations, PokemonProfile)
│   ├── pokeapi_client.py    # Wrapper async de PokeAPI (httpx, caché memoria+disco, semáforo, retries)
│   ├── strategy_engine.py   # Motor puro: matriz 18 tipos, roles, sinergia, entropía y duelo 1v1
│   ├── tools.py             # 6 Tools tipadas expuestas al modelo generativo
│   └── telemetry.py         # Auditoría en vivo de tokens (prompt/output) y llamadas HTTP vs caché
├── tests/                   # Suite de pruebas unitarias y de esquemas ADK (pytest)
├── main.py                  # CLI interactivo con Rich + ejecución directa por banderas
├── PRUEBAS.md               # Evidencia completa de tests unitarios, prompts y salidas reales E2E
├── .env.example             # Plantilla de configuración (sin secretos)
├── requirements.txt         # Dependencias compatibles con venv + pip
└── pyproject.toml           # Definición del proyecto Python 3.10+ y configuración de pytest
```

---

## Instalación y Configuración

### Requisitos previos
- **Python 3.10+** (probado en Python 3.12).
- Una **API Key de Gemini** obtenida en [Google AI Studio](https://aistudio.google.com/apikey).

### 1. Crear entorno virtual e instalar dependencias

**Opción A — Estándar (`venv` + `pip`):**
```bash
python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

**Opción B — Con `uv` (rápido):**
```bash
uv sync
```

### 2. Configurar variables de entorno (Gemini API Key)

Copia la plantilla `.env.example` a `.env` y coloca tu clave:

```bash
cp .env.example .env
```

Edita `.env`:
```env
GOOGLE_API_KEY=tu_api_key_real_de_ai_studio
GEMINI_MODEL=gemini-3.5-flash-lite
```

---

## Formas de Ejecución

### 1. CLI Interactivo (Recomendado)
Incluye menú guiado para los **4 casos de uso** (con modo demo o parámetros personalizados), **chat estratégico multi-turno** y un **Panel de Auditoría** al final de cada turno con tokens consumidos y llamadas a PokeAPI:

```bash
python main.py
```

### 2. Ejecución Directa por Argumentos CLI
```bash
# Ejecutar un caso de uso obligatorio específico (1, 2, 3 o 4)
python main.py --case 1
python main.py --case 4

# Ejecutar los 4 casos de uso en secuencia con reporte acumulado de tokens y API
python main.py --case all

# Hacer cualquier pregunta libre desde la terminal
python main.py --prompt "¿Qué equipo de 4 Pokémon resiste bien a Agua y Eléctrico en la Generación 3?"

# Verificar en vivo la conexión a PokeAPI y las 4 tools (no requiere GOOGLE_API_KEY)
python main.py --verify-tools
```

### 3. Interfaz Web Oficial de Google ADK (`adk web`)
Gracias a la estructura estándar del paquete `pokemon_agent/`, puedes inspeccionar visualmente las llamadas a tools y trazas del agente:
```bash
adk web
```

### 4. Ejecutar Pruebas Unitarias
```bash
pytest -v
```

---

## Casos de Uso Implementados

| # | Caso de Uso | Tool Principal | Qué resuelve y cómo estructura la respuesta |
| :-: | :--- | :--- | :--- |
| **1** | **Equipo recomendado para combate** | `find_team_candidates` / `evaluate_team_synergy` | Filtra candidatos reales en PokeAPI según tamaño `N`, estilo (`balanced`, `fast`, `bulky`, `trick_room`), tipos rivales a contrarrestar y exclusión opcional de legendarios. Construye un equipo diverso evitando debilidades acumuladas y detalla **ventajas tácticas y riesgos**. |
| **2** | **Agrupar y clasificar Pokémon** | `classify_and_group_pokemon` | Extrae una lista específica, un tipo elemental o una muestra representativa de una generación y la agrupa por **rol táctico** (*Physical/Special Sweeper*, *Wall*, *Tank*, *Pivot*), **tipo**, **tier de BST** o **Speed Tier**, generando una **tabla en Markdown con comentarios**. |
| **3** | **Generación más completa** | `compare_generations` | Evalúa concurrentemente **mínimo 3 generaciones completas** en PokeAPI calculando promedio/mediana de BST, % de especies competitivas ($\text{BST} \ge 500$), **entropía de Shannon de los 18 tipos (0–100)**, % de doble tipo y equilibrio de roles para justificar objetivamente la ganadora. |
| **4** | **Caso Creativo: Simulador Táctico de Matchups 1v1** | `simulate_1v1_matchup` | Enfrenta a dos Pokémon comparando diferencial exacto de **Velocidad** (*quién golpea primero*), multiplicadores reales de **STAB** (`0x` a `4x`), inmunidades pasivas por habilidad (*Levitate*, *Flash Fire*, *Water/Volt Absorb*), asimetría Física vs. Especial (`Atk/Def` vs `SpA/SpD`), ventana proyectada de KO (`OHKO`/`2HKO`/`3HKO+`) y factores de *upset*. |

*(Adicionalmente se expone `get_pokemon_details` para inspeccionar perfiles individuales en preguntas de seguimiento).*

---

## Supuestos Documentados

1. **Igualdad de condiciones competitivas**: Los cálculos de roles, presión ofensiva 1v1 y sinergia evalúan las **estadísticas base oficiales** a igual nivel, naturaleza neutra y sin objetos equipados (aunque el agente señala en su análisis cualitativo cuándo un *Choice Scarf* o cobertura extra cambiaría un duelo).
2. **Exclusión de formas especiales no estándar en muestreos**: Al muestrear por tipo o generación se priorizan especies canónicas (`id < 10000`) para evitar sesgar promedios con formas Totem o Gmax; en `find_team_candidates` los Pokémon legendarios/míticos se excluyen por defecto (`exclude_legendaries=True`) salvo que el usuario los pida.
3. **Inmunidades por habilidad**: Si un Pokémon posee una única habilidad en PokeAPI que otorga inmunidad (ej. `Levitate` en *Rotom-Wash* o *Flygon*), se trata como inmunidad garantizada (`0x`); si comparte ranura con otras habilidades posibles (ej. *Bronzong*), se reporta como **inmunidad condicional** para no inducir errores tácticos.

---

## Uso de IA (Documentación Crítica Obligatoria)

### 1. Dónde se usó IA y por qué
- **En tiempo de ejecución (Agente en Producción)**: Se utiliza **Gemini** a través de **Google ADK** exclusivamente donde aporta valor cognitivo real: interpretar la intención en lenguaje natural del usuario (en español), decidir qué combinación de tools invocar y sintetizar hallazgos numéricos complejos en recomendaciones estratégicas accionables (explicando *por qué* un núcleo funciona y *qué riesgos* corre). Toda la aritmética de tipos, agregaciones y rankings se delegó deliberadamente a Python determinista.
- **Durante el desarrollo**: Se empleó asistencia de IA para acelerar el *scaffolding* modular del paquete, diseñar los casos de prueba con `httpx.MockTransport` para validar la caché de dos niveles sin depender de red, y estructurar la interfaz en terminal con `rich`.

### 2. Sugerencias aceptadas vs. reescritas
- **Aceptadas**:
  - La convención nativa de Google ADK (`root_agent` expuesto en `pokemon_agent/agent.py` y exportado en `__init__.py`) para lograr compatibilidad simultánea entre nuestro CLI y `adk web`.
  - El uso de entropía de Shannon normalizada (`0–100`) en `strategy_engine.py` para cuantificar objetivamente la diversidad de tipos entre generaciones en el Caso 3.
- **Reescritas / Descartadas con criterio técnico**:
  - *Paso crudo de respuestas de PokeAPI al LLM (Reescrito)*: Un endpoint `/pokemon/{name}` devuelve decenas de miles de caracteres (sprites, índices de juegos desde Red/Blue y cientos de movimientos). Pasarlo directo al agente disparaba los tokens y degradaba el razonamiento. Se reescribió usando `PokemonProfile.to_summary_dict()`, comprimiendo cada Pokémon a ~120 tokens con sus métricas ya destiladas (reducción >99% de payload).
  - *Verificación ingenua de legendarios en toda una generación (Reescrito)*: Consultar `/pokemon-species/{id}` para 300+ Pokémon duplicaba las llamadas HTTP. Se reescribió en `find_team_candidates` aplicando un pre-filtro estadístico por estilo y verificando `/pokemon-species` únicamente sobre el *top 30* de candidatos.
  - *Cliente HTTP global único en entornos asíncronos (Reescrito)*: Un `httpx.AsyncClient` global falla con `RuntimeError: Event loop is closed` cuando distintos tests o ejecuciones recrean el *event loop* en Windows. Se reescribió vinculando clientes y semáforos al `id(asyncio.get_running_loop())`.

### 3. Riesgos detectados y mitigación
| Riesgo Detectado | Impacto | Estrategia de Mitigación Implementada |
| :--- | :--- | :--- |
| **Alucinación de stats, tipos o generaciones** | Recomendaciones falsas (ej. olvidar el tipo Hada en generaciones recientes o errar multiplicadores `4x`). | Cálculo 100% determinista en `strategy_engine.py` contra los endpoints `/type` y `/pokemon` de PokeAPI + regla estricta anti-memoria en `AGENT_INSTRUCTION`. |
| **Explosión de tokens en comparaciones masivas** | Latencia alta y agotamiento de cuota al comparar 3–4 generaciones (~400+ Pokémon). | Las tools pre-agregan distribuciones, promedios, entropía y solo serializan el *Top 5* de representantes por generación hacia el contexto del LLM (~700–1,200 tokens de entrada de tool). |
| **Saturación / Rate-Limiting hacia PokeAPI** | Errores `429` o bloqueos de red al lanzar cientos de GET concurrentes. | `asyncio.Semaphore(15)` para limitar concurrencia, reintentos automáticos con *exponential backoff* (`429`/`5xx`) y caché de dos niveles (memoria + JSON en `.cache/pokeapi` con TTL de 24h). |
| **Desajuste de idioma y nombres compuestos** | Usuario pregunta por *"Tierra/Dragón"* o *"Mr. Mime"* y PokeAPI espera slugs en inglés (`ground`, `mr-mime`). | Diccionario `COMMON_NAME_ALIASES` + fallback automático a `/pokemon-species/{slug}` para formas por defecto (`landorus` -> `landorus-incarnate`) + instrucción explícita de traducción ES→EN en el prompt del agente. |

### 4. Breve resumen de prompts y enfoque

#### A) Arquitectura del System Prompt del Agente (`pokemon_agent/agent.py`)
El `AGENT_INSTRUCTION` que gobierna al agente en producción se diseñó en **4 capas de control**:
1. **Identidad y restricción epistémica (*Grounding* estricto)**: Define el rol de *Pokémon Strategy Advisor* y prohíbe inventar estadísticas base, tipos, habilidades o generaciones sin invocar primero una tool de PokeAPI.
2. **Puente semántico bilingüe**: Instruye al modelo a traducir automáticamente criterios, tipos y nombres del español a los identificadores canónicos en inglés de PokeAPI (`"Dragón y Fuego"` $\rightarrow$ `"dragon,fire"`, `"ofensivo veloz"` $\rightarrow$ `"fast"`), respondiendo siempre en español técnico.
3. **Pensamiento crítico obligatorio**: Exige interpretar qué implican los datos en combate real (cuellos de botella de velocidad, habilidades negativas como *Truant*, daño residual de *Stealth Rock* o condiciones de *upset*) en lugar de limitarse a parafrasear JSON.
4. **Contratos de salida por caso de uso**: Especifica tablas Markdown obligatorias, separación explícita entre **Ventajas** y **Riesgos**, y justificación estadística al comparar generaciones.

#### B) Bitácora de Prompts usados durante el desarrollo asistido por IA
Durante la construcción del proyecto se utilizó IA como copiloto de ingeniería bajo revisión humana iterativa:
1. **Análisis de requerimientos y rúbrica**: *"Analiza el documento del reto para desglosar arquitectura esperada, casos de uso obligatorios y pesos de evaluación."* $\rightarrow$ Permitió alinear desde el inicio la separación en 3 capas (`pokeapi_client`, `tools`/`strategy_engine` y `agent`) y diseñar el módulo `telemetry.py`.
2. **Planificación arquitectónica antes de codificar**: *"Hagamos primero el plan de trabajo para resolver esto con Python + Google ADK, CLI interactivo con panel de métricas y un simulador táctico 1v1 como caso creativo."* $\rightarrow$ Se validó el diseño de pre-agregación determinista antes de escribir código.
3. **Selección crítica de modelo por vigencia y costo**: *"El modelo anterior (`gemini-2.5-flash`) fue deprecado; evalúa cuál es el mejor modelo vigente en Google AI Studio que sea económico para este flujo."* $\rightarrow$ Se verificó el catálogo activo de la API y se migró a `gemini-3.5-flash-lite` (\$0.30 / \$2.50 por millón de tokens).
4. **Auditoría de pruebas y trazabilidad**: *"Documenta los prompts enviados al agente y genera un reporte en Markdown (`PRUEBAS.md`) con todas las pruebas unitarias y ejecuciones reales realizadas."*

#### C) Prompts exactos de evaluación enviados al Agente (4 Casos de Uso + Caso Borde)
> Las salidas completas generadas por el agente y los logs de `pytest` pueden consultarse íntegramente en **[PRUEBAS.md](./PRUEBAS.md)**.

- **Caso 1 (Equipo recomendado):**
  > *"¿Qué grupo de 6 Pokémon sería más fuerte para elegir en un combate de estilo ofensivo veloz contra rivales de tipo Dragón y Fuego, usando Pokémon de las generaciones 1, 3 y 4 sin legendarios? Explica las ventajas estratégicas y los riesgos del equipo."*
- **Caso 2 (Agrupar y clasificar):**
  > *"Agrupa una muestra de 24 Pokémon de la Generación 1 y clasifícalos según su rol táctico en combate. Muestra una tabla en Markdown con los grupos, métricas clave y comentarios estratégicos."*
- **Caso 3 (Generación más completa):**
  > *"¿Cuál es la generación de Pokémon más completa en términos de balance competitivo general (estadísticas base, diversidad de tipos y equilibrio de roles) evaluando las generaciones 1, 2, 3 y 4? Explica el criterio cuantitativo y justifica la elección."*
- **Caso 4 — Creativo (Simulador Táctico 1v1):**
  > *"Simula y analiza tácticamente un enfrentamiento 1v1 entre Garchomp y Weavile. Compara velocidad, efectividad STAB, perfil físico/especial y explica la condición de victoria y riesgos de cada uno."*
- **Caso Borde Anti-Alucinación (Entidad ajena a Pokémon):**
  > *"Simula un duelo 1v1 entre Pikachu y Agumon."*

### 5. Modelo elegido y por qué
Se eligió **`gemini-3.5-flash-lite`** (parametrizable mediante `GEMINI_MODEL` en `.env`, pudiendo escalar a `gemini-3.8-flash` si se requiere razonamiento de horizonte más largo) por tres razones de ingeniería en producción:
1. **Vigencia y reemplazo oficial**: Tras la deprecación de `gemini-2.5-flash` en Google AI Studio, `gemini-3.5-flash-lite` es el modelo vigente recomendado para flujos agénticos rápidos de alto rendimiento con ventana de contexto de 1M de tokens.
2. **Calidad en *Tool Calling* + baja latencia**: Dado que toda la aritmética pesada (multiplicadores `0x`–`4x`, entropía de Shannon, rankings y simulación 1v1) reside de forma determinista en `strategy_engine.py`, `gemini-3.5-flash-lite` ofrece precisión sobresaliente al invocar tools y sintetizar tablas Markdown reduciendo al mínimo la latencia de respuesta en flujos de múltiples pasos.
3. **Máxima eficiencia de costos**: Con una tarifa de **\$0.30 USD / 1M tokens de entrada** y **\$2.50 USD / 1M tokens de salida** (más *Free Tier* en AI Studio), cuesta menos de la mitad que `gemini-3.8-flash` (\$0.75 / \$3.75), permitiendo ejecutar los 4 casos de uso completos por fracción de centavo.

### 6. Resumen del uso de tokens y llamadas a PokeAPI
El proyecto incluye un módulo de observabilidad en tiempo real (`pokemon_agent/telemetry.py`) que captura `usage_metadata` de cada evento del `Runner` de Google ADK y audita cada acceso a PokeAPI. A continuación se reportan las **métricas empíricas exactas** obtenidas al ejecutar los 4 casos de uso en vivo con **`gemini-3.5-flash-lite`** (2 llamadas al LLM por consulta: selección de tool + síntesis estratégica final):

| Caso de Uso Ejecutado | Lookups PokeAPI (Frío vs. Caché Caliente) | Llamadas LLM | Tokens Prompt (2 turnos ADK) | Tokens Salida | Tokens Totales |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **1. Equipo recomendado** (6 Pokémon, Gen 1/3/4, sin legendarios) | 276 GETs $\rightarrow$ **0 HTTP** (100% caché) | 2 | 7,349 | 1,226 | **8,575** |
| **2. Agrupar y clasificar** (24 Pokémon Gen 1 por rol táctico) | 25 GETs $\rightarrow$ **0 HTTP** (100% caché) | 2 | 6,998 | 1,509 | **8,507** |
| **3. Generación más completa** (Gen 1, 2, 3 y 4; 240 especies evaluadas) | 244 GETs $\rightarrow$ **0 HTTP** (100% caché) | 2 | 6,999 | 1,102 | **8,101** |
| **4. Simulador Táctico 1v1** (*Garchomp vs. Weavile*) | 22 GETs $\rightarrow$ **0 HTTP** (100% caché) | 2 | 6,046 | 1,202 | **7,248** |
| **Total Acumulado (4 Casos)** | **567 lookups** (**0 HTTP** tras poblar caché) | **8** | **27,392** | **5,039** | **32,431** |

> **Análisis crítico de eficiencia y costo:**
> - **Control de contexto**: En cada caso el `Runner` de ADK realiza 2 inferencias enviando las instrucciones del sistema y los esquemas de las 6 tools (~2,800 tokens por llamada). Notablemente, comparar **4 generaciones (240 especies)** en el Caso 3 consumió prácticamente los mismos tokens de entrada (`6,999`) que el duelo 1v1 (`6,046`), demostrando que la pre-agregación estadística en Python evita por completo la explosión de contexto.
> - **Costo real medido**: Los `32,431` tokens totales de los 4 casos representan apenas **~\$0.021 USD** a tarifa estándar de `gemini-3.5-flash-lite` (\$0.0082 de entrada + \$0.0126 de salida), o **\$0.00 USD** dentro del *Free Tier* de Google AI Studio.

### 7. Mejoras futuras que haría para llevarlo a producción
1. **Integración de *Learnsets*, Objetos y Habilidades Ofensivas**: Cruzar los endpoints `/move` y `/pokemon/{id}` para verificar si un Pokémon realmente aprende movimientos de cobertura específicos (ej. *Ice Spinner*, *Earthquake*) y modelar objetos clave (*Choice Scarf*, *Heavy-Duty Boots*, *Focus Sash*) en el simulador 1v1.
2. **Persistencia distribuida y despliegue API Cloud**: Reemplazar la caché en disco local por **Redis** (compartida entre réplicas) y exponer el agente mediante `adk api_server` / **FastAPI en Cloud Run** con límites de cuota por sesión y trazabilidad OpenTelemetry hacia Cloud Trace.
3. **Suite de Evals Automatizadas (*LLM-as-a-Judge*)**: Construir un *dataset* dorado de 30 escenarios competitivos para evaluar automáticamente en CI/CD que el agente nunca contradiga un multiplicador de la tool (`faithfulness`) y siempre incluya sección de riesgos.
