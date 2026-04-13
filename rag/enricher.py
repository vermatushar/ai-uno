"""LLM metadata enrichment via Gemini Flash."""

import json
from dataclasses import dataclass, field

from rag.retry import retry_on_rate_limit

from google import genai

from rag.config import GEMINI_API_KEY, GENERATION_MODEL
from rag.parser import ParsedEmail

ENRICHMENT_PROMPT = """\
You are an email metadata extraction assistant.

Analyze the following email and return a JSON object with these fields:
- "topic": a short string (1-5 words) describing the main topic
- "entities": a list of strings (people, organizations, products, places mentioned)
- "action_items": a list of strings describing tasks or action items requested
- "summary": a 1-2 sentence summary of the email
- "sentiment": one of "positive", "neutral", "negative"

Return ONLY valid JSON, no markdown, no explanation.

Email:
Subject: {subject}
From: {from_addr}
To: {to_addr}
Date: {date}

Body:
{body}
"""


@dataclass
class EnrichedMetadata:
    topic: str
    entities: list[str] = field(default_factory=list)
    action_items: list[str] = field(default_factory=list)
    summary: str = ""
    sentiment: str = "neutral"


_client = None


def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=GEMINI_API_KEY)
    return _client


@retry_on_rate_limit
def _call_gemini(prompt: str) -> str:
    """Call Gemini Flash and return the text response."""
    client = _get_client()
    response = client.models.generate_content(
        model=GENERATION_MODEL,
        contents=prompt,
    )
    return response.text


def enrich_email(email: ParsedEmail) -> EnrichedMetadata:
    """Enrich a single email with LLM-extracted metadata.

    Returns EnrichedMetadata. On malformed JSON falls back to topic="unknown".
    """
    prompt = ENRICHMENT_PROMPT.format(
        subject=email.subject,
        from_addr=email.from_addr,
        to_addr=email.to_addr,
        date=email.date,
        body=email.body,
    )
    raw = _call_gemini(prompt)

    try:
        # Strip markdown code fences if present
        text = raw.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            # Remove first and last fence lines
            lines = [l for l in lines if not l.strip().startswith("```")]
            text = "\n".join(lines)
        data = json.loads(text)
        return EnrichedMetadata(
            topic=data.get("topic", "unknown"),
            entities=data.get("entities", []),
            action_items=data.get("action_items", []),
            summary=data.get("summary", ""),
            sentiment=data.get("sentiment", "neutral"),
        )
    except (json.JSONDecodeError, AttributeError, TypeError):
        return EnrichedMetadata(topic="unknown")


def enrich_emails_batch(emails: list[ParsedEmail]) -> dict[str, EnrichedMetadata]:
    """Enrich a list of emails. Returns dict keyed by email_id."""
    return {email.email_id: enrich_email(email) for email in emails}
