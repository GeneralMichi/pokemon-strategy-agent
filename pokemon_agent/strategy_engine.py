"""Motor determinista de estrategia Pokémon: matriz de tipos, roles, sinergia, generaciones y 1v1."""

from __future__ import annotations

import math
import statistics
from collections import Counter
from typing import Any, Mapping, Sequence

from .models import BaseStats, PokemonProfile, TypeRelations

CANONICAL_TYPES: tuple[str, ...] = (
    "normal",
    "fire",
    "water",
    "electric",
    "grass",
    "ice",
    "fighting",
    "poison",
    "ground",
    "flying",
    "psychic",
    "bug",
    "rock",
    "ghost",
    "dragon",
    "dark",
    "steel",
    "fairy",
)

# Habilidades defensivas clave que otorgan inmunidad directa a un tipo elemental
ABILITY_TYPE_IMMUNITIES: dict[str, tuple[str, ...]] = {
    "levitate": ("ground",),
    "earth-eater": ("ground",),
    "flash-fire": ("fire",),
    "well-baked-body": ("fire",),
    "water-absorb": ("water",),
    "storm-drain": ("water",),
    "dry-skin": ("water",),
    "volt-absorb": ("electric",),
    "lightning-rod": ("electric",),
    "motor-drive": ("electric",),
    "sap-sipper": ("grass",),
}


def detect_ability_immunities(abilities: Sequence[str]) -> tuple[str, ...]:
    """Detecta inmunidades elementales potenciales derivadas de las habilidades del Pokémon."""
    immunities: list[str] = []
    for ability in abilities:
        for immune_type in ABILITY_TYPE_IMMUNITIES.get(ability.lower(), ()):
            if immune_type not in immunities:
                immunities.append(immune_type)
    return tuple(immunities)


def classify_tactical_role(stats: BaseStats) -> str:
    """Clasifica el rol táctico competitivo según la distribución de estadísticas base."""
    if stats.bst < 380:
        return "Developing / Early-Stage"

    if stats.speed >= 95:
        if stats.attack >= 100 and stats.attack >= stats.special_attack + 15:
            return "Physical Sweeper"
        if stats.special_attack >= 100 and stats.special_attack >= stats.attack + 15:
            return "Special Sweeper"
        if stats.attack >= 95 and stats.special_attack >= 95:
            return "Mixed Sweeper"
        if stats.speed >= 110:
            return "Fast Pivot / Speed Control"

    if stats.offensive_peak >= 110 and stats.speed < 95:
        if stats.bulk_score >= 120:
            return "Bulky Attacker"
        return "Wallbreaker"

    if stats.defense >= 110 and stats.defense >= stats.special_defense + 20 and stats.hp >= 65:
        return "Physical Wall"
    if stats.special_defense >= 110 and stats.special_defense >= stats.defense + 20 and stats.hp >= 65:
        return "Special Wall"
    if stats.bulk_score >= 130:
        return "Mixed Tank"

    return "Balanced / All-Rounder"


def compute_type_multiplier(
    attack_type: str,
    defender_types: Sequence[str],
    type_map: Mapping[str, TypeRelations],
    *,
    guaranteed_immunities: Sequence[str] = (),
) -> float:
    """Calcula el multiplicador exacto de daño (0x, 0.25x, 0.5x, 1x, 2x, 4x) de un tipo contra tipos defensores."""
    atk = attack_type.lower()
    if atk in {t.lower() for t in guaranteed_immunities}:
        return 0.0

    multiplier = 1.0
    for def_type in defender_types:
        rel = type_map.get(def_type.lower())
        if not rel:
            continue
        if atk in rel.no_damage_from:
            return 0.0
        if atk in rel.double_damage_from:
            multiplier *= 2.0
        elif atk in rel.half_damage_from:
            multiplier *= 0.5
    return multiplier


