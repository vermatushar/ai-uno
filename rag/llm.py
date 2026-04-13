"""Unified LLM caller — supports Anthropic and Gemini backends."""

from rag.config import (
    ANTHROPIC_API_KEY,
    GEMINI_API_KEY,
    GENERATION_MODEL,
    LLM_PROVIDER,
)
from rag.retry import retry_on_rate_limit

_anthropic_client = None
_gemini_client = None


def _get_anthropic_client():
    global _anthropic_client
    if _anthropic_client is None:
        import anthropic
        _anthropic_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    return _anthropic_client


def _get_gemini_client():
    global _gemini_client
    if _gemini_client is None:
        from google import genai
        _gemini_client = genai.Client(api_key=GEMINI_API_KEY)
    return _gemini_client


@retry_on_rate_limit
def call_llm(prompt: str, max_tokens: int = 1024) -> str:
    """Call the configured LLM and return text response."""
    if LLM_PROVIDER == "anthropic":
        client = _get_anthropic_client()
        response = client.messages.create(
            model=GENERATION_MODEL,
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text.strip()
    else:
        client = _get_gemini_client()
        response = client.models.generate_content(
            model=GENERATION_MODEL,
            contents=prompt,
        )
        return response.text.strip()
