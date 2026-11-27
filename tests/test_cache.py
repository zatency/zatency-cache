from fastapi.testclient import TestClient

from src.main import app

client = TestClient(app)


def test_health_and_readiness() -> None:
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200


def test_exact_and_semantic_cache_hits_with_tenant_isolation() -> None:
    headers_acme = {"X-Tenant-ID": "acme-prod"}

    # 1. Initial prompt -> MISS
    r1 = client.post(
        "/v1/chat/completions",
        headers=headers_acme,
        json={
            "model": "zatency-slm-8b",
            "messages": [{"role": "user", "content": "Explain SOC2 encryption at rest requirements"}],
        },
    )
    assert r1.status_code == 200
    assert r1.json()["zatency_cache"]["cache_status"] == "MISS"

    # 2. Identical prompt -> HIT
    r2 = client.post(
        "/v1/chat/completions",
        headers=headers_acme,
        json={
            "model": "zatency-slm-8b",
            "messages": [{"role": "user", "content": "Explain SOC2 encryption at rest requirements"}],
        },
    )
    assert r2.json()["zatency_cache"]["cache_status"] == "HIT"
    assert r2.json()["zatency_cache"]["estimated_tokens_saved"] > 0

    # 3. Paraphrased prompt -> SEMANTIC_HIT
    r3 = client.post(
        "/v1/chat/completions",
        headers={**headers_acme, "X-Cache-Threshold": "0.60"},
        json={
            "model": "zatency-slm-8b",
            "messages": [{"role": "user", "content": "Explain SOC2 encryption at rest"}],
        },
    )
    assert r3.json()["zatency_cache"]["cache_status"] == "SEMANTIC_HIT"

    # 4. Different tenant must NOT receive Acme's cached response
    r_other = client.post(
        "/v1/chat/completions",
        headers={"X-Tenant-ID": "other-tenant"},
        json={
            "model": "zatency-slm-8b",
            "messages": [{"role": "user", "content": "Explain SOC2 encryption at rest requirements"}],
        },
    )
    assert r_other.json()["zatency_cache"]["cache_status"] == "MISS"

    # 5. Stats & Purge verification
    stats = client.get("/v1/cache/stats/acme-prod").json()
    assert stats["exact_hits"] == 1
    assert stats["semantic_hits"] == 1

    purged = client.delete("/v1/cache/acme-prod").json()
    assert purged["entries_removed"] == 1