def compute_defensive_matchups(
    pokemon: PokemonProfile,
    type_map: Mapping[str, TypeRelations],
) -> dict[str, Any]:
    """Desglosa debilidades (4x, 2x), resistencias (0.5x, 0.25x) e inmunidades de un Pokémon."""
    # Si el Pokémon tiene una única habilidad y otorga inmunidad (ej. Levitate en Rotom/Flygon), es garantizada
    guaranteed_immunities = (
        pokemon.ability_immunities if len(pokemon.abilities) == 1 else ()
    )
    conditional_immunities = (
        pokemon.ability_immunities if len(pokemon.abilities) > 1 else ()
    )

    weak_4x: list[str] = []
    weak_2x: list[str] = []
    resist_half: list[str] = []
    resist_quarter: list[str] = []
    immune: list[str] = []

    for atk_type in CANONICAL_TYPES:
        mult = compute_type_multiplier(
            atk_type,
            pokemon.types,
            type_map,
            guaranteed_immunities=guaranteed_immunities,
        )
        if mult == 0.0:
            immune.append(atk_type)
        elif mult >= 4.0:
            weak_4x.append(atk_type)
        elif mult >= 2.0:
            weak_2x.append(atk_type)
        elif mult <= 0.25:
            resist_quarter.append(atk_type)
        elif mult <= 0.5:
            resist_half.append(atk_type)

    return {
        "weak_4x": weak_4x,
        "weak_2x": weak_2x,
        "resist_0_5x": resist_half,
        "resist_0_25x": resist_quarter,
        "immune_0x": immune,
        "conditional_ability_immunities": list(conditional_immunities),
    }


def analyze_team_synergy(
    team: Sequence[PokemonProfile],
    type_map: Mapping[str, TypeRelations],
) -> dict[str, Any]:
    """Evalúa cobertura ofensiva STAB, vulnerabilidades defensivas acumuladas y balance de roles de un equipo."""
    if not team:
        return {"error": "El equipo está vacío."}

    n_members = len(team)
    role_counts = Counter(p.tactical_role for p in team)
    bias_counts = Counter(p.stats.offensive_bias for p in team)

    # Cobertura ofensiva STAB contra los 18 tipos
    stab_types = sorted({t for p in team for t in p.types})
    super_effective_coverage: list[str] = []
    unhit_neutral_or_resisted: list[str] = []

    for target_type in CANONICAL_TYPES:
        best_mult = max(
            (compute_type_multiplier(stab, (target_type,), type_map) for stab in stab_types),
            default=1.0,
        )
        if best_mult >= 2.0:
            super_effective_coverage.append(target_type)
        elif best_mult < 1.0:
            unhit_neutral_or_resisted.append(target_type)

    # Matriz defensiva del equipo por cada tipo atacante
    type_vulnerability_summary: dict[str, dict[str, int]] = {}
    compound_weaknesses: list[dict[str, Any]] = []
    well_covered_types: list[str] = []

    weak_threshold = 2 if n_members <= 4 else 3

    for atk_type in CANONICAL_TYPES:
        weak_count = 0
        resist_or_immune_count = 0
        weak_members: list[str] = []

        for member in team:
            guaranteed = member.ability_immunities if len(member.abilities) == 1 else ()
            mult = compute_type_multiplier(
                atk_type, member.types, type_map, guaranteed_immunities=guaranteed
            )
            if mult >= 2.0:
                weak_count += 1
                weak_members.append(f"{member.name} ({mult:g}x)")
            elif mult < 1.0:
                resist_or_immune_count += 1

        type_vulnerability_summary[atk_type] = {
            "weak": weak_count,
            "resist_or_immune": resist_or_immune_count,
        }

        if weak_count >= weak_threshold and resist_or_immune_count == 0:
            compound_weaknesses.append(
                {
                    "attack_type": atk_type,
                    "severity": "CRITICAL (sin resistencias)",
                    "affected_members": weak_members,
                }
            )
        elif weak_count >= weak_threshold:
            compound_weaknesses.append(
                {
                    "attack_type": atk_type,
                    "severity": "MODERATE",
                    "affected_members": weak_members,
                    "resists_available": resist_or_immune_count,
                }
            )
        if resist_or_immune_count >= 2 and weak_count <= 1:
            well_covered_types.append(atk_type)

    avg_bst = round(statistics.mean(p.stats.bst for p in team), 1)
    avg_speed = round(statistics.mean(p.stats.speed for p in team), 1)

    return {
        "team_size": n_members,
        "members": [p.to_summary_dict() for p in team],
        "averages": {"bst": avg_bst, "speed": avg_speed},
        "role_distribution": dict(role_counts),
        "damage_split": dict(bias_counts),
        "stab_types_present": stab_types,
        "offensive_super_effective_coverage_count": len(super_effective_coverage),
        "offensive_super_effective_against": super_effective_coverage,
        "types_resisting_all_team_stabs": unhit_neutral_or_resisted,
        "compound_defensive_weaknesses": compound_weaknesses,
        "strong_defensive_resistances": well_covered_types,
    }


