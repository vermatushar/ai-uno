"""Tests for rag.enricher — LLM metadata enrichment via Gemini Flash."""

import json
from unittest.mock import patch

import pytest

from rag.enricher import EnrichedMetadata, enrich_email, enrich_emails_batch
from rag.parser import ParsedEmail


def _make_email(email_id: str = "test_001") -> ParsedEmail:
    return ParsedEmail(
        email_id=email_id,
        from_addr="alice@example.com",
        to_addr="bob@example.com",
        subject="Project Update",
        date="Mon, 01 Jan 2024 10:00:00 +0000",
        body="Hi Bob, please review the Q4 report and send feedback by Friday. Thanks, Alice",
        is_malformed=False,
        is_stub=False,
        parse_method="standard",
    )


VALID_JSON_RESPONSE = json.dumps({
    "topic": "project update",
    "entities": ["Alice", "Bob", "Q4 report"],
    "action_items": ["review the Q4 report", "send feedback by Friday"],
    "summary": "Alice requests Bob review the Q4 report and provide feedback by Friday.",
    "sentiment": "positive",
})


class TestEnrichEmail:
    def test_returns_enriched_metadata(self):
        email = _make_email()
        with patch("rag.enricher._call_gemini", return_value=VALID_JSON_RESPONSE):
            result = enrich_email(email)
        assert isinstance(result, EnrichedMetadata)
        assert result.topic == "project update"
        assert "Alice" in result.entities
        assert "Bob" in result.entities
        assert len(result.action_items) == 2
        assert result.sentiment == "positive"

    def test_handles_malformed_json(self):
        email = _make_email()
        with patch("rag.enricher._call_gemini", return_value="this is not json {{{}"):
            result = enrich_email(email)
        assert isinstance(result, EnrichedMetadata)
        assert result.topic == "unknown"

    def test_summary_field_populated(self):
        email = _make_email()
        with patch("rag.enricher._call_gemini", return_value=VALID_JSON_RESPONSE):
            result = enrich_email(email)
        assert result.summary
        assert len(result.summary) > 0

    def test_handles_empty_json_object(self):
        """Empty JSON dict should return defaults without crashing."""
        email = _make_email()
        with patch("rag.enricher._call_gemini", return_value="{}"):
            result = enrich_email(email)
        assert isinstance(result, EnrichedMetadata)
        assert result.topic == "unknown"
        assert result.entities == []
        assert result.action_items == []

    def test_handles_markdown_wrapped_json(self):
        """LLM sometimes wraps JSON in markdown code fences."""
        email = _make_email()
        wrapped = f"```json\n{VALID_JSON_RESPONSE}\n```"
        with patch("rag.enricher._call_gemini", return_value=wrapped):
            result = enrich_email(email)
        assert result.topic == "project update"


class TestEnrichEmailsBatch:
    def test_returns_dict_keyed_by_email_id(self):
        emails = [_make_email("email_001"), _make_email("email_002")]
        with patch("rag.enricher._call_gemini", return_value=VALID_JSON_RESPONSE):
            result = enrich_emails_batch(emails)
        assert set(result.keys()) == {"email_001", "email_002"}

    def test_each_value_is_enriched_metadata(self):
        emails = [_make_email("email_001")]
        with patch("rag.enricher._call_gemini", return_value=VALID_JSON_RESPONSE):
            result = enrich_emails_batch(emails)
        assert isinstance(result["email_001"], EnrichedMetadata)

    def test_empty_list_returns_empty_dict(self):
        result = enrich_emails_batch([])
        assert result == {}
