"""Pruebas unitarias para el motor determinista de estrategia Pokémon."""

from __future__ import annotations

from pokemon_agent.models import BaseStats, PokemonProfile, TypeRelations
from pokemon_agent.strategy_engine import (
    analyze_team_synergy,
    classify_tactical_role,
    compute_defensive_matchups,
    compute_type_multiplier,
    detect_ability_immunities,
    evaluate_generation_metrics,
    simulate_tactical_1v1,
)


def _sample_type_map() -> dict[str, TypeRelations]:
    return {
        "ice": TypeRelations(
            name="ice",
            double_damage_from=("fire", "fighting", "rock", "steel"),
            half_damage_from=("ice",),
            double_damage_to=("dragon", "ground", "flying", "grass"),
        ),
        "dragon": TypeRelations(
            name="dragon",
            double_damage_from=("ice", "dragon", "fairy"),
            half_damage_from=("fire", "water", "electric", "grass"),
            double_damage_to=("dragon",),
        ),
        "ground": TypeRelations(
            name="ground",
            double_damage_from=("water", "grass", "ice"),
            half_damage_from=("poison", "rock"),
            no_damage_from=("electric",),
            double_damage_to=("fire", "electric", "poison", "rock", "steel"),
            no_damage_to=("flying",),
        ),
        "dark": TypeRelations(
            name="dark",
            double_damage_from=("fighting", "bug", "fairy"),
            half_damage_from=("ghost", "dark"),
            no_damage_from=("psychic",),
            double_damage_to=("psychic", "ghost"),
        ),
        "electric": TypeRelations(
            name="electric",
            double_damage_from=("ground",),
            half_damage_from=("electric", "flying", "steel"),
            double_damage_to=("water", "flying"),
        ),
        "water": TypeRelations(
            name="water",
            double_damage_from=("electric", "grass"),
            half_damage_from=("fire", "water", "ice", "steel"),
            double_damage_to=("fire", "ground", "rock"),
        ),
        "fire": TypeRelations(
            name="fire",
            double_damage_from=("water", "ground", "rock"),
            half_damage_from=("fire", "grass", "ice", "bug", "steel", "fairy"),
            double_damage_to=("grass", "ice", "bug", "steel"),
        ),
        "flying": TypeRelations(
            name="flying",
            double_damage_from=("electric", "ice", "rock"),
            half_damage_from=("grass", "fighting", "bug"),
            no_damage_from=("ground",),
        ),
    }


def _make_garchomp() -> PokemonProfile:
    stats = BaseStats(hp=108, attack=130, defense=95, special_attack=80, special_defense=85, speed=102)
    return PokemonProfile(
        id=445,
        name="garchomp",
        types=("dragon", "ground"),
        stats=stats,
        abilities=("sand-veil", "rough-skin"),
        generation=4,
        tactical_role=classify_tactical_role(stats),
    )


def _make_weavile() -> PokemonProfile:
    stats = BaseStats(hp=70, attack=120, defense=65, special_attack=45, special_defense=85, speed=125)
    return PokemonProfile(
        id=461,
        name="weavile",
        types=("dark", "ice"),
        stats=stats,
        abilities=("pressure", "pickpocket"),
        generation=4,
        tactical_role=classify_tactical_role(stats),
    )


def _make_rotom_wash() -> PokemonProfile:
    stats = BaseStats(hp=50, attack=65, defense=107, special_attack=105, special_defense=107, speed=86)
    abilities = ("levitate",)
    return PokemonProfile(
        id=10008,
        name="rotom-wash",
        types=("electric", "water"),
        stats=stats,
        abilities=abilities,
        generation=4,
        tactical_role=classify_tactical_role(stats),
        ability_immunities=detect_ability_immunities(abilities),
    )


def test_role_classification_and_stats() -> None:
    garchomp = _make_garchomp()
    assert garchomp.stats.bst == 600
    assert garchomp.stats.offensive_bias == "Physical"
    assert garchomp.tactical_role == "Physical Sweeper"

    blissey_stats = BaseStats(hp=255, attack=10, defense=10, special_attack=75, special_defense=135, speed=55)
    assert classify_tactical_role(blissey_stats) == "Special Wall"

    caterpie_stats = BaseStats(hp=45, attack=30, defense=35, special_attack=20, special_defense=20, speed=45)
    assert classify_tactical_role(caterpie_stats) == "Developing / Early-Stage"


def test_dual_type_multipliers_and_levitate_immunity() -> None:
    type_map = _sample_type_map()
    garchomp = _make_garchomp()
    rotom = _make_rotom_wash()

    # Hielo vs Dragón/Tierra = 4x
    assert compute_type_multiplier("ice", garchomp.types, type_map) == 4.0
    # Eléctrico vs Dragón/Tierra = 0x (inmunidad de Tierra)
    assert compute_type_multiplier("electric", garchomp.types, type_map) == 0.0
    # Planta vs Fuego/Volador = 0.25x
    assert compute_type_multiplier("grass", ("fire", "flying"), type_map) == 0.25

    # Rotom-Wash tiene Levitate como única habilidad -> inmunidad garantizada a Tierra pese a ser Eléctrico
    rotom_def = compute_defensive_matchups(rotom, type_map)
    assert "ground" in rotom_def["immune_0x"]
    assert "ground" not in rotom_def["weak_2x"]


def test_1v1_matchup_weavile_counters_garchomp() -> None:
    type_map = _sample_type_map()
    garchomp = _make_garchomp()
    weavile = _make_weavile()

    result = simulate_tactical_1v1(garchomp, weavile, type_map)
    assert result["speed_control"]["faster_pokemon"] == "weavile"
    assert result["speed_control"]["speed_delta"] == 23
    assert result["b_attacking_a"]["best_stab_type"] == "ice"
    assert result["b_attacking_a"]["best_stab_multiplier"] == 4.0
    assert result["tactical_verdict"]["favored"] == "weavile"
    assert result["tactical_verdict"]["estimated_win_index_b_pct"] > 65.0


def test_team_synergy_detects_compound_weakness() -> None:
    type_map = _sample_type_map()
    garchomp = _make_garchomp()
    # Segundo miembro también débil a Hielo (Volador/Tierra simulado)
    gliscor_like = PokemonProfile(
        id=472,
        name="gliscor",
        types=("ground", "flying"),
        stats=BaseStats(hp=75, attack=95, defense=125, special_attack=45, special_defense=75, speed=95),
        abilities=("hyper-cutter", "poison-heal"),
        generation=4,
    )

    synergy = analyze_team_synergy([garchomp, gliscor_like], type_map)
    weak_types = {w["attack_type"]: w["severity"] for w in synergy["compound_defensive_weaknesses"]}
    assert "ice" in weak_types
    assert "CRITICAL" in weak_types["ice"]


def test_generation_metrics_calculation() -> None:
    profiles = [_make_garchomp(), _make_weavile(), _make_rotom_wash()]
    metrics = evaluate_generation_metrics(4, profiles, criterion="general")
    assert metrics["generation"] == 4
    assert metrics["species_evaluated"] == 3
    assert metrics["stats_summary"]["competitive_bst_500_plus_count"] == 3
    assert metrics["completeness_score"] > 0