def score_candidate_for_combat(
    pokemon: PokemonProfile,
    type_map: Mapping[str, TypeRelations],
    *,
    style: str = "balanced",
    target_rival_types: Sequence[str] = (),
) -> tuple[float, dict[str, Any]]:
    """Puntúa un candidato según estilo de combate y ventaja contra tipos rivales."""
    s = pokemon.stats
    style_norm = style.lower().strip()

    if style_norm in {"fast", "hyper_offense", "offensive", "sweeper", "ofensivo", "rapido"}:
        base_score = s.offensive_peak * 1.35 + s.speed * 1.25 + s.bulk_score * 0.4
    elif style_norm in {"bulky", "defensive", "stall", "tank", "defensivo", "resistente"}:
        base_score = s.bulk_score * 1.65 + s.offensive_peak * 0.65 + s.speed * 0.25
    elif style_norm in {"trick_room", "slow_bulky", "lento"}:
        speed_bonus = max(0, 120 - s.speed) * 1.1
        base_score = s.offensive_peak * 1.2 + s.bulk_score * 1.1 + speed_bonus
    else:
        # Balanced competitivo
        base_score = s.offensive_peak * 1.05 + s.bulk_score * 0.95 + s.speed * 0.85

    matchup_bonus = 0.0
    counter_notes: list[str] = []
    guaranteed = pokemon.ability_immunities if len(pokemon.abilities) == 1 else ()

    for rival_t in target_rival_types:
        rt = rival_t.lower().strip()
        if not rt:
            continue
        # Ventaja ofensiva de los STAB del candidato contra el tipo rival
        best_off = max(
            (compute_type_multiplier(my_t, (rt,), type_map) for my_t in pokemon.types),
            default=1.0,
        )
        if best_off >= 2.0:
            matchup_bonus += 45.0
            counter_notes.append(f"STAB superefectivo ({best_off:g}x) vs {rt}")

        # Resistencia defensiva del candidato frente a ataques del tipo rival
        def_mult = compute_type_multiplier(
            rt, pokemon.types, type_map, guaranteed_immunities=guaranteed
        )
        if def_mult == 0.0:
            matchup_bonus += 55.0
            counter_notes.append(f"Inmune (0x) a {rt}")
        elif def_mult <= 0.5:
            matchup_bonus += 30.0 if def_mult == 0.5 else 42.0
            counter_notes.append(f"Resiste ({def_mult:g}x) a {rt}")
        elif def_mult >= 2.0:
            matchup_bonus -= 40.0 * (def_mult / 2.0)

    total_score = round(base_score + matchup_bonus, 1)
    return total_score, {"combat_score": total_score, "matchup_highlights": counter_notes}


