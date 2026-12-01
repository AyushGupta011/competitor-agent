from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class _ProviderCircuit:
    failure_threshold: int
    cooldown_seconds: int
    state: CircuitState = CircuitState.CLOSED
    consecutive_failures: int = 0
    opened_at: float | None = None


class CircuitBreakerRegistry:
    """Tracks per-provider failures and enforces cooldown periods."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._circuits: dict[str, _ProviderCircuit] = {}
        self._clock = clock

    def register(self, provider: str, failure_threshold: int, cooldown_seconds: int) -> None:
        self._circuits[provider] = _ProviderCircuit(
            failure_threshold=failure_threshold,
            cooldown_seconds=cooldown_seconds,
        )

    def allow_request(self, provider: str) -> bool:
        circuit = self._circuits.get(provider)
        if circuit is None:
            return True
        if circuit.state == CircuitState.CLOSED:
            return True
        if circuit.state == CircuitState.OPEN:
            assert circuit.opened_at is not None
            if (self._clock() - circuit.opened_at) >= circuit.cooldown_seconds:
                circuit.state = CircuitState.HALF_OPEN
                return True
            return False
        # HALF_OPEN allows a single probe
        return True

    def record_success(self, provider: str) -> None:
        circuit = self._circuits.get(provider)
        if circuit is None:
            return
        circuit.consecutive_failures = 0
        circuit.opened_at = None
        circuit.state = CircuitState.CLOSED

    def record_failure(self, provider: str) -> None:
        circuit = self._circuits.get(provider)
        if circuit is None:
            return
        circuit.consecutive_failures += 1
        if (
            circuit.state == CircuitState.HALF_OPEN
            or circuit.consecutive_failures >= circuit.failure_threshold
        ):
            circuit.state = CircuitState.OPEN
            circuit.opened_at = self._clock()

    def get_state(self, provider: str) -> CircuitState:
        circuit = self._circuits.get(provider)
        if circuit is None:
            return CircuitState.CLOSED
        if (
            circuit.state == CircuitState.OPEN
            and circuit.opened_at is not None
            and (self._clock() - circuit.opened_at) >= circuit.cooldown_seconds
        ):
            return CircuitState.HALF_OPEN
        return circuit.state
