"""Tests for rag/retriever.py — mocks _call_gemini and avoids real API/FlashRank calls."""

from unittest.mock import MagicMock, patch

import pytest

from rag.retriever import (
    deduplicate_results,
    expand_query,
    generate_hyde_document,
    rerank,
    retrieve,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_result(chunk_id: str, distance: float = 0.2, chunk_text: str = "some text") -> dict:
    return {
        "chunk_id": chunk_id,
        "chunk_text": chunk_text,
        "parent_text": f"parent of {chunk_id}",
        "metadata": {"email_id": chunk_id, "from": "a@b.com", "to": "c@d.com", "subject": "Re: test", "date": "2024-01-01"},
        "email_id": chunk_id,
        "distance": distance,
    }


# ---------------------------------------------------------------------------
# TestGenerateHydeDocument
# ---------------------------------------------------------------------------

class TestGenerateHydeDocument:
    def test_returns_string(self):
        with patch("rag.retriever._call_gemini", return_value="Hypothetical email body text.") as mock_call:
            result = generate_hyde_document("What is the project deadline?")
        assert isinstance(result, str)
        assert len(result) > 0
        mock_call.assert_called_once()

    def test_passes_query_in_prompt(self):
        with patch("rag.retriever._call_gemini", return_value="Some email body.") as mock_call:
            generate_hyde_document("Who sent the budget report?")
        call_args = mock_call.call_args[0][0]
        assert "Who sent the budget report?" in call_args

    def test_uses_hyde_prompt_template(self):
        with patch("rag.retriever._call_gemini", return_value="Response") as mock_call:
            generate_hyde_document("test query")
        call_args = mock_call.call_args[0][0]
        # HYDE_PROMPT should mention "hypothetical email"
        assert "hypothetical" in call_args.lower() or "email" in call_args.lower()


# ---------------------------------------------------------------------------
# TestExpandQuery
# ---------------------------------------------------------------------------

class TestExpandQuery:
    def test_returns_list(self):
        with patch("rag.retriever._call_gemini", return_value="Reformulation one\nReformulation two\nReformulation three"):
            result = expand_query("What is the deadline?")
        assert isinstance(result, list)

    def test_includes_original(self):
        original = "What is the project budget?"
        with patch("rag.retriever._call_gemini", return_value="Alt question one\nAlt question two"):
            result = expand_query(original)
        assert result[0] == original

    def test_includes_expansions(self):
        with patch("rag.retriever._call_gemini", return_value="Alt one\nAlt two\nAlt three"):
            result = expand_query("Some query")
        assert len(result) >= 2  # original + at least one expansion

    def test_empty_gemini_response_returns_original_only(self):
        with patch("rag.retriever._call_gemini", return_value=""):
            result = expand_query("My query")
        assert result == ["My query"]


# ---------------------------------------------------------------------------
# TestDeduplicateResults
# ---------------------------------------------------------------------------

class TestDeduplicateResults:
    def test_deduplicates_by_chunk_id(self):
        results = [
            _make_result("chunk-1", distance=0.3),
            _make_result("chunk-1", distance=0.1),  # lower distance — should win
            _make_result("chunk-2", distance=0.2),
        ]
        deduped = deduplicate_results(results)
        ids = [r["chunk_id"] for r in deduped]
        assert ids.count("chunk-1") == 1
        assert ids.count("chunk-2") == 1

    def test_keeps_lowest_distance(self):
        results = [
            _make_result("chunk-1", distance=0.5),
            _make_result("chunk-1", distance=0.1),
        ]
        deduped = deduplicate_results(results)
        assert len(deduped) == 1
        assert deduped[0]["distance"] == 0.1

    def test_handles_empty_input(self):
        assert deduplicate_results([]) == []

    def test_no_duplicates_unchanged(self):
        results = [
            _make_result("chunk-1", distance=0.1),
            _make_result("chunk-2", distance=0.2),
            _make_result("chunk-3", distance=0.3),
        ]
        deduped = deduplicate_results(results)
        assert len(deduped) == 3

    def test_single_result(self):
        results = [_make_result("chunk-1", distance=0.4)]
        deduped = deduplicate_results(results)
        assert len(deduped) == 1
        assert deduped[0]["chunk_id"] == "chunk-1"


# ---------------------------------------------------------------------------
# TestRerank
# ---------------------------------------------------------------------------

class TestRerank:
    def test_returns_top_k_results(self):
        results = [_make_result(f"chunk-{i}", distance=float(i) * 0.1) for i in range(10)]
        mock_ranker = MagicMock()
        # FlashRank returns list of dicts with "id" key
        mock_ranker.rerank.return_value = [{"id": i, "score": 10 - i} for i in range(5)]
        with patch("rag.retriever._get_ranker", return_value=mock_ranker):
            reranked = rerank("test query", results, top_k=5)
        assert len(reranked) == 5

    def test_returns_empty_for_empty_input(self):
        assert rerank("query", [], top_k=5) == []

    def test_preserves_result_dicts(self):
        results = [_make_result(f"chunk-{i}") for i in range(3)]
        mock_ranker = MagicMock()
        mock_ranker.rerank.return_value = [{"id": 0, "score": 1.0}, {"id": 2, "score": 0.5}]
        with patch("rag.retriever._get_ranker", return_value=mock_ranker):
            reranked = rerank("test query", results, top_k=2)
        assert reranked[0]["chunk_id"] == "chunk-0"
        assert reranked[1]["chunk_id"] == "chunk-2"


# ---------------------------------------------------------------------------
# TestRetrieve (integration of the full pipeline)
# ---------------------------------------------------------------------------

class TestRetrieve:
    def _make_store(self, results_per_query=5):
        store = MagicMock()
        store.query.return_value = [
            _make_result(f"chunk-{i}", distance=float(i) * 0.1)
            for i in range(results_per_query)
        ]
        return store

    def test_returns_list(self):
        store = self._make_store(results_per_query=5)
        mock_ranker = MagicMock()
        mock_ranker.rerank.return_value = [{"id": i, "score": 5 - i} for i in range(5)]
        with patch("rag.retriever._call_gemini", return_value="Hypothetical doc"), \
             patch("rag.retriever.embed_texts", return_value=[[0.1] * 768]), \
             patch("rag.retriever.embed_query", return_value=[0.2] * 768), \
             patch("rag.retriever._get_ranker", return_value=mock_ranker):
            results = retrieve("test query", store)
        assert isinstance(results, list)

    def test_calls_store_with_hyde_and_original(self):
        store = self._make_store(results_per_query=5)
        mock_ranker = MagicMock()
        mock_ranker.rerank.return_value = [{"id": i, "score": 5 - i} for i in range(5)]
        with patch("rag.retriever._call_gemini", return_value="Hypothetical doc"), \
             patch("rag.retriever.embed_texts", return_value=[[0.1] * 768]), \
             patch("rag.retriever.embed_query", return_value=[0.2] * 768), \
             patch("rag.retriever._get_ranker", return_value=mock_ranker):
            retrieve("test query", store)
        # Should be called at least twice (HyDE + original query)
        assert store.query.call_count >= 2

    def test_triggers_multi_query_when_few_results(self):
        """When HyDE + original returns fewer than MULTI_QUERY_FALLBACK_THRESHOLD unique results."""
        store = MagicMock()
        # Only 1 unique result returned each query (same chunk_id)
        store.query.return_value = [_make_result("chunk-only", distance=0.1)]
        mock_ranker = MagicMock()
        mock_ranker.rerank.return_value = [{"id": 0, "score": 1.0}]
        with patch("rag.retriever._call_gemini", return_value="Hypothetical doc\nExpansion 1\nExpansion 2\nExpansion 3"), \
             patch("rag.retriever.embed_texts", return_value=[[0.1] * 768]), \
             patch("rag.retriever.embed_query", return_value=[0.2] * 768), \
             patch("rag.retriever._get_ranker", return_value=mock_ranker):
            retrieve("test query", store)
        # Should call store.query more than twice (fallback triggered)
        assert store.query.call_count > 2

    def test_no_multi_query_when_enough_results(self):
        """When HyDE + original returns >= MULTI_QUERY_FALLBACK_THRESHOLD unique results, no fallback."""
        store = MagicMock()
        # Return 5 unique results each time
        store.query.side_effect = [
            [_make_result(f"chunk-{i}", distance=0.1) for i in range(5)],
            [_make_result(f"chunk-{i+5}", distance=0.1) for i in range(5)],
        ]
        mock_ranker = MagicMock()
        mock_ranker.rerank.return_value = [{"id": i, "score": 10 - i} for i in range(5)]
        with patch("rag.retriever._call_gemini", return_value="Hypothetical doc"), \
             patch("rag.retriever.embed_texts", return_value=[[0.1] * 768]), \
             patch("rag.retriever.embed_query", return_value=[0.2] * 768), \
             patch("rag.retriever._get_ranker", return_value=mock_ranker):
            retrieve("test query", store)
        # Should only call store.query twice (HyDE + original, no fallback)
        assert store.query.call_count == 2
