"""Módulo de Tools expuestas al agente de Google ADK para consultas, agrupación, ranking y simulación."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any

from .models import PokemonProfile
from .pokeapi_client import PokeAPIError, default_pokeapi_client
from .strategy_engine import (
    analyze_team_synergy,
    compute_defensive_matchups,
     compute_type_multiplier,
    evaluate_generation_metrics,
    score_candidate_for_combat,
    simulate_tactical_1v1,
)
from .telemetry import telemetry


def _parse_csv_strings(raw_csv: str) -> list[str]:
    if not raw_csv or not raw_csv.strip():
        return []
    return [item.strip().lower() for item in raw_csv.split(",") if item.strip()]


def _parse_csv_ints(raw_csv: str, default: tuple[int, ...] = (1, 2, 3, 4)) -> list[int]:
    items = _parse_csv_strings(raw_csv)
    parsed: list[int] = []
    for item in items:
        digits = "".join(ch for ch in item if ch.isdigit())
        if digits:
            val = int(digits)
            if 1 <= val <= 9 and val not in parsed:
                parsed.append(val)
    return parsed or list(default)


def _select_diverse_team(
    scored_candidates: list[tuple[float, PokemonProfile, dict[str, Any]]],
    team_size: int,
    type_map: dict[str, Any],
) -> list[PokemonProfile]:
    """Construye vorazmente un equipo diverso evitando solapamiento excesivo de tipos y debilidades."""
    selected: list[PokemonProfile] = []
    used_types: dict[str, int] = defaultdict(int)

    for _, candidate, _ in scored_candidates:
        if len(selected) >= team_size:
            break
        if any(p.id == candidate.id for p in selected):
            continue

        # Evitar repetir tipos si aún hay suficientes candidatos disponibles
        if any(used_types[t] >= 1 for t in candidate.types) and len(scored_candidates) > team_size * 2:
            # Permitir máximo 2 del mismo tipo solo si aporta combinación dual única muy valiosa
            if any(used_types[t] >= 2 for t in candidate.types):
                continue
            # Verificar si empeora una debilidad compartida ya existente en >=2 miembros
            skip = False
            for existing_type_atk in type_map:
                weak_in_team = sum(
                    1
                    for member in selected
                    if compute_type_multiplier(existing_type_atk, member.types, type_map) >= 2.0
                )
                cand_weak = (
                    compute_type_multiplier(existing_type_atk, candidate.types, type_map) >= 2.0
                )
                if weak_in_team >= 2 and cand_weak:
                    skip = True
                    break
            if skip or any(used_types[t] >= 1 for t in candidate.types):
                continue

        selected.append(candidate)
        for t in candidate.types:
            used_types[t] += 1

    # Rellenar si el filtro estricto de tipos únicos dejó menos de team_size
    if len(selected) < team_size:
        for _, candidate, _ in scored_candidates:
            if len(selected) >= team_size:
                break
            if all(p.id != candidate.id for p in selected):
                selected.append(candidate)

    return selected


async def get_pokemon_details(pokemon_name: str) -> dict[str, Any]:
    """Consulta en PokeAPI el perfil completo de un Pokémon: stats base, tipos, generación, rol y debilidades.

    Args:
        pokemon_name: Nombre o ID del Pokémon en inglés (ej. 'garchomp', 'rotom-wash', 'charizard').

    Returns:
        Diccionario con estadísticas oficiales, tipos, habilidades, rol táctico y efectividades defensivas.
    """
    telemetry.record_tool_call("get_pokemon_details")
    try:
        profile, type_map = await asyncio.gather(
            default_pokeapi_client.get_pokemon_profile(pokemon_name, include_species=True),
            default_pokeapi_client.get_all_canonical_types(),
        )
        matchups = compute_defensive_matchups(profile, type_map)
        return {
            "status": "ok",
            "pokemon": profile.to_summary_dict(),
            "defensive_type_profile": matchups,
        }
    except PokeAPIError as exc:
        return {"status": "error", "message": str(exc)}


async def find_team_candidates(
    team_size: int = 6,
    combat_style: str = "balanced",
    rival_types_csv: str = "",
    allowed_generations_csv: str = "1,3,4",
    exclude_legendaries: bool = True,
) -> dict[str, Any]:
    """Recomienda los mejores candidatos y un equipo óptimo de N Pokémon desde PokeAPI según estilo y tipos rivales.

    Args:
        team_size: Cantidad N de Pokémon en el equipo (entre 1 y 6, por defecto 6).
        combat_style: Estilo táctico buscado: 'balanced', 'fast' (ofensivo veloz), 'bulky' (defensivo/resistente) o 'trick_room' (lentos potentes).
        rival_types_csv: Tipos elementales rivales a contrarrestar separados por coma en inglés (ej. 'dragon,fire' o '' si es general).
        allowed_generations_csv: Generaciones (1 a 9) donde buscar candidatos separadas por coma (ej. '1,2,3' o '4,5').
        exclude_legendaries: Si es True, excluye Pokémon legendarios y singulares/míticos para formato estándar justo.

    Returns:
        Equipo recomendado de N Pokémon con análisis de sinergia, debilidades y pool de candidatos alternativos.
    """
    telemetry.record_tool_call("find_team_candidates")
    team_size = max(1, min(6, int(team_size)))
    rival_types = _parse_csv_strings(rival_types_csv)
    gen_ids = _parse_csv_ints(allowed_generations_csv, default=(1, 3, 4))[:4]

    try:
        type_map = await default_pokeapi_client.get_all_canonical_types()
        gen_batches = await asyncio.gather(
            *(
                default_pokeapi_client.get_generation_profiles(
                    gid, include_species_flags=False, sample_size=65
                )
                for gid in gen_ids
            )
        )
        pool: dict[int, PokemonProfile] = {}
        for batch in gen_batches:
            for p in batch:
                if p.stats.bst >= 450:
                    pool[p.id] = p

        scored_prelim: list[tuple[float, PokemonProfile, dict[str, Any]]] = []
        for candidate in pool.values():
            score, meta = score_candidate_for_combat(
                candidate,
                type_map,
                style=combat_style,
                target_rival_types=rival_types,
            )
            scored_prelim.append((score, candidate, meta))

        scored_prelim.sort(key=lambda item: item[0], reverse=True)

        # Verificar flag real is_legendary/is_mythical en PokeAPI solo para el top 30 preseleccionado (ahorra cientos de llamadas HTTP)
        top_slice = scored_prelim[:30]
        verified_candidates: list[tuple[float, PokemonProfile, dict[str, Any]]] = []

        if exclude_legendaries:
            enriched_profiles = await asyncio.gather(
                *(
                    default_pokeapi_client.get_pokemon_profile(
                        cand.id, include_species=True, known_generation=cand.generation
                    )
                    for _, cand, _ in top_slice
                )
            )
            for (score, _, meta), full_prof in zip(top_slice, enriched_profiles):
                if not (full_prof.is_legendary or full_prof.is_mythical):
                    verified_candidates.append((score, full_prof, meta))
        else:
            verified_candidates = top_slice

        recommended_team = _select_diverse_team(verified_candidates, team_size, type_map)
        synergy_report = analyze_team_synergy(recommended_team, type_map)

        recommended_ids = {p.id for p in recommended_team}
        alternatives = [
            {
                **cand.to_summary_dict(),
                **meta,
            }
            for _, cand, meta in verified_candidates
            if cand.id not in recommended_ids
        ][:6]

        return {
            "status": "ok",
            "search_parameters": {
                "requested_team_size": team_size,
                "combat_style": combat_style,
                "target_rival_types": rival_types,
                "generations_searched": gen_ids,
                "exclude_legendaries": exclude_legendaries,
                "candidates_evaluated": len(pool),
            },
            "recommended_team_synergy": synergy_report,
            "top_alternative_candidates": alternatives,
        }
    except (PokeAPIError, ValueError) as exc:
        return {"status": "error", "message": str(exc)}


async def evaluate_team_synergy(pokemon_names: list[str]) -> dict[str, Any]:
    """Evalúa la sinergia ofensiva, cobertura STAB y vulnerabilidades defensivas de una lista específica de Pokémon.

    Args:
        pokemon_names: Lista de 1 a 6 nombres de Pokémon en inglés (ej. ['tyranitar', 'excadrill', 'zapdos']).

    Returns:
        Auditoría completa de cobertura de tipos, debilidades acumuladas, promedios de stats y roles.
    """
    telemetry.record_tool_call("evaluate_team_synergy")
    names = [n.strip() for n in pokemon_names if n and n.strip()][:6]
    if not names:
        return {"status": "error", "message": "Debes proporcionar al menos un nombre de Pokémon."}

    try:
        type_map = await default_pokeapi_client.get_all_canonical_types()
        profiles = await asyncio.gather(
            *(default_pokeapi_client.get_pokemon_profile(name, include_species=True) for name in names)
        )
        return {
            "status": "ok",
            "synergy_analysis": analyze_team_synergy(profiles, type_map),
        }
    except PokeAPIError as exc:
        return {"status": "error", "message": str(exc)}


async def classify_and_group_pokemon(
    criterion: str = "role",
    pokemon_names_csv: str = "",
    source_generation: int = 1,
    source_type: str = "",
    max_pokemon: int = 24,
) -> dict[str, Any]:
    """Obtiene un conjunto de Pokémon desde PokeAPI y los agrupa/clasifica según un criterio táctico o estadístico.

    Args:
        criterion: Criterio de agrupación: 'role' (rol táctico), 'type' (tipo primario), 'tier' (rango de BST) o 'speed' (nivel de velocidad).
        pokemon_names_csv: Lista opcional de nombres separados por coma (ej. 'pikachu,snorlax,gengar,alakazam'). Si está vacía, usa source_type o source_generation.
        source_generation: Número de generación (1 a 9) de donde extraer la muestra si no se especificaron nombres ni tipo.
        source_type: Tipo elemental opcional en inglés (ej. 'water', 'dragon') para agrupar Pokémon de ese tipo.
        max_pokemon: Límite de Pokémon a clasificar (entre 6 y 45, por defecto 24) para una tabla clara.

    Returns:
        Grupos estructurados con conteos, estadísticas promedio y detalles de cada Pokémon para formatear en tabla Markdown.
    """
    telemetry.record_tool_call("classify_and_group_pokemon")
    limit = max(6, min(45, int(max_pokemon)))
    explicit_names = _parse_csv_strings(pokemon_names_csv)

    try:
        if explicit_names:
            profiles = list(
                await asyncio.gather(
                    *(
                        default_pokeapi_client.get_pokemon_profile(n, include_species=True)
                        for n in explicit_names[:limit]
                    )
                )
            )
            dataset_origin = f"Lista específica ({len(profiles)} Pokémon)"
        elif source_type.strip():
            profiles = await default_pokeapi_client.get_type_pokemon_profiles(
                source_type.strip(), limit=limit
            )
            dataset_origin = f"Muestra representativa del tipo '{source_type.strip().lower()}' ({len(profiles)} Pokémon)"
        else:
            gen_id = max(1, min(9, int(source_generation)))
            profiles = await default_pokeapi_client.get_generation_profiles(
                gen_id, include_species_flags=False, sample_size=limit
            )
            dataset_origin = f"Muestra representativa de la Generación {gen_id} ({len(profiles)} Pokémon)"

        crit = criterion.lower().strip()
        groups: dict[str, list[PokemonProfile]] = defaultdict(list)

        for p in profiles:
            if crit in {"type", "tipo", "element", "elemento"}:
                key = p.types[0].capitalize() if p.types else "Unknown"
            elif crit in {"tier", "bst", "power", "poder", "stats"}:
                if p.stats.bst >= 525:
                    key = "Tier S/A - Élite (BST >= 525)"
                elif p.stats.bst >= 450:
                    key = "Tier B - Competitivo Estándar (BST 450-524)"
                elif p.stats.bst >= 380:
                    key = "Tier C - Transición / Nicho (BST 380-449)"
                else:
                    key = "Tier D - Etapa Inicial (BST < 380)"
            elif crit in {"speed", "velocidad", "speed_tier"}:
                if p.stats.speed >= 110:
                    key = "Ultra Rápidos (Spe >= 110)"
                elif p.stats.speed >= 85:
                    key = "Rápidos (Spe 85-109)"
                elif p.stats.speed >= 60:
                    key = "Velocidad Media (Spe 60-84)"
                else:
                    key = "Lentos / Aptos para Trick Room (Spe < 60)"
            else:
                # Por defecto: rol táctico competitivo
                key = p.tactical_role

            groups[key].append(p)

        formatted_groups: list[dict[str, Any]] = []
        for group_name, members in sorted(
            groups.items(), key=lambda item: len(item[1]), reverse=True
        ):
            members_sorted = sorted(members, key=lambda m: m.stats.bst, reverse=True)
            avg_bst = round(sum(m.stats.bst for m in members_sorted) / len(members_sorted), 1)
            avg_spe = round(sum(m.stats.speed for m in members_sorted) / len(members_sorted), 1)
            formatted_groups.append(
                {
                    "group_name": group_name,
                    "count": len(members_sorted),
                    "group_avg_bst": avg_bst,
                    "group_avg_speed": avg_spe,
                    "pokemon_list": [
                        {
                            "name": m.name,
                            "types": list(m.types),
                            "role": m.tactical_role,
                            "bst": m.stats.bst,
                            "atk": m.stats.attack,
                            "sp_atk": m.stats.special_attack,
                            "bulk_score": m.stats.bulk_score,
                            "spe": m.stats.speed,
                        }
                        for m in members_sorted
                    ],
                }
            )

        return {
            "status": "ok",
            "dataset_origin": dataset_origin,
            "criterion_used": criterion,
            "total_classified": len(profiles),
            "groups_count": len(formatted_groups),
            "groups": formatted_groups,
        }
    except (PokeAPIError, ValueError) as exc:
        return {"status": "error", "message": str(exc)}


async def compare_generations(
    generation_ids: list[int],
    criterion: str = "general",
    sample_per_generation: int = 60,
) -> dict[str, Any]:
    """Compara al menos 3 generaciones de Pokémon usando datos reales de PokeAPI para determinar la más completa.

    Args:
        generation_ids: Lista de IDs de generaciones a evaluar (del 1 al 9, mínimo 3 generaciones; ej. [1, 3, 4, 5]).
        criterion: Criterio principal de comparación: 'general' (balance integral), 'offensive' (poder y velocidad), 'defensive' (resistencia y tipos duales) o 'type_diversity' (distribución de los 18 tipos).
        sample_per_generation: Muestra estratificada por generación para optimizar latencia y llamadas API (por defecto 60; usar 0 para escanear el 100% de la generación).

    Returns:
        Ranking comparativo cuantitativo con métricas de BST, % competitivo, entropía de tipos, balance de roles y Top 5 por generación.
    """
    telemetry.record_tool_call("compare_generations")
    clean_ids: list[int] = []
    for gid in generation_ids:
        if 1 <= int(gid) <= 9 and int(gid) not in clean_ids:
            clean_ids.append(int(gid))

    # Garantizar el requisito obligatorio de evaluar al menos 3 generaciones
    for fallback_gid in (1, 3, 4, 5):
        if len(clean_ids) >= 3:
            break
        if fallback_gid not in clean_ids:
            clean_ids.append(fallback_gid)

    sample = 0 if sample_per_generation <= 0 else max(25, min(160, int(sample_per_generation)))

    try:
        # Evaluamos las especies de cada generación concurrentemente
        gen_profiles_list = await asyncio.gather(
            *(
                default_pokeapi_client.get_generation_profiles(
                    gid, include_species_flags=False, sample_size=sample
                )
                for gid in clean_ids
            )
        )

        evaluations = [
            evaluate_generation_metrics(gid, profs, criterion=criterion)
            for gid, profs in zip(clean_ids, gen_profiles_list)
        ]
        evaluations.sort(key=lambda e: e.get("completeness_score", 0.0), reverse=True)

        winner = evaluations[0]
        runner_up = evaluations[1] if len(evaluations) > 1 else None

        return {
            "status": "ok",
            "criterion_evaluated": criterion,
            "generations_compared_count": len(evaluations),
            "recommended_most_complete_generation": winner["generation"],
            "score_margin_over_second": (
                round(winner["completeness_score"] - runner_up["completeness_score"], 1)
                if runner_up
                else 0.0
            ),
            "methodology_note": (
                "Se analizaron todas las especies introducidas por generación en PokeAPI midiendo: "
                "BST promedio/mediana, proporción de Pokémon competitivos (BST >= 500), "
                "entropía de Shannon de los 18 tipos (0-100), % de doble tipo y equilibrio de roles tácticos."
            ),
            "generation_rankings": evaluations,
        }
    except (PokeAPIError, ValueError) as exc:
        return {"status": "error", "message": str(exc)}


async def simulate_1v1_matchup(pokemon_a: str, pokemon_b: str) -> dict[str, Any]:
    """Simula tácticamente un duelo 1v1 entre dos Pokémon comparando Velocidad, ventaja STAB, habilidades y presión Física/Especial.

    Args:
        pokemon_a: Nombre del primer Pokémon en inglés (ej. 'garchomp').
        pokemon_b: Nombre del segundo Pokémon en inglés (ej. 'weavile').

    Returns:
        Análisis táctico detallado con control de velocidad, multiplicadores de daño, ventana estimada de KO y veredicto.
    """
    telemetry.record_tool_call("simulate_1v1_matchup")
    try:
        type_map = await default_pokeapi_client.get_all_canonical_types()
        prof_a, prof_b = await asyncio.gather(
            default_pokeapi_client.get_pokemon_profile(pokemon_a, include_species=True),
            default_pokeapi_client.get_pokemon_profile(pokemon_b, include_species=True),
        )
        simulation = simulate_tactical_1v1(prof_a, prof_b, type_map)
        simulation["defensive_profile_a"] = compute_defensive_matchups(prof_a, type_map)
        simulation["defensive_profile_b"] = compute_defensive_matchups(prof_b, type_map)
        return {
            "status": "ok",
            "simulation": simulation,
        }
    except PokeAPIError as exc:
        return {"status": "error", "message": str(exc)}


ALL_STRATEGY_TOOLS = [
    get_pokemon_details,
    find_team_candidates,
    evaluate_team_synergy,
    classify_and_group_pokemon,
    compare_generations,
    simulate_1v1_matchup,
]
