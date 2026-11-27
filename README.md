# Zatency Cache

**Sub-4ms Tenant-Isolated Semantic Cache & Prompt Deduplication Proxy.**

Sits transparently in front of OpenAI-compatible inference endpoints (`Zatency Shield`, `Zatency Edge`, vLLM, or frontier APIs)—serving exact and semantically equivalent enterprise prompts in under 4ms while cutting recurring LLM token spend by up to 70%.

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://python.org)
[![Zatency](https://img.shields.io/badge/Engineered%20by-Zatency-0f172a.svg)](https://zatency.com)

---

## Architecture Overview

```text
                       ┌──────────────────────────────────────┐
                       │  Client / Agent / OpenAI SDK         │
                       │  POST /v1/chat/completions           │
                       └──────────────────┬───────────────────┘
                                          │
                                          ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                       Zatency Cache Sub-4ms Memory Engine                       │
│                                                                                 │
│  1. Tenant Partition Guard     ──► Strict isolation by (X-Tenant-ID, model)     │
│  2. O(1) Exact SHA-256 Lookup  ──► Instant hit on identical prompt payloads     │
│  3. Semantic Cosine Matcher    ──► Sub-4ms similarity match (>= threshold)      │
│  4. LRU + TTL Eviction Manager ──► Bounded memory footprint + TCO savings ledger│
└─────────────────────────┬───────────────────────────────┬───────────────────────┘
                          │ HIT / SEMANTIC_HIT (<4ms)     │ MISS
                          ▼                               ▼
               ┌─────────────────────┐         ┌─────────────────────┐
               │  Immediate Response │         │  Upstream Inference │
               │  (0 Upstream Tokens)│         │  (Shield / vLLM)    │
               └─────────────────────┘         └─────────────────────┘
```

### Core Capabilities
* **Two-Tier Exact + Semantic Matching:** Resolves identical prompts in O(1) via SHA-256 (`HIT`) and paraphrased queries via cosine similarity (`SEMANTIC_HIT`).
* **Strict Multi-Tenant Partitioning:** Cache entries are isolated by `(X-Tenant-ID, model)` so one customer organization can never receive another tenant's cached completions.
* **Cache-Control Policy Overrides:** Supports `X-Cache-Control: no-cache`, per-request `X-Cache-Threshold`, and instant tenant cache purging (`DELETE /v1/cache/{tenant_id}`).
* **Real-Time TCO & Token Savings Telemetry:** Tracks `hit_ratio`, `total_tokens_saved`, and `total_cost_saved_usd` per tenant.

---

## Quickstart (30 Seconds)

```bash
git clone https://github.com/zatency/zatency-cache.git
cd zatency-cache
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ruff check src tests
python -m pytest -v
uvicorn src.main:app --host 0.0.0.0 --port 8084
```

---

## Observability Endpoints
* **`GET /health`** — Service liveness probe and upstream mode (`proxy` vs. `local_sandbox`).
* **`GET /ready`** — Readiness probe with active similarity threshold and TTL settings.
* **`GET /metrics`** — Prometheus exposition endpoint (`zatency_cache_lookups_total`).
* **`GET /v1/cache/stats/{tenant_id}`** — Per-tenant hit ratio, tokens saved, and USD savings.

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

Need distributed multi-node Redis clusters, dense embedding caches, or enterprise SLAs?  
👉 **[Schedule an Architecture Session at zatency.com](https://zatency.com/contact)**

## License
Licensed under the [Apache License 2.0](LICENSE).
