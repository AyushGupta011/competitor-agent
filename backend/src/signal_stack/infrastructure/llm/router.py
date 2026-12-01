from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

import litellm
from pydantic import BaseModel, ValidationError

from signal_stack.domain.exceptions import LLMBadRequestError, LLMRoutingError
from signal_stack.domain.ports import LLMAttemptLog, LLMCachePort, LLMResult, LLMRouterPort
from signal_stack.domain.value_objects import LLMTask
from signal_stack.infrastructure.llm.circuit_breaker import CircuitBreakerRegistry
from signal_stack.infrastructure.llm.config_loader import LLMChainsConfig
from signal_stack.infrastructure.llm.rate_limiter import RateLimiterRegistry

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)
CompletionFn = Callable[..., Awaitable[Any]]

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


def strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    match = _CODE_FENCE_RE.match(text)
    if match:
        return match.group(1).strip()
    return text


def compute_prompt_hash(
    task: LLMTask,
    messages: list[dict[str, str]],
    schema: type[BaseModel],
) -> str:
    canonical = {
        "task": str(task),
        "schema_name": schema.__name__,
        "schema_json": schema.model_json_schema(),
        "messages": messages,
    }
    encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _extract_content(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, dict):
        return str(response["choices"][0]["message"]["content"])
    return str(response.choices[0].message.content)


def _classify_exception(exc: Exception) -> str:
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError, litellm.Timeout)):
        return "timeout"

    status_code = getattr(exc, "status_code", None)

    if isinstance(exc, litellm.RateLimitError) or status_code == 429:
        return "rate_limit"

    if isinstance(
        exc,
        (
            litellm.BadRequestError,
            litellm.NotFoundError,
            litellm.UnprocessableEntityError,
        ),
    ) or status_code in (400, 404, 422):
        return "bad_request"

    if status_code == 408:
        return "timeout"

    if (
        isinstance(
            exc,
            (
                litellm.InternalServerError,
                litellm.ServiceUnavailableError,
                litellm.APIConnectionError,
            ),
        )
        or (isinstance(status_code, int) and 500 <= status_code < 600)
    ):
        return "server_error"

    if isinstance(status_code, int) and 400 <= status_code < 500:
        # 401/403 are provider auth issues; treat other 4xx as bad request
        if status_code in (401, 403):
            return "auth_error"
        return "bad_request"

    return "server_error"


