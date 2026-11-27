from typing import Any

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)


class ChatCompletionRequest(BaseModel):
    model: str = Field(default="zatency-slm-8b")
    messages: list[ChatMessage] = Field(..., min_length=1)
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    max_tokens: int = Field(default=512, ge=1, le=32768)


class CacheTelemetry(BaseModel):
    request_id: str
    tenant_id: str
    cache_status: str
    similarity_score: float
    lookup_latency_ms: float
    estimated_tokens_saved: int
    estimated_cost_saved_usd: float


class ChatCompletionResponse(BaseModel):
    id: str
    object: str = "chat.completion"
    created: int
    model: str
    choices: list[dict[str, Any]]
    usage: dict[str, int]
    zatency_cache: CacheTelemetry


class CacheStatsResponse(BaseModel):
    tenant_id: str
    active_entries: int
    exact_hits: int
    semantic_hits: int
    misses: int
    hit_ratio: float
    total_tokens_saved: int
    total_cost_saved_usd: float
