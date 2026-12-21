"""Pruebas unitarias para el wrapper asíncrono de PokeAPI, caché y telemetría."""

from __future__ import annotations

from pathlib import Path
import httpx
import pytest

from pokemon_agent.config import Settings
from pokemon_agent.pokeapi_client import (
    PokeAPIClient,
    PokemonNotFoundError,
    normalize_identifier,
)
from pokemon_agent.telemetry import TelemetryTracker


def _build_test_settings(cache_dir: Path) -> Settings:
    return Settings(
        google_api_key="test-key",
        gemini_model="gemini-3.5-flash-lite",
        pokeapi_base_url="https://pokeapi.co/api/v2",
        pokeapi_timeout_seconds=5.0,
        pokeapi_max_concurrency=5,
        pokeapi_cache_ttl_seconds=3600,
        pokeapi_cache_dir=cache_dir,
    )


def test_normalize_identifier_aliases_and_symbols() -> None:
    assert normalize_identifier("Mr. Mime") == "mr-mime"
    assert normalize_identifier("Rotom Wash") == "rotom-wash"
    assert normalize_identifier("  Garchomp ") == "garchomp"
    assert normalize_identifier(445) == "445"


@pytest.mark.asyncio
async def test_pokeapi_client_parses_profile_and_uses_cache(tmp_path: Path) -> None:
    request_counter = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        request_counter["count"] += 1
        if request.url.path.endswith("/pokemon/garchomp"):
            return httpx.Response(
                200,
                json={
                    "id": 445,
                    "name": "garchomp",
                    "types": [
                        {"slot": 1, "type": {"name": "dragon"}},
                        {"slot": 2, "type": {"name": "ground"}},
                    ],
                    "stats": [
                        {"base_stat": 108, "stat": {"name": "hp"}},
                        {"base_stat": 130, "stat": {"name": "attack"}},
                        {"base_stat": 95, "stat": {"name": "defense"}},
                        {"base_stat": 80, "stat": {"name": "special-attack"}},
                        {"base_stat": 85, "stat": {"name": "special-defense"}},
                        {"base_stat": 102, "stat": {"name": "speed"}},
                    ],
                    "abilities": [{"ability": {"name": "rough-skin"}}],
                    "species": {"url": "https://pokeapi.co/api/v2/pokemon-species/445/"},
                },
            )
        if request.url.path.endswith("/pokemon-species/445"):
            return httpx.Response(
                200,
                json={
                    "id": 445,
                    "generation": {"name": "generation-iv"},
                    "is_legendary": False,
                    "is_mythical": False,
                },
            )
        return httpx.Response(404, json={"detail": "Not found"})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(base_url="https://pokeapi.co/api/v2", transport=transport) as http_client:
        tracker = TelemetryTracker()
        settings = _build_test_settings(tmp_path / "cache")
        client = PokeAPIClient(settings=settings, tracker=tracker, http_client=http_client)

        # Primera consulta: golpea la red simulada (2 endpoints: /pokemon y /pokemon-species)
        profile = await client.get_pokemon_profile("Garchomp", include_species=True)
        assert profile.id == 445
        assert profile.types == ("dragon", "ground")
        assert profile.generation == 4
        assert profile.stats.bst == 600
        assert request_counter["count"] == 2
        assert tracker.snapshot_turn()["pokeapi_http_calls"] == 2
        assert tracker.snapshot_turn()["pokeapi_cache_hits"] == 0

        # Segunda consulta en la misma instancia: 100% desde caché en memoria
        _ = await client.get_pokemon_profile("garchomp", include_species=True)
        assert request_counter["count"] == 2
        assert tracker.snapshot_turn()["pokeapi_cache_hits"] == 2

        # Nueva instancia sin memoria pero apuntando al mismo directorio: 100% desde caché en disco
        fresh_client = PokeAPIClient(settings=settings, tracker=tracker, http_client=http_client)
        _ = await fresh_client.get_pokemon_profile("garchomp", include_species=True)
        assert request_counter["count"] == 2
        assert tracker.snapshot_turn()["pokeapi_cache_hits"] == 4


@pytest.mark.asyncio
async def test_pokeapi_client_404_raises_domain_error(tmp_path: Path) -> None:
    transport = httpx.MockTransport(lambda req: httpx.Response(404))
    async with httpx.AsyncClient(base_url="https://pokeapi.co/api/v2", transport=transport) as http_client:
        tracker = TelemetryTracker()
        client = PokeAPIClient(
            settings=_build_test_settings(tmp_path / "cache"),
            tracker=tracker,
            http_client=http_client,
        )
        with pytest.raises(PokemonNotFoundError):
            await client.get_pokemon_profile("agumon")
        assert tracker.snapshot_turn()["pokeapi_http_errors"] >= 1
