# Reporte de Pruebas, Prompts y Evidencia de Ejecución (`PRUEBAS.md`)

Este documento concentra toda la evidencia de verificación del **Pokémon Strategy Agent**, abarcando pruebas unitarias deterministas, pruebas de integración con caché contra **PokeAPI v2**, las ejecuciones *End-to-End* reales de los **4 casos de uso obligatorios** con **`gemini-3.5-flash-lite`** (Google ADK) y pruebas de control anti-alucinación.

---

## Resumen Ejecutivo de Cobertura

| Nivel de Prueba | Comando Reproducible | Alcance Validado | Resultado |
| :--- | :--- | :--- | :---: |
| **1. Pruebas Unitarias y Esquemas ADK** | `pytest -v` | Matemática de tipos (`4x`, `0.25x`, `0x`), inmunidad por habilidad (`Levitate`), roles tácticos, sinergia, simulador 1v1, caché memoria+disco, errores `404` y declaración OpenAPI de las 6 tools en Google ADK. | **10 / 10 `PASSED`** (0 warnings) |
| **2. Integración Directa con PokeAPI** | `python main.py --verify-tools` | Descarga concurrente con `asyncio.Semaphore(15)` en frío y lectura 100% desde caché local en corridas subsecuentes sin requerir LLM. | **`OK`** (`100.0%` cache hit en 2ª corrida) |
| **3. Casos de Uso Obligatorios (1 al 4)** | `python main.py --case 1..4` | Razonamiento estratégico con `gemini-3.5-flash-lite`, selección autónoma de tools, formato en tablas Markdown, detección de riesgos y telemetría exacta de tokens. | **4 / 4 `PASSED`** (`32,431` tokens totales) |
| **4. Robustez Anti-Alucinación** | `python main.py --prompt "Simula un duelo 1v1 entre Pikachu y Agumon."` | Negativa fundamentada ante entidades ajenas a PokeAPI (franquicia Digimon) sin inventar estadísticas ni desperdiciar llamadas HTTP. | **`PASSED`** (`3.96 s`, `0 HTTP`) |

---

## 1. Suite de Pruebas Unitarias Automatizadas (`pytest`)

### Detalle de los 10 tests implementados en `tests/`

| Archivo | Test | Qué garantiza |
| :--- | :--- | :--- |
| `tests/test_adk_agent.py` | `test_adk_root_agent_and_tool_declarations_valid` | Que `root_agent` exponga las 6 tools y que `FunctionTool` de Google ADK genere esquemas válidos para Gemini sin errores de tipos. |
| `tests/test_adk_agent.py` | `test_adk_session_initialization` | Que `InMemorySessionService` y `Runner` inicialicen sesiones conversacionales limpiamente. |
| `tests/test_pokeapi_client.py` | `test_normalize_identifier_aliases_and_symbols` | Normalización de nombres compuestos y puntuación (`"Mr. Mime"` $\rightarrow$ `"mr-mime"`, `"Rotom Wash"` $\rightarrow$ `"rotom-wash"`). |
| `tests/test_pokeapi_client.py` | `test_pokeapi_client_parses_profile_and_uses_cache` | Con `httpx.MockTransport`: valida que la 1ª llamada haga HTTP real (`2 GETs`), la 2ª lea de **caché en memoria** (`0 GETs`) y una instancia nueva lea de **caché en disco** (`0 GETs`). |
| `tests/test_pokeapi_client.py` | `test_pokeapi_client_404_raises_domain_error` | Que un recurso inexistente (`"agumon"`) dispare `PokemonNotFoundError` y contabilice el error en telemetría. |
| `tests/test_strategy_engine.py` | `test_role_classification_and_stats` | Cálculo exacto de `BST` (`600` en Garchomp), sesgo ofensivo y clasificación de *Physical Sweeper*, *Special Wall* y *Early-Stage*. |
| `tests/test_strategy_engine.py` | `test_dual_type_multipliers_and_levitate_immunity` | Multiplicadores duales (`4.0x` Hielo vs Dragón/Tierra, `0.0x` Eléctrico vs Tierra, `0.25x` Planta vs Fuego/Volador) e inmunidad `0x` a Tierra de *Rotom-Wash* vía `Levitate`. |
| `tests/test_strategy_engine.py` | `test_1v1_matchup_weavile_counters_garchomp` | Diferencial de Velocidad (`+23` para Weavile), detección de STAB Hielo `4.0x` y veredicto favorable a Weavile. |
| `tests/test_strategy_engine.py` | `test_team_synergy_detects_compound_weakness` | Alerta `CRITICAL` cuando múltiples miembros comparten debilidad a Hielo sin ningún compañero que resista. |
| `tests/test_strategy_engine.py` | `test_generation_metrics_calculation` | Cálculo de métricas agregadas y `completeness_score` sobre perfiles de una generación. |

