"""Retriever: HyDE primary, multi-query fallback, FlashRank reranking."""

from flashrank import Ranker, RerankRequest
from google import genai

from rag.config import (
    FINAL_TOP_K,
    GEMINI_API_KEY,
    GENERATION_MODEL,
    MULTI_QUERY_FALLBACK_THRESHOLD,
    NUM_QUERY_EXPANSIONS,
    TOP_K_PER_QUERY,
)
from rag.embedder import embed_query, embed_texts
from rag.retry import retry_on_rate_limit

_client = None
_ranker = None

HYDE_PROMPT = """Write a short hypothetical email snippet (2-3 sentences) that would directly answer the following question. Write only the email body text, no subject or headers.

Question: {query}

Hypothetical email snippet:"""

EXPAND_PROMPT = """Generate {n} different reformulations of the following question to help retrieve relevant emails. Return only the reformulations, one per line, without numbering or extra text.

Original question: {query}

Reformulations:"""


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=GEMINI_API_KEY)
    return _client


def _get_ranker() -> Ranker:
    global _ranker
    if _ranker is None:
        _ranker = Ranker(model_name="ms-marco-MiniLM-L-12-v2", cache_dir="/tmp/flashrank")
    return _ranker


@retry_on_rate_limit
def _call_gemini(prompt: str) -> str:
    """Call Gemini Flash and return the response text."""
    client = _get_client()
    response = client.models.generate_content(
        model=GENERATION_MODEL,
        contents=prompt,
    )
    return response.text.strip()


def generate_hyde_document(query: str) -> str:
    """Generate a hypothetical email document that would answer the query."""
    prompt = HYDE_PROMPT.format(query=query)
    return _call_gemini(prompt)


def expand_query(query: str) -> list[str]:
    """Generate multi-query expansions. Returns [original] + expansions."""
    prompt = EXPAND_PROMPT.format(n=NUM_QUERY_EXPANSIONS, query=query)
    raw = _call_gemini(prompt)
    expansions = [line.strip() for line in raw.splitlines() if line.strip()]
    return [query] + expansions


def deduplicate_results(results: list[dict]) -> list[dict]:
    """Deduplicate by chunk_id, keeping the result with the lowest distance."""
    seen: dict[str, dict] = {}
    for result in results:
        chunk_id = result["chunk_id"]
        if chunk_id not in seen or result["distance"] < seen[chunk_id]["distance"]:
            seen[chunk_id] = result
    return list(seen.values())


def rerank(query: str, results: list[dict], top_k: int = FINAL_TOP_K) -> list[dict]:
    """Rerank results using FlashRank cross-encoder, return top_k."""
    if not results:
        return []
    ranker = _get_ranker()
    passages = [
        {"id": i, "text": r.get("parent_text") or r.get("chunk_text", "")}
        for i, r in enumerate(results)
    ]
    request = RerankRequest(query=query, passages=passages)
    reranked = ranker.rerank(request)
    top = reranked[:top_k]
    return [results[item["id"]] for item in top]


def retrieve(query: str, store) -> list[dict]:
    """Full retrieval pipeline: HyDE primary → original query → dedup → fallback → rerank."""
    all_results: list[dict] = []

    # Step 1: HyDE primary — embed hypothetical document and search
    hyde_doc = generate_hyde_document(query)
    hyde_embedding = embed_texts([hyde_doc], task_type="RETRIEVAL_DOCUMENT")[0]
    hyde_results = store.query(hyde_embedding, top_k=TOP_K_PER_QUERY)
    all_results.extend(hyde_results)

    # Step 2: Also search with original query embedding
    query_embedding = embed_query(query)
    query_results = store.query(query_embedding, top_k=TOP_K_PER_QUERY)
    all_results.extend(query_results)

    # Step 3: Deduplicate
    unique_results = deduplicate_results(all_results)

    # Step 4: Multi-query fallback if too few unique results
    if len(unique_results) < MULTI_QUERY_FALLBACK_THRESHOLD:
        expansions = expand_query(query)
        # Skip original (index 0) since we already searched it
        for expansion in expansions[1:]:
            exp_embedding = embed_query(expansion)
            exp_results = store.query(exp_embedding, top_k=TOP_K_PER_QUERY)
            all_results.extend(exp_results)
        unique_results = deduplicate_results(all_results)

    # Step 5: FlashRank rerank → top-5
    return rerank(query, unique_results, top_k=FINAL_TOP_K)
