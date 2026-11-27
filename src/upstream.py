import httpx

from .config import settings
from .models import ChatCompletionRequest


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


async def fetch_upstream_completion(req: ChatCompletionRequest) -> tuple[str, int, int]:
    """Forwards cache misses to an OpenAI-compatible upstream or runs local sandbox inference."""
    prompt_joined = "\n".join(m.content for m in req.messages)

    if settings.upstream_llm_url:
        headers = {"Content-Type": "application/json"}
        if settings.upstream_api_key:
            headers["Authorization"] = f"Bearer {settings.upstream_api_key}"
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{settings.upstream_llm_url.rstrip('/')}/v1/chat/completions",
                headers=headers,
                json=req.model_dump(),
            )
            resp.raise_for_status()
            data = resp.json()
            first_choice = next(iter(data["choices"]))
            content = first_choice["message"]["content"]
            usage = data.get("usage", {})
            p_tok = int(usage.get("prompt_tokens", _estimate_tokens(prompt_joined)))
            c_tok = int(usage.get("completion_tokens", _estimate_tokens(content)))
            return content, p_tok, c_tok

    last_user = next(
        (m.content for m in reversed(req.messages) if m.role == "user"),
        prompt_joined,
    )
    content = f"[Zatency Cache Upstream Sandbox • {req.model}] Synthesized response for: '{last_user}'"
    return content, _estimate_tokens(prompt_joined), _estimate_tokens(content)
