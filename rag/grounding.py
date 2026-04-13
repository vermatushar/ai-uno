"""Grounding gate: entity check + LLM judge."""

import re

from rag.config import (
    DECLINE_KEYWORDS_SHORT,
    DECLINE_PHRASES,
    DECLINE_RESPONSE,
    ENTITY_UNSUPPORTED_THRESHOLD,
    LLM_JUDGE_THRESHOLD,
)
from rag.llm import call_llm

JUDGE_PROMPT = """Rate on a scale of 1 to 5 how well the answer is supported by the provided context.

1 = Answer contradicts or ignores the context entirely
2 = Answer has significant unsupported claims
3 = Answer is mostly supported with minor gaps
4 = Answer is well supported by the context
5 = Answer is fully and directly supported by the context

Context:
{context}

Answer: {answer}

Respond with a single integer between 1 and 5. Do not include any other text."""


def extract_entities(text: str) -> list[str]:
    """Extract named entities: capitalized words (skip sentence starters), dollar amounts, emails, dates."""
    entities = []

    # Dollar amounts: $1,000 or $5.99 etc.
    dollar_amounts = re.findall(r'\$[\d,]+(?:\.\d+)?', text)
    entities.extend(dollar_amounts)

    # Email addresses
    email_addresses = re.findall(r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}', text)
    entities.extend(email_addresses)

    # Dates: patterns like "January 5, 2023" or "2023-01-05" or "01/05/2023"
    date_patterns = re.findall(
        r'\b(?:January|February|March|April|May|June|July|August|September|October|November|December)'
        r'\s+\d{1,2}(?:,\s*\d{4})?\b'
        r'|\b\d{4}-\d{2}-\d{2}\b'
        r'|\b\d{1,2}/\d{1,2}/\d{2,4}\b',
        text,
    )
    entities.extend(date_patterns)

    # Capitalized words — skip sentence starters (first word after . ! ?)
    # Split into tokens and track which positions are sentence starters
    sentences = re.split(r'(?<=[.!?])\s+', text)
    non_sentence_starters: list[str] = []
    for sentence in sentences:
        words = sentence.split()
        # Skip the first word of each sentence (sentence starter)
        for word in words[1:]:
            # Strip punctuation from word
            clean = re.sub(r'[^a-zA-Z]', '', word)
            if clean and clean[0].isupper() and len(clean) > 1:
                non_sentence_starters.append(clean)

    entities.extend(non_sentence_starters)
    return entities


def _is_decline(answer: str) -> bool:
    """
    Full-phrase matching decline detection — avoids false positives.

    An answer is a decline if:
    1. The entire normalized answer matches a DECLINE_PHRASES entry (after stripping quotes)
    2. The first paragraph/line of the answer matches a DECLINE_PHRASES entry
    3. A complete sentence in the answer matches a DECLINE_PHRASES entry
    4. The answer is short (< 15 chars) and contains a DECLINE_KEYWORDS_SHORT keyword
    """
    # Strip surrounding quotation marks and whitespace
    stripped = answer.strip().strip('"\'').strip()
    normalized = stripped.lower()

    # Rule 1: entire answer (after stripping quotes) matches a decline phrase
    # Also check with trailing punctuation removed
    for variant in [normalized, normalized.rstrip('.!?')]:
        if variant in DECLINE_PHRASES or variant + '.' in DECLINE_PHRASES:
            return True

    # Rule 2: first paragraph matches a decline phrase
    # (catches "I cannot find...\n\nThe email mentions..." patterns)
    paragraphs = [p.strip().strip('"\'').strip() for p in normalized.split('\n\n') if p.strip()]
    if paragraphs:
        first_para = paragraphs[0].rstrip('.!?').strip()
        if first_para in DECLINE_PHRASES or first_para + '.' in DECLINE_PHRASES:
            return True

    # Rule 3: a complete sentence in the answer matches a decline phrase
    sentences = re.split(r'(?<=[.!?])\s+', normalized)
    for sentence in sentences:
        sentence = sentence.strip().strip('"\'').strip().rstrip('.!?').strip()
        sentence_with_period = sentence + '.'
        if sentence in DECLINE_PHRASES or sentence_with_period in DECLINE_PHRASES:
            return True

    # Rule 4: short answer (< 15 chars) with decline keyword
    if len(stripped) < 15:
        lower = stripped.lower()
        for keyword in DECLINE_KEYWORDS_SHORT:
            if keyword in lower:
                return True

    return False


def check_entity_grounding(answer: str, chunks: list[dict]) -> bool:
    """
    Check if entities in the answer are grounded in the retrieved chunks.
    Returns True if grounded (passes), False if too many unsupported entities.
    """
    entities = extract_entities(answer)
    if not entities:
        return True  # No entities to check — pass through

    # Build a combined corpus from chunk text
    all_text = " ".join(
        (r.get("parent_text") or r.get("chunk_text", "")) for r in chunks
    ).lower()

    unsupported = 0
    for entity in entities:
        if entity.lower() not in all_text:
            unsupported += 1

    ratio = unsupported / len(entities)
    return ratio <= ENTITY_UNSUPPORTED_THRESHOLD


def _call_llm_judge(prompt: str) -> int:
    """Call LLM as a judge, extracting a 1-5 score."""
    raw = call_llm(prompt, max_tokens=16)
    match = re.search(r'[1-5]', raw)
    if match:
        return int(match.group())
    return 1  # Default to lowest score if parsing fails


def check_grounding(answer: str, chunks: list[dict]) -> str:
    """
    Dual grounding gate: entity check + LLM judge.

    - If answer is already a decline → pass through unchanged
    - Check 1: entity grounding (>30% unsupported entities → decline)
    - Check 2: LLM judge (score < 3 → decline)
    - Either fails → replace with DECLINE_RESPONSE
    """
    # Pass through decline answers
    if _is_decline(answer):
        return answer

    # Check 1: entity grounding
    if not check_entity_grounding(answer, chunks):
        return DECLINE_RESPONSE

    # Build context for LLM judge
    context = "\n---\n".join(
        (r.get("parent_text") or r.get("chunk_text", "")) for r in chunks
    )
    prompt = JUDGE_PROMPT.format(context=context, answer=answer)
    score = _call_llm_judge(prompt)

    # Check 2: LLM judge score
    if score < LLM_JUDGE_THRESHOLD:
        return DECLINE_RESPONSE

    return answer
