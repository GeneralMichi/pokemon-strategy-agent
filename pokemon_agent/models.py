"""Modelos de dominio tipados para Pokémon, estadísticas, tipos y análisis estratégico."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class BaseStats:
    """Estadísticas base oficiales obtenidas de PokeAPI."""

    hp: int
    attack: int
    defense: int
    special_attack: int
    special_defense: int
    speed: int

    @property
    def bst(self) -> int:
        """Base Stat Total (suma de las 6 estadísticas base)."""
        return (
            self.hp
            + self.attack
            + self.defense
            + self.special_attack
            + self.special_defense
            + self.speed
        )

    @property
    def offensive_peak(self) -> int:
        return max(self.attack, self.special_attack)

    @property
    def bulk_score(self) -> float:
        """Índice heurístico de resistencia combinada (HP ponderado con defensas)."""
        return round(self.hp * 0.45 + (self.defense + self.special_defense) * 0.55, 1)

    @property
    def offensive_bias(self) -> str:
        diff = self.attack - self.special_attack
        if diff >= 20:
            return "Physical"
        if diff <= -20:
            return "Special"
        return "Mixed"

    def to_dict(self) -> dict[str, Any]:
        return {
            "hp": self.hp,
            "atk": self.attack,
            "def": self.defense,
            "sp_atk": self.special_attack,
            "sp_def": self.special_defense,
            "spe": self.speed,
            "bst": self.bst,
            "offensive_bias": self.offensive_bias,
            "bulk_score": self.bulk_score,
        }


@dataclass(frozen=True)
class TypeRelations:
    """Relaciones de daño ofensivas y defensivas de un tipo elemental en PokeAPI."""

    name: str
    double_damage_from: tuple[str, ...] = ()
    half_damage_from: tuple[str, ...] = ()
    no_damage_from: tuple[str, ...] = ()
    double_damage_to: tuple[str, ...] = ()
    half_damage_to: tuple[str, ...] = ()
    no_damage_to: tuple[str, ...] = ()


@dataclass(frozen=True)
class PokemonProfile:
    """Perfil estratégico consolidado de un Pokémon."""

    id: int
    name: str
    types: tuple[str, ...]
    stats: BaseStats
    abilities: tuple[str, ...]
    generation: int = 0
    is_legendary: bool = False
    is_mythical: bool = False
    tactical_role: str = "Balanced"
    ability_immunities: tuple[str, ...] = field(default_factory=tuple)

    def to_summary_dict(self) -> dict[str, Any]:
        """Representación compacta optimizada para minimizar el consumo de tokens del LLM."""
        return {
            "id": self.id,
            "name": self.name,
            "generation": self.generation,
            "types": list(self.types),
            "role": self.tactical_role,
            "is_legendary_or_mythical": self.is_legendary or self.is_mythical,
            "abilities": list(self.abilities),
            "ability_immunities": list(self.ability_immunities),
            "stats": self.stats.to_dict(),
        }

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
