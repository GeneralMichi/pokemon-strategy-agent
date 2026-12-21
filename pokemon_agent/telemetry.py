"""Telemetría de llamadas a PokeAPI, caché, uso de tools y consumo de tokens de Gemini."""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
import time
from typing import Any


@dataclass
class TurnMetrics:
    """Métricas capturadas durante una consulta individual o sesión acumulada."""

    started_at: float = field(default_factory=time.perf_counter)
    http_calls: int = 0
    cache_hits: int = 0
    http_errors: int = 0
    network_time_ms: float = 0.0
    endpoints_called: list[str] = field(default_factory=list)
    tools_invoked: list[str] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    llm_calls: int = 0

    def to_dict(self) -> dict[str, Any]:
        total_lookups = self.http_calls + self.cache_hits
        cache_rate = round((self.cache_hits / total_lookups) * 100, 1) if total_lookups else 0.0
        wall_ms = round((time.perf_counter() - self.started_at) * 1000.0, 1)
        return {
            "pokeapi_http_calls": self.http_calls,
            "pokeapi_cache_hits": self.cache_hits,
            "pokeapi_cache_hit_rate_pct": cache_rate,
            "pokeapi_http_errors": self.http_errors,
            "pokeapi_cumulative_rtt_ms": round(self.network_time_ms, 1),
            "wall_time_ms": wall_ms,
            "tools_invoked": list(self.tools_invoked),
            "llm_calls": self.llm_calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }


class TelemetryTracker:
    """Registro centralizado thread-safe para auditar consumo de API e IA."""

    def __init__(self) -> None:
        self._lock = Lock()
        self.current_turn = TurnMetrics()
        self.session_total = TurnMetrics()

    def reset_turn(self) -> None:
        with self._lock:
            self.current_turn = TurnMetrics()

    def record_api_access(
        self,
        endpoint: str,
        *,
        cached: bool,
        elapsed_ms: float = 0.0,
        error: bool = False,
    ) -> None:
        with self._lock:
            for target in (self.current_turn, self.session_total):
                if cached:
                    target.cache_hits += 1
                else:
                    target.http_calls += 1
                    target.network_time_ms += elapsed_ms
                    if len(target.endpoints_called) < 50:
                        target.endpoints_called.append(endpoint)
                if error:
                    target.http_errors += 1

    def record_tool_call(self, tool_name: str) -> None:
        with self._lock:
            self.current_turn.tools_invoked.append(tool_name)
            self.session_total.tools_invoked.append(tool_name)

    def record_llm_usage(
        self,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
    ) -> None:
        with self._lock:
            computed_total = total_tokens or (prompt_tokens + completion_tokens)
            for target in (self.current_turn, self.session_total):
                target.llm_calls += 1
                target.prompt_tokens += prompt_tokens
                target.completion_tokens += completion_tokens
                target.total_tokens += computed_total

    def snapshot_turn(self) -> dict[str, Any]:
        with self._lock:
            return self.current_turn.to_dict()

    def snapshot_session(self) -> dict[str, Any]:
        with self._lock:
            return self.session_total.to_dict()


# Instancia compartida para observabilidad entre el wrapper, las tools y el runner
telemetry = TelemetryTracker()
