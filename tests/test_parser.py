import pytest
from rag.parser import parse_email, ParsedEmail


VALID_EMAIL = """From: alice@corp.com
To: bob@corp.com
Subject: Q3 Budget Approval
Date: 2024-09-01

Hi Bob,

Please review the Q3 budget proposal attached. The total amount is $150,000
and covers all department expenses for the upcoming quarter.

Best regards,
Alice
"""

MALFORMED_NO_SUBJECT = """From: charlie@corp.com
To: dave@corp.com
Date: 2024-09-02

This email has no subject line but contains important content about
the upcoming team meeting scheduled for next Monday.
"""

MALFORMED_GARBLED = """From: eve@corp.com
To: frank@corp.com
Subject: Rèunion planifiée
Date: 2024-09-03

Weâ\x80\x99re meeting at 3pm to discuss the â\x80\x9cnew projectâ\x80\x9d timeline.
"""

MALFORMED_DUPLICATE_HEADERS = """From: grace@corp.com
To: heidi@corp.com
Subject: First Subject
From: imposter@evil.com
Subject: Second Subject
Date: 2024-09-04

Body content here about vendor proposals.
"""

MALFORMED_NONSTANDARD_ORDER = """Date: 2024-09-05
Subject: Reversed Headers
To: judy@corp.com
From: ivan@corp.com

Content about training opportunities available this quarter.
"""

STUB_EMAIL = """From: kate@corp.com
To: leo@corp.com
Subject: Re: OK
Date: 2024-09-06

OK thanks.
"""

RAW_GARBAGE = """some random
garbled text without
any email structure at all but has enough words to not be a stub
we need at least twenty tokens here for the body content check
"""


class TestParseValidEmail:
    def test_extracts_fields(self):
        result = parse_email(VALID_EMAIL, "email_001")
        assert result.email_id == "email_001"
        assert result.from_addr == "alice@corp.com"
        assert result.to_addr == "bob@corp.com"
        assert result.subject == "Q3 Budget Approval"
        assert "Q3 budget proposal" in result.body
        assert result.is_malformed is False
        assert result.is_stub is False
        assert result.parse_method == "standard"

    def test_body_excludes_headers(self):
        result = parse_email(VALID_EMAIL, "email_001")
        assert "From:" not in result.body
        assert "To:" not in result.body


class TestMalformedEmails:
    def test_missing_subject_gets_sentinel(self):
        result = parse_email(MALFORMED_NO_SUBJECT, "email_002")
        assert result.subject == "[No Subject]"
        assert result.is_malformed is True
        assert "team meeting" in result.body

    def test_garbled_encoding_cleaned(self):
        result = parse_email(MALFORMED_GARBLED, "email_003")
        assert "â\x80" not in result.body
        assert result.is_malformed is True

    def test_duplicate_headers_first_wins(self):
        result = parse_email(MALFORMED_DUPLICATE_HEADERS, "email_004")
        assert result.from_addr == "grace@corp.com"
        assert result.subject == "First Subject"

    def test_nonstandard_order_parsed(self):
        result = parse_email(MALFORMED_NONSTANDARD_ORDER, "email_005")
        assert result.from_addr == "ivan@corp.com"
        assert result.to_addr == "judy@corp.com"
        assert result.subject == "Reversed Headers"

    def test_stub_email_flagged(self):
        result = parse_email(STUB_EMAIL, "email_006")
        assert result.is_stub is True
        assert result.is_malformed is False

    def test_raw_garbage_fallback(self):
        result = parse_email(RAW_GARBAGE, "email_007")
        assert result.parse_method == "raw"
        assert result.is_malformed is True
        assert result.from_addr == ""
        assert result.subject == "[No Subject]"


class TestParseEmailReturnType:
    def test_returns_parsed_email(self):
        result = parse_email(VALID_EMAIL, "email_001")
        assert isinstance(result, ParsedEmail)
