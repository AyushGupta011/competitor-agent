from __future__ import annotations

from typing import Any

import litellm
import pytest

from signal_stack.application.schemas.llm_outputs import HealthProbeSchema
from signal_stack.domain.exceptions import LLMBadRequestError, LLMRoutingError
from signal_stack.domain.value_objects import LLMTask
from signal_stack.infrastructure.llm.cache import InMemoryLLMCache
from signal_stack.infrastructure.llm.circuit_breaker import CircuitBreakerRegistry, CircuitState
from signal_stack.infrastructure.llm.config_loader import (
    CircuitBreakerSettings,
    LLMChainsConfig,
    ModelChainEntry,
    ProviderConfig,
    TaskChainConfig,
)
from signal_stack.infrastructure.llm.rate_limiter import RateLimiterRegistry
from signal_stack.infrastructure.llm.router import LiteLLMRouter


def _make_config(
    *,
    failure_threshold: int = 2,
    cooldown_seconds: int = 30,
    rpm: float = 60.0,
    burst: int = 5,
) -> LLMChainsConfig:
    return LLMChainsConfig(
        providers={
            "gemini": ProviderConfig(
                env_key="GEMINI_API_KEY",
                rpm=rpm,
                burst=burst,
                timeout_seconds=5.0,
                circuit_breaker=CircuitBreakerSettings(
                    failure_threshold=failure_threshold,
                    cooldown_seconds=cooldown_seconds,
                ),
            ),
            "groq": ProviderConfig(
                env_key="GROQ_API_KEY",
                rpm=rpm,
                burst=burst,
                timeout_seconds=5.0,
                circuit_breaker=CircuitBreakerSettings(
                    failure_threshold=failure_threshold,
                    cooldown_seconds=cooldown_seconds,
                ),
            ),
            "openrouter": ProviderConfig(
                env_key="OPENROUTER_API_KEY",
                rpm=rpm,
                burst=burst,
                timeout_seconds=5.0,
                circuit_breaker=CircuitBreakerSettings(
                    failure_threshold=failure_threshold,
                    cooldown_seconds=cooldown_seconds,
                ),
            ),
        },
        tasks={
            "extract": TaskChainConfig(
                temperature=0.1,
                max_tokens=512,
                models=[
                    ModelChainEntry(provider="gemini", model="gemini/gemini-2.5-flash-lite"),
                    ModelChainEntry(provider="groq", model="groq/llama-3.1-8b-instant"),
                    ModelChainEntry(
                        provider="openrouter", model="openrouter/meta-llama/llama-3.2-3b-instruct:free"
                    ),
                ],
            )
        },
    )


def _env_all(_: str) -> str:
    return "dummy-key"


class _FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


async def test_fallback_on_429() -> None:
    calls: list[str] = []

    async def fake_completion(**kwargs: Any) -> str:
        model = kwargs["model"]
        calls.append(model)
        if model.startswith("gemini/"):
            raise litellm.RateLimitError(
                message="429 rate limit exceeded",
                llm_provider="gemini",
                model=model,
            )
        return '{"status": "ok", "echo": "from-groq"}'

    router = LiteLLMRouter(
        config=_make_config(),
        cache=InMemoryLLMCache(),
        env_getter=_env_all,
        completion_fn=fake_completion,
    )

    result = await router.complete_structured(
        task=LLMTask.EXTRACT,
        messages=[{"role": "user", "content": "probe"}],
        schema=HealthProbeSchema,
    )

    assert calls == ["gemini/gemini-2.5-flash-lite", "groq/llama-3.1-8b-instant"]
    assert result.provider == "groq"
    assert result.model == "groq/llama-3.1-8b-instant"
    assert result.data.echo == "from-groq"
    assert result.attempts[0].error_type == "rate_limit"
    assert result.attempts[1].status == "success"