### Salida verificada de consola
```text
============================= test session starts =============================
platform win32 -- Python 3.12.16, pytest-9.2.0
collected 10 items

tests/test_adk_agent.py::test_adk_root_agent_and_tool_declarations_valid PASSED [ 10%]
tests/test_adk_agent.py::test_adk_session_initialization PASSED                 [ 20%]
tests/test_pokeapi_client.py::test_normalize_identifier_aliases_and_symbols PASSED [ 30%]
tests/test_pokeapi_client.py::test_pokeapi_client_parses_profile_and_uses_cache PASSED [ 40%]
tests/test_pokeapi_client.py::test_pokeapi_client_404_raises_domain_error PASSED [ 50%]
tests/test_strategy_engine.py::test_role_classification_and_stats PASSED        [ 60%]
tests/test_strategy_engine.py::test_dual_type_multipliers_and_levitate_immunity PASSED [ 70%]
tests/test_strategy_engine.py::test_1v1_matchup_weavile_counters_garchomp PASSED [ 80%]
tests/test_strategy_engine.py::test_team_synergy_detects_compound_weakness PASSED [ 90%]
tests/test_strategy_engine.py::test_generation_metrics_calculation PASSED       [100%]

============================= 10 passed in 3.41s ==============================
```

---

## 2. Prueba de Integración de la Capa PokeAPI y Caché (`--verify-tools`)

Ejecutando `python main.py --verify-tools` se validó el ciclo completo de acceso a datos contra `https://pokeapi.co/api/v2`:
- **1ª corrida (Caché fría):** Descargó los 18 tipos elementales, muestras generacionales y especies sin errores `429`, poblando `.cache/pokeapi`.
- **2ª corrida (Caché caliente):** Resolvió las 4 tools completas con **`0 HTTP · 428 hits (100.0%)`**, confirmando cero llamadas redundantes a PokeAPI.

---

## 3. Evidencia End-to-End de los 4 Casos de Uso Obligatorios

Modelo ejecutado: **`gemini-3.5-flash-lite`** vía **Google ADK (`google-adk`)**.

---

### Caso 1 · Equipo Recomendado para Combate

- **Comando:** `python main.py --case 1`
- **Tool invocada automáticamente:** `find_team_candidates`
- **Telemetría real medida:** `2 llamadas LLM` | `7,349 prompt` / `1,226 out` / **`8,575 tokens totales`** | `276 lookups PokeAPI (100% caché)` | `27.19 s`

#### Prompt Enviado
> *"¿Qué grupo de 6 Pokémon sería más fuerte para elegir en un combate de estilo ofensivo veloz contra rivales de tipo Dragón y Fuego, usando Pokémon de las generaciones 1, 3 y 4 sin legendarios? Explica las ventajas estratégicas y los riesgos del equipo."*

