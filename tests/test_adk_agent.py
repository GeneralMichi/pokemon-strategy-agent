"""Pruebas de integración del agente Google ADK y generación de esquemas de Tools para Gemini."""

from __future__ import annotations

from google.adk.tools import FunctionTool

from pokemon_agent.agent import StrategyAgentSession, root_agent
from pokemon_agent.tools import ALL_STRATEGY_TOOLS


def test_adk_root_agent_and_tool_declarations_valid() -> None:
    """Verifica que Google ADK construya declaraciones OpenAPI/Gemini válidas para las 6 tools."""
    assert root_agent.name == "pokemon_strategy_agent"
    assert len(root_agent.tools) == 6

    for func in ALL_STRATEGY_TOOLS:
        ft = FunctionTool(func=func)
        decl = ft._get_declaration()
        assert decl is not None
        assert decl.name == func.__name__
        assert decl.description


async def test_adk_session_initialization() -> None:
    """Comprueba que InMemorySessionService y Runner inicialicen la sesión sin errores."""
    session = StrategyAgentSession()
    sid = await session._ensure_session()
    assert isinstance(sid, str) and len(sid) > 0