class LiteLLMRouter(LLMRouterPort):
    """Per-task LiteLLM router with rate limiting, circuit breaker, cache, and fallbacks."""

    def __init__(
        self,
        config: LLMChainsConfig,
        cache: LLMCachePort | None = None,
        cache_enabled: bool = True,
        cache_ttl_seconds: int = 86400,
        env_getter: Callable[[str], str] | None = None,
        completion_fn: CompletionFn | None = None,
        rate_limiter: RateLimiterRegistry | None = None,
        circuit_breaker: CircuitBreakerRegistry | None = None,
        rate_limit_wait_seconds: float = 0.5,
    ) -> None:
        self._config = config
        self._cache = cache
        self._cache_enabled = cache_enabled and cache is not None
        self._cache_ttl_seconds = cache_ttl_seconds
        self._env_getter = env_getter or (lambda key: os.getenv(key, ""))
        self._completion_fn = completion_fn or litellm.acompletion
        self._rate_limit_wait_seconds = rate_limit_wait_seconds

        self._rate_limiter = rate_limiter or RateLimiterRegistry()
        self._circuit_breaker = circuit_breaker or CircuitBreakerRegistry()

        if rate_limiter is None:
            for provider_name, pcfg in config.providers.items():
                self._rate_limiter.register(provider_name, rpm=pcfg.rpm, burst=pcfg.burst)
        if circuit_breaker is None:
            for provider_name, pcfg in config.providers.items():
                self._circuit_breaker.register(
                    provider_name,
                    failure_threshold=pcfg.circuit_breaker.failure_threshold,
                    cooldown_seconds=pcfg.circuit_breaker.cooldown_seconds,
                )

    def _has_provider_key(self, provider: str) -> bool:
        pcfg = self._config.providers.get(provider)
        if pcfg is None:
            return False
        return bool(self._env_getter(pcfg.env_key).strip())

    def _build_schema_messages(
        self,
        messages: list[dict[str, str]],
        schema: type[BaseModel],
    ) -> list[dict[str, str]]:
        schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        instruction = (
            "Respond with a single valid JSON object matching this JSON Schema. "
            "Do not include prose outside JSON.\n"
            f"JSON Schema: {schema_json}"
        )
        return [*messages, {"role": "system", "content": instruction}]

    async def _invoke_model(
        self,
        provider: str,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        timeout_seconds: float,
    ) -> str:
        pcfg = self._config.providers.get(provider)
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "timeout": timeout_seconds,
            "drop_params": True,
        }
        try:
            supported_params = litellm.get_supported_openai_params(model=model) or []
            if "temperature" in supported_params:
                kwargs["temperature"] = temperature
            if "response_format" in supported_params:
                kwargs["response_format"] = {"type": "json_object"}
        except (AttributeError, KeyError, ValueError, TypeError) as exc:
            logger.debug("response_format capability check failed for %s: %s", model, exc)
        if pcfg is not None:
            api_key = self._env_getter(pcfg.env_key).strip()
            if api_key:
                kwargs["api_key"] = api_key

        response = await asyncio.wait_for(
            self._completion_fn(**kwargs),
            timeout=timeout_seconds,
        )
        return _extract_content(response)

    async def complete_structured(
        self,
        task: LLMTask,
        messages: list[dict[str, str]],
        schema: type[T],
        bypass_cache: bool = False,
    ) -> LLMResult[T]:
        task_key = str(task)
        task_cfg = self._config.tasks.get(task_key)
        if task_cfg is None:
            raise LLMRoutingError(f"Unknown LLM task '{task_key}'")

        prompt_hash = compute_prompt_hash(task, messages, schema)
        if self._cache_enabled and not bypass_cache and self._cache is not None:
            cached = await self._cache.get(prompt_hash)
            if cached is not None:
                parsed = schema.model_validate(cached["data"])
                logger.info(
                    "llm_call task=%s provider=%s model=%s cached=true",
                    task_key,
                    cached["provider"],
                    cached["model"],
                )
                return LLMResult(
                    data=parsed,
                    provider=cached["provider"],
                    model=cached["model"],
                    cached=True,
                    attempts=[
                        LLMAttemptLog(
                            provider=cached["provider"],
                            model=cached["model"],
                            status="cache_hit",
                            latency_ms=0,
                        )
                    ],
                )

        prepared_messages = self._build_schema_messages(messages, schema)
        attempts: list[LLMAttemptLog] = []

        for entry in task_cfg.models:
            provider = entry.provider
            model = entry.model

            if not self._has_provider_key(provider):
                attempts.append(
                    LLMAttemptLog(
                        provider=provider,
                        model=model,
                        status="skipped_no_key",
                        latency_ms=0,
                    )
                )
                continue

            if not self._circuit_breaker.allow_request(provider):
                logger.warning(
                    "llm_skip task=%s provider=%s model=%s reason=circuit_open",
                    task_key,
                    provider,
                    model,
                )
                attempts.append(
                    LLMAttemptLog(
                        provider=provider,
                        model=model,
                        status="skipped_circuit_open",
                        latency_ms=0,
                    )
                )
                continue

            acquired = await self._rate_limiter.acquire(
                provider, wait_timeout=self._rate_limit_wait_seconds
            )
            if not acquired:
                logger.warning(
                    "llm_skip task=%s provider=%s model=%s reason=rate_limited",
                    task_key,
                    provider,
                    model,
                )
                attempts.append(
                    LLMAttemptLog(
                        provider=provider,
                        model=model,
                        status="skipped_rate_limited",
                        latency_ms=0,
                    )
                )
                continue

            timeout_seconds = self._config.providers[provider].timeout_seconds
            current_messages = list(prepared_messages)

            # Up to 2 tries on the same model ONLY for schema/JSON validation failure (1 retry).
            for validation_attempt in range(2):
                started = time.perf_counter()
                try:
                    raw_content = await self._invoke_model(
                        provider=provider,
                        model=model,
                        messages=current_messages,
                        temperature=task_cfg.temperature,
                        max_tokens=task_cfg.max_tokens,
                        timeout_seconds=timeout_seconds,
                    )
                    cleaned = strip_json_fences(raw_content)
                    parsed = schema.model_validate_json(cleaned)
                    latency_ms = int((time.perf_counter() - started) * 1000)

                    self._circuit_breaker.record_success(provider)
                    attempts.append(
                        LLMAttemptLog(
                            provider=provider,
                            model=model,
                            status="success",
                            latency_ms=latency_ms,
                        )
                    )
                    logger.info(
                        "llm_call task=%s provider=%s model=%s cached=false latency_ms=%d",
                        task_key,
                        provider,
                        model,
                        latency_ms,
                    )

                    if self._cache_enabled and self._cache is not None:
                        await self._cache.set(
                            prompt_hash=prompt_hash,
                            task=task_key,
                            provider=provider,
                            model=model,
                            payload_json=parsed.model_dump(mode="json"),
                            ttl_seconds=self._cache_ttl_seconds,
                        )

                    return LLMResult(
                        data=parsed,
                        provider=provider,
                        model=model,
                        cached=False,
                        attempts=attempts,
                    )

                except (ValidationError, json.JSONDecodeError, ValueError) as val_exc:
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    err_msg = str(val_exc)[:400]
                    attempts.append(
                        LLMAttemptLog(
                            provider=provider,
                            model=model,
                            status="validation_failed",
                            latency_ms=latency_ms,
                            error_type="validation_error",
                            error_detail=err_msg,
                        )
                    )
                    logger.warning(
                        "llm_validation_error task=%s provider=%s model=%s attempt=%d err=%s",
                        task_key,
                        provider,
                        model,
                        validation_attempt + 1,
                        err_msg,
                    )
                    if validation_attempt == 0:
                        # Retry once on the same model with error feedback
                        current_messages = [
                            *prepared_messages,
                            {
                                "role": "user",
                                "content": (
                                    "Your previous response failed JSON schema validation with:\n"
                                    f"{err_msg}\nReturn ONLY valid JSON matching the schema."
                                ),
                            },
                        ]
                        continue
                    self._circuit_breaker.record_failure(provider)
                    break

                except Exception as exc:
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    kind = _classify_exception(exc)
                    err_msg = str(exc)[:400]
                    logger.warning(
                        "llm_error task=%s provider=%s model=%s kind=%s latency_ms=%d err=%s",
                        task_key,
                        provider,
                        model,
                        kind,
                        latency_ms,
                        err_msg,
                    )
                    if kind == "bad_request":
                        # Do not fallback on our own 4xx bad request
                        raise LLMBadRequestError(
                            f"Bad request sent to {provider}/{model}: {err_msg}"
                        ) from exc

                    self._circuit_breaker.record_failure(provider)
                    attempts.append(
                        LLMAttemptLog(
                            provider=provider,
                            model=model,
                            status="failed",
                            latency_ms=latency_ms,
                            error_type=kind,
                            error_detail=err_msg,
                        )
                    )
                    break

        raise LLMRoutingError(
            f"All models failed for task '{task_key}'. Attempts: {attempts}"
        )
