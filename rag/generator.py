"""Generator: prompt templates and LLM answer generation."""

from rag.config import DECLINE_RESPONSE
from rag.llm import call_llm

GENERATION_PROMPT = """You are an email assistant. Answer the user's question using ONLY the email context provided below.

RULES:
1. Answer strictly from the provided email context — do not use outside knowledge.
2. If the SPECIFIC information asked for is not explicitly stated in the context, respond with EXACTLY this text (no quotes, no explanation, nothing else):
{decline}
3. Do NOT say "the email does not specify..." or "no specific details..." — if the exact answer is not in the context, use the decline response above.
4. Do NOT add qualifications, explanations, or parenthetical notes after a decline response.
5. Cite relevant email details (sender, recipient, subject, date) when appropriate.
6. Keep your answer concise: 1-3 sentences.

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


def generate_answer(query: str, results: list[dict]) -> str:
    """Generate an answer from retrieved results."""
    if not results:
        return DECLINE_RESPONSE

    context = format_context(results)
    prompt = GENERATION_PROMPT.format(
        decline=DECLINE_RESPONSE,
        context=context,
        query=query,
    )
    return call_llm(prompt)
