"""Configuración centralizada del proyecto cargada desde variables de entorno."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Cargar .env desde la raíz del proyecto o desde el paquete si existe
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(Path(__file__).resolve().parent / ".env")

# Compatibilidad automática entre GOOGLE_API_KEY y GEMINI_API_KEY para Google ADK
if not os.getenv("GOOGLE_API_KEY") and os.getenv("GEMINI_API_KEY"):
    os.environ["GOOGLE_API_KEY"] = os.environ["GEMINI_API_KEY"]


@dataclass(frozen=True)
class Settings:
    """Parámetros de ejecución del agente y del wrapper de PokeAPI."""

    google_api_key: str
    gemini_model: str
    pokeapi_base_url: str
    pokeapi_timeout_seconds: float
    pokeapi_max_concurrency: int
    pokeapi_cache_ttl_seconds: int
    pokeapi_cache_dir: Path

    @property
    def has_valid_api_key(self) -> bool:
        key = (self.google_api_key or "").strip()
        return bool(key and key not in {"tu_api_key_aqui", "YOUR_API_KEY", "changeme"})


def get_settings() -> Settings:
    """Construye la configuración leyendo las variables de entorno actuales."""
    cache_dir_raw = os.getenv("POKEAPI_CACHE_DIR", ".cache/pokeapi")
    cache_dir = Path(cache_dir_raw)
    if not cache_dir.is_absolute():
        cache_dir = PROJECT_ROOT / cache_dir

    return Settings(
        google_api_key=os.getenv("GOOGLE_API_KEY", ""),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        pokeapi_base_url=os.getenv("POKEAPI_BASE_URL", "https://pokeapi.co/api/v2").rstrip("/"),
        pokeapi_timeout_seconds=float(os.getenv("POKEAPI_TIMEOUT_SECONDS", "15")),
        pokeapi_max_concurrency=int(os.getenv("POKEAPI_MAX_CONCURRENCY", "15")),
        pokeapi_cache_ttl_seconds=int(os.getenv("POKEAPI_CACHE_TTL_SECONDS", "86400")),
        pokeapi_cache_dir=cache_dir,
    )
