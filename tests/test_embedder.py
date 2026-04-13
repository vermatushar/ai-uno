"""Tests for rag.embedder — Gemini Embedding 001 wrapper."""

from unittest.mock import MagicMock, patch

import pytest

from rag.embedder import embed_texts, embed_query


def _make_mock_embedding(dim: int = 768) -> MagicMock:
    """Return a mock embedding object with a .values list."""
    emb = MagicMock()
    emb.values = [0.1] * dim
    return emb


def _make_mock_client(embeddings: list) -> MagicMock:
    """Build a mock genai client whose embed_content returns the given embeddings."""
    mock_result = MagicMock()
    mock_result.embeddings = embeddings
    mock_client = MagicMock()
    mock_client.models.embed_content.return_value = mock_result
    return mock_client


class TestEmbedTexts:
    def test_returns_list_of_arrays(self):
        texts = ["Hello world", "Goodbye world"]
        mock_embeddings = [_make_mock_embedding() for _ in texts]
        mock_client = _make_mock_client(mock_embeddings)

        with patch("rag.embedder._get_client", return_value=mock_client):
            result = embed_texts(texts)

        assert isinstance(result, list)
        assert len(result) == 2
        assert len(result[0]) == 768

    def test_uses_retrieval_document_task_type(self):
        from google.genai import types
        texts = ["sample text"]
        mock_embeddings = [_make_mock_embedding()]
        mock_client = _make_mock_client(mock_embeddings)

        with patch("rag.embedder._get_client", return_value=mock_client):
            embed_texts(texts, task_type="RETRIEVAL_DOCUMENT")

        call_kwargs = mock_client.models.embed_content.call_args
        config_arg = call_kwargs.kwargs.get("config") or call_kwargs.args[2] if len(call_kwargs.args) > 2 else call_kwargs.kwargs.get("config")
        assert config_arg is not None
        assert config_arg.task_type == "RETRIEVAL_DOCUMENT"

    def test_batches_large_input(self):
        """Verify batching: 25 texts with batch_size=20 triggers 2 API calls."""
        texts = [f"text {i}" for i in range(25)]
        # First batch: 20 embeddings, second batch: 5 embeddings
        batch1 = [_make_mock_embedding() for _ in range(20)]
        batch2 = [_make_mock_embedding() for _ in range(5)]

        mock_result1 = MagicMock()
        mock_result1.embeddings = batch1
        mock_result2 = MagicMock()
        mock_result2.embeddings = batch2

        mock_client = MagicMock()
        mock_client.models.embed_content.side_effect = [mock_result1, mock_result2]

        with patch("rag.embedder._get_client", return_value=mock_client):
            result = embed_texts(texts, batch_size=20)

        assert mock_client.models.embed_content.call_count == 2
        assert len(result) == 25

    def test_empty_texts_returns_empty_list(self):
        mock_client = MagicMock()
        with patch("rag.embedder._get_client", return_value=mock_client):
            result = embed_texts([])
        assert result == []
        mock_client.models.embed_content.assert_not_called()


class TestEmbedQuery:
    def test_embed_query_uses_retrieval_query_task_type(self):
        mock_embeddings = [_make_mock_embedding()]
        mock_client = _make_mock_client(mock_embeddings)

        with patch("rag.embedder._get_client", return_value=mock_client):
            result = embed_query("What is the status of the project?")

        call_kwargs = mock_client.models.embed_content.call_args
        config_arg = call_kwargs.kwargs.get("config")
        assert config_arg is not None
        assert config_arg.task_type == "RETRIEVAL_QUERY"

    def test_returns_single_embedding_vector(self):
        mock_embeddings = [_make_mock_embedding(768)]
        mock_client = _make_mock_client(mock_embeddings)

        with patch("rag.embedder._get_client", return_value=mock_client):
            result = embed_query("test query")

        assert isinstance(result, list)
        assert len(result) == 768
