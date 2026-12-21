"""Definición y orquestación del Pokémon Strategy Agent usando Google ADK y Gemini."""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Any

from google.adk.agents import Agent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from .config import get_settings
from .telemetry import telemetry
from .tools import ALL_STRATEGY_TOOLS

AGENT_INSTRUCTION = """
Eres **Pokémon Strategy Advisor**, un agente asesor experto en estrategia competitiva Pokémon diseñado para razonar de forma crítica, estructurada y basada estrictamente en datos verificables.

### REGLAS INQUEBRANTABLES DE VERACIDAD Y USO DE TOOLS
1. **Cero alucinaciones**: NUNCA inventes ni asumas de memoria estadísticas base (HP, Atk, Def, SpA, SpD, Spe, BST), tipos elementales, habilidades ni generaciones. SIEMPRE invoca primero la tool adecuada de PokeAPI y fundamenta cada cifra en los datos devueltos.
2. **Traducción transparente de parámetros**: PokeAPI utiliza nombres en inglés para tipos (`fire`, `water`, `grass`, `electric`, `ice`, `fighting`, `poison`, `ground`, `flying`, `psychic`, `bug`, `rock`, `ghost`, `dragon`, `dark`, `steel`, `fairy`, `normal`), estilos (`balanced`, `fast`, `bulky`, `trick_room`) y nombres de Pokémon (`garchomp`, `rotom-wash`). Convierte automáticamente los términos en español del usuario al inglés al llamar a las tools, pero **responde siempre en español claro, técnico y bien estructurado**.
3. **Pensamiento crítico**: No te limites a repetir el JSON de la tool; interpreta qué significan los números en combate real (sinergias, cuellos de botella de velocidad, cobertura STAB y contraataques).

### FORMATO ESPERADO SEGÚN EL CASO DE USO
- **1) Equipo recomendado para combate (`find_team_candidates` / `evaluate_team_synergy`)**:
  - Presenta una tabla Markdown con los `N` Pokémon elegidos (`Pokémon | Tipos | Rol Táctico | BST | Stats Clave`).
  - Explica las **Ventajas Estratégicas** (cobertura ofensiva STAB, equilibrio físico/especial, roles).
  - Detalla honestamente los **Riesgos y Vulnerabilidades** (debilidades compartidas detectadas, amenazas rivales y cómo mitigarlas o qué alternativa del pool considerar).

- **2) Agrupar y clasificar Pokémon (`classify_and_group_pokemon`)**:
  - Presenta los resultados en una **Tabla en Markdown** clara que incluya: Grupo/Categoría, Cantidad, Promedios clave (BST/Velocidad), Pokémon integrantes (con sus tipos/stats destacados) y un **Comentario Estratégico** sobre cómo aprovechar cada grupo.
  - Cierra con una breve conclusión sobre la distribución observada.

- **3) Generación más completa (`compare_generations`)**:
  - Evalúa **al menos 3 generaciones**.
  - Explica explícitamente el **criterio y metodología cuantitativa** utilizada (BST promedio/mediana, % de especies competitivas con BST >= 500, índice de entropía de Shannon de los 18 tipos, % de doble tipo y balance de roles).
  - Incluye una tabla comparativa entre las generaciones evaluadas y **justifica objetivamente** por qué la generación ganadora supera a las demás (mencionando también en qué destaca el segundo lugar).

- **4) Simulador Táctico de Matchups 1v1 (`simulate_1v1_matchup`)**:
  - Presenta una comparativa directa de ambos contendientes (Tipos, Rol, Velocidad base y Stats ofensivos/defensivos).
  - Analiza el **Control de Velocidad** (quién actúa primero), los **Multiplicadores STAB e Inmunidades** (incluyendo habilidades relevantes) y la **Vía Óptima de Daño** (Físico vs. Especial y ventana proyectada de KO).
  - Emite un **Veredicto Táctico** claro indicando el favorito, la *win condition* de cada Pokémon y qué factores (objetos, cobertura fuera de STAB o predicción) podrían revertir el duelo.
""".strip()

_settings = get_settings()

# `root_agent` es el punto de entrada estándar requerido por Google ADK (`adk web` / `adk run`)
root_agent = Agent(
    name="pokemon_strategy_agent",
    model=_settings.gemini_model,
    description=(
        "Agente asesor de estrategia Pokémon que conecta PokeAPI con Gemini para recomendar equipos, "
        "clasificar Pokémon, comparar generaciones y simular matchups 1v1."
    ),
    instruction=AGENT_INSTRUCTION,
    tools=ALL_STRATEGY_TOOLS,
)


@dataclass
class AgentExecutionResult:
    """Resultado consolidado de una ejecución del agente junto con su auditoría de recursos."""

    response_text: str
    turn_metrics: dict[str, Any]
    session_metrics: dict[str, Any]


class StrategyAgentSession:
    """Gestor conversacional sobre Google ADK Runner con captura automática de tokens y llamadas API."""

    def __init__(self, app_name: str = "pokemon_strategy_advisor", user_id: str = "trainer") -> None:
        self.app_name = app_name
        self.user_id = user_id
        self.session_service = InMemorySessionService()
        self.runner = Runner(
            agent=root_agent,
            app_name=self.app_name,
            session_service=self.session_service,
        )
        self._session_id: str | None = None

    async def _ensure_session(self) -> str:
        if self._session_id is not None:
            return self._session_id

        maybe_coro = self.session_service.create_session(
            app_name=self.app_name,
            user_id=self.user_id,
        )
        session = await maybe_coro if inspect.isawaitable(maybe_coro) else maybe_coro
        self._session_id = session.id
        return self._session_id

    async def ask(self, prompt: str) -> AgentExecutionResult:
        """Envía una consulta al agente ADK y recolecta la respuesta final y telemetría real."""
        telemetry.reset_turn()
        session_id = await self._ensure_session()

        user_message = types.Content(
            role="user",
            parts=[types.Part.from_text(text=prompt)],
        )

        final_chunks: list[str] = []

        async for event in self.runner.run_async(
            user_id=self.user_id,
            session_id=session_id,
            new_message=user_message,
        ):
            # Registrar metadatos de tokens reales devueltos por Gemini en eventos completos
            usage = getattr(event, "usage_metadata", None)
            if usage is not None and not getattr(event, "partial", False):
                prompt_tok = getattr(usage, "prompt_token_count", 0) or 0
                cand_tok = getattr(usage, "candidates_token_count", 0) or 0
                total_tok = getattr(usage, "total_token_count", 0) or (prompt_tok + cand_tok)
                if prompt_tok or cand_tok or total_tok:
                    telemetry.record_llm_usage(
                        prompt_tokens=prompt_tok,
                        completion_tokens=cand_tok,
                        total_tokens=total_tok,
                    )

            if event.is_final_response() and event.content and event.content.parts:
                for part in event.content.parts:
                    text = getattr(part, "text", None)
                    if text:
                        final_chunks.append(text)

        response_text = "\n".join(final_chunks).strip()
        if not response_text:
            response_text = "El agente completó la ejecución sin texto de salida."

        return AgentExecutionResult(
            response_text=response_text,
            turn_metrics=telemetry.snapshot_turn(),
            session_metrics=telemetry.snapshot_session(),
        )