def evaluate_generation_metrics(
    generation_id: int,
    profiles: Sequence[PokemonProfile],
    *,
    criterion: str = "general",
) -> dict[str, Any]:
    """Calcula indicadores estadísticos y de diversidad para evaluar qué tan completa es una generación."""
    if not profiles:
        return {"generation": generation_id, "error": "Sin datos disponibles"}

    n = len(profiles)
    bst_values = [p.stats.bst for p in profiles]
    speed_values = [p.stats.speed for p in profiles]
    off_values = [p.stats.offensive_peak for p in profiles]
    bulk_values = [p.stats.bulk_score for p in profiles]

    avg_bst = round(statistics.mean(bst_values), 1)
    median_bst = round(statistics.median(bst_values), 1)
    competitive = [p for p in profiles if p.stats.bst >= 500]
    competitive_pct = round((len(competitive) / n) * 100, 1)

    # Diversidad de tipos (conteo de tipos únicos + entropía de Shannon normalizada)
    type_counts: Counter[str] = Counter()
    dual_type_count = 0
    for p in profiles:
        if len(p.types) >= 2:
            dual_type_count += 1
        for t in p.types:
            type_counts[t] += 1

    total_type_slots = sum(type_counts.values())
    unique_types = len(type_counts)
    entropy = 0.0
    if total_type_slots > 0 and unique_types > 1:
        for count in type_counts.values():
            prob = count / total_type_slots
            entropy -= prob * math.log2(prob)
        max_entropy = math.log2(len(CANONICAL_TYPES))
        type_balance_index = round((entropy / max_entropy) * 100, 1)
    else:
        type_balance_index = 0.0

    # Balance de roles competitivos (excluyendo etapas tempranas para medir madurez táctica)
    mature_roles = Counter(
        p.tactical_role for p in profiles if p.tactical_role != "Developing / Early-Stage"
    )
    distinct_roles = len(mature_roles)
    role_entropy = 0.0
    total_mature = sum(mature_roles.values())
    if total_mature > 0 and distinct_roles > 1:
        for count in mature_roles.values():
            prob = count / total_mature
            role_entropy -= prob * math.log2(prob)
        role_balance_index = round((role_entropy / math.log2(8)) * 100, 1)
    else:
        role_balance_index = 0.0

    dual_type_pct = round((dual_type_count / n) * 100, 1)
    avg_off = round(statistics.mean(off_values), 1)
    avg_bulk = round(statistics.mean(bulk_values), 1)
    avg_speed = round(statistics.mean(speed_values), 1)

    # Índice compuesto adaptable al criterio consultado
    crit = criterion.lower().strip()
    norm_bst = min(100.0, max(0.0, (avg_bst - 360.0) / 1.4))
    norm_off = min(100.0, max(0.0, (avg_off - 70.0) * 1.6))
    norm_bulk = min(100.0, max(0.0, (avg_bulk - 85.0) * 1.5))
    norm_speed = min(100.0, max(0.0, (avg_speed - 55.0) * 2.0))

    if crit in {"offensive", "ofensivo", "ataque", "power"}:
        completeness_score = round(
            norm_off * 0.45 + competitive_pct * 0.30 + norm_speed * 0.15 + type_balance_index * 0.10,
            1,
        )
    elif crit in {"defensive", "defensivo", "bulk", "resistencia"}:
        completeness_score = round(
            norm_bulk * 0.45 + dual_type_pct * 0.20 + type_balance_index * 0.20 + competitive_pct * 0.15,
            1,
        )
    elif crit in {"type_diversity", "tipos", "diversidad", "cobertura"}:
        completeness_score = round(
            type_balance_index * 0.55 + dual_type_pct * 0.30 + role_balance_index * 0.15,
            1,
        )
    else:
        # Criterio integral ("general" / "competitivo" / "balance")
        completeness_score = round(
            norm_bst * 0.25
            + competitive_pct * 0.25
            + type_balance_index * 0.25
            + min(100.0, role_balance_index) * 0.15
            + dual_type_pct * 0.10,
            1,
        )

    top_standouts = sorted(profiles, key=lambda p: p.stats.bst, reverse=True)[:5]

    return {
        "generation": generation_id,
        "species_evaluated": n,
        "completeness_score": completeness_score,
        "criterion_applied": criterion,
        "stats_summary": {
            "avg_bst": avg_bst,
            "median_bst": median_bst,
            "avg_offensive_peak": avg_off,
            "avg_bulk_score": avg_bulk,
            "avg_speed": avg_speed,
            "competitive_bst_500_plus_count": len(competitive),
            "competitive_bst_500_plus_pct": competitive_pct,
        },
        "diversity_summary": {
            "unique_types_present": unique_types,
            "missing_types": [t for t in CANONICAL_TYPES if t not in type_counts],
            "dual_type_pct": dual_type_pct,
            "type_shannon_balance_0_100": type_balance_index,
            "role_balance_0_100": min(100.0, role_balance_index),
            "top_3_most_common_types": [t for t, _ in type_counts.most_common(3)],
        },
        "role_distribution": dict(mature_roles),
        "top_5_pokemon_by_bst": [
            {
                "name": p.name,
                "types": list(p.types),
                "bst": p.stats.bst,
                "role": p.tactical_role,
            }
            for p in top_standouts
        ],
    }


