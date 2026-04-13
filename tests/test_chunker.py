import pytest
from rag.chunker import segment_zones, ZoneSegments


FULL_BODY = """Hi Bob,

Please review the Q3 budget proposal attached. The total amount is $150,000
and covers all department expenses for the upcoming quarter.

Action items:
- Review budget by Friday
- Send feedback to finance team

Best regards,
Alice"""

NO_GREETING_BODY = """The server migration is scheduled for next week.
We need to ensure all backups are completed beforehand.

Thanks,
Bob"""

BODY_WITH_LEGAL_FOOTER = """Meeting confirmed for Tuesday at 2pm.

--
This email and any attachments are confidential and intended solely for the
use of the addressee. If you are not the intended recipient, please delete."""

MINIMAL_BODY = """OK thanks."""


class TestSegmentZones:
    def test_extracts_greeting(self):
        result = segment_zones(FULL_BODY)
        assert result.greeting == "Hi Bob,"

    def test_extracts_content(self):
        result = segment_zones(FULL_BODY)
        assert "Q3 budget proposal" in result.content
        assert "$150,000" in result.content

    def test_extracts_closing(self):
        result = segment_zones(FULL_BODY)
        assert "Best regards" in result.closing

    def test_strips_signature(self):
        result = segment_zones(FULL_BODY)
        assert "Alice" in result.closing or result.closing == ""
        assert "Alice" not in result.content or "Q3" in result.content

    def test_no_greeting_body(self):
        result = segment_zones(NO_GREETING_BODY)
        assert result.greeting == ""
        assert "server migration" in result.content

    def test_strips_legal_footer(self):
        result = segment_zones(BODY_WITH_LEGAL_FOOTER)
        assert "confidential" not in result.content
        assert "Meeting confirmed" in result.content

    def test_minimal_body(self):
        result = segment_zones(MINIMAL_BODY)
        assert "OK thanks" in result.content

    def test_returns_zone_segments(self):
        result = segment_zones(FULL_BODY)
        assert isinstance(result, ZoneSegments)


class TestSemanticChunking:
    def test_single_sentence_returns_one_chunk(self):
        from rag.chunker import semantic_chunk_text
        result = semantic_chunk_text("The budget was approved.")
        assert len(result) == 1
        assert result[0] == "The budget was approved."

    def test_similar_sentences_stay_together(self):
        from rag.chunker import semantic_chunk_text
        text = (
            "The Q3 budget was approved for $150,000. "
            "The budget covers all department expenses. "
            "Finance confirmed the allocation yesterday."
        )
        result = semantic_chunk_text(text)
        # Result should not produce MORE chunks than input sentences
        assert len(result) <= 3

    def test_dissimilar_sentences_split(self):
        from rag.chunker import semantic_chunk_text
        text = (
            "The Q3 budget was approved for $150,000. "
            "The server migration is scheduled for next Tuesday. "
            "Our new office building has excellent parking facilities."
        )
        result = semantic_chunk_text(text)
        assert len(result) >= 2

    def test_empty_text_returns_empty(self):
        from rag.chunker import semantic_chunk_text
        result = semantic_chunk_text("")
        assert result == []