async def test_fallback_on_5xx_and_timeout() -> None:
    calls: list[str] = []

    async def fake_completion(**kwargs: Any) -> str:
        model = kwargs["model"]
        calls.append(model)
        if model.startswith("gemini/"):
            raise litellm.ServiceUnavailableError(
                message="503 upstream down",
                llm_provider="gemini",
                model=model,
            )
        if model.startswith("groq/"):
            raise TimeoutError("request timed out")
        return '```json\n{"status": "ok", "echo": "from-openrouter"}\n```'

    router = LiteLLMRouter(
        config=_make_config(),
        cache=InMemoryLLMCache(),
        env_getter=_env_all,
        completion_fn=fake_completion,
    )

    result = await router.complete_structured(
        task=LLMTask.EXTRACT,
        messages=[{"role": "user", "content": "probe"}],
        schema=HealthProbeSchema,
    )

    assert len(calls) == 3
    assert result.provider == "openrouter"
    assert result.data.echo == "from-openrouter"
    assert result.attempts[0].error_type == "server_error"
    assert result.attempts[1].error_type == "timeout"


async def test_invalid_json_retries_once_then_succeeds_same_model() -> None:
    calls: list[str] = []

    async def fake_completion(**kwargs: Any) -> str:
        model = kwargs["model"]
        calls.append(model)
        if len(calls) == 1:
            return "{not valid json"
        return '{"status": "ok", "echo": "recovered-on-retry"}'

    router = LiteLLMRouter(
        config=_make_config(),
        cache=InMemoryLLMCache(),
        env_getter=_env_all,
        completion_fn=fake_completion,
    )

    result = await router.complete_structured(
        task=LLMTask.EXTRACT,
        messages=[{"role": "user", "content": "probe"}],
        schema=HealthProbeSchema,
    )

    assert calls == ["gemini/gemini-2.5-flash-lite", "gemini/gemini-2.5-flash-lite"]
    assert result.provider == "gemini"
    assert result.data.echo == "recovered-on-retry"
    assert result.attempts[0].status == "validation_failed"
    assert result.attempts[1].status == "success"


async def test_invalid_json_falls_back_after_one_retry() -> None:
    calls: list[str] = []

    async def fake_completion(**kwargs: Any) -> str:
        model = kwargs["model"]
        calls.append(model)
        if model.startswith("gemini/"):
            # Fails schema validation (status must be "ok", echo non-empty)
            return '{"status": "bad", "echo": ""}'
        return '{"status": "ok", "echo": "groq-valid"}'

    router = LiteLLMRouter(
        config=_make_config(),
        cache=InMemoryLLMCache(),
        env_getter=_env_all,
        completion_fn=fake_completion,
    )

    result = await router.complete_structured(
        task=LLMTask.EXTRACT,
        messages=[{"role": "user", "content": "probe"}],
        schema=HealthProbeSchema,
    )

    # Exactly 2 tries on Gemini (initial + 1 retry), then fallback to Groq
    assert calls == [
        "gemini/gemini-2.5-flash-lite",
        "gemini/gemini-2.5-flash-lite",
        "groq/llama-3.1-8b-instant",
    ]
    assert result.provider == "groq"
    assert result.data.echo == "groq-valid"


async def test_no_fallback_on_400_bad_request() -> None:
    calls: list[str] = []

    async def fake_completion(**kwargs: Any) -> str:
        calls.append(kwargs["model"])
        raise litellm.BadRequestError(
            message="400 malformed payload",
            llm_provider="gemini",
            model=kwargs["model"],
        )

    router = LiteLLMRouter(
        config=_make_config(),
        cache=InMemoryLLMCache(),
        env_getter=_env_all,
        completion_fn=fake_completion,
    )

    with pytest.raises(LLMBadRequestError):
        await router.complete_structured(
            task=LLMTask.EXTRACT,
            messages=[{"role": "user", "content": "probe"}],
            schema=HealthProbeSchema,
        )

    assert calls == ["gemini/gemini-2.5-flash-lite"]


