import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    app_name: str = "zatency-cache"
    version: str = "0.1.0"
    bind_host: str = os.getenv("BIND_HOST", "0.0.0.0")
    bind_port: int = int(os.getenv("BIND_PORT", "8084"))
    gateway_api_key: str = os.getenv("CACHE_GATEWAY_KEY", "").strip()
    upstream_llm_url: str = os.getenv("UPSTREAM_LLM_URL", "").strip()
    upstream_api_key: str = os.getenv("UPSTREAM_API_KEY", "").strip()
    similarity_threshold: float = float(os.getenv("SIMILARITY_THRESHOLD", "0.86"))
    default_ttl_seconds: int = int(os.getenv("DEFAULT_TTL_SECONDS", "3600"))
    max_entries_per_tenant: int = int(os.getenv("MAX_ENTRIES_PER_TENANT", "5000"))
    cost_per_1k_tokens_usd: float = float(os.getenv("COST_PER_1K_TOKENS_USD", "0.005"))


settings = Settings()
