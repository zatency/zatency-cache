# zatency-cache — Sub-4ms Tenant-Isolated Semantic Cache & Deduplication Proxy

**O(1) Exact SHA-256 Lookup, Sub-4ms Semantic Cosine Similarity Matching, Strict `(X-Tenant-ID, model)` Partitioning, and Real-Time Token Savings Telemetry for Enterprise LLM Workloads.**

[![Zatency Platform](https://img.shields.io/badge/Zatency-Platform_v4.2-0F172A?style=flat-square&logo=googlechrome&logoColor=white)](https://zatency.com)
[![Port](https://img.shields.io/badge/Default_Port-8084-2563EB?style=flat-square&logo=fastapi&logoColor=white)](#api-reference)
[![License](https://img.shields.io/badge/License-Apache_2.0-22C55E?style=flat-square&logo=apache&logoColor=white)](https://www.apache.org/licenses/LICENSE-2.0)
[![Latency](https://img.shields.io/badge/Cache_Hit_Latency-Sub--4ms_p99-76B900?style=flat-square&logo=redis&logoColor=white)](#latency--tco-benchmarks)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](#quickstart)

---

## Sections
- [Overview](#overview)
- [Execution Lifecycle & Architecture](#execution-lifecycle--architecture)
- [Core Capabilities](#core-capabilities)
- [Latency & TCO Benchmarks](#latency--tco-benchmarks)
- [Quickstart](#quickstart)
- [API Reference](#api-reference)
- [Configuration](#configuration)
- [Security & Observability](#security--observability)
- [Open-Core vs. Enterprise Edition](#open-core-vs-enterprise-edition)
- [Ecosystem Integration](#ecosystem-integration)

---

## Overview

**`zatency-cache`** is the distributed semantic caching and prompt deduplication proxy of the **[Zatency Platform](https://github.com/zatency)**. It sits transparently in front of OpenAI-compatible inference endpoints (**[`zatency-shield`](https://github.com/zatency/zatency-shield)**, **[`zatency-edge`](https://github.com/zatency/zatency-edge)**, **vLLM**, or frontier APIs)—serving exact and semantically equivalent enterprise queries in **under 4ms** while significantly reducing recurring LLM token volume and upstream compute spend.

Engineered for **single-tenant private VPCs (AWS, Microsoft Azure, Google Cloud)** and **physically air-gapped deployments**, `zatency-cache` enforces cryptographic tenant isolation by `(X-Tenant-ID, model)`, prevents cross-tenant data leakage, and provides real-time USD and token savings attribution via Prometheus OpenMetrics.

---

## Execution Lifecycle & Architecture

`zatency-cache` runs on default port **`:8084`**, resolving exact SHA-256 digests and semantic cosine matches before forwarding cache misses downstream to `zatency-shield` (`:8080`):

```mermaid
sequenceDiagram
    autonumber
    participant Caller as Client / zatency-flow (:8082)
    participant Cache as zatency-cache (:8084)
    participant Store as Tenant Partitioned Memory / Redis
    participant Shield as zatency-shield (:8080)

    Caller->>+Cache: POST /v1/chat/completions (X-Tenant-ID, model, prompt)
    Cache->>Cache: Constant-time auth (zck-...) & policy check (X-Cache-Control)
    Cache->>+Store: O(1) Exact SHA-256 Lookup (tenant + model namespace)
    alt Exact Hash HIT (<1ms)
        Store-->>Cache: Cached completion + usage metadata
        Cache-->>Caller: 200 OK (X-Cache: HIT, 0 upstream tokens)
    else Exact Miss -> Semantic Cosine Search (<4ms)
        Cache->>Store: Cosine similarity search (>= X-Cache-Threshold)
        alt Semantic Cosine HIT (<4ms)
            Store-->>Cache: Semantically matched completion
            Cache-->>Caller: 200 OK (X-Cache: SEMANTIC_HIT, 0 upstream tokens)
        else Cache MISS
            Store-->>-Cache: Miss
            Cache->>+Shield: Forward POST /v1/chat/completions
            Shield-->>-Cache: Verified model completion
            Cache->>Store: Store SHA-256 + embedding vector (bounded LRU + TTL)
            Cache-->>-Caller: 200 OK (X-Cache: MISS)
        end
    end
```

---

## Core Capabilities

- **Two-Tier Exact + Semantic Matching:** Resolves identical prompts in **O(1)** via SHA-256 (`X-Cache: HIT`) and paraphrased queries via normalized cosine similarity (`X-Cache: SEMANTIC_HIT`) in `<4ms`.
- **Strict Multi-Tenant Partitioning:** Every cache entry is strictly isolated by `(X-Tenant-ID, model)` so one organization or business unit can never retrieve another tenant's cached completions.
- **Granular Cache-Control Headers:** Supports per-request `X-Cache-Control: no-cache`, dynamic `X-Cache-Threshold` overrides (e.g., `0.96`), custom `X-Cache-TTL`, and instant tenant purging (`DELETE /v1/cache/{tenant_id}`).
- **Bounded LRU + TTL Eviction:** Enforces deterministic memory caps and automatic TTL expiration to prevent stale responses or out-of-memory conditions under burst traffic.
- **Real-Time TCO & Token Savings Ledger:** Continuously computes `hit_ratio`, `exact_hits`, `semantic_hits`, `total_tokens_saved`, and `total_cost_saved_usd` per tenant.
- **Zero-Config Local Sandbox:** Boots immediately out-of-the-box in `local_sandbox` mode with deterministic local embeddings and in-memory LRU storage—zero external Redis or upstream API keys required for local testing.

---

## Latency & TCO Benchmarks

| Workload Pattern | Cache Outcome | p99 Response Latency | Upstream Tokens Consumed | Effective Cost Reduction |
| :--- | :--- | :---: | :---: | :---: |
| **Repeated System / RAG Prompts** | `HIT` (Exact SHA-256) | **< 1.0 ms** | 0 tokens | **~100% per hit** |
| **Paraphrased Support / Policy Queries** | `SEMANTIC_HIT` (Cosine >= 0.96) | **< 4.0 ms** | 0 tokens | **~100% per hit** |
| **Net-New / Uncached Queries** | `MISS` (Pass-through to Shield) | Upstream + ~1.2 ms | 100% upstream | Baseline |
| **Blended Enterprise Traffic (45% Hit Rate)** | Mixed (`HIT` + `SEMANTIC_HIT`) | **~2.8 ms (cached)** | -45% to -70%* | **Up to 70% TCO reduction*** |

*\*Note: Blended enterprise figures reflect internal simulations at a 45% combined exact/semantic cache-hit rate; actual token and cost reductions vary depending on prompt repetition and workload complexity.*

---

## Quickstart

### Option 1: Run with Docker (Recommended)

```bash
git clone https://github.com/zatency/zatency-cache.git
cd zatency-cache

docker build -t zatency-cache .

# 1. Local Sandbox Mode (zero external dependencies)
docker run -p 8084:8084 zatency-cache

# 2. Connected Runtime Mode (Forwarding misses to zatency-shield + Redis)
docker run -p 8084:8084 \
  -e ZATENCY_UPSTREAM_URL="http://zatency-shield:8080" \
  -e ZATENCY_REDIS_URL="redis://redis:6379/0" \
  -e CACHE_GATEWAY_KEY="zck-your-secret-gateway-key" \
  zatency-cache
```

### Option 2: Run from Source

```bash
git clone https://github.com/zatency/zatency-cache.git
cd zatency-cache

python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

ruff check src tests
python -m pytest -v

uvicorn src.main:app --host 0.0.0.0 --port 8084
```

### Send an OpenAI-Compatible Completion & Inspect Cache Headers

```bash
curl -i -X POST http://localhost:8084/v1/chat/completions \
  -H "X-Tenant-ID: acme-finserv-prod" \
  -H "X-Cache-Threshold: 0.95" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "Qwen/Qwen2.5-7B-Instruct",
    "messages": [
      {"role": "user", "content": "Summarize PCI-DSS 4.0 key rotation requirements."}
    ]
  }'
```

---

## API Reference

All `/v1/*` endpoints support constant-time Bearer token authentication (`Authorization: Bearer zck-...`) when `CACHE_GATEWAY_KEY` is configured and expose Prometheus telemetry at `GET /metrics`.

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/v1/chat/completions` | OpenAI-compatible proxy checking `(X-Tenant-ID, model)` exact and semantic caches before forwarding misses upstream. |
| `GET` | `/v1/cache/stats/{tenant_id}` | Returns per-tenant `hit_ratio`, `exact_hits`, `semantic_hits`, `total_tokens_saved`, and `total_cost_saved_usd`. |
| `DELETE` | `/v1/cache/{tenant_id}` | Immediately invalidates and purges all cached entries belonging to a specific `tenant_id`. |
| `GET` | `/health` | Service liveness probe (`200 OK` JSON). |
| `GET` | `/ready` | Readiness probe reporting active similarity threshold, max LRU entries, and backing store mode (`redis` vs. `local_sandbox`). |
| `GET` | `/metrics` | Prometheus OpenMetrics endpoint (`zatency_cache_lookups_total`, latency histograms, and token savings counters). |

---

## Configuration

| Environment Variable | Default | Description |
| :--- | :--- | :--- |
| `BIND_HOST` | `0.0.0.0` | Network interface bind address. |
| `BIND_PORT` | `8084` | HTTP/2 listen port for the `zatency-cache` proxy. |
| `CACHE_GATEWAY_KEY` | *(empty — open local mode)* | Constant-time Bearer token (`zck-...`) enforced on `/v1/*` endpoints. |
| `ZATENCY_UPSTREAM_URL` | `http://localhost:8080` | Downstream OpenAI-compatible endpoint (`zatency-shield` or `vLLM`). |
| `ZATENCY_SIMILARITY_THRESHOLD` | `0.95` | Default cosine similarity threshold (`0.0`–`1.0`) for `SEMANTIC_HIT` matches. |
| `ZATENCY_CACHE_MAX_ENTRIES` | `50000` | Maximum bounded LRU entries held in memory before eviction. |
| `ZATENCY_CACHE_TTL_SECONDS` | `3600` | Default time-to-live (in seconds) for cached completions. |
| `ZATENCY_REDIS_URL` | *(empty — in-memory LRU)* | Redis / Valkey connection URI for distributed multi-node cluster mode. |

---

## Security & Observability

- **Container & Transport Hardening:** Runs as a non-root container user (`zatency`), enforces constant-time API key comparison (`hmac.compare_digest`), and injects `X-Content-Type-Options: nosniff` and `Cache-Control: no-store` on all responses.
- **Health & Readiness Probes:** Exposes `GET /health` (liveness check) and `GET /ready` (readiness probe reporting active similarity threshold, LRU capacity, and backing store state) for Kubernetes (`EKS` / `AKS` / `GKE`).
- **Prometheus Telemetry:** Exposes `GET /metrics` (`zatency_cache_lookups_total`, `zatency_cache_hit_latency_seconds`, `zatency_cache_tokens_saved_total`) for real-time hit-ratio and TCO savings observability.

---

## Open-Core vs. Enterprise Edition

| Capability | Community Edition (Apache 2.0) | Zatency Cache Enterprise |
| :--- | :---: | :---: |
| Tenant-isolated exact SHA-256 & semantic cosine cache | ✅ | ✅ |
| Bounded LRU capacity & per-entry TTL eviction | ✅ | ✅ |
| Real-time token & USD savings telemetry (`/v1/cache/stats`) | ✅ | ✅ |
| Distributed Redis Enterprise / Valkey cluster backend | Roadmap | ✅ |
| Voyage AI / ONNX dense cross-encoder reranking | — | ✅ |
| Automatic CDC cache invalidation via `zatency-stream` | — | ✅ |
| Immutable SOC 2 / HIPAA cache-access audit logs | — | ✅ |

> **Enterprise Deployment:** Evaluating distributed Redis/Valkey clusters, dense cross-encoder reranking, or single-tenant VPC SLAs? [Schedule an Architecture Session](https://zatency.com/contact) or review the [System Architecture Blueprint](https://zatency.com/architecture).

---

## Ecosystem Integration

- **Upstream Orchestration:** Called directly by **[`zatency-flow`](https://github.com/zatency/zatency-flow)** (`:8082`) during multi-step FSM agent execution to eliminate redundant LLM calls across agent loops.
- **Zero-Trust Downstream Forwarding:** Cache misses forward directly to **[`zatency-shield`](https://github.com/zatency/zatency-shield)** (`:8080`) for inline PII redaction, prompt-injection defense, and SLM routing.
- **Event-Driven Invalidation:** Pairs with **[`zatency-stream`](https://github.com/zatency/zatency-stream)** (`:8083`) to automatically invalidate stale cached answers whenever underlying database rows or RBAC permissions change.

---

## License

Licensed under the [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0).
