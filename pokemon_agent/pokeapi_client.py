"""Capa de acceso asíncrona a PokeAPI v2 con caché de dos niveles, control de concurrencia y telemetría."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

import httpx

from .config import Settings, get_settings
from .models import BaseStats, PokemonProfile, TypeRelations
from .strategy_engine import (
    CANONICAL_TYPES,
    classify_tactical_role,
    detect_ability_immunities,
)
from .telemetry import TelemetryTracker, telemetry

ROMAN_GENERATION_MAP: dict[str, int] = {
    "generation-i": 1,
    "generation-ii": 2,
    "generation-iii": 3,
    "generation-iv": 4,
    "generation-v": 5,
    "generation-vi": 6,
    "generation-vii": 7,
    "generation-viii": 8,
    "generation-ix": 9,
}

COMMON_NAME_ALIASES: dict[str, str] = {
    "mr mime": "mr-mime",
    "mr. mime": "mr-mime",
    "mime jr": "mime-jr",
    "mime jr.": "mime-jr",
    "type null": "type-null",
    "type: null": "type-null",
    "tapu koko": "tapu-koko",
    "tapu lele": "tapu-lele",
    "tapu bulu": "tapu-bulu",
    "tapu fini": "tapu-fini",
    "great tusk": "great-tusk",
    "iron valiant": "iron-valiant",
    "iron bundle": "iron-bundle",
    "iron hands": "iron-hands",
    "iron moth": "iron-moth",
    "iron treads": "iron-treads",
    "flutter mane": "flutter-mane",
    "roaring moon": "roaring-moon",
    "raging bolt": "raging-bolt",
    "gouging fire": "gouging-fire",
    "walking wake": "walking-wake",
    "kingambit": "kingambit",
    "urshifu": "urshifu-single-strike",
    "landorus": "landorus-incarnate",
    "landorus therian": "landorus-therian",
    "tornadus": "tornadus-incarnate",
    "thundurus": "thundurus-incarnate",
    "rotom wash": "rotom-wash",
    "rotom heat": "rotom-heat",
    "rotom mow": "rotom-mow",
    "aegislash": "aegislash-shield",
    "mimikyu": "mimikyu-disguised",
    "basculegion": "basculegion-male",
    "indeedee": "indeedee-male",
    "toxtricity": "toxtricity-amped",
    "palafin": "palafin-hero",
}


class PokeAPIError(Exception):
    """Error de dominio al consultar recursos de PokeAPI."""


class PokemonNotFoundError(PokeAPIError):
    """El Pokémon o recurso solicitado no existe en PokeAPI."""


def normalize_identifier(raw: str | int) -> str:
    """Normaliza nombres de Pokémon o IDs al formato slug esperado por PokeAPI."""
    if isinstance(raw, int):
        return str(raw)
    cleaned = str(raw).strip().lower()
    if cleaned in COMMON_NAME_ALIASES:
        return COMMON_NAME_ALIASES[cleaned]
    cleaned = cleaned.replace(".", "").replace("'", "").replace(":", "")
    cleaned = re.sub(r"\s+", "-", cleaned)
    return cleaned


def _extract_id_from_url(url: str) -> int:
    match = re.search(r"/(\d+)/?$", url)
    return int(match.group(1)) if match else 0


class PokeAPIClient:
    """Wrapper asíncrono para PokeAPI con caché en memoria/disco, semáforo y reintentos."""

    def __init__(
        self,
        settings: Settings | None = None,
        tracker: TelemetryTracker | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.tracker = tracker or telemetry
        self._injected_client = http_client
        self._memory_cache: dict[str, Any] = {}
        self._loop_clients: dict[int, httpx.AsyncClient] = {}
        self._loop_semaphores: dict[int, asyncio.Semaphore] = {}

    def _get_client_and_semaphore(self) -> tuple[httpx.AsyncClient, asyncio.Semaphore]:
        loop = asyncio.get_running_loop()
        loop_id = id(loop)

        if loop_id not in self._loop_semaphores:
            self._loop_semaphores[loop_id] = asyncio.Semaphore(
                self.settings.pokeapi_max_concurrency
            )

        if self._injected_client is not None:
            return self._injected_client, self._loop_semaphores[loop_id]

        client = self._loop_clients.get(loop_id)
        if client is None or client.is_closed:
            client = httpx.AsyncClient(
                base_url=self.settings.pokeapi_base_url,
                timeout=httpx.Timeout(self.settings.pokeapi_timeout_seconds),
                headers={"User-Agent": "PokemonStrategyAgent-Enacment/0.1"},
                follow_redirects=True,
            )
            self._loop_clients[loop_id] = client

        return client, self._loop_semaphores[loop_id]

    def _disk_cache_path(self, endpoint: str) -> Path:
        digest = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:20]
        safe_slug = re.sub(r"[^a-zA-Z0-9_-]", "_", endpoint.strip("/"))[:60]
        return self.settings.pokeapi_cache_dir / f"{safe_slug}_{digest}.json"

    def _read_cache(self, endpoint: str) -> Any | None:
        if endpoint in self._memory_cache:
            return self._memory_cache[endpoint]

        if self.settings.pokeapi_cache_ttl_seconds <= 0:
            return None

        path = self._disk_cache_path(endpoint)
        if not path.exists():
            return None

        try:
            age = time.time() - path.stat().st_mtime
            if age > self.settings.pokeapi_cache_ttl_seconds:
                return None
            data = json.loads(path.read_text(encoding="utf-8"))
            self._memory_cache[endpoint] = data
            return data
        except (OSError, json.JSONDecodeError):
            return None

    def _write_cache(self, endpoint: str, payload: Any) -> None:
        self._memory_cache[endpoint] = payload
        if self.settings.pokeapi_cache_ttl_seconds <= 0:
            return
        try:
            self.settings.pokeapi_cache_dir.mkdir(parents=True, exist_ok=True)
            path = self._disk_cache_path(endpoint)
            path.write_text(json.dumps(payload), encoding="utf-8")
        except OSError:
            pass

    async def get_json(self, endpoint: str) -> dict[str, Any]:
        """Realiza un GET resiliente sobre un endpoint relativo (p. ej. '/pokemon/garchomp')."""
        norm_endpoint = "/" + endpoint.lstrip("/")
        cached = self._read_cache(norm_endpoint)
        if cached is not None:
            self.tracker.record_api_access(norm_endpoint, cached=True)
            return cached

        client, semaphore = self._get_client_and_semaphore()
        last_exc: Exception | None = None

        async with semaphore:
            # Doble verificación tras adquirir el semáforo por si otra corrutina ya lo pobló
            cached_after_wait = self._read_cache(norm_endpoint)
            if cached_after_wait is not None:
                self.tracker.record_api_access(norm_endpoint, cached=True)
                return cached_after_wait

            for attempt in range(3):
                t0 = time.perf_counter()
                try:
                    response = await client.get(norm_endpoint)
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0

                    if response.status_code == 404:
                        self.tracker.record_api_access(
                            norm_endpoint, cached=False, elapsed_ms=elapsed_ms, error=True
                        )
                        raise PokemonNotFoundError(
                            f"Recurso no encontrado en PokeAPI: '{norm_endpoint}'"
                        )

                    if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                        await asyncio.sleep(0.4 * (2**attempt))
                        continue

                    response.raise_for_status()
                    data = response.json()
                    self._write_cache(norm_endpoint, data)
                    self.tracker.record_api_access(
                        norm_endpoint, cached=False, elapsed_ms=elapsed_ms
                    )
                    return data

                except PokemonNotFoundError:
                    raise
                except httpx.HTTPError as exc:
                    last_exc = exc
                    if attempt < 2:
                        await asyncio.sleep(0.4 * (2**attempt))
                        continue
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    self.tracker.record_api_access(
                        norm_endpoint, cached=False, elapsed_ms=elapsed_ms, error=True
                    )

        raise PokeAPIError(
            f"Fallo de red al consultar PokeAPI ({norm_endpoint}): {last_exc}"
        ) from last_exc

    async def get_type_relations(self, type_name: str) -> TypeRelations:
        """Obtiene las relaciones de daño ofensivas y defensivas de un tipo elemental."""
        slug = normalize_identifier(type_name)
        data = await self.get_json(f"/type/{slug}")
        rel = data.get("damage_relations", {})
        return TypeRelations(
            name=data["name"],
            double_damage_from=tuple(x["name"] for x in rel.get("double_damage_from", [])),
            half_damage_from=tuple(x["name"] for x in rel.get("half_damage_from", [])),
            no_damage_from=tuple(x["name"] for x in rel.get("no_damage_from", [])),
            double_damage_to=tuple(x["name"] for x in rel.get("double_damage_to", [])),
            half_damage_to=tuple(x["name"] for x in rel.get("half_damage_to", [])),
            no_damage_to=tuple(x["name"] for x in rel.get("no_damage_to", [])),
        )

    async def get_all_canonical_types(self) -> dict[str, TypeRelations]:
        """Carga concurrentemente la matriz oficial completa de los 18 tipos de PokeAPI."""
        results = await asyncio.gather(*(self.get_type_relations(t) for t in CANONICAL_TYPES))
        return {r.name: r for r in results}

    async def get_pokemon_profile(
        self,
        identifier: str | int,
        *,
        include_species: bool = True,
        known_generation: int = 0,
    ) -> PokemonProfile:
        """Construye el perfil estratégico completo de un Pokémon desde PokeAPI."""
        slug = normalize_identifier(identifier)
        try:
            poke_data = await self.get_json(f"/pokemon/{slug}")
        except PokemonNotFoundError:
            # Fallback por si es un Pokémon con sufijo de forma en PokeAPI (ej. landorus -> species -> default variety)
            species_data = await self.get_json(f"/pokemon-species/{slug}")
            varieties = species_data.get("varieties", [])
            default_var = next(
                (v["pokemon"]["name"] for v in varieties if v.get("is_default")),
                None,
            )
            if not default_var:
                raise
            poke_data = await self.get_json(f"/pokemon/{default_var}")

        stat_lookup = {
            entry["stat"]["name"]: int(entry["base_stat"])
            for entry in poke_data.get("stats", [])
        }
        stats = BaseStats(
            hp=stat_lookup.get("hp", 0),
            attack=stat_lookup.get("attack", 0),
            defense=stat_lookup.get("defense", 0),
            special_attack=stat_lookup.get("special-attack", 0),
            special_defense=stat_lookup.get("special-defense", 0),
            speed=stat_lookup.get("speed", 0),
        )

        types = tuple(
            entry["type"]["name"]
            for entry in sorted(poke_data.get("types", []), key=lambda t: t.get("slot", 0))
        )
        abilities = tuple(
            entry["ability"]["name"] for entry in poke_data.get("abilities", [])
        )

        generation = known_generation
        is_legendary = False
        is_mythical = False

        if include_species:
            species_url = poke_data.get("species", {}).get("url", "")
            species_id = _extract_id_from_url(species_url) or poke_data["id"]
            species_data = await self.get_json(f"/pokemon-species/{species_id}")
            gen_name = species_data.get("generation", {}).get("name", "")
            generation = ROMAN_GENERATION_MAP.get(gen_name, known_generation)
            is_legendary = bool(species_data.get("is_legendary", False))
            is_mythical = bool(species_data.get("is_mythical", False))

        return PokemonProfile(
            id=int(poke_data["id"]),
            name=poke_data["name"],
            types=types,
            stats=stats,
            abilities=abilities,
            generation=generation,
            is_legendary=is_legendary,
            is_mythical=is_mythical,
            tactical_role=classify_tactical_role(stats),
            ability_immunities=detect_ability_immunities(abilities),
        )

    async def get_generation_profiles(
        self,
        generation_id: int,
        *,
        include_species_flags: bool = False,
        sample_size: int = 0,
    ) -> list[PokemonProfile]:
        """Obtiene concurrentemente los perfiles de los Pokémon introducidos en una generación (1-9)."""
        if not 1 <= generation_id <= 9:
            raise ValueError(f"La generación debe estar entre 1 y 9 (recibido: {generation_id}).")

        gen_data = await self.get_json(f"/generation/{generation_id}")
        species_entries = gen_data.get("pokemon_species", [])
        species_ids = sorted(
            _extract_id_from_url(entry["url"])
            for entry in species_entries
            if _extract_id_from_url(entry.get("url", "")) > 0
        )

        if sample_size > 0 and len(species_ids) > sample_size:
            # Muestreo uniforme determinista a lo largo de la Pokédex regional para preservar iniciales, medios y finales/legendarios
            step = len(species_ids) / sample_size
            species_ids = [species_ids[int(i * step)] for i in range(sample_size)]

        async def _safe_fetch(sp_id: int) -> PokemonProfile | None:
            try:
                return await self.get_pokemon_profile(
                    sp_id,
                    include_species=include_species_flags,
                    known_generation=generation_id,
                )
            except PokeAPIError:
                return None

        fetched = await asyncio.gather(*(_safe_fetch(sid) for sid in species_ids))
        return [p for p in fetched if p is not None]

    async def get_type_pokemon_profiles(
        self,
        type_name: str,
        *,
        limit: int = 25,
    ) -> list[PokemonProfile]:
        """Obtiene una muestra representativa de Pokémon de un tipo elemental específico."""
        slug = normalize_identifier(type_name)
        data = await self.get_json(f"/type/{slug}")
        entries = data.get("pokemon", [])

        # Filtrar formas especiales/totem/mega (ID >= 10000) para priorizar especies estándar
        standard_ids: list[int] = []
        for item in entries:
            pid = _extract_id_from_url(item.get("pokemon", {}).get("url", ""))
            if 0 < pid < 10000:
                standard_ids.append(pid)

        if len(standard_ids) > limit:
            step = len(standard_ids) / limit
            standard_ids = [standard_ids[int(i * step)] for i in range(limit)]

        async def _safe_fetch(pid: int) -> PokemonProfile | None:
            try:
                return await self.get_pokemon_profile(pid, include_species=False)
            except PokeAPIError:
                return None

        fetched = await asyncio.gather(*(_safe_fetch(pid) for pid in standard_ids))
        return [p for p in fetched if p is not None]

    async def close(self) -> None:
        for client in self._loop_clients.values():
            if not client.is_closed:
                await client.aclose()
        self._loop_clients.clear()


# Cliente compartido por defecto para las tools del agente
default_pokeapi_client = PokeAPIClient()