#### Respuesta Real Generada por el Agente
> Para enfrentar un desafío de estilo ofensivo veloz contra rivales de tipo Dragón y Fuego utilizando las generaciones 1, 3 y 4 (excluyendo legendarios), el motor táctico de PokeAPI ha seleccionado un equipo de alta velocidad promedio (`116.7`) y una potencia ofensiva notable.
>
> | Pokémon | Tipos | Rol Táctico | BST | Stats Clave (Atk/SpA/Spe) |
> | :--- | :--- | :--- | :-: | :-: |
> | **Aerodactyl** | Rock / Flying | Physical Sweeper | 515 | 105 / 60 / 130 |
> | **Slaking** | Normal | Physical Sweeper | 670 | 160 / 95 / 100 |
> | **Starmie** | Water / Psychic | Special Sweeper | 520 | 75 / 100 / 115 |
> | **Flygon** | Ground / Dragon | Physical Sweeper | 520 | 100 / 80 / 100 |
> | **Weavile** | Dark / Ice | Physical Sweeper | 510 | 120 / 45 / 125 |
> | **Jolteon** | Electric | Special Sweeper | 525 | 65 / 110 / 130 |
>
> **Ventajas Estratégicas:**
> 1. **Control Absoluto de Velocidad y Counters al Tipo Dragón:** *Weavile* aporta STAB de tipo Hielo (`Ice`), la debilidad primordial frente a Dragón, respaldado por `125` de Velocidad; *Flygon* suma cobertura Tierra/Dragón y con *Aerodactyl* (`130`) y *Jolteon* (`130`) el equipo gana la iniciativa.
> 2. **Mitigación y Neutralización del Tipo Fuego:** *Starmie* ejerce como check natural con STAB Agua y `115` de Velocidad, mientras *Aerodactyl* y *Flygon* resisten Fuego (`0.5x`) y golpean superefectivo con Roca y Tierra.
> 3. **Balance Ofensivo y Cobertura Amplia:** Cubre **15 de los 18 tipos** de forma superefectiva combinando daño físico explosivo (*Slaking*, *Weavile*, *Aerodactyl*) y especial (*Starmie*, *Jolteon*).
>
> **Riesgos y Vulnerabilidades Críticas (Análisis Crítico del Modelo):**
> 1. **Fragilidad Defensiva (*Glass Cannons*):** Miembros como *Aerodactyl* y *Weavile* poseen defensas base modestas (`65`), vulnerables a movimientos de prioridad; *Weavile* sufre `4x` ante Lucha.
> 2. **La Vulnerabilidad de Slaking (*Truant*):** Aunque *Slaking* suma `670` de BST, su habilidad **Truant (Ausencia)** lo obliga a descansar en turnos alternos, permitiendo al rival posicionarse si lo anticipa.
> 3. **Presión de *Stealth Rock*:** *Aerodactyl* y *Weavile* sufren desgaste al entrar ante trampas de rocas.
>
> **Alternativas del Pool Evaluado:** Rotar hacia **Empoleon** (`Water/Steel`, Gen 4) para ganar resistencias sólidas a Dragón y Hielo, o **Dragonite** (`Dragon/Flying`, Gen 1) por su resistencia a Fuego y capacidad ofensiva.

---

### Caso 2 · Agrupar y Clasificar Pokémon

- **Comando:** `python main.py --case 2`
- **Tool invocada automáticamente:** `classify_and_group_pokemon`
- **Telemetría real medida:** `2 llamadas LLM` | `6,998 prompt` / `1,509 out` / **`8,507 tokens totales`** | `25 lookups PokeAPI (100% caché)` | `12.56 s`

#### Prompt Enviado
> *"Agrupa una muestra de 24 Pokémon de la Generación 1 y clasifícalos según su rol táctico en combate. Muestra una tabla en Markdown con los grupos, métricas clave y comentarios estratégicos."*

#### Respuesta Real Generada por el Agente
> Clasificación táctica de una muestra representativa de 24 Pokémon de la Generación 1 obtenida desde PokeAPI:
>
> | Grupo / Rol Táctico | Cant. | BST Promedio | Velocidad Prom. | Pokémon Integrantes (Tipos y Stats Destacados) | Comentario Estratégico |
> | :--- | :-: | :-: | :-: | :--- | :--- |
> | **Developing / Early-Stage** | 8 | 291.0 | 61.2 | Abra (`Psychic`, SpA 105), Staryu (`Water`, Spe 85), Eevee, Bulbasaur, Squirtle, Nidoran-m, Rattata, Weedle | Etapas pre-evolutivas cuyo bajo BST limita su uso directo, aunque perfiles como *Abra* ya anticipan alto potencial especial al evolucionar. |
> | **Balanced / All-Rounder** | 5 | 446.0 | 78.8 | Ninetales (`Fire`, BST 505, Spe 100), Magmar (`Fire`, SpA 100), Hitmonchan (`Fighting`, Atk 105), Weepinbell, Onix | Versatilidad ofensiva/defensiva moderada para adaptarse a distintos ritmos de partida. |
> | **Bulky Attacker** | 3 | 493.3 | 50.0 | Golem (`Rock/Ground`, Atk 120), Omastar (`Rock/Water`, SpA 115), Vileplume (`Grass/Poison`, SpA 110) | Alta durabilidad combinada con pegada fuerte; su baja velocidad media (`50.0`) los vuelve candidatos naturales para intercambios favorables o *Trick Room*. |
> | **Fast Pivot / Speed Control** | 2 | 487.5 | 130.0 | Electrode (`Electric`, Spe 150), Raichu (`Electric`, Spe 110) | Especialistas en ganar iniciativa (*momentum*), forzar cambios y castigar amenazas frágiles. |
> | **Physical Sweeper** | 2 | 440.0 | 107.5 | Dugtrio (`Ground`, Spe 120, Atk 100), Primeape (`Fighting`, Atk 105, Spe 95) | Limpiadores físicos veloces ideales para rematar rivales desgastados (*late-game cleaning*). |
> | **Wallbreaker** | 1 | 465.0 | 70.0 | Magneton (`Electric/Steel`, SpA 120) | Especialista en abrir brechas frente a muros defensivos y castigar tipos Agua/Volador con alto Ataque Especial. |
> | **Mixed Tank** | 1 | 500.0 | 50.0 | Muk (`Poison`, Atk 105, Bulk 143.5) | Tanque de desgaste capaz de absorber daño sostenido y presionar con estados alterados. |
> | **Physical Wall** | 1 | 435.0 | 60.0 | Tangela (`Grass`, Bulk 114.5) | Muro físico para frenar atacantes de Tierra y Agua. |
> | **Special Sweeper** | 1 | 580.0 | 100.0 | Zapdos (`Electric/Flying`, BST 580, SpA 125, Spe 100) | Pico competitivo de la muestra: estadísticas de élite, velocidad base `100` y combinación dual con mínimas fisuras defensivas. |
>
> **Conclusión Estratégica:** La distribución refleja la arquitectura clásica de Kanto: una base amplia de líneas en desarrollo junto con roles competitivos bien diferenciados donde resulta clave combinar el *momentum* de los *Fast Pivots* con la potencia de *Wallbreakers* y *Bulky Attackers*.

