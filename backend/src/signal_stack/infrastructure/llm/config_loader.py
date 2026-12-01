from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field


class CircuitBreakerSettings(BaseModel):
    failure_threshold: int = Field(default=3, ge=1)
    cooldown_seconds: int = Field(default=60, ge=1)


class ProviderConfig(BaseModel):
    env_key: str
    rpm: float = Field(default=15.0, gt=0)
    burst: int = Field(default=3, ge=1)
    timeout_seconds: float = Field(default=45.0, gt=0)
    circuit_breaker: CircuitBreakerSettings = Field(default_factory=CircuitBreakerSettings)


class ModelChainEntry(BaseModel):
    provider: str
    model: str


class TaskChainConfig(BaseModel):
    temperature: float = 0.2
    max_tokens: int = 2048
    models: list[ModelChainEntry] = Field(min_length=1)


class LLMChainsConfig(BaseModel):
    providers: dict[str, ProviderConfig]
    tasks: dict[str, TaskChainConfig]


def load_llm_chains_config(path: str | Path) -> LLMChainsConfig:
    config_path = Path(path)
    with config_path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return LLMChainsConfig.model_validate(raw)
