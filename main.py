"""CLI interactivo y ejecutor por argumentos para el Pokémon Strategy Agent (Google ADK + PokeAPI)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table

from pokemon_agent.agent import StrategyAgentSession
from pokemon_agent.config import get_settings
from pokemon_agent.pokeapi_client import default_pokeapi_client
from pokemon_agent.telemetry import telemetry
from pokemon_agent.tools import (
    classify_and_group_pokemon,
    compare_generations,
    find_team_candidates,
    simulate_1v1_matchup,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

console = Console()

DEFAULT_PROMPTS: dict[int, tuple[str, str]] = {
    1: (
        "Caso 1 · Equipo Recomendado para Combate",
        (
            "¿Qué grupo de 6 Pokémon sería más fuerte para elegir en un combate de estilo ofensivo veloz "
            "contra rivales de tipo Dragón y Fuego, usando Pokémon de las generaciones 1, 3 y 4 sin legendarios? "
            "Explica las ventajas estratégicas y los riesgos del equipo."
        ),
    ),
    2: (
        "Caso 2 · Agrupar y Clasificar Pokémon",
        (
            "Agrupa una muestra de 24 Pokémon de la Generación 1 y clasifícalos según su rol táctico en combate. "
            "Muestra una tabla en Markdown con los grupos, métricas clave y comentarios estratégicos."
        ),
    ),
    3: (
        "Caso 3 · Generación Más Completa",
        (
            "¿Cuál es la generación de Pokémon más completa en términos de balance competitivo general "
            "(estadísticas base, diversidad de tipos y equilibrio de roles) evaluando las generaciones 1, 2, 3 y 4? "
            "Explica el criterio cuantitativo y justifica la elección."
        ),
    ),
    4: (
        "Caso 4 (Creativo) · Simulador Táctico de Matchups 1v1",
        (
            "Simula y analiza tácticamente un enfrentamiento 1v1 entre Garchomp y Weavile. "
            "Compara velocidad, efectividad STAB, perfil físico/especial y explica la condición de victoria y riesgos de cada uno."
        ),
    ),
}


def render_metrics_panel(metrics: dict[str, Any], title: str = "Auditoría de IA y PokeAPI (Turno Actual)") -> None:
    """Muestra en consola una tabla compacta con el consumo real de tokens, tools y llamadas HTTP."""
    table = Table(show_header=True, header_style="bold cyan", expand=True)
    table.add_column("Llamadas LLM", justify="right")
    table.add_column("Tokens (Prompt / Out / Total)", justify="right")
    table.add_column("Tools Invocadas", justify="left")
    table.add_column("PokeAPI HTTP / Caché", justify="right")
    table.add_column("Tiempo Real", justify="right")

    tools_list = ", ".join(metrics.get("tools_invoked", [])) or "Ninguna"
    tokens_str = (
        f"{metrics.get('prompt_tokens', 0):,} / "
        f"{metrics.get('completion_tokens', 0):,} / "
        f"[bold]{metrics.get('total_tokens', 0):,}[/bold]"
    )
    api_str = (
        f"{metrics.get('pokeapi_http_calls', 0)} HTTP · "
        f"{metrics.get('pokeapi_cache_hits', 0)} hits "
        f"({metrics.get('pokeapi_cache_hit_rate_pct', 0.0)}%)"
    )
    wall_ms = metrics.get("wall_time_ms", 0.0)
    time_str = f"{wall_ms / 1000.0:.2f} s" if wall_ms >= 1000 else f"{wall_ms:.0f} ms"

    table.add_row(
        str(metrics.get("llm_calls", 0)),
        tokens_str,
        tools_list,
        api_str,
        time_str,
    )
    console.print(Panel(table, title=title, border_style="dim cyan"))


def check_api_key_or_warn() -> bool:
    settings = get_settings()
    if settings.has_valid_api_key:
        return True

    console.print(
        Panel(
            "[bold yellow]No se detectó una GOOGLE_API_KEY válida.[/bold yellow]\n\n"
            "1. Copia [cyan].env.example[/cyan] a [cyan].env[/cyan].\n"
            "2. Agrega tu clave de Google AI Studio ([link=https://aistudio.google.com/apikey]https://aistudio.google.com/apikey[/link]).\n"
            "3. Vuelve a ejecutar el comando.\n\n"
            "[dim]Tip: Puedes probar la capa de PokeAPI y las 4 tools sin API key ejecutando:[/dim]\n"
            "[green]python main.py --verify-tools[/green]",
            title="Configuración Requerida (Gemini API)",
            border_style="yellow",
        )
    )
    return False


async def execute_prompt(session: StrategyAgentSession, prompt: str, title: str = "Consulta al Agente") -> None:
    console.print(Panel(f"[italic]{prompt}[/italic]", title=f"[bold green]{title}[/bold green]", border_style="green"))
    if console.is_terminal:
        with console.status("[bold cyan]Consultando PokeAPI y razonando estrategia con Gemini (Google ADK)...[/bold cyan]"):
            result = await session.ask(prompt)
    else:
        console.print("[cyan]Consultando PokeAPI y razonando estrategia con Gemini (Google ADK)...[/cyan]")
        sys.stdout.flush()
        result = await session.ask(prompt)

    console.print(Panel(Markdown(result.response_text), title="[bold magenta]Respuesta del Agente[/bold magenta]", border_style="magenta"))
    render_metrics_panel(result.turn_metrics)
    sys.stdout.flush()


async def run_tools_verification() -> None:
    """Verifica en vivo las 4 tools contra PokeAPI sin requerir API Key de Gemini."""
    console.print(
        Panel(
            "Ejecutando prueba directa de integración contra [bold]PokeAPI v2[/bold] para los 4 casos de uso...",
            title="Verificación de Capa de Datos y Tools",
            border_style="cyan",
        )
    )
    telemetry.reset_turn()
    r1 = await find_team_candidates(
        team_size=4,
        combat_style="fast",
        rival_types_csv="dragon,fire",
        allowed_generations_csv="1,4",
        exclude_legendaries=True,
    )
    if r1.get("status") == "error":
        console.print(
            Panel(
                f"[bold red]No fue posible conectar con PokeAPI:[/bold red] {r1.get('message')}",
                border_style="red",
            )
        )
        return

    r2 = await classify_and_group_pokemon(criterion="role", source_generation=1, max_pokemon=12)
    r3 = await compare_generations(generation_ids=[1, 2, 3], criterion="general")
    r4 = await simulate_1v1_matchup("garchomp", "weavile")

    summary = {
        "case_1_team_members": [m["name"] for m in r1["recommended_team_synergy"]["members"]],
        "case_2_groups_found": [g["group_name"] for g in r2["groups"]],
        "case_3_winner_generation": r3["recommended_most_complete_generation"],
        "case_4_1v1_favored": r4["simulation"]["tactical_verdict"],
    }
    console.print_json(json.dumps(summary, indent=2, ensure_ascii=False))
    render_metrics_panel(telemetry.snapshot_turn(), title="Telemetría Real de PokeAPI (4 Tools combinadas)")


def build_custom_case_prompt(case_num: int) -> str:
    _, default_prompt = DEFAULT_PROMPTS[case_num]
    mode = Prompt.ask(
        "¿Usar consulta de demostración recomendada o personalizar parámetros?",
        choices=["demo", "custom"],
        default="demo",
    )
    if mode == "demo":
        return default_prompt

    if case_num == 1:
        n = Prompt.ask("Número de Pokémon (1-6)", default="6")
        characteristics = Prompt.ask(
            "Características del combate (ej. 'resistente contra Agua y Eléctrico en gen 1, 2 y 3')",
            default="equilibrado contra rivales tipo Hada y Acero sin legendarios",
        )
        return (
            f"¿Qué grupo de {n} Pokémon sería más fuerte para elegir en un combate {characteristics}? "
            "Consulta PokeAPI y explica ventajas y riesgos."
        )
    if case_num == 2:
        scope = Prompt.ask(
            "Conjunto a clasificar (ej. 'Generación 3', 'tipo Dragón', o lista de nombres)",
            default="Generación 3 (24 Pokémon)",
        )
        crit = Prompt.ask(
            "Criterio de clasificación (rol táctico / tipo / tier de BST / velocidad)",
            default="rol táctico",
        )
        return (
            f"Agrupa los Pokémon de {scope} y clasifícalos según {crit}. "
            "Muestra una tabla en Markdown con grupos y comentarios estratégicos."
        )
    if case_num == 3:
        gens = Prompt.ask("Generaciones a evaluar (mínimo 3, ej. '1, 3, 4, 5')", default="1, 3, 4, 5")
        crit = Prompt.ask(
            "Criterio de evaluación (balance general / poder ofensivo / solidez defensiva / diversidad de tipos)",
            default="balance general",
        )
        return (
            f"¿Cuál es la generación de Pokémon más completa en términos de {crit} evaluando las generaciones {gens}? "
            "Explica el criterio y justifica tu elección con datos."
        )

    poke_a = Prompt.ask("Primer Pokémon", default="tyranitar")
    poke_b = Prompt.ask("Segundo Pokémon", default="rotom-wash")
    return (
        f"Simula y analiza tácticamente un duelo 1v1 entre {poke_a} y {poke_b}. "
        "Compara velocidad, ventaja de tipos STAB, habilidades y vía de daño óptima."
    )


async def interactive_loop() -> None:
    settings = get_settings()
    console.print(
        Panel(
            "[bold cyan]Pokémon Strategy Agent[/bold cyan] · [white]Enacment Technical Challenge[/white]\n"
            f"Framework: [green]Google ADK[/green] | Modelo configurado: [yellow]{settings.gemini_model}[/yellow] | Datos: [blue]PokeAPI v2[/blue]",
            border_style="bright_blue",
        )
    )

    session = StrategyAgentSession()

    while True:
        console.print("\n[bold]Selecciona una opción:[/bold]")
        console.print("  [cyan]1[/cyan]) Caso 1: Equipo recomendado para combate")
        console.print("  [cyan]2[/cyan]) Caso 2: Agrupar y clasificar Pokémon (Tabla Markdown)")
        console.print("  [cyan]3[/cyan]) Caso 3: Generación más completa (>= 3 generaciones)")
        console.print("  [cyan]4[/cyan]) Caso 4 (Creativo): Simulador Táctico de Matchups 1v1")
        console.print("  [cyan]5[/cyan]) Consulta estratégica libre (chat multi-turno)")
        console.print("  [cyan]6[/cyan]) Ver telemetría acumulada de la sesión")
        console.print("  [cyan]7[/cyan]) Probar capa PokeAPI + Tools (no requiere API Key)")
        console.print("  [cyan]0[/cyan]) Salir")

        choice = Prompt.ask("\nOpción", choices=["0", "1", "2", "3", "4", "5", "6", "7"], default="1")

        if choice == "0":
            console.print("[green]¡Hasta pronto, Estratega![/green]")
            break

        if choice == "6":
            render_metrics_panel(
                telemetry.snapshot_session(),
                title="Auditoría Acumulada de toda la Sesión",
            )
            continue

        if choice == "7":
            await run_tools_verification()
            continue

        if not check_api_key_or_warn():
            continue

        try:
            if choice in {"1", "2", "3", "4"}:
                c_num = int(choice)
                title, _ = DEFAULT_PROMPTS[c_num]
                prompt_text = build_custom_case_prompt(c_num)
                await execute_prompt(session, prompt_text, title=title)
            elif choice == "5":
                console.print("[dim]Escribe 'salir' para volver al menú principal.[/dim]")
                while True:
                    user_q = Prompt.ask("[bold green]Tú[/bold green]").strip()
                    if not user_q or user_q.lower() in {"salir", "exit", "menu", "menú"}:
                        break
                    await execute_prompt(session, user_q, title="Consulta Libre")
        except Exception as exc:
            console.print(Panel(f"[bold red]Error durante la ejecución:[/bold red] {exc}", border_style="red"))


async def async_main() -> None:
    parser = argparse.ArgumentParser(
        description="Pokémon Strategy Agent (Google ADK + Gemini + PokeAPI)"
    )
    parser.add_argument(
        "--case",
        choices=["1", "2", "3", "4", "all"],
        help="Ejecuta directamente uno de los 4 casos de uso obligatorios (o 'all' para los 4).",
    )
    parser.add_argument(
        "--prompt",
        type=str,
        help="Ejecuta una consulta personalizada directamente desde línea de comandos.",
    )
    parser.add_argument(
        "--verify-tools",
        action="store_true",
        help="Ejecuta una prueba de integración en vivo contra PokeAPI de las 4 tools sin llamar a Gemini.",
    )
    args = parser.parse_args()

    try:
        if args.verify_tools:
            await run_tools_verification()
            return

        if args.case or args.prompt:
            if not check_api_key_or_warn():
                sys.exit(1)
            session = StrategyAgentSession()
            if args.case == "all":
                for num in (1, 2, 3, 4):
                    title, prompt_text = DEFAULT_PROMPTS[num]
                    await execute_prompt(session, prompt_text, title=title)
                render_metrics_panel(
                    telemetry.snapshot_session(),
                    title="Resumen Total (4 Casos de Uso)",
                )
            elif args.case:
                num = int(args.case)
                title, prompt_text = DEFAULT_PROMPTS[num]
                await execute_prompt(session, prompt_text, title=title)
            elif args.prompt:
                await execute_prompt(session, args.prompt, title="Consulta CLI")
            return

        await interactive_loop()
    finally:
        await default_pokeapi_client.close()


if __name__ == "__main__":
    asyncio.run(async_main())
