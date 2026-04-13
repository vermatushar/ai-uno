"""Tests for rag/generator.py — mocks _call_gemini."""

from unittest.mock import patch

import pytest

from rag.config import DECLINE_RESPONSE
from rag.generator import format_context, generate_answer


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_result(
    chunk_id: str = "chunk-1",
    from_addr: str = "alice@example.com",
    to_addr: str = "bob@example.com",
    subject: str = "Project Update",
    date: str = "2024-03-15",
    parent_text: str = "The project deadline is March 31st.",
    chunk_text: str = "deadline is March 31st",
) -> dict:
    return {
        "chunk_id": chunk_id,
        "chunk_text": chunk_text,
        "parent_text": parent_text,
        "metadata": {
            "from": from_addr,
            "to": to_addr,
            "subject": subject,
            "date": date,
            "email_id": chunk_id,
        },
        "email_id": chunk_id,
        "distance": 0.1,
    }


# ---------------------------------------------------------------------------
# Tests for format_context
# ---------------------------------------------------------------------------

class TestFormatContext:
    def test_formats_with_email_header(self):
        result = _make_result(
            from_addr="alice@example.com",
            to_addr="bob@example.com",
            subject="Project Update",
            date="2024-03-15",
            parent_text="The project deadline is March 31st.",
        )
        context = format_context([result])
        assert "From: alice@example.com" in context
        assert "To: bob@example.com" in context
        assert "Subject: Project Update" in context
        assert "Date: 2024-03-15" in context
        assert "The project deadline is March 31st." in context

    def test_includes_email_numbering(self):
        results = [_make_result("chunk-1"), _make_result("chunk-2")]
        context = format_context(results)
        assert "[Email 1]" in context
        assert "[Email 2]" in context

    def test_separates_emails_with_dashes(self):
        results = [_make_result("chunk-1"), _make_result("chunk-2")]
        context = format_context(results)
        assert "---" in context

    def test_empty_results_returns_empty_string(self):
        context = format_context([])
        assert context == ""

    def test_single_result(self):
        result = _make_result(parent_text="Meeting scheduled for Friday.")
        context = format_context([result])
        assert "[Email 1]" in context
        assert "Meeting scheduled for Friday." in context

    def test_uses_parent_text_over_chunk_text(self):
        result = _make_result(
            parent_text="Full parent email body.",
            chunk_text="chunk only",
        )
        context = format_context([result])
        assert "Full parent email body." in context

    def test_fallback_to_chunk_text_when_no_parent(self):
        result = _make_result()
        result["parent_text"] = ""
        result["chunk_text"] = "Only chunk text available."
        context = format_context([result])
        assert "Only chunk text available." in context


# ---------------------------------------------------------------------------
# Tests for generate_answer
# ---------------------------------------------------------------------------

class TestGenerateAnswer:
    def test_empty_results_returns_decline_response(self):
        answer = generate_answer("What is the deadline?", [])
        assert answer == DECLINE_RESPONSE

    def test_returns_answer_string(self):
        results = [_make_result(parent_text="The deadline is March 31st.")]
        with patch("rag.generator._call_gemini", return_value="The deadline is March 31st."):
            answer = generate_answer("What is the deadline?", results)
        assert isinstance(answer, str)
        assert len(answer) > 0
        assert "March 31st" in answer

    def test_passes_context_to_prompt(self):
        results = [_make_result(
            from_addr="sender@test.com",
            parent_text="Budget approved for $10,000.",
        )]
        with patch("rag.generator._call_gemini", return_value="Budget is $10,000.") as mock_call:
            generate_answer("What is the budget?", results)
        prompt_used = mock_call.call_args[0][0]
        # Prompt must include context with email details
        assert "sender@test.com" in prompt_used or "Budget approved" in prompt_used

    def test_passes_query_to_prompt(self):
        results = [_make_result()]
        with patch("rag.generator._call_gemini", return_value="Some answer.") as mock_call:
            generate_answer("Who approved the budget?", results)
        prompt_used = mock_call.call_args[0][0]
        assert "Who approved the budget?" in prompt_used

    def test_calls_gemini_with_non_empty_results(self):
        results = [_make_result()]
        with patch("rag.generator._call_gemini", return_value="Answer text.") as mock_call:
            answer = generate_answer("Some query?", results)
        mock_call.assert_called_once()
        assert answer == "Answer text."

    def test_multiple_results_all_included_in_context(self):
        results = [
            _make_result("chunk-1", from_addr="alice@a.com", parent_text="Alice's message."),
            _make_result("chunk-2", from_addr="bob@b.com", parent_text="Bob's reply."),
        ]
        with patch("rag.generator._call_gemini", return_value="Composite answer.") as mock_call:
            generate_answer("What did they say?", results)
        prompt_used = mock_call.call_args[0][0]
        assert "alice@a.com" in prompt_used or "Alice's message" in prompt_used
        assert "bob@b.com" in prompt_used or "Bob's reply" in prompt_used