async def test_circuit_breaker_opens_and_recovers_after_cooldown() -> None:
    clock = _FakeClock()
    cb = CircuitBreakerRegistry(clock=clock)
    cb.register("gemini", failure_threshold=2, cooldown_seconds=30)
    cb.register("groq", failure_threshold=2, cooldown_seconds=30)
    cb.register("openrouter", failure_threshold=2, cooldown_seconds=30)

    gemini_calls = 0

    async def fake_completion(**kwargs: Any) -> str:
        nonlocal gemini_calls
        model = kwargs["model"]
        if model.startswith("gemini/"):
            gemini_calls += 1
            if gemini_calls <= 2:
                raise litellm.RateLimitError("429", llm_provider="gemini", model=model)
            return '{"status": "ok", "echo": "gemini-recovered"}'
        return '{"status": "ok", "echo": "groq-fallback"}'

    router = LiteLLMRouter(
        config=_make_config(failure_threshold=2, cooldown_seconds=30),
        cache=InMemoryLLMCache(),
        cache_enabled=False,
        env_getter=_env_all,
        completion_fn=fake_completion,
        circuit_breaker=cb,
    )

    # First 2 calls trip Gemini's circuit breaker
    await router.complete_structured(
        task=LLMTask.EXTRACT, messages=[{"role": "user", "content": "1"}], schema=HealthProbeSchema
    )
    await router.complete_structured(
        task=LLMTask.EXTRACT, messages=[{"role": "user", "content": "2"}], schema=HealthProbeSchema
    )
    assert cb.get_state("gemini") == CircuitState.OPEN
    assert gemini_calls == 2

    # 3rd call skips Gemini immediately without invoking fake_completion for Gemini
    res3 = await router.complete_structured(
        task=LLMTask.EXTRACT, messages=[{"role": "user", "content": "3"}], schema=HealthProbeSchema
    )
    assert gemini_calls == 2
    assert res3.provider == "groq"
    assert res3.attempts[0].status == "skipped_circuit_open"

    # Advance past cooldown -> half-open probe succeeds and closes circuit
    clock.advance(31)
    res4 = await router.complete_structured(
        task=LLMTask.EXTRACT, messages=[{"role": "user", "content": "4"}], schema=HealthProbeSchema
    )
    assert gemini_calls == 3
    assert res4.provider == "gemini"
    assert cb.get_state("gemini") == CircuitState.CLOSED


async def test_rate_limiter_skips_exhausted_provider() -> None:
    clock = _FakeClock()
    rl = RateLimiterRegistry(clock=clock)
    rl.register("gemini", rpm=6.0, burst=1)
    rl.register("groq", rpm=60.0, burst=5)
    rl.register("openrouter", rpm=60.0, burst=5)

    calls: list[str] = []

    async def fake_completion(**kwargs: Any) -> str:
        calls.append(kwargs["model"])
        return '{"status": "ok", "echo": "ok"}'

    router = LiteLLMRouter(
        config=_make_config(),
        cache=InMemoryLLMCache(),
        cache_enabled=False,
        env_getter=_env_all,
        completion_fn=fake_completion,
        rate_limiter=rl,
        rate_limit_wait_seconds=0.05,
    )

    res1 = await router.complete_structured(
        task=LLMTask.EXTRACT, messages=[{"role": "user", "content": "1"}], schema=HealthProbeSchema
    )
    res2 = await router.complete_structured(
        task=LLMTask.EXTRACT, messages=[{"role": "user", "content": "2"}], schema=HealthProbeSchema
    )

    assert res1.provider == "gemini"
    assert res2.provider == "groq"
    assert res2.attempts[0].status == "skipped_rate_limited"


async def test_prompt_hash_cache_hit() -> None:
    calls = 0

    async def fake_completion(**kwargs: Any) -> str:
        nonlocal calls
        calls += 1
        return '{"status": "ok", "echo": "cached-val"}'

    router = LiteLLMRouter(
        config=_make_config(),
        cache=InMemoryLLMCache(),
        cache_enabled=True,
        env_getter=_env_all,
        completion_fn=fake_completion,
    )

    res1 = await router.complete_structured(
        task=LLMTask.EXTRACT, messages=[{"role": "user", "content": "same"}], schema=HealthProbeSchema
    )
    res2 = await router.complete_structured(
        task=LLMTask.EXTRACT, messages=[{"role": "user", "content": "same"}], schema=HealthProbeSchema
    )

    assert calls == 1
    assert res1.cached is False
    assert res2.cached is True
    assert res2.provider == "gemini"
    assert res2.data.echo == "cached-val"


async def test_all_providers_missing_keys_raises_routing_error() -> None:
    async def fake_completion(**kwargs: Any) -> str:
        return "{}"

    router = LiteLLMRouter(
        config=_make_config(),
        cache=InMemoryLLMCache(),
        env_getter=lambda _: "",
        completion_fn=fake_completion,
    )

    with pytest.raises(LLMRoutingError):
        await router.complete_structured(
            task=LLMTask.EXTRACT,
            messages=[{"role": "user", "content": "probe"}],
            schema=HealthProbeSchema,
        )
