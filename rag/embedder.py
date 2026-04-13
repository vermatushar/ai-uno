"""Gemini Embedding 001 wrapper with task_type support and batch processing."""

from google import genai
from google.genai import types

from rag.config import GEMINI_API_KEY, EMBEDDING_MODEL
from rag.retry import retry_on_rate_limit

_client = None


def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=GEMINI_API_KEY)
    return _client


@retry_on_rate_limit
def _embed_batch(client, batch: list[str], task_type: str) -> list[list[float]]:
    """Embed a single batch with retry."""
    result = client.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=batch,
        config=types.EmbedContentConfig(task_type=task_type),
    )
    return [emb.values for emb in result.embeddings]


def embed_texts(
    texts: list[str],
    task_type: str = "RETRIEVAL_DOCUMENT",
    batch_size: int = 20,
) -> list[list[float]]:
    """Embed texts using Gemini Embedding 001 with task_type."""
    client = _get_client()
    all_embeddings = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        batch_embs = _embed_batch(client, batch, task_type)
        all_embeddings.extend(batch_embs)
    return all_embeddings


def embed_query(query: str) -> list[float]:
    """Embed a single query with RETRIEVAL_QUERY task type."""
    result = embed_texts([query], task_type="RETRIEVAL_QUERY")
    return result[0]
