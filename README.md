# Pokémon Strategy Agent

An autonomous tactical advisor for competitive Pokémon analysis powered by **Google ADK**, **Gemini**, and **PokeAPI v2**. It separates deterministic domain calculations (type matrices, ability immunities, team synergy, 1v1 combat scoring, and cross-generation statistical benchmarking) from LLM orchestration so recommendations stay grounded in live, verified data rather than hallucinated stats.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Google ADK](https://img.shields.io/badge/Google-ADK%201.0+-4285F4?logo=google&logoColor=white)
![Gemini](https://img.shields.io/badge/LLM-Gemini-8E75B2?logo=googlegemini&logoColor=white)
![PokeAPI](https://img.shields.io/badge/API-PokeAPI%20v2-EF5350)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063?logo=pydantic&logoColor=white)
![httpx](https://img.shields.io/badge/Async-httpx-2C3E50)
![pytest](https://img.shields.io/badge/Tests-pytest--asyncio-0A9EDC?logo=pytest&logoColor=white)

## Architecture & Data Flow

```mermaid
flowchart TD
    UI["Entrypoints\nRich CLI (main.py) · Google ADK (adk web / adk run)"] --> Session["StrategyAgentSession / root_agent\n(pokemon_agent/agent.py)"]
    Session <--> LLM["Gemini Model\n(GOOGLE_API_KEY / GEMINI_MODEL)"]
    Session --> Tools["ADK Tool Layer (pokemon_agent/tools.py)\nget_pokemon_details · find_team_candidates\nevaluate_team_synergy · classify_and_group_pokemon\ncompare_generations · simulate_1v1_matchup"]
    Tools --> Engine["Deterministic Strategy Engine\n(pokemon_agent/strategy_engine.py)\nType multipliers · Ability immunities\nTactical roles · Synergy & 1v1 scoring"]
    Tools --> Client["Async PokeAPIClient\n(pokemon_agent/pokeapi_client.py)\nhttpx + Semaphore concurrency"]
    Client <--> Cache["Two-Tier Cache\nIn-Memory + TTL Disk Cache (.cache/pokeapi)"]
    Client <--> PokeAPI["PokeAPI v2\nhttps://pokeapi.co/api/v2"]
    Session -.-> Telemetry["TelemetryTracker (telemetry.py)\nAPI hits · Cache ratio · Tool calls · LLM tokens"]
    Client -.-> Telemetry
```

## Key Technical Features

- **Deterministic Strategy Engine:** Offloads math-heavy analysis (`compute_type_multiplier`, `detect_ability_immunities`, `classify_tactical_role`, `analyze_team_synergy`, `evaluate_generation_metrics`, `simulate_tactical_1v1`) to pure Python modules with typed domain models (`BaseStats`, `TypeRelations`, `PokemonProfile`).
- **Six Composable Google ADK Tools:** Exposes `get_pokemon_details`, `find_team_candidates`, `evaluate_team_synergy`, `classify_and_group_pokemon`, `compare_generations`, and `simulate_1v1_matchup` to `root_agent`.
- **Two-Tier Async Caching & Concurrency Control:** `PokeAPIClient` uses `httpx.AsyncClient` with configurable `asyncio.Semaphore` throttling (`POKEAPI_MAX_CONCURRENCY`), in-memory caching, and TTL disk persistence (`.cache/pokeapi`).
- **Built-In Observability:** `TelemetryTracker` captures per-turn and cumulative session metrics—PokeAPI requests, cache hit rate, tool invocations, and Gemini token consumption—rendered in Rich terminal panels.
- **Multi-Surface Execution & Test Suite:** Supports interactive CLI mode, scripted benchmark cases (`--case 1..4|all`), live tool verification without LLM calls (`--verify-tools`), Google ADK Web UI (`adk web`), and async unit tests (`pytest-asyncio`).

## Project Structure

```text
pokemon-strategy-agent/
├── main.py                        # Rich CLI entrypoint (--case, --prompt, --verify-tools, interactive)
├── pokemon_agent/
│   ├── __init__.py                # ADK package entrypoint
│   ├── agent.py                   # Google ADK root_agent & StrategyAgentSession orchestration
│   ├── tools.py                   # 6 ADK tool functions exposed to Gemini
│   ├── strategy_engine.py         # Deterministic type matrix, role, synergy, and 1v1 engine
│   ├── pokeapi_client.py          # Async httpx PokeAPI v2 wrapper with 2-tier cache
│   ├── models.py                  # Typed domain models (BaseStats, TypeRelations, PokemonProfile)
│   ├── telemetry.py               # API, cache, tool, and LLM token telemetry tracker
│   └── config.py                  # Environment-driven Settings loader
├── tests/
│   ├── test_adk_agent.py          # Agent orchestration tests
│   ├── test_pokeapi_client.py     # Async client & cache tests
│   └── test_strategy_engine.py    # Deterministic strategy calculation tests
├── pyproject.toml                 # Project metadata and pytest-asyncio configuration
├── requirements.txt               # Pip requirements
├── uv.lock                        # Locked dependency graph for uv
└── .env.example                   # Environment variable template
```

## Quick Start (Local Execution)

### 1. Clone & install dependencies

Using **uv** (recommended):
```bash
git clone https://github.com/GeneralMichi/pokemon-strategy-agent.git
cd pokemon-strategy-agent
uv sync
```

Or using **venv + pip**:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment variables

Copy `.env.example` to `.env` and set your Gemini API key (never commit `.env`):
```bash
cp .env.example .env
```

| Variable | Required | Default | Description |
| :--- | :---: | :--- | :--- |
| `GOOGLE_API_KEY` | Yes | — | Gemini API key from Google AI Studio |
| `GEMINI_MODEL` | No | `gemini-3.5-flash-lite` | Target Gemini model for `root_agent` |
| `POKEAPI_BASE_URL` | No | `https://pokeapi.co/api/v2` | PokeAPI v2 base endpoint |
| `POKEAPI_TIMEOUT_SECONDS` | No | `15` | HTTP request timeout |
| `POKEAPI_MAX_CONCURRENCY` | No | `15` | Max concurrent async PokeAPI calls |
| `POKEAPI_CACHE_TTL_SECONDS` | No | `86400` | Disk cache TTL in seconds |
| `POKEAPI_CACHE_DIR` | No | `.cache/pokeapi` | Local disk cache directory |

### 3. Run the agent & tests

```bash
# Interactive CLI
python main.py

# Run a single prompt or predefined benchmark cases (1-4 or all)
python main.py --prompt "Build a balanced team around Garchomp"
python main.py --case all

# Verify live PokeAPI tool integration without calling Gemini
python main.py --verify-tools

# Launch Google ADK Web UI
adk web

# Run unit tests
pytest
```
