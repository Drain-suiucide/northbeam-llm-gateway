from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, PrivateAttr


class TaskType(StrEnum):
    classify = "classify"
    extract = "extract"
    answer = "answer"
    summarize = "summarize"


class GatewayRequest(BaseModel):
    _principal: str = PrivateAttr(default='owner')
    project: str = Field(min_length=2, max_length=80)
    user_id: str = Field(min_length=2, max_length=120)
    task: TaskType
    prompt: str = Field(min_length=1, max_length=20_000)
    contains_pii: bool | None = None
    quality_floor: float = Field(default=0.8, ge=0, le=1)
    model: Literal["demo", "auto", "llama3.2:3b", "llama3.1:8b"] = "demo"
    simulate_provider_failure: bool = False


class ChatInput(BaseModel):
    messages: list[dict[str, str]]
    options: dict[str, int | float]
    finish_reason: Literal["stop", "length"] = Field(default="stop", exclude=True)


class ChatRequest(GatewayRequest):
    chat: ChatInput


class Usage(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    generation_ns: int = Field(ge=0)
    first_token_ms: int | None = None


class GatewayResponse(BaseModel):
    usage: Usage | None = None
    request_id: str
    answer: str
    model: str
    provider_region: str
    route_reason: str
    cache_hit: bool
    fallback_used: bool
    pii_detected: bool
    redacted_prompt: str
    estimated_cost_cents: float
    latency_ms: int
    budget_remaining_cents: float
    trace: list[str]
    finish_reason: Literal["stop", "length"] = "stop"


class HealthResponse(BaseModel):
    status: Literal["ok"]
    mode: str
    configured_models: int


class DashboardStats(BaseModel):
    requests_today: int
    cost_today_cents: float
    cache_hit_rate: float
    fallback_rate: float
    pii_redactions: int
    budget_remaining_cents: float
