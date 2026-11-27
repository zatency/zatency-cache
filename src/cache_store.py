import hashlib
import math
import re
import time
from collections import OrderedDict, defaultdict
from dataclasses import dataclass

from .config import settings
from .models import CacheStatsResponse

_WORD_RE = re.compile(r"[a-zA-Z0-9]+")


def compute_semantic_vector(text: str, dims: int = 128) -> list[float]:
    """Sub-millisecond normalized n-gram + token projection for edge semantic similarity."""
    vec = [0.0] * dims
    tokens = [m.group(0).lower() for m in _WORD_RE.finditer(text)]
    if not tokens:
        return vec

    features = list(tokens)
    for i in range(len(tokens) - 1):
        features.append(f"{tokens[i]}_{tokens[i + 1]}")

    for feat in features:
        digest = hashlib.sha256(feat.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % dims
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))


@dataclass
class CacheEntry:
    exact_key: str
    tenant_id: str
    model: str
    prompt_text: str
    embedding: list[float]
    assistant_content: str
    prompt_tokens: int
    completion_tokens: int
    expires_at: float


@dataclass
class TenantMetrics:
    exact_hits: int = 0
    semantic_hits: int = 0
    misses: int = 0
    tokens_saved: int = 0
    cost_saved_usd: float = 0.0


class TenantSemanticCache:
    """Tenant-isolated exact + semantic vector LRU/TTL cache."""

    def __init__(self) -> None:
        # tenant_id -> OrderedDict[exact_key, CacheEntry]
        self._partitions: dict[str, OrderedDict[str, CacheEntry]] = defaultdict(OrderedDict)
        self._stats: dict[str, TenantMetrics] = defaultdict(TenantMetrics)

    def lookup(
        self,
        tenant_id: str,
        model: str,
        prompt_text: str,
        threshold: float,
    ) -> tuple[CacheEntry | None, str, float]:
        now = time.time()
        partition = self._partitions[tenant_id]
        exact_key = hashlib.sha256(f"{tenant_id}:{model}:{prompt_text}".encode()).hexdigest()

        # 1. O(1) Exact Hash Match
        exact = partition.get(exact_key)
        if exact is not None:
            if exact.expires_at > now:
                partition.move_to_end(exact_key)
                self._record_hit(tenant_id, exact, is_semantic=False)
                return exact, "HIT", 1.0
            del partition[exact_key]

        # 2. Semantic Cosine Similarity Search within tenant & model boundary
        query_vec = compute_semantic_vector(prompt_text)
        best_entry: CacheEntry | None = None
        best_sim = 0.0
        expired_keys: list[str] = []

        for key, entry in partition.items():
            if entry.expires_at <= now:
                expired_keys.append(key)
                continue
            if entry.model != model:
                continue
            sim = cosine_similarity(query_vec, entry.embedding)
            if sim > best_sim:
                best_sim = sim
                best_entry = entry

        for key in expired_keys:
            partition.pop(key, None)

        if best_entry is not None and best_sim >= threshold:
            partition.move_to_end(best_entry.exact_key)
            self._record_hit(tenant_id, best_entry, is_semantic=True)
            return best_entry, "SEMANTIC_HIT", round(best_sim, 4)

        self._stats[tenant_id].misses += 1
        return None, "MISS", round(best_sim, 4)

    def store(
        self,
        tenant_id: str,
        model: str,
        prompt_text: str,
        assistant_content: str,
        prompt_tokens: int,
        completion_tokens: int,
        ttl_seconds: int | None = None,
    ) -> None:
        ttl = ttl_seconds if ttl_seconds is not None else settings.default_ttl_seconds
        if ttl <= 0:
            return

        partition = self._partitions[tenant_id]
        exact_key = hashlib.sha256(f"{tenant_id}:{model}:{prompt_text}".encode()).hexdigest()
        entry = CacheEntry(
            exact_key=exact_key,
            tenant_id=tenant_id,
            model=model,
            prompt_text=prompt_text,
            embedding=compute_semantic_vector(prompt_text),
            assistant_content=assistant_content,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            expires_at=time.time() + ttl,
        )
        partition[exact_key] = entry
        partition.move_to_end(exact_key)

        while len(partition) > settings.max_entries_per_tenant:
            partition.popitem(last=False)

    def purge_tenant(self, tenant_id: str) -> int:
        partition = self._partitions.get(tenant_id)
        if not partition:
            return 0
        count = len(partition)
        partition.clear()
        return count

    def get_stats(self, tenant_id: str) -> CacheStatsResponse:
        now = time.time()
        partition = self._partitions[tenant_id]
        active = sum(1 for e in partition.values() if e.expires_at > now)
        m = self._stats[tenant_id]
        total_lookups = m.exact_hits + m.semantic_hits + m.misses
        hit_ratio = (
            round((m.exact_hits + m.semantic_hits) / total_lookups, 4) if total_lookups else 0.0
        )
        return CacheStatsResponse(
            tenant_id=tenant_id,
            active_entries=active,
            exact_hits=m.exact_hits,
            semantic_hits=m.semantic_hits,
            misses=m.misses,
            hit_ratio=hit_ratio,
            total_tokens_saved=m.tokens_saved,
            total_cost_saved_usd=round(m.cost_saved_usd, 6),
        )

    def _record_hit(self, tenant_id: str, entry: CacheEntry, is_semantic: bool) -> None:
        m = self._stats[tenant_id]
        if is_semantic:
            m.semantic_hits += 1
        else:
            m.exact_hits += 1
        saved_tokens = entry.prompt_tokens + entry.completion_tokens
        m.tokens_saved += saved_tokens
        m.cost_saved_usd += (saved_tokens / 1000.0) * settings.cost_per_1k_tokens_usd
