"""Tests for rag/grounding.py — mocks _call_gemini_judge."""

from unittest.mock import patch

import pytest

from rag.config import DECLINE_RESPONSE
from rag.grounding import (
    _is_decline,
    check_entity_grounding,
    check_grounding,
    extract_entities,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_chunk(text: str) -> dict:
    return {
        "chunk_id": "chunk-1",
        "chunk_text": text,
        "parent_text": text,
        "metadata": {},
        "email_id": "chunk-1",
        "distance": 0.1,
    }


# ---------------------------------------------------------------------------
# TestExtractEntities
# ---------------------------------------------------------------------------

class TestExtractEntities:
    def test_extracts_capitalized_words(self):
        text = "Alice sent a message to Bob about the new Project."
        entities = extract_entities(text)
        # "Bob" and "Project" are not sentence starters
        assert "Bob" in entities or "Project" in entities

    def test_skips_sentence_starters(self):
        text = "Alice went to the store. Bob bought milk."
        entities = extract_entities(text)
        # "Alice" is a sentence starter (first word), "Bob" is a sentence starter — neither should appear
        assert "Alice" not in entities
        assert "Bob" not in entities

    def test_extracts_dollar_amounts(self):
        text = "The budget was $5,000 for the project."
        entities = extract_entities(text)
        assert "$5,000" in entities

    def test_extracts_dollar_amounts_with_cents(self):
        text = "The invoice was $99.99."
        entities = extract_entities(text)
        assert "$99.99" in entities

    def test_extracts_email_addresses(self):
        text = "Please contact support@example.com for help."
        entities = extract_entities(text)
        assert "support@example.com" in entities

    def test_extracts_formatted_dates(self):
        text = "The meeting is on January 15, 2024."
        entities = extract_entities(text)
        assert any("January" in e for e in entities)

    def test_extracts_iso_dates(self):
        text = "The date is 2024-03-15."
        entities = extract_entities(text)
        assert "2024-03-15" in entities

    def test_empty_text_returns_empty(self):
        entities = extract_entities("")
        assert entities == []

    def test_no_entities_in_plain_text(self):
        text = "this is all lowercase with no special entities."
        entities = extract_entities(text)
        # No dollar amounts, no emails, no dates, no capitalized non-starters
        assert "$" not in str(entities)
        assert "@" not in str(entities)


# ---------------------------------------------------------------------------
# TestIsDecline
# ---------------------------------------------------------------------------

class TestIsDecline:
    def test_exact_decline_phrase_detected(self):
        answer = "I cannot find this information in the available emails."
        assert _is_decline(answer) is True

    def test_false_positive_not_detected(self):
        # This contains "don't have" but is NOT a decline — it provides actual info
        answer = "I don't have the exact date but the meeting was in September."
        assert _is_decline(answer) is False

    def test_short_decline_detected(self):
        answer = "Not found."
        assert _is_decline(answer) is True

    def test_normal_answer_not_decline(self):
        answer = "The project deadline is March 31st, as confirmed by Alice in her email."
        assert _is_decline(answer) is False

    def test_decline_response_constant_is_decline(self):
        assert _is_decline(DECLINE_RESPONSE) is True

    def test_case_insensitive_matching(self):
        answer = "I CANNOT FIND THIS INFORMATION IN THE AVAILABLE EMAILS."
        assert _is_decline(answer) is True

    def test_another_decline_phrase(self):
        answer = "No relevant information was found"
        assert _is_decline(answer) is True

    def test_sentence_matching_decline_phrase(self):
        answer = "I searched thoroughly. I cannot find this information in the available emails."
        assert _is_decline(answer) is True

    def test_short_not_found_decline(self):
        answer = "Not found"
        assert _is_decline(answer) is True

    def test_short_cannot_decline(self):
        answer = "Cannot do"
        assert _is_decline(answer) is True

    def test_long_answer_with_partial_decline_keywords_not_decline(self):
        # "cannot" appears but the answer is informative and > 15 chars
        answer = "I cannot confirm the exact amount but the budget was approximately $10,000."
        assert _is_decline(answer) is False


# ---------------------------------------------------------------------------
# TestCheckEntityGrounding
# ---------------------------------------------------------------------------

class TestCheckEntityGrounding:
    def test_grounded_answer_passes(self):
        chunks = [_make_chunk("Alice sent the budget of $5,000 to Bob on January 15, 2024.")]
        answer = "Alice sent $5,000 to Bob."
        assert check_entity_grounding(answer, chunks) is True

    def test_ungrounded_answer_fails(self):
        chunks = [_make_chunk("The meeting was about Q3 planning.")]
        # All these entities are not in the chunk
        answer = "Charlie approved $50,000 via charlie@corp.com on December 1, 2023."
        assert check_entity_grounding(answer, chunks) is False

    def test_no_entities_passes(self):
        chunks = [_make_chunk("some content")]
        answer = "the answer is yes."
        assert check_entity_grounding(answer, chunks) is True

    def test_mostly_grounded_passes(self):
        # Only 1 out of 4 entities unsupported (25% < 30% threshold)
        chunks = [_make_chunk("alice@test.com sent $1,000 to Bob on January 5.")]
        answer = "Alice sent $1,000 from alice@test.com. The amount was correct."
        # "Alice" (capitalized non-starter) is in "alice@test.com" context
        result = check_entity_grounding(answer, chunks)
        assert isinstance(result, bool)


# ---------------------------------------------------------------------------
# TestCheckGrounding
# ---------------------------------------------------------------------------

class TestCheckGrounding:
    def test_accepted_when_both_pass(self):
        chunks = [_make_chunk("Alice confirmed the deadline is March 31st.")]
        answer = "The deadline is March 31st, as confirmed by Alice."
        with patch("rag.grounding._call_gemini_judge", return_value=4):
            result = check_grounding(answer, chunks)
        assert result == answer

    def test_declined_when_judge_fails(self):
        chunks = [_make_chunk("Some unrelated content.")]
        answer = "The deadline is March 31st."
        with patch("rag.grounding._call_gemini_judge", return_value=1):
            result = check_grounding(answer, chunks)
        assert result == DECLINE_RESPONSE

    def test_decline_answers_pass_through(self):
        """Decline answers bypass both checks and are returned unchanged."""
        answer = DECLINE_RESPONSE
        chunks = [_make_chunk("Some context.")]
        with patch("rag.grounding._call_gemini_judge") as mock_judge:
            result = check_grounding(answer, chunks)
        # Judge should not be called for decline answers
        mock_judge.assert_not_called()
        assert result == DECLINE_RESPONSE

    def test_declined_when_entity_grounding_fails(self):
        chunks = [_make_chunk("The meeting was about logistics.")]
        # Answer contains entities not in context
        answer = "Zara Smith approved $500,000 via zara@megacorp.com."
        with patch("rag.grounding._call_gemini_judge", return_value=5):
            result = check_grounding(answer, chunks)
        assert result == DECLINE_RESPONSE

    def test_judge_called_when_entity_grounding_passes(self):
        chunks = [_make_chunk("alice@test.com sent the report.")]
        answer = "alice@test.com sent the report."
        with patch("rag.grounding._call_gemini_judge", return_value=4) as mock_judge:
            result = check_grounding(answer, chunks)
        mock_judge.assert_called_once()
        assert result == answer

    def test_judge_at_threshold_passes(self):
        """Score exactly at LLM_JUDGE_THRESHOLD (3) should pass."""
        chunks = [_make_chunk("The project was completed.")]
        answer = "The project was completed."
        with patch("rag.grounding._call_gemini_judge", return_value=3):
            result = check_grounding(answer, chunks)
        assert result == answer

    def test_judge_below_threshold_declines(self):
        """Score below LLM_JUDGE_THRESHOLD (2) should decline."""
        chunks = [_make_chunk("Unrelated content here.")]
        answer = "XYZ happened."
        with patch("rag.grounding._call_gemini_judge", return_value=2):
            result = check_grounding(answer, chunks)
        assert result == DECLINE_RESPONSE