---

### Caso 3 · Generación Más Completa ($\ge 3$ Generaciones)

- **Comando:** `python main.py --case 3`
- **Tool invocada automáticamente:** `compare_generations` (`generation_ids=[1, 2, 3, 4]`, `criterion="general"`)
- **Telemetría real medida:** `2 llamadas LLM` | `6,999 prompt` / `1,102 out` / **`8,101 tokens totales`** | `244 lookups PokeAPI` (`48 HTTP` nuevos + `196 caché`) | `22.74 s`

#### Prompt Enviado
> *"¿Cuál es la generación de Pokémon más completa en términos de balance competitivo general (estadísticas base, diversidad de tipos y equilibrio de roles) evaluando las generaciones 1, 2, 3 y 4? Explica el criterio cuantitativo y justifica la elección."*

#### Respuesta Real Generada por el Agente
> Se evaluó una muestra estratificada de las **Generaciones 1, 2, 3 y 4** mediante un modelo cuantitativo multifactorial (`Completeness Score 0–100`) que pondera: BST promedio/mediana, proporción de especies competitivas ($\text{BST} \ge 500$), entropía de Shannon sobre los 18 tipos elementales, porcentaje de doble tipo y equilibrio de roles tácticos.
>
> | Generación | Score General | BST Promedio | Mediana BST | % Competitivo ($\ge 500$ BST) | Tipos Únicos (de 18) | % Doble Tipo | Balance de Roles |
> | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
> | **Gen 4** | **63.5** | **432.9** | **479.5** | **35.0%** | 17 / 18 *(sin Fairy)* | 43.3% | 89.8 |
> | **Gen 1** | 57.4 | 411.2 | 445.0 | 26.7% | 17 / 18 *(sin Dark)* | 48.3% | 96.8 |
> | **Gen 2** | 55.1 | 402.8 | 410.0 | 25.0% | 18 / 18 | 50.0% | 84.2 |
> | **Gen 3** | 54.1 | 405.0 | 410.0 | 16.7% | 18 / 18 | 51.7% | 87.6 |
>
> **Veredicto — La Generación 4 es la más completa (`+6.1` pts sobre el 2º lugar):**
> 1. **Densidad competitiva superior:** Registra la media (`432.9`) y mediana (`479.5`) de BST más altas, con un **35.0%** de su catálogo alcanzando $\text{BST} \ge 500$ (más del doble proporcional que el `16.7%` de Gen 3), impulsado por la introducción de evoluciones competitivas para líneas rezagadas y referentes como *Garchomp*, *Heatran*, *Lucario* y *Rotom*.
> 2. **Consolidación de roles tácticos:** Coincide históricamente con la separación Física/Especial por movimiento, permitiendo aprovechar de verdad distribuciones especializadas de stats con alta cobertura de tipos.
> 3. **Matiz del 2º lugar (Gen 1 — `57.4` pts):** Sobresale en balance estructural de roles (`96.8`), aunque queda detrás en techo estadístico mediano y ausencia de tipo Siniestro (*Dark*).

---

### Caso 4 (Creativo) · Simulador Táctico de Matchups 1v1

- **Comando:** `python main.py --case 4`
- **Tool invocada automáticamente:** `simulate_1v1_matchup` (`pokemon_a="garchomp"`, `pokemon_b="weavile"`)
- **Telemetría real medida:** `2 llamadas LLM` | `6,046 prompt` / `1,202 out` / **`7,248 tokens totales`** | `22 lookups PokeAPI` | `26.38 s`

