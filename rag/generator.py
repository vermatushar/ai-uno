"""Generator: prompt templates and Gemini Flash answer generation."""

from rag.config import DECLINE_RESPONSE, GENERATION_MODEL, GEMINI_API_KEY
from rag.retriever import _get_client
from rag.retry import retry_on_rate_limit

GENERATION_PROMPT = """You are an email assistant. Answer the user's question using ONLY the email context provided below.

RULES:
1. Answer strictly from the provided email context — do not use outside knowledge.
2. If the answer is not found in the context, respond with exactly: "{decline}"
3. Cite relevant email details (sender, recipient, subject, date) when appropriate.
4. Keep your answer concise: 1-3 sentences.

Context:
{context}

Question: {query}

Answer:"""


def format_context(results: list[dict]) -> str:
    """Format retrieved results into a readable context block."""
    parts = []
    for i, result in enumerate(results, start=1):
        meta = result.get("metadata", {})
        from_addr = meta.get("from", meta.get("sender", "Unknown"))
        to_addr = meta.get("to", meta.get("recipients", "Unknown"))
        subject = meta.get("subject", "Unknown")
        date = meta.get("date", "Unknown")
        parent_text = result.get("parent_text") or result.get("chunk_text", "")
        header = f"[Email {i}] From: {from_addr} | To: {to_addr} | Subject: {subject} | Date: {date}"
        parts.append(f"{header}\n{parent_text}\n---")
    return "\n".join(parts)


@retry_on_rate_limit
def _call_gemini(prompt: str) -> str:
    """Call Gemini Flash and return the response text."""
    client = _get_client()
    response = client.models.generate_content(
        model=GENERATION_MODEL,
        contents=prompt,
    )
    return response.text.strip()


def generate_answer(query: str, results: list[dict]) -> str:
    """Generate an answer from retrieved results using Gemini Flash."""
    if not results:
        return DECLINE_RESPONSE

    context = format_context(results)
    prompt = GENERATION_PROMPT.format(
        decline=DECLINE_RESPONSE,
        context=context,
        query=query,
    )
    return _call_gemini(prompt)
