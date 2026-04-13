"""Tests for RAG pipeline orchestrator."""

import os
import shutil
import tempfile

import pytest
from unittest.mock import patch, MagicMock

from rag.pipeline import RAGPipeline


class TestRAGPipelineIngest:
    @patch("rag.pipeline.embed_texts")
    @patch("rag.pipeline.enrich_emails_batch")
    @patch("rag.pipeline.load_emails")
    def test_ingest_calls_all_stages(self, mock_load, mock_enrich, mock_embed):
        from rag.parser import ParsedEmail
        from rag.enricher import EnrichedMetadata

        mock_load.return_value = [ParsedEmail(
            email_id="email_001", from_addr="a@b.com", to_addr="c@d.com",
            subject="Test", date="2024-01-01",
            body="This is a test email with enough words to not be a stub for processing.",
            is_malformed=False, is_stub=False, parse_method="standard",
        )]
        mock_enrich.return_value = {
            "email_001": EnrichedMetadata(
                topic="general", entities=[], action_items=[],
                summary="Test email.", sentiment="neutral",
            )
        }
        mock_embed.return_value = [[0.1] * 768]

        chroma_dir = "test_pipe_chroma"
        try:
            pipeline = RAGPipeline(chroma_dir=chroma_dir)
            pipeline.ingest("fake_emails_dir")

            mock_load.assert_called_once()
            mock_enrich.assert_called_once()
            mock_embed.assert_called_once()
        finally:
            if os.path.exists(chroma_dir):
                shutil.rmtree(chroma_dir)


class TestRAGPipelineQuery:
    @patch("rag.pipeline.check_grounding")
    @patch("rag.pipeline.generate_answer")
    @patch("rag.pipeline.retrieve")
    def test_query_returns_result(self, mock_retrieve, mock_generate, mock_ground):
        mock_retrieve.return_value = [
            {"chunk_id": "c1", "email_id": "e1", "parent_text": "text", "chunk_text": "text", "metadata": {}}
        ]
        mock_generate.return_value = "The answer is X."
        mock_ground.return_value = "The answer is X."  # Returns string, NOT dict

        chroma_dir = "test_q_chroma"
        try:
            pipeline = RAGPipeline(chroma_dir=chroma_dir)
            result = pipeline.query("What is X?")

            assert result["answer"] == "The answer is X."
            assert result["grounding_accepted"] is True
            assert len(result["retrieved"]) == 1
        finally:
            if os.path.exists(chroma_dir):
                shutil.rmtree(chroma_dir)

    @patch("rag.pipeline.check_grounding")
    @patch("rag.pipeline.generate_answer")
    @patch("rag.pipeline.retrieve")
    def test_query_grounding_rejected(self, mock_retrieve, mock_generate, mock_ground):
        """When grounding changes the answer, grounding_accepted should be False."""
        mock_retrieve.return_value = [
            {"chunk_id": "c1", "email_id": "e1", "parent_text": "text", "chunk_text": "text", "metadata": {}}
        ]
        mock_generate.return_value = "The answer is X."
        mock_ground.return_value = "I cannot find this information in the available emails."

        chroma_dir = "test_q_reject_chroma"
        try:
            pipeline = RAGPipeline(chroma_dir=chroma_dir)
            result = pipeline.query("What is X?")

            assert result["answer"] == "I cannot find this information in the available emails."
            assert result["grounding_accepted"] is False
            assert result["raw_answer"] == "The answer is X."
        finally:
            if os.path.exists(chroma_dir):
                shutil.rmtree(chroma_dir)


@pytest.fixture
def sample_emails_dir():
    """Create a temp directory with sample email files."""
    tmpdir = tempfile.mkdtemp()
    emails = [
        ("email_001.txt", """From: alice@corp.com
To: bob@corp.com
Subject: Q3 Budget Approval
Date: 2024-09-01

Hi Bob,

The Q3 budget of $150,000 has been approved. Please proceed with the allocations
for the marketing and engineering departments as discussed in our last meeting.

Best regards,
Alice"""),
        ("email_002.txt", """From: charlie@corp.com
To: team@corp.com
Subject: Server Migration Update
Date: 2024-09-02

Team,

The server migration to AWS is scheduled for October 15th. All services will
experience a 2-hour downtime window from 2am to 4am EST. Please ensure your
applications have proper health checks configured.

Thanks,
Charlie"""),
        ("email_003.txt", """From: dave@corp.com
To: eve@corp.com
Subject: Client Meeting Notes
Date: 2024-09-03

Hi Eve,

Following our meeting with Acme Corp today, they've agreed to extend the contract
through Q4 2024. The new terms include a 15% discount on volume orders above
10,000 units. Frank from legal will send the updated contract by Friday.

Regards,
Dave"""),
    ]
    for fname, content in emails:
        with open(os.path.join(tmpdir, fname), "w") as f:
            f.write(content)
    yield tmpdir
    shutil.rmtree(tmpdir)


class TestFullRoundTrip:
    """Integration test — requires GEMINI_API_KEY set in environment."""

    @pytest.mark.skipif(
        not os.environ.get("GEMINI_API_KEY"),
        reason="GEMINI_API_KEY not set"
    )
    def test_ingest_and_query(self, sample_emails_dir):
        chroma_dir = tempfile.mkdtemp()
        try:
            pipeline = RAGPipeline(chroma_dir=chroma_dir)

            # Ingest
            result = pipeline.ingest(sample_emails_dir)
            assert result["emails_parsed"] == 3
            assert result["chunks_created"] >= 3

            # Query
            result = pipeline.query("What was the Q3 budget amount?")
            assert "answer" in result
            assert len(result["retrieved"]) > 0
            assert "email_001" in result["retrieved_email_ids"]
        finally:
            shutil.rmtree(chroma_dir)