def _evaluate_directional_pressure(
    attacker: PokemonProfile,
    defender: PokemonProfile,
    type_map: Mapping[str, TypeRelations],
) -> dict[str, Any]:
    """Calcula la mejor vía de ataque STAB y presión ofensiva relativa de Attacker sobre Defender."""
    guaranteed_def_immunities = (
        defender.ability_immunities if len(defender.abilities) == 1 else ()
    )
    conditional_def_immunities = (
        defender.ability_immunities if len(defender.abilities) > 1 else ()
    )

    stab_options: list[dict[str, Any]] = []
    best_mult = 0.0
    best_type = attacker.types[0] if attacker.types else "normal"

    for atk_t in attacker.types:
        mult = compute_type_multiplier(
            atk_t,
            defender.types,
            type_map,
            guaranteed_immunities=guaranteed_def_immunities,
        )
        stab_options.append(
            {
                "type": atk_t,
                "multiplier": mult,
                "blocked_if_defender_has_ability": atk_t in conditional_def_immunities,
            }
        )
        if mult >= best_mult:
            best_mult = mult
            best_type = atk_t

    phys_ratio = attacker.stats.attack / max(1, defender.stats.defense)
    spec_ratio = attacker.stats.special_attack / max(1, defender.stats.special_defense)
    optimal_category = "Physical" if phys_ratio >= spec_ratio else "Special"
    best_stat_ratio = max(phys_ratio, spec_ratio)

    # Si ambos STAB son inmunes (0x), asumimos movimiento de cobertura neutro (sin bono STAB 1.5x -> factor 0.67)
    effective_stab_factor = best_mult * 1.5 if best_mult > 0 else 0.67
    hp_factor = 100.0 / max(40, defender.stats.hp)

    # Índice heurístico: ~1.0+ suele proyectar potencial de OHKO; ~0.55-0.99 rango 2HKO; <0.55 3HKO+
    pressure_index = round(best_stat_ratio * effective_stab_factor * hp_factor * 0.42, 2)
    if pressure_index >= 1.0:
        ko_projection = "Potencial OHKO (1 golpe) con movimiento STAB de alta potencia"
    elif pressure_index >= 0.55:
        ko_projection = "Rango probable de 2HKO (2 golpes)"
    elif pressure_index >= 0.35:
        ko_projection = "Rango probable de 3HKO (desgaste medio)"
    else:
        ko_projection = "4HKO o más (baja capacidad de abrir brecha sin boosts)"

    return {
        "best_stab_type": best_type,
        "best_stab_multiplier": best_mult,
        "all_stab_interactions": stab_options,
        "optimal_damage_category": optimal_category,
        "physical_atk_vs_def_ratio": round(phys_ratio, 2),
        "special_spa_vs_spd_ratio": round(spec_ratio, 2),
        "offensive_pressure_index": pressure_index,
        "estimated_ko_window": ko_projection,
    }


