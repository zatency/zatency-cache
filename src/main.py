import time
import uuid

from fastapi import Depends, FastAPI, Header, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

from .auth import verify_cache_auth
from .cache_store import TenantSemanticCache
from .config import settings
from .models import (
    CacheStatsResponse,
    CacheTelemetry,
    ChatCompletionRequest,
    ChatCompletionResponse,
)
from .upstream import fetch_upstream_completion

app = FastAPI(
    title="Zatency Cache",
    version=settings.version,
    description="Sub-4ms tenant-isolated semantic cache and prompt deduplication proxy.",
)

cache_store = TenantSemanticCache()

CACHE_LOOKUPS = Counter(
    "zatency_cache_lookups_total", "Semantic cache lookups by outcome", ["status"]
)


@app.middleware("http")
async def tracing_and_security_headers(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or f"zc-{uuid.uuid4().hex[:12]}"
    t0 = time.perf_counter()
    response: Response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    response.headers["X-Request-ID"] = req_id
    response.headers["X-Response-Time-Ms"] = str(elapsed_ms)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.version,
        "upstream_mode": "proxy" if settings.upstream_llm_url else "local_sandbox",
    }


@app.get("/ready")
async def readiness() -> dict:
    return {
        "status": "ready",
        "similarity_threshold": settings.similarity_threshold,
        "default_ttl_seconds": settings.default_ttl_seconds,
    }


@app.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post(
    "/v1/chat/completions",
    response_model=ChatCompletionResponse,
    dependencies=[Depends(verify_cache_auth)],
)
async def chat_completions_cached(
    payload: ChatCompletionRequest,
    request: Request,
    response: Response,
    x_tenant_id: str = Header(default="default"),
    x_cache_control: str = Header(default=""),
    x_cache_threshold: float | None = Header(default=None),
) -> ChatCompletionResponse:
    t0 = time.perf_counter()
    req_id = request.headers.get("X-Request-ID") or f"zc-{uuid.uuid4().hex[:12]}"
    tenant_id = x_tenant_id.strip() or "default"
    threshold = (
        x_cache_threshold
        if x_cache_threshold is not None
        else settings.similarity_threshold
    )
    prompt_text = "\n".join(f"{m.role}:{m.content}" for m in payload.messages)
    bypass = "no-cache" in x_cache_control.lower() or payload.temperature > 0.5

    if not bypass:
        entry, status_label, sim_score = cache_store.lookup(
            tenant_id=tenant_id,
            model=payload.model,
            prompt_text=prompt_text,
            threshold=threshold,
        )
        if entry is not None:
            lookup_ms = round((time.perf_counter() - t0) * 1000, 3)
            saved_tokens = entry.prompt_tokens + entry.completion_tokens
            saved_usd = round((saved_tokens / 1000.0) * settings.cost_per_1k_tokens_usd, 6)
            CACHE_LOOKUPS.labels(status=status_label).inc()
            response.headers["X-Zatency-Cache"] = status_label
            return ChatCompletionResponse(
                id=f"chatcmpl-{req_id}",
                created=int(time.time()),
                model=payload.model,
                choices=[
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": entry.assistant_content},
                        "finish_reason": "stop",
                    }
                ],
                usage={
                    "prompt_tokens": entry.prompt_tokens,
                    "completion_tokens": entry.completion_tokens,
                    "total_tokens": saved_tokens,
                },
                zatency_cache=CacheTelemetry(
                    request_id=req_id,
                    tenant_id=tenant_id,
                    cache_status=status_label,
                    similarity_score=sim_score,
                    lookup_latency_ms=lookup_ms,
                    estimated_tokens_saved=saved_tokens,
                    estimated_cost_saved_usd=saved_usd,
                ),
            )
    else:
        status_label = "BYPASS"
        sim_score = 0.0

    content, p_tok, c_tok = await fetch_upstream_completion(payload)
    cache_store.store(
        tenant_id=tenant_id,
        model=payload.model,
        prompt_text=prompt_text,
        assistant_content=content,
        prompt_tokens=p_tok,
        completion_tokens=c_tok,
    )
    lookup_ms = round((time.perf_counter() - t0) * 1000, 3)
    CACHE_LOOKUPS.labels(status=status_label).inc()
    response.headers["X-Zatency-Cache"] = status_label

    return ChatCompletionResponse(
        id=f"chatcmpl-{req_id}",
        created=int(time.time()),
        model=payload.model,
        choices=[
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        usage={
            "prompt_tokens": p_tok,
            "completion_tokens": c_tok,
            "total_tokens": p_tok + c_tok,
        },
        zatency_cache=CacheTelemetry(
            request_id=req_id,
            tenant_id=tenant_id,
            cache_status=status_label,
            similarity_score=sim_score,
            lookup_latency_ms=lookup_ms,
            estimated_tokens_saved=0,
            estimated_cost_saved_usd=0.0,
        ),
    )


@app.get(
    "/v1/cache/stats/{tenant_id}",
    response_model=CacheStatsResponse,
    dependencies=[Depends(verify_cache_auth)],
)
async def tenant_cache_stats(tenant_id: str) -> CacheStatsResponse:
    return cache_store.get_stats(tenant_id)


@app.delete(
    "/v1/cache/{tenant_id}",
    dependencies=[Depends(verify_cache_auth)],
)
async def purge_tenant_cache(tenant_id: str) -> dict:
    removed = cache_store.purge_tenant(tenant_id)
    return {"status": "purged", "tenant_id": tenant_id, "entries_removed": removed}