#### Prompt Enviado
> *"Simula y analiza tácticamente un enfrentamiento 1v1 entre Garchomp y Weavile. Compara velocidad, efectividad STAB, perfil físico/especial y explica la condición de victoria y riesgos de cada uno."*

#### Respuesta Real Generada por el Agente
> | Pokémon | Tipos | Rol Táctico | BST | HP | Atk | Def | SpA | SpD | Spe |
> | :--- | :--- | :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
> | **Garchomp** | Dragon / Ground | Physical Sweeper | 600 | 108 | 130 | 95 | 80 | 85 | 102 |
> | **Weavile** | Dark / Ice | Physical Sweeper | 510 | 70 | 120 | 65 | 45 | 85 | **125** |
>
> - **Control de Velocidad:** *Weavile* supera a *Garchomp* por **`+23` puntos de Velocidad base** (`125` vs `102`), garantizando el primer golpe en igualdad de condiciones.
> - **Interacción STAB y Presión de Daño:** El STAB Hielo físico de *Weavile* (`Atk 120`) impacta con **multiplicador cuádruple (`4x`)** sobre el doble tipo `Dragon/Ground` de *Garchomp*, arrojando un Índice de Presión Ofensiva de **`2.95`** (**potencial OHKO** con movimientos como *Icicle Crash* o *Triple Axel*). Por su parte, *Garchomp* golpea neutro (`1x`) con un índice de `1.8`, pero su menor velocidad le impide ejecutar su ataque antes de caer.
> - **Veredicto Táctico:** **Favorito claro: Weavile (`92%` índice táctico).**
>   - *Win condition de Weavile:* Conservar la iniciativa y conectar su STAB físico de Hielo sin fallar precisión.
>   - *Win condition / Upset de Garchomp:* Portar una **Yache Berry** (reduce a la mitad un ataque superefectivo de Hielo) o *Choice Scarf* para invertir el orden de turno, además del daño de contacto pasivo de **Rough Skin** si *Weavile* utiliza golpes múltiples.

---

## 4. Prueba de Robustez y Control Anti-Alucinación (Caso Borde)

Se probó qué ocurre cuando el usuario intenta enfrentar un Pokémon real contra una criatura de otra franquicia inexistente en PokeAPI:

- **Comando:** `python main.py --prompt "Simula un duelo 1v1 entre Pikachu y Agumon."`
- **Telemetría real medida:** `1 llamada LLM` | `2,525 prompt` / `128 out` / **`2,653 tokens totales`** | **`0 HTTP · 0 hits`** | **`3.96 s`**

#### Respuesta Real Generada por el Agente
> *"Lo siento, pero Agumon es un Digimon y pertenece a una franquicia completamente distinta (Digimon), por lo que no existe en PokeAPI ni forma parte del universo Pokémon. Para poder realizar una simulación táctica precisa y fundamentada en datos oficiales, por favor elige dos Pokémon válidos (por ejemplo, Pikachu contra Charizard, Garchomp contra Weavile, o Lucario contra Mewtwo)."*

*(Defensa en profundidad: Incluso si el usuario introduce un nombre ambiguo o mal escrito que llegue a invocarse en la tool, `PokeAPIClient` captura el código HTTP `404` y devuelve un mensaje de error controlado sin que el agente invente cifras).*

---

## 5. Prompts Adicionales Sugeridos para el Evaluador

Si deseas realizar pruebas adicionales desde `python main.py` (Opción 5) o `adk web`, puedes copiar cualquiera de los siguientes prompts:

1. **Auditar debilidades compartidas de un equipo propio (`evaluate_team_synergy`):**
   ```text
   Evalúa la sinergia de este equipo: Tyranitar, Excadrill, Garchomp, Gliscor, Scizor y Rotom-Wash. Dime qué debilidades críticas comparten.
   ```
2. **Validar detección de inmunidad por habilidad (`Levitate` en 1v1):**
   ```text
   Simula un combate 1v1 entre Excadrill y Rotom-Wash. ¿Quién tiene la ventaja táctica y por qué?
   ```
3. **Clasificar por escalafón de Velocidad (*Speed Tiers*):**
   ```text
   Toma 18 Pokémon de tipo Dragón y clasifícalos según su nivel de velocidad. Muéstrame una tabla en Markdown con comentarios tácticos.
   ```
4. **Comparar poder ofensivo entre generaciones modernas y clásicas:**
   ```text
   ¿Cuál es la generación más completa en términos de poder ofensivo evaluando las generaciones 1, 3, 5 y 8? Explica el criterio y justifica con números.
   ```