def simulate_tactical_1v1(
    pokemon_a: PokemonProfile,
    pokemon_b: PokemonProfile,
    type_map: Mapping[str, TypeRelations],
) -> dict[str, Any]:
    """Simula tácticamente un enfrentamiento 1v1 comparando velocidad, tipos, habilidades y presión de daño."""
    a_vs_b = _evaluate_directional_pressure(pokemon_a, pokemon_b, type_map)
    b_vs_a = _evaluate_directional_pressure(pokemon_b, pokemon_a, type_map)

    speed_diff = pokemon_a.stats.speed - pokemon_b.stats.speed
    if speed_diff > 0:
        initiative = pokemon_a.name
        speed_summary = f"{pokemon_a.name} supera en Velocidad base por +{speed_diff} ({pokemon_a.stats.speed} vs {pokemon_b.stats.speed}) y ataca primero en igualdad de condiciones."
    elif speed_diff < 0:
        initiative = pokemon_b.name
        speed_summary = f"{pokemon_b.name} supera en Velocidad base por +{abs(speed_diff)} ({pokemon_b.stats.speed} vs {pokemon_a.stats.speed}) y ataca primero en igualdad de condiciones."
    else:
        initiative = "Speed Tie (50/50)"
        speed_summary = f"Empate exacto de Velocidad base ({pokemon_a.stats.speed}); se define por Speed Tie (50/50) o naturaleza/objetos."

    # Puntuación táctica relativa (base 50 - 50)
    score_a = 50.0
    pressure_delta = a_vs_b["offensive_pressure_index"] - b_vs_a["offensive_pressure_index"]
    score_a += max(-30.0, min(30.0, pressure_delta * 38.0))

    # El bono por atacar primero pesa mucho más si quien es más rápido amenaza con OHKO/2HKO
    if speed_diff > 0:
        init_bonus = 14.0 if a_vs_b["offensive_pressure_index"] >= 0.85 else 8.0
        score_a += init_bonus
    elif speed_diff < 0:
        init_penalty = 14.0 if b_vs_a["offensive_pressure_index"] >= 0.85 else 8.0
        score_a -= init_penalty

    score_a = round(max(8.0, min(92.0, score_a)), 1)
    score_b = round(100.0 - score_a, 1)

    if abs(score_a - 50.0) <= 6.0:
        favored = "Matchup muy parejo / dependiente de set y predicción"
        confidence = "Reñido"
    elif score_a > 50.0:
        favored = pokemon_a.name
        confidence = "Ventaja clara" if score_a >= 68.0 else "Ventaja moderada"
    else:
        favored = pokemon_b.name
        confidence = "Ventaja clara" if score_b >= 68.0 else "Ventaja moderada"

    return {
        "matchup": f"{pokemon_a.name} vs {pokemon_b.name}",
        "assumptions": "Nivel igualado, sin objetos externos, evaluando estadísticas base oficiales, STAB y habilidades pasivas de inmunidad.",
        "pokemon_a": pokemon_a.to_summary_dict(),
        "pokemon_b": pokemon_b.to_summary_dict(),
        "speed_control": {
            "faster_pokemon": initiative,
            "speed_delta": abs(speed_diff),
            "analysis": speed_summary,
        },
        "a_attacking_b": a_vs_b,
        "b_attacking_a": b_vs_a,
        "tactical_verdict": {
            "favored": favored,
            "advantage_tier": confidence,
            "estimated_win_index_a_pct": score_a,
            "estimated_win_index_b_pct": score_b,
        },
    }
