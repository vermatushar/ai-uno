# Mini RAG System Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a RAG pipeline that ingests 100 synthetic emails, retrieves relevant chunks, and generates grounded answers — hitting Recall@5 ≥ 0.80, Answer Accuracy ≥ 0.75, Hallucination Rate ≤ 0.20.

**Architecture:** Monolith Python package (`rag/`) with separate modules per pipeline stage. Ingestion: parse → chunk (5-stage) → embed → store. Query: expand → retrieve → rerank → generate → ground. Parent-child dual store triggers at 256-word email boundary.

**Tech Stack:** Python 3.11+, google-genai (Gemini Embedding 001 with task_type), anthropic (Claude Sonnet 4.6 for all LLM tasks via unified `call_llm()`), ChromaDB, FlashRank, sentence-transformers (all-MiniLM-L6-v2), ftfy, chardet, pytest.

---

## File Structure

| File | Responsibility |
|---|---|
| `requirements.txt` | All pip dependencies |
| `rag/__init__.py` | Package init, version |
| `rag/config.py` | Centralized constants: API keys, model names, thresholds |
| `rag/parser.py` | Email parsing cascade (RFC 2822 → regex → raw), cleaning, `ParsedEmail` dataclass |
| `rag/chunker.py` | 5-stage chunking: zone segmentation, semantic splitting, parent-child, metadata augmentation |
| `rag/enricher.py` | LLM metadata enrichment via call_llm (Anthropic/Gemini) (topic, entities, summary, sentiment) |
| `rag/embedder.py` | Gemini Embedding 001 wrapper, batch embedding with task_type (RETRIEVAL_DOCUMENT / RETRIEVAL_QUERY) |
| `rag/store.py` | ChromaDB interface: two collections (chunks + parents), add/query/get |
| `rag/retriever.py` | HyDE primary, multi-query fallback (< 3 results), FlashRank re-ranking, top-k retrieval |
| `rag/generator.py` | Prompt templates, LLM generation via call_llm, context formatting |
| `rag/grounding.py` | Entity grounding check + LLM judge, decline logic |
| `rag/pipeline.py` | Orchestrator: `ingest()` and `query()` entry points |
| `main.py` | CLI: `python main.py ingest` / `python main.py query "..."` / `python main.py eval` |
| `eval.py` | Evaluation: Recall@5, Answer Accuracy, Hallucination Rate against `test_queries.json` |
| `tests/test_parser.py` | Unit tests for parsing cascade and cleaning |
| `tests/test_chunker.py` | Unit tests for zone segmentation, semantic chunking, parent-child |
| `tests/test_enricher.py` | Unit tests for metadata enrichment (mocked LLM) |
| `tests/test_store.py` | Integration tests for ChromaDB operations |
| `tests/test_retriever.py` | Unit tests for query expansion, dedup, reranking logic |
| `tests/test_generator.py` | Unit tests for prompt formatting and context assembly |
| `tests/test_grounding.py` | Unit tests for entity extraction, grounding decision logic |
| `tests/test_pipeline.py` | Integration test for full ingest → query round-trip |

---

### Task 1: Project Setup & Configuration

**Files:**
- Create: `requirements.txt`
- Create: `rag/__init__.py`
- Create: `rag/config.py`
- Create: `tests/__init__.py`
- Create: `prompts/conversation.md`
- Create: `.gitignore`

- [ ] **Step 1: Initialize git repo and create .gitignore**

```bash
cd /Users/tushar/Projects/ai-uno
git init
```

`.gitignore`:
```
__pycache__/
*.pyc
.env
*.egg-info/
dist/
build/
.chromadb/
chroma_data/
.pytest_cache/
```

- [ ] **Step 2: Create requirements.txt**

```
google-genai>=1.0.0
chromadb>=0.6.0
flashrank>=0.2.0
sentence-transformers>=3.0.0
ftfy>=6.0
chardet>=5.0
pytest>=8.0
python-dotenv>=1.0.0
```

- [ ] **Step 3: Create rag/config.py**

```python
import os
from dotenv import load_dotenv

load_dotenv()

# API
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# Models
EMBEDDING_MODEL = "gemini-embedding-001"
GENERATION_MODEL = "claude-sonnet-4-6"    # Anthropic model for all LLM tasks
LLM_PROVIDER = "anthropic"                # "anthropic" or "gemini"
SENTENCE_MODEL = "all-MiniLM-L6-v2"

# Chunking thresholds
SEMANTIC_SIMILARITY_THRESHOLD = 0.7
SEMANTIC_EXTEND_THRESHOLD = 0.8
PARENT_CHILD_WORD_THRESHOLD = 256
STUB_TOKEN_THRESHOLD = 20

# Retrieval
TOP_K_PER_QUERY = 10
FINAL_TOP_K = 5
NUM_QUERY_EXPANSIONS = 3  # only used in multi-query fallback
MULTI_QUERY_FALLBACK_THRESHOLD = 3  # trigger multi-query if HyDE returns < 3 unique results

# Grounding
ENTITY_UNSUPPORTED_THRESHOLD = 0.3  # flag if >30% entities unsupported
LLM_JUDGE_THRESHOLD = 3  # flag if confidence < 3

# ChromaDB
CHROMA_PERSIST_DIR = "chroma_data"
CHUNKS_COLLECTION = "email_chunks"
PARENTS_COLLECTION = "email_parents"

# Paths
EMAILS_DIR = "emails"
TEST_QUERIES_PATH = "test_queries.json"

# Generation
DECLINE_RESPONSE = "I cannot find this information in the available emails."
# Full-phrase decline detection (not substring).
# An answer is a decline only if the entire answer matches a phrase,
# or a complete sentence is a decline phrase.
# Avoids false positives on "I don't have the exact date but..."
DECLINE_PHRASES = [
    "i cannot find this information in the available emails.",
    "i cannot find this information",
    "no relevant information was found",
    "unable to determine from the available emails",
    "this information is not mentioned in the available emails",
    "i cannot answer this based on the available emails",
    "the available emails do not contain this information",
]
# Short answers (< 15 chars) with these keywords are also declines
DECLINE_KEYWORDS_SHORT = ["cannot", "no information", "not found", "unable"]
```

- [ ] **Step 4: Create rag/__init__.py and tests/__init__.py**

`rag/__init__.py`:
```python
"""Mini RAG System for email retrieval and generation."""
```

`tests/__init__.py`:
```python
```

- [ ] **Step 5: Create prompts/conversation.md scaffold**

`prompts/conversation.md`:
```markdown
# Conversation Log — Mini RAG System

Raw, unedited dump of the full AI conversation history.

---
```

- [ ] **Step 6: Install dependencies and commit**

```bash
pip install -r requirements.txt
git add .gitignore requirements.txt rag/__init__.py rag/config.py tests/__init__.py prompts/conversation.md
git commit -m "feat: project setup with dependencies and config"
```

---

### Task 2: Email Parser

**Files:**
- Create: `rag/parser.py`
- Create: `tests/test_parser.py`

- [ ] **Step 1: Write failing tests for email parser**

`tests/test_parser.py`:
```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd /Users/tushar/Projects/ai-uno
python -m pytest tests/test_parser.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'rag.parser'`

- [ ] **Step 3: Implement email parser**

`rag/parser.py`:
```python
"""Email parsing with 3-level cascade and malformed handling."""

import re
import email
from email import policy
from dataclasses import dataclass

import ftfy
import chardet

from rag.config import STUB_TOKEN_THRESHOLD


@dataclass
class ParsedEmail:
    email_id: str
    from_addr: str
    to_addr: str
    subject: str
    date: str
    body: str
    is_malformed: bool
    is_stub: bool
    parse_method: str  # "standard" | "regex" | "raw"


def _fix_encoding(text: str) -> str:
    """Fix garbled encoding using ftfy, fall back to chardet."""
    fixed = ftfy.fix_text(text)
    if fixed != text:
        return fixed
    # Try chardet detection for raw bytes
    try:
        raw = text.encode("latin-1")
        detected = chardet.detect(raw)
        if detected["encoding"] and detected["encoding"].lower() != "ascii":
            return raw.decode(detected["encoding"], errors="replace")
    except (UnicodeDecodeError, UnicodeEncodeError):
        pass
    return text


def _extract_first_header(text: str, header_name: str) -> str:
    """Extract first occurrence of a header via regex."""
    pattern = rf"^{header_name}:\s*(.+)$"
    match = re.search(pattern, text, re.MULTILINE | re.IGNORECASE)
    return match.group(1).strip() if match else ""


def _parse_standard(text: str) -> dict | None:
    """Parse email using Python's email.parser (RFC 2822)."""
    try:
        msg = email.message_from_string(text, policy=policy.default)
        from_addr = msg.get("From", "")
        to_addr = msg.get("To", "")
        subject = msg.get("Subject", "")
        date = msg.get("Date", "")

        # Extract body
        if msg.is_multipart():
            body = ""
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    body += part.get_content()
        else:
            body = msg.get_content()

        if isinstance(body, bytes):
            body = body.decode("utf-8", errors="replace")

        # Check if we got meaningful fields
        if from_addr or to_addr or subject:
            return {
                "from_addr": from_addr,
                "to_addr": to_addr,
                "subject": subject,
                "date": date,
                "body": body.strip(),
                "parse_method": "standard",
            }
    except Exception:
        pass
    return None


def _parse_regex(text: str) -> dict | None:
    """Fallback: extract headers via regex."""
    from_addr = _extract_first_header(text, "From")
    to_addr = _extract_first_header(text, "To")
    subject = _extract_first_header(text, "Subject")
    date = _extract_first_header(text, "Date")

    if not (from_addr or to_addr):
        return None

    # Body is everything after the last header block
    # Find the first blank line after headers
    lines = text.split("\n")
    body_start = 0
    for i, line in enumerate(lines):
        if line.strip() == "" and i > 0:
            body_start = i + 1
            break
    body = "\n".join(lines[body_start:]).strip()

    return {
        "from_addr": from_addr,
        "to_addr": to_addr,
        "subject": subject,
        "date": date,
        "body": body,
        "parse_method": "regex",
    }


def _parse_raw(text: str) -> dict:
    """Last resort: treat entire text as body."""
    return {
        "from_addr": "",
        "to_addr": "",
        "subject": "",
        "date": "",
        "body": text.strip(),
        "parse_method": "raw",
    }


def parse_email(text: str, email_id: str) -> ParsedEmail:
    """Parse an email string with 3-level cascade.

    1. Standard RFC 2822 parse
    2. Regex fallback for header extraction
    3. Raw text extraction with [MALFORMED] flag
    """
    # Fix encoding first
    text = _fix_encoding(text)

    # Try parsing cascade
    result = _parse_standard(text)
    if result is None:
        result = _parse_regex(text)
    if result is None:
        result = _parse_raw(text)

    # Determine malformed status
    is_malformed = (
        result["parse_method"] != "standard"
        or not result["subject"]
        or not result["from_addr"]
    )

    # Apply sentinels
    subject = result["subject"] if result["subject"] else "[No Subject]"

    # Check stub status
    body_tokens = result["body"].split()
    is_stub = len(body_tokens) < STUB_TOKEN_THRESHOLD

    return ParsedEmail(
        email_id=email_id,
        from_addr=result["from_addr"],
        to_addr=result["to_addr"],
        subject=subject,
        date=result["date"],
        body=result["body"],
        is_malformed=is_malformed,
        is_stub=is_stub,
        parse_method=result["parse_method"],
    )


def load_emails(emails_dir: str) -> list[ParsedEmail]:
    """Load all email files from a directory."""
    import os

    emails = []
    for filename in sorted(os.listdir(emails_dir)):
        filepath = os.path.join(emails_dir, filename)
        if os.path.isfile(filepath):
            with open(filepath, "r", errors="replace") as f:
                text = f.read()
            email_id = os.path.splitext(filename)[0]
            emails.append(parse_email(text, email_id))
    return emails
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_parser.py -v
```
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add rag/parser.py tests/test_parser.py
git commit -m "feat: email parser with 3-level cascade and malformed handling"
```

---

### Task 3: Chunker — Zone Segmentation

**Files:**
- Create: `rag/chunker.py`
- Create: `tests/test_chunker.py`

- [ ] **Step 1: Write failing tests for zone segmentation**

`tests/test_chunker.py`:
```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_chunker.py -v
```
Expected: FAIL — `ImportError`

- [ ] **Step 3: Implement zone segmentation**

`rag/chunker.py`:
```python
"""5-stage chunking pipeline: structure first, semantics within structure."""

import re
import uuid
from dataclasses import dataclass, field

from rag.parser import ParsedEmail
from rag.config import (
    SEMANTIC_SIMILARITY_THRESHOLD,
    SEMANTIC_EXTEND_THRESHOLD,
    PARENT_CHILD_WORD_THRESHOLD,
)


@dataclass
class ZoneSegments:
    greeting: str
    content: str
    closing: str


@dataclass
class Chunk:
    chunk_id: str
    email_id: str
    chunk_text: str      # metadata-augmented (for embedding)
    parent_text: str     # parent context (for LLM)
    metadata: dict
    chunk_type: str      # "child" | "whole"


GREETING_PATTERNS = re.compile(
    r"^(hi|hello|hey|dear|good\s+(morning|afternoon|evening))\b",
    re.IGNORECASE,
)

CLOSING_PATTERNS = re.compile(
    r"^(best(\s+regards)?|regards|sincerely|thanks|thank\s+you|cheers|warm\s+regards|kind\s+regards)",
    re.IGNORECASE,
)

SIGNATURE_SEPARATOR = re.compile(r"^--\s*$")

FOOTER_PATTERNS = re.compile(
    r"(confidential|disclaimer|intended\s+solely|sent\s+from\s+(my\s+)?(iphone|android|mobile)|"
    r"this\s+email\s+(and\s+any|is\s+confidential)|if\s+you\s+are\s+not\s+the\s+intended)",
    re.IGNORECASE,
)


def segment_zones(body: str) -> ZoneSegments:
    """Stage 2: Split email body into greeting, content, and closing zones.

    Strips signature/footer noise.
    """
    lines = body.strip().split("\n")
    if not lines:
        return ZoneSegments(greeting="", content="", closing="")

    greeting = ""
    content_start = 0
    closing = ""
    content_end = len(lines)

    # Detect greeting (first 1-2 non-empty lines)
    for i, line in enumerate(lines[:2]):
        stripped = line.strip()
        if stripped and GREETING_PATTERNS.match(stripped):
            greeting = stripped
            content_start = i + 1
            # Skip blank line after greeting
            if content_start < len(lines) and lines[content_start].strip() == "":
                content_start += 1
            break

    # Detect closing/signature from the bottom
    # First check for -- separator
    for i in range(len(lines) - 1, max(content_start - 1, 0), -1):
        if SIGNATURE_SEPARATOR.match(lines[i].strip()):
            content_end = i
            break

    # Check for footer patterns (legal disclaimers etc.)
    footer_start = content_end
    for i in range(footer_start - 1, max(content_start - 1, 0), -1):
        if FOOTER_PATTERNS.search(lines[i]):
            content_end = min(content_end, i)

    # Check for closing phrase in last 3-5 lines of content
    scan_start = max(content_start, content_end - 5)
    for i in range(content_end - 1, scan_start - 1, -1):
        stripped = lines[i].strip()
        if stripped and CLOSING_PATTERNS.match(stripped):
            closing_lines = [l.strip() for l in lines[i:content_end] if l.strip()]
            closing = "\n".join(closing_lines)
            content_end = i
            break

    # Extract content
    content_lines = lines[content_start:content_end]
    content = "\n".join(content_lines).strip()

    return ZoneSegments(greeting=greeting, content=content, closing=closing)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_chunker.py -v
```
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add rag/chunker.py tests/test_chunker.py
git commit -m "feat: zone segmentation for email chunking"
```

---

### Task 4: Chunker — Semantic Chunking Within Zones

**Files:**
- Modify: `rag/chunker.py`
- Modify: `tests/test_chunker.py`

- [ ] **Step 1: Write failing tests for semantic chunking**

Append to `tests/test_chunker.py`:
```python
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
        # All sentences are about budget — should stay in 1 chunk
        assert len(result) <= 2

    def test_dissimilar_sentences_split(self):
        from rag.chunker import semantic_chunk_text
        text = (
            "The Q3 budget was approved for $150,000. "
            "The server migration is scheduled for next Tuesday. "
            "Our new office building has excellent parking facilities."
        )
        result = semantic_chunk_text(text)
        # Very different topics — should split
        assert len(result) >= 2

    def test_empty_text_returns_empty(self):
        from rag.chunker import semantic_chunk_text
        result = semantic_chunk_text("")
        assert result == []
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_chunker.py::TestSemanticChunking -v
```
Expected: FAIL — `ImportError: cannot import name 'semantic_chunk_text'`

- [ ] **Step 3: Implement semantic chunking**

Add to `rag/chunker.py`:
```python
import numpy as np
from sentence_transformers import SentenceTransformer

_sentence_model = None


def _get_sentence_model() -> SentenceTransformer:
    """Lazy-load sentence transformer model."""
    global _sentence_model
    if _sentence_model is None:
        from rag.config import SENTENCE_MODEL
        _sentence_model = SentenceTransformer(SENTENCE_MODEL)
    return _sentence_model


def _split_sentences(text: str) -> list[str]:
    """Split text into sentences using regex."""
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    return [s.strip() for s in sentences if s.strip()]


def semantic_chunk_text(text: str) -> list[str]:
    """Stage 3: Split text into semantic chunks using sentence embeddings.

    Consecutive sentences with cosine similarity < SEMANTIC_SIMILARITY_THRESHOLD
    get split into separate chunks. Similarity > SEMANTIC_EXTEND_THRESHOLD
    extends the current chunk.
    """
    sentences = _split_sentences(text)
    if len(sentences) <= 1:
        return sentences

    model = _get_sentence_model()
    embeddings = model.encode(sentences, convert_to_numpy=True)

    chunks = []
    current_chunk = [sentences[0]]

    for i in range(1, len(sentences)):
        # Cosine similarity between consecutive sentences
        sim = np.dot(embeddings[i - 1], embeddings[i]) / (
            np.linalg.norm(embeddings[i - 1]) * np.linalg.norm(embeddings[i])
        )

        if sim < SEMANTIC_SIMILARITY_THRESHOLD:
            # Topic shift — cut here
            chunks.append(" ".join(current_chunk))
            current_chunk = [sentences[i]]
        else:
            # Similar enough — extend
            current_chunk.append(sentences[i])

    if current_chunk:
        chunks.append(" ".join(current_chunk))

    return chunks
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_chunker.py -v
```
Expected: All tests PASS (sentence-transformer model will download on first run).

- [ ] **Step 5: Commit**

```bash
git add rag/chunker.py tests/test_chunker.py
git commit -m "feat: semantic chunking with sentence-transformer similarity"
```

---

### Task 5: Chunker — Parent-Child + Metadata Augmentation + Full Pipeline

**Files:**
- Modify: `rag/chunker.py`
- Modify: `tests/test_chunker.py`

- [ ] **Step 1: Write failing tests for full chunking pipeline**

Append to `tests/test_chunker.py`:
```python
from rag.parser import ParsedEmail


def _make_email(body: str, email_id: str = "email_001") -> ParsedEmail:
    return ParsedEmail(
        email_id=email_id,
        from_addr="alice@corp.com",
        to_addr="bob@corp.com",
        subject="Test Subject",
        date="2024-09-01",
        body=body,
        is_malformed=False,
        is_stub=False,
        parse_method="standard",
    )


SHORT_BODY = """Hi Bob,

Please review the Q3 budget proposal. The total is $150,000.

Best regards,
Alice"""

LONG_BODY = "Hi Team,\n\n" + " ".join(
    [f"Sentence number {i} about topic {chr(65 + i % 26)} with extra words for padding." for i in range(80)]
) + "\n\nRegards,\nAlice"


class TestChunkEmail:
    def test_short_email_produces_whole_chunk(self):
        from rag.chunker import chunk_email
        email = _make_email(SHORT_BODY)
        chunks = chunk_email(email)
        assert len(chunks) >= 1
        assert all(c.chunk_type == "whole" for c in chunks)

    def test_chunk_has_metadata_prefix(self):
        from rag.chunker import chunk_email
        email = _make_email(SHORT_BODY)
        chunks = chunk_email(email)
        assert "[Email ID: email_001" in chunks[0].chunk_text
        assert "From: alice@corp.com" in chunks[0].chunk_text
        assert "Subject: Test Subject" in chunks[0].chunk_text

    def test_chunk_metadata_dict(self):
        from rag.chunker import chunk_email
        email = _make_email(SHORT_BODY)
        chunks = chunk_email(email)
        assert chunks[0].metadata["email_id"] == "email_001"
        assert chunks[0].metadata["from_addr"] == "alice@corp.com"
        assert chunks[0].metadata["subject"] == "Test Subject"

    def test_whole_chunk_parent_equals_chunk(self):
        from rag.chunker import chunk_email
        email = _make_email(SHORT_BODY)
        chunks = chunk_email(email)
        for c in chunks:
            if c.chunk_type == "whole":
                assert c.parent_text == c.chunk_text

    def test_long_email_produces_child_chunks(self):
        from rag.chunker import chunk_email
        email = _make_email(LONG_BODY)
        chunks = chunk_email(email)
        # Long email should produce multiple chunks
        assert len(chunks) >= 2
        child_chunks = [c for c in chunks if c.chunk_type == "child"]
        if len(chunks) > 1:
            assert len(child_chunks) >= 1

    def test_chunk_ids_are_unique(self):
        from rag.chunker import chunk_email
        email = _make_email(LONG_BODY)
        chunks = chunk_email(email)
        ids = [c.chunk_id for c in chunks]
        assert len(ids) == len(set(ids))
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_chunker.py::TestChunkEmail -v
```
Expected: FAIL — `ImportError: cannot import name 'chunk_email'`

- [ ] **Step 3: Implement parent-child chunking and metadata augmentation**

Add to `rag/chunker.py`:
```python
def _build_metadata_prefix(email: ParsedEmail) -> str:
    """Stage 5: Build metadata-augmented prefix for a chunk."""
    return (
        f"[Email ID: {email.email_id} | "
        f"From: {email.from_addr} | "
        f"To: {email.to_addr} | "
        f"Subject: {email.subject} | "
        f"Date: {email.date}]"
    )


def _build_metadata_dict(email: ParsedEmail, zone: str = "content") -> dict:
    """Build metadata dict for ChromaDB storage."""
    return {
        "email_id": email.email_id,
        "from_addr": email.from_addr,
        "to_addr": email.to_addr,
        "subject": email.subject,
        "date": email.date,
        "is_malformed": email.is_malformed,
        "is_stub": email.is_stub,
        "zone": zone,
        "parse_method": email.parse_method,
    }


def chunk_email(email: ParsedEmail, enriched_metadata: dict | None = None) -> list[Chunk]:
    """Full 5-stage chunking pipeline for a single email.

    Stages:
    1. Structural parse (done by parser.py — metadata on ParsedEmail)
    2. Zone segmentation (greeting/content/closing)
    3. Semantic chunking within content zone
    4. Parent-child dual store (if email > 256 words)
    5. Metadata-augmented chunk construction
    """
    # Stage 2: Zone segmentation
    zones = segment_zones(email.body)
    content = zones.content
    if not content:
        content = email.body

    # Stage 3: Semantic chunking within content
    semantic_chunks = semantic_chunk_text(content)
    if not semantic_chunks:
        semantic_chunks = [content] if content else [email.body]

    # Build metadata
    prefix = _build_metadata_prefix(email)
    base_metadata = _build_metadata_dict(email)
    if enriched_metadata:
        base_metadata.update(enriched_metadata)

    word_count = len(email.body.split())

    # Stage 4: Parent-child decision
    if word_count > PARENT_CHILD_WORD_THRESHOLD and len(semantic_chunks) > 1:
        # Build parent text (full content with prefix)
        full_parent = f"{prefix}\n{content}"

        chunks = []
        for i, chunk_text in enumerate(semantic_chunks):
            augmented = f"{prefix}\n{chunk_text}"
            chunks.append(Chunk(
                chunk_id=f"{email.email_id}_chunk_{i}",
                email_id=email.email_id,
                chunk_text=augmented,
                parent_text=full_parent,
                metadata={**base_metadata, "chunk_index": i},
                chunk_type="child",
            ))
        return chunks
    else:
        # Stage 5: Single whole chunk
        full_text = f"{prefix}\n{content}"
        return [Chunk(
            chunk_id=f"{email.email_id}_chunk_0",
            email_id=email.email_id,
            chunk_text=full_text,
            parent_text=full_text,
            metadata={**base_metadata, "chunk_index": 0},
            chunk_type="whole",
        )]
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_chunker.py -v
```
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add rag/chunker.py tests/test_chunker.py
git commit -m "feat: parent-child chunking and metadata-augmented construction"
```

---

### Task 6: LLM Metadata Enrichment

**Files:**
- Create: `rag/enricher.py`
- Create: `tests/test_enricher.py`

- [ ] **Step 1: Write failing tests for enricher**

`tests/test_enricher.py`:
```python
import pytest
from unittest.mock import patch, MagicMock
from rag.enricher import enrich_email, EnrichedMetadata
from rag.parser import ParsedEmail


def _make_email() -> ParsedEmail:
    return ParsedEmail(
        email_id="email_001",
        from_addr="alice@corp.com",
        to_addr="bob@corp.com",
        subject="Q3 Budget Approval",
        date="2024-09-01",
        body="Please review the Q3 budget proposal. The total is $150,000.",
        is_malformed=False,
        is_stub=False,
        parse_method="standard",
    )


MOCK_LLM_RESPONSE = """{
    "topic": "budget_approval",
    "entities": ["Q3", "alice@corp.com", "bob@corp.com", "$150,000"],
    "action_items": ["Review budget proposal"],
    "summary": "Alice requests Bob to review the Q3 budget proposal totaling $150,000.",
    "sentiment": "neutral"
}"""


class TestEnrichEmail:
    @patch("rag.enricher.call_llm")
    def test_returns_enriched_metadata(self, mock_call):
        mock_call.return_value = MOCK_LLM_RESPONSE
        result = enrich_email(_make_email())
        assert isinstance(result, EnrichedMetadata)
        assert result.topic == "budget_approval"
        assert "$150,000" in result.entities
        assert len(result.action_items) >= 1
        assert "budget" in result.summary.lower()

    @patch("rag.enricher.call_llm")
    def test_handles_malformed_json(self, mock_call):
        mock_call.return_value = "not valid json at all"
        result = enrich_email(_make_email())
        # Should return a default/fallback enrichment, not crash
        assert isinstance(result, EnrichedMetadata)
        assert result.topic == "unknown"

    @patch("rag.enricher.call_llm")
    def test_summary_field_populated(self, mock_call):
        mock_call.return_value = MOCK_LLM_RESPONSE
        result = enrich_email(_make_email())
        assert len(result.summary) > 0
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_enricher.py -v
```
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement enricher**

`rag/enricher.py`:
```python
"""LLM metadata enrichment via call_llm (Anthropic/Gemini)."""

import json
from dataclasses import dataclass, field

from google import genai

from rag.config import GEMINI_API_KEY, GENERATION_MODEL
from rag.parser import ParsedEmail


@dataclass
class EnrichedMetadata:
    topic: str
    entities: list[str]
    action_items: list[str]
    summary: str
    sentiment: str


ENRICHMENT_PROMPT = """Analyze this email and extract structured metadata. Return ONLY valid JSON with these exact keys:

{{
    "topic": "<one of: budget_approval, meeting_request, project_update, technical_issue, client_feedback, team_announcement, deadline_extension, training_opportunity, vendor_proposal, performance_review, general>",
    "entities": ["<list of key people names, project names, dollar amounts, dates mentioned>"],
    "action_items": ["<list of action items or requests in the email>"],
    "summary": "<1-2 sentence summary of the email>",
    "sentiment": "<one of: positive, neutral, negative, urgent>"
}}

Email:
From: {from_addr}
To: {to_addr}
Subject: {subject}
Date: {date}

{body}

JSON:"""


_client = None


def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=GEMINI_API_KEY)
    return _client


def call_llm(prompt: str) -> str:
    """Call LLM for enrichment."""
    client = _get_client()
    response = client.models.generate_content(
        model=GENERATION_MODEL,
        contents=prompt,
    )
    return response.text


def enrich_email(email: ParsedEmail) -> EnrichedMetadata:
    """Extract enriched metadata from an email using LLM."""
    prompt = ENRICHMENT_PROMPT.format(
        from_addr=email.from_addr,
        to_addr=email.to_addr,
        subject=email.subject,
        date=email.date,
        body=email.body,
    )

    try:
        response_text = call_llm(prompt)
        # Strip markdown code fences if present
        text = response_text.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

        data = json.loads(text)
        return EnrichedMetadata(
            topic=data.get("topic", "unknown"),
            entities=data.get("entities", []),
            action_items=data.get("action_items", []),
            summary=data.get("summary", ""),
            sentiment=data.get("sentiment", "neutral"),
        )
    except (json.JSONDecodeError, KeyError, Exception):
        return EnrichedMetadata(
            topic="unknown",
            entities=[],
            action_items=[],
            summary=f"{email.subject}: {email.body[:100]}",
            sentiment="neutral",
        )


def enrich_emails_batch(emails: list[ParsedEmail]) -> dict[str, EnrichedMetadata]:
    """Enrich all emails, returning a dict keyed by email_id."""
    results = {}
    for email in emails:
        results[email.email_id] = enrich_email(email)
    return results
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_enricher.py -v
```
Expected: All tests PASS (uses mocked LLM calls).

- [ ] **Step 5: Commit**

```bash
git add rag/enricher.py tests/test_enricher.py
git commit -m "feat: LLM metadata enrichment via call_llm (Anthropic/Gemini)"
```

---

### Task 7: Embedder — Gemini Embedding 001 with Task Types

**Files:**
- Create: `rag/embedder.py`
- Create: `tests/test_embedder.py`

- [ ] **Step 1: Write failing tests for embedder**

`tests/test_embedder.py`:
```python
import pytest
from unittest.mock import patch, MagicMock
import numpy as np
from rag.embedder import embed_texts, embed_query


MOCK_EMBEDDING = [0.1] * 768


class TestEmbedTexts:
    @patch("rag.embedder._get_client")
    def test_returns_list_of_arrays(self, mock_get_client):
        mock_client = MagicMock()
        mock_result = MagicMock()
        mock_embedding = MagicMock()
        mock_embedding.values = MOCK_EMBEDDING
        mock_result.embeddings = [mock_embedding, mock_embedding]
        mock_client.models.embed_content.return_value = mock_result
        mock_get_client.return_value = mock_client

        result = embed_texts(["hello", "world"])
        assert len(result) == 2
        assert len(result[0]) == 768

    @patch("rag.embedder._get_client")
    def test_uses_retrieval_document_task_type(self, mock_get_client):
        mock_client = MagicMock()
        mock_result = MagicMock()
        mock_embedding = MagicMock()
        mock_embedding.values = MOCK_EMBEDDING
        mock_result.embeddings = [mock_embedding]
        mock_client.models.embed_content.return_value = mock_result
        mock_get_client.return_value = mock_client

        embed_texts(["doc text"], task_type="RETRIEVAL_DOCUMENT")
        call_kwargs = mock_client.models.embed_content.call_args
        assert call_kwargs.kwargs["config"].task_type == "RETRIEVAL_DOCUMENT"

    @patch("rag.embedder._get_client")
    def test_embed_query_uses_retrieval_query_task_type(self, mock_get_client):
        mock_client = MagicMock()
        mock_result = MagicMock()
        mock_embedding = MagicMock()
        mock_embedding.values = MOCK_EMBEDDING
        mock_result.embeddings = [mock_embedding]
        mock_client.models.embed_content.return_value = mock_result
        mock_get_client.return_value = mock_client

        embed_query("test query")
        call_kwargs = mock_client.models.embed_content.call_args
        assert call_kwargs.kwargs["config"].task_type == "RETRIEVAL_QUERY"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_embedder.py -v
```
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement embedder**

`rag/embedder.py`:
```python
"""Gemini Embedding 001 wrapper with task_type support and batch processing."""

from google import genai
from google.genai import types

from rag.config import GEMINI_API_KEY, EMBEDDING_MODEL


_client = None


def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=GEMINI_API_KEY)
    return _client


def embed_texts(
    texts: list[str],
    task_type: str = "RETRIEVAL_DOCUMENT",
    batch_size: int = 20,
) -> list[list[float]]:
    """Embed a list of texts using Gemini Embedding 001.

    Uses task_type=RETRIEVAL_DOCUMENT for document chunks (ingestion)
    and task_type=RETRIEVAL_QUERY for queries (retrieval).
    Processes in batches to respect API rate limits.
    Returns list of embedding vectors (768 dimensions each).
    """
    client = _get_client()
    all_embeddings = []

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        result = client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=batch,
            config=types.EmbedContentConfig(task_type=task_type),
        )
        for emb in result.embeddings:
            all_embeddings.append(emb.values)

    return all_embeddings


def embed_query(query: str) -> list[float]:
    """Embed a single query string with RETRIEVAL_QUERY task type."""
    result = embed_texts([query], task_type="RETRIEVAL_QUERY")
    return result[0]
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_embedder.py -v
```
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add rag/embedder.py tests/test_embedder.py
git commit -m "feat: Gemini Embedding 001 wrapper with task_type support"
```

---

### Task 8: Vector Store — ChromaDB

**Files:**
- Create: `rag/store.py`
- Create: `tests/test_store.py`

- [ ] **Step 1: Write failing tests for store**

`tests/test_store.py`:
```python
import pytest
import shutil
import os
from rag.store import VectorStore
from rag.chunker import Chunk


TEST_CHROMA_DIR = "test_chroma_data"


@pytest.fixture
def store():
    """Create a fresh VectorStore for each test, clean up after."""
    s = VectorStore(persist_dir=TEST_CHROMA_DIR)
    yield s
    # Cleanup
    if os.path.exists(TEST_CHROMA_DIR):
        shutil.rmtree(TEST_CHROMA_DIR)


def _make_chunk(chunk_id="c1", email_id="email_001", text="budget approved for $150k",
                parent_text=None, chunk_type="whole") -> Chunk:
    if parent_text is None:
        parent_text = text
    return Chunk(
        chunk_id=chunk_id,
        email_id=email_id,
        chunk_text=text,
        parent_text=parent_text,
        metadata={"email_id": email_id, "from_addr": "alice@corp.com",
                  "subject": "Budget", "to_addr": "bob@corp.com",
                  "date": "2024-09-01", "is_malformed": False,
                  "is_stub": False, "zone": "content", "parse_method": "standard"},
        chunk_type=chunk_type,
    )


class TestVectorStore:
    def test_add_and_query(self, store):
        chunk = _make_chunk()
        embeddings = [[0.1] * 768]
        store.add_chunks([chunk], embeddings)
        results = store.query([0.1] * 768, top_k=1)
        assert len(results) == 1
        assert results[0]["chunk_id"] == "c1"
        assert results[0]["email_id"] == "email_001"

    def test_query_returns_top_k(self, store):
        chunks = [
            _make_chunk("c1", "email_001", "budget meeting"),
            _make_chunk("c2", "email_002", "server migration"),
            _make_chunk("c3", "email_003", "team lunch"),
        ]
        embeddings = [[0.9, 0.1] + [0.0] * 766,
                      [0.1, 0.9] + [0.0] * 766,
                      [0.5, 0.5] + [0.0] * 766]
        store.add_chunks(chunks, embeddings)
        results = store.query([0.9, 0.1] + [0.0] * 766, top_k=2)
        assert len(results) == 2
        assert results[0]["chunk_id"] == "c1"

    def test_parent_text_stored_and_retrievable(self, store):
        chunk = _make_chunk(
            "c1", "email_001",
            text="child chunk text",
            parent_text="full parent context with more detail",
            chunk_type="child",
        )
        store.add_chunks([chunk], [[0.1] * 768])
        results = store.query([0.1] * 768, top_k=1)
        assert results[0]["parent_text"] == "full parent context with more detail"

    def test_get_parent_text(self, store):
        chunk = _make_chunk(
            "c1", "email_001",
            text="child text",
            parent_text="parent text here",
            chunk_type="child",
        )
        store.add_chunks([chunk], [[0.1] * 768])
        parent = store.get_parent_text("c1")
        assert parent == "parent text here"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_store.py -v
```
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement vector store**

`rag/store.py`:
```python
"""ChromaDB vector store interface with two collections."""

import chromadb

from rag.config import CHROMA_PERSIST_DIR, CHUNKS_COLLECTION, PARENTS_COLLECTION
from rag.chunker import Chunk


class VectorStore:
    def __init__(self, persist_dir: str | None = None):
        self._persist_dir = persist_dir or CHROMA_PERSIST_DIR
        self._client = chromadb.PersistentClient(path=self._persist_dir)
        self._chunks = self._client.get_or_create_collection(
            name=CHUNKS_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )
        self._parents = self._client.get_or_create_collection(
            name=PARENTS_COLLECTION,
        )

    def add_chunks(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        """Add chunks and their embeddings to the store."""
        if not chunks:
            return

        ids = []
        documents = []
        metadatas = []
        parent_ids = []
        parent_docs = []

        for chunk, emb in zip(chunks, embeddings):
            ids.append(chunk.chunk_id)
            documents.append(chunk.chunk_text)

            # ChromaDB metadata must be str, int, float, or bool
            clean_meta = {}
            for k, v in chunk.metadata.items():
                if isinstance(v, (str, int, float, bool)):
                    clean_meta[k] = v
                elif isinstance(v, list):
                    clean_meta[k] = ", ".join(str(x) for x in v)
                else:
                    clean_meta[k] = str(v)
            clean_meta["chunk_type"] = chunk.chunk_type
            metadatas.append(clean_meta)

            # Store parent text separately
            parent_ids.append(chunk.chunk_id)
            parent_docs.append(chunk.parent_text)

        self._chunks.add(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )

        self._parents.add(
            ids=parent_ids,
            documents=parent_docs,
        )

    def query(
        self,
        query_embedding: list[float],
        top_k: int = 5,
        where: dict | None = None,
    ) -> list[dict]:
        """Query the chunk collection, return results with parent text."""
        kwargs = {
            "query_embeddings": [query_embedding],
            "n_results": top_k,
            "include": ["documents", "metadatas", "distances"],
        }
        if where:
            kwargs["where"] = where

        results = self._chunks.query(**kwargs)

        output = []
        for i in range(len(results["ids"][0])):
            chunk_id = results["ids"][0][i]
            parent_text = self.get_parent_text(chunk_id)
            output.append({
                "chunk_id": chunk_id,
                "chunk_text": results["documents"][0][i],
                "parent_text": parent_text,
                "metadata": results["metadatas"][0][i],
                "email_id": results["metadatas"][0][i].get("email_id", ""),
                "distance": results["distances"][0][i],
            })

        return output

    def get_parent_text(self, chunk_id: str) -> str:
        """Retrieve parent text for a chunk."""
        result = self._parents.get(ids=[chunk_id], include=["documents"])
        if result["documents"]:
            return result["documents"][0]
        return ""

    def count(self) -> int:
        """Return number of chunks stored."""
        return self._chunks.count()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_store.py -v
```
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add rag/store.py tests/test_store.py
git commit -m "feat: ChromaDB vector store with chunk and parent collections"
```

---

### Task 9: Retriever — HyDE Primary + Multi-Query Fallback + FlashRank

**Files:**
- Create: `rag/retriever.py`
- Create: `tests/test_retriever.py`

- [ ] **Step 1: Write failing tests for retriever**

`tests/test_retriever.py`:
```python
import pytest
from unittest.mock import patch, MagicMock
from rag.retriever import generate_hyde_document, expand_query, deduplicate_results, retrieve


class TestGenerateHydeDocument:
    @patch("rag.retriever.call_llm")
    def test_returns_string(self, mock_call):
        mock_call.return_value = "Hi team, the Q3 budget of $150,000 was approved by the finance department yesterday."
        result = generate_hyde_document("who approved the budget?")
        assert isinstance(result, str)
        assert len(result) > 10

class TestExpandQuery:
    @patch("rag.retriever.call_llm")
    def test_returns_list_of_strings(self, mock_call):
        mock_call.return_value = "1. who approved the quarterly budget\n2. budget approval email Q3\n3. financial authorization message"
        result = expand_query("who approved the budget?")
        assert isinstance(result, list)
        assert len(result) >= 2

    @patch("rag.retriever.call_llm")
    def test_includes_original_query(self, mock_call):
        mock_call.return_value = "1. expanded query one\n2. expanded query two"
        result = expand_query("original query")
        assert "original query" in result


class TestDeduplicateResults:
    def test_removes_duplicates_by_chunk_id(self):
        results = [
            {"chunk_id": "c1", "distance": 0.1, "email_id": "e1"},
            {"chunk_id": "c2", "distance": 0.2, "email_id": "e2"},
            {"chunk_id": "c1", "distance": 0.15, "email_id": "e1"},
        ]
        deduped = deduplicate_results(results)
        assert len(deduped) == 2
        c1 = [r for r in deduped if r["chunk_id"] == "c1"][0]
        assert c1["distance"] == 0.1

    def test_empty_input(self):
        assert deduplicate_results([]) == []
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_retriever.py -v
```
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement retriever**

`rag/retriever.py`:
```python
"""Retrieval pipeline: HyDE primary, multi-query fallback, FlashRank re-ranking.

HyDE is primary because it generates an email-like snippet that directly bridges
the vocabulary gap between query phrasing and document style — stronger signal
for this email corpus than multi-query reformulation. Multi-query is reserved as
fallback for ambiguous queries where HyDE's single hypothetical misses.
This cuts per-query API calls from ~6-8 to ~2-3.
"""

from google import genai
from flashrank import Ranker, RerankRequest

from rag.config import (
    GEMINI_API_KEY,
    GENERATION_MODEL,
    NUM_QUERY_EXPANSIONS,
    TOP_K_PER_QUERY,
    FINAL_TOP_K,
    MULTI_QUERY_FALLBACK_THRESHOLD,
)
from rag.embedder import embed_query
from rag.store import VectorStore


_client = None
_ranker = None


def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=GEMINI_API_KEY)
    return _client


def _get_ranker():
    global _ranker
    if _ranker is None:
        _ranker = Ranker()
    return _ranker


def call_llm(prompt: str) -> str:
    client = _get_client()
    response = client.models.generate_content(
        model=GENERATION_MODEL,
        contents=prompt,
    )
    return response.text


HYDE_PROMPT = """Given this question about emails, write a short hypothetical email snippet (2-3 sentences) that would contain the answer. The snippet should read like a real email body — include realistic names, dates, or specifics. Write ONLY the email snippet, nothing else.

Question: {query}

Hypothetical email snippet:"""

EXPAND_PROMPT = """Generate {n} alternative search queries for the following question.
Each query should capture a different aspect or use different vocabulary.
Return ONLY the queries, one per line, numbered.

Original question: {query}

Alternative queries:"""


def generate_hyde_document(query: str) -> str:
    """HyDE: generate a hypothetical email snippet that would answer the query."""
    prompt = HYDE_PROMPT.format(query=query)
    return call_llm(prompt).strip()


def expand_query(query: str) -> list[str]:
    """Multi-query expansion: generate alternative formulations (fallback only)."""
    prompt = EXPAND_PROMPT.format(n=NUM_QUERY_EXPANSIONS, query=query)
    response = call_llm(prompt)

    expansions = []
    for line in response.strip().split("\n"):
        cleaned = line.strip().lstrip("0123456789.-) ").strip()
        if cleaned and len(cleaned) > 5:
            expansions.append(cleaned)

    return [query] + expansions[:NUM_QUERY_EXPANSIONS]


def deduplicate_results(results: list[dict]) -> list[dict]:
    """Deduplicate results by chunk_id, keeping best (lowest) distance."""
    seen = {}
    for r in results:
        cid = r["chunk_id"]
        if cid not in seen or r["distance"] < seen[cid]["distance"]:
            seen[cid] = r
    return list(seen.values())


def rerank(query: str, results: list[dict], top_k: int) -> list[dict]:
    """Re-rank results using FlashRank cross-encoder."""
    if not results:
        return []

    ranker = _get_ranker()
    passages = [
        {"id": r["chunk_id"], "text": r["chunk_text"], "meta": r}
        for r in results
    ]
    rerank_request = RerankRequest(query=query, passages=passages)
    ranked = ranker.rerank(rerank_request)

    reranked = []
    for item in ranked[:top_k]:
        meta = item["meta"]
        meta["rerank_score"] = item["score"]
        reranked.append(meta)

    return reranked


def retrieve(query: str, store: VectorStore) -> list[dict]:
    """Full retrieval pipeline: HyDE primary → multi-query fallback → rerank → top-5.

    HyDE is tried first (1 LLM call + 1 embed). If it returns fewer than
    MULTI_QUERY_FALLBACK_THRESHOLD unique results, multi-query expansion
    kicks in as fallback.
    """
    all_results = []

    # Step 1: HyDE primary — generate hypothetical email, embed, search
    hyde_doc = generate_hyde_document(query)
    hyde_embedding = embed_query(hyde_doc)
    hyde_results = store.query(hyde_embedding, top_k=TOP_K_PER_QUERY)
    all_results.extend(hyde_results)

    # Also search with the original query embedding
    orig_embedding = embed_query(query)
    orig_results = store.query(orig_embedding, top_k=TOP_K_PER_QUERY)
    all_results.extend(orig_results)

    # Step 2: Deduplicate
    deduped = deduplicate_results(all_results)

    # Step 3: Multi-query fallback if HyDE returned too few unique results
    if len(deduped) < MULTI_QUERY_FALLBACK_THRESHOLD:
        queries = expand_query(query)
        for q in queries[1:]:  # skip original (already searched)
            q_embedding = embed_query(q)
            results = store.query(q_embedding, top_k=TOP_K_PER_QUERY)
            all_results.extend(results)
        deduped = deduplicate_results(all_results)

    # Step 4: Re-rank and return top-k
    return rerank(query, deduped, FINAL_TOP_K)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_retriever.py -v
```
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add rag/retriever.py tests/test_retriever.py
git commit -m "feat: retriever with HyDE primary, multi-query fallback, FlashRank reranking"
```

---

### Task 10: Generator — Prompt Templates + LLM Generation

**Files:**
- Create: `rag/generator.py`
- Create: `tests/test_generator.py`

- [ ] **Step 1: Write failing tests for generator**

`tests/test_generator.py`:
```python
import pytest
from unittest.mock import patch
from rag.generator import format_context, generate_answer


MOCK_RESULTS = [
    {
        "chunk_id": "email_042_chunk_0",
        "email_id": "email_042",
        "parent_text": "[Email ID: email_042 | From: alice@corp.com | To: bob@corp.com | Subject: Q3 Budget | Date: 2024-09-01]\nThe Q3 budget of $150,000 was approved.",
        "metadata": {
            "email_id": "email_042",
            "from_addr": "alice@corp.com",
            "to_addr": "bob@corp.com",
            "subject": "Q3 Budget",
            "date": "2024-09-01",
        },
    },
]


class TestFormatContext:
    def test_formats_with_email_header(self):
        result = format_context(MOCK_RESULTS)
        assert "[Email email_042]" in result
        assert "alice@corp.com" in result
        assert "Q3 Budget" in result

    def test_empty_results(self):
        result = format_context([])
        assert result == ""


class TestGenerateAnswer:
    @patch("rag.generator.call_llm")
    def test_returns_answer_string(self, mock_call):
        mock_call.return_value = "The Q3 budget of $150,000 was approved by Alice."
        answer = generate_answer("What was the Q3 budget?", MOCK_RESULTS)
        assert "150,000" in answer

    @patch("rag.generator.call_llm")
    def test_passes_context_to_prompt(self, mock_call):
        mock_call.return_value = "test answer"
        generate_answer("test query", MOCK_RESULTS)
        called_prompt = mock_call.call_args[0][0]
        assert "Q3 Budget" in called_prompt
        assert "test query" in called_prompt
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_generator.py -v
```
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement generator**

`rag/generator.py`:
```python
"""Prompt templates and LLM generation via call_llm."""

from google import genai

from rag.config import GEMINI_API_KEY, GENERATION_MODEL, DECLINE_RESPONSE


_client = None


def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=GEMINI_API_KEY)
    return _client


def call_llm(prompt: str) -> str:
    client = _get_client()
    response = client.models.generate_content(
        model=GENERATION_MODEL,
        contents=prompt,
    )
    return response.text


GENERATION_PROMPT = """You are an email assistant that answers questions based ONLY on the provided email context.

RULES:
1. Answer ONLY using information found in the context below
2. If the answer is not in the context, respond EXACTLY with: "{decline}"
3. Be specific — cite the email subject, sender, or date when relevant
4. Keep answers concise (1-3 sentences)
5. Do NOT infer, speculate, or use external knowledge
6. If you are unsure whether the context supports the answer, decline rather than guess

CONTEXT (Retrieved Emails):
---
{context}
---

QUESTION: {query}

ANSWER:"""


def format_context(results: list[dict]) -> str:
    """Format retrieved results into context string for the prompt."""
    if not results:
        return ""

    parts = []
    for r in results:
        meta = r.get("metadata", {})
        header = (
            f"[Email {meta.get('email_id', 'unknown')}] "
            f"From: {meta.get('from_addr', 'unknown')} | "
            f"To: {meta.get('to_addr', 'unknown')} | "
            f"Subject: {meta.get('subject', 'unknown')} | "
            f"Date: {meta.get('date', 'unknown')}"
        )
        body = r.get("parent_text", r.get("chunk_text", ""))
        parts.append(f"{header}\n{body}\n---")

    return "\n".join(parts)


def generate_answer(query: str, results: list[dict]) -> str:
    """Generate an answer using LLM with retrieved context."""
    if not results:
        return DECLINE_RESPONSE

    context = format_context(results)
    prompt = GENERATION_PROMPT.format(
        decline=DECLINE_RESPONSE,
        context=context,
        query=query,
    )

    return call_llm(prompt).strip()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_generator.py -v
```
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add rag/generator.py tests/test_generator.py
git commit -m "feat: generator with prompt templates and LLM generation"
```

---

### Task 11: Grounding Gate — Entity Check + LLM Judge

**Files:**
- Create: `rag/grounding.py`
- Create: `tests/test_grounding.py`

- [ ] **Step 1: Write failing tests for grounding**

`tests/test_grounding.py`:
```python
import pytest
from unittest.mock import patch
from rag.grounding import extract_entities, check_entity_grounding, check_grounding


CONTEXT_CHUNKS = [
    {
        "parent_text": "Alice sent the Q3 budget of $150,000 to Bob on 2024-09-01.",
        "chunk_text": "Alice sent the Q3 budget of $150,000 to Bob on 2024-09-01.",
    }
]


class TestExtractEntities:
    def test_extracts_capitalized_words(self):
        entities = extract_entities("Alice sent the report to Bob.")
        assert "Alice" in entities
        assert "Bob" in entities

    def test_extracts_dollar_amounts(self):
        entities = extract_entities("The budget was $150,000.")
        assert "$150,000" in entities

    def test_extracts_email_addresses(self):
        entities = extract_entities("Contact alice@corp.com for details.")
        assert "alice@corp.com" in entities

    def test_empty_text(self):
        assert extract_entities("") == []


class TestCheckEntityGrounding:
    def test_grounded_answer_passes(self):
        answer = "Alice sent the Q3 budget of $150,000 to Bob."
        is_grounded, ratio = check_entity_grounding(answer, CONTEXT_CHUNKS)
        assert is_grounded is True

    def test_ungrounded_answer_fails(self):
        answer = "Charlie approved the Q4 budget of $200,000 for the Marketing team."
        is_grounded, ratio = check_entity_grounding(answer, CONTEXT_CHUNKS)
        # Charlie, Q4, $200,000, Marketing are not in context
        assert is_grounded is False


class TestCheckGrounding:
    @patch("rag.grounding._call_llm_judge")
    def test_grounded_answer_accepted(self, mock_judge):
        mock_judge.return_value = 5
        answer = "Alice sent the Q3 budget of $150,000 to Bob."
        result = check_grounding(answer, CONTEXT_CHUNKS)
        assert result["accepted"] is True
        assert result["final_answer"] == answer

    @patch("rag.grounding._call_llm_judge")
    def test_ungrounded_answer_declined(self, mock_judge):
        mock_judge.return_value = 1
        answer = "Charlie approved the Q4 budget."
        result = check_grounding(answer, CONTEXT_CHUNKS)
        assert result["accepted"] is False
        assert "cannot find" in result["final_answer"].lower()

    @patch("rag.grounding._call_llm_judge")
    def test_decline_answer_passed_through(self, mock_judge):
        from rag.config import DECLINE_RESPONSE
        result = check_grounding(DECLINE_RESPONSE, CONTEXT_CHUNKS)
        assert result["accepted"] is True
        assert result["final_answer"] == DECLINE_RESPONSE
        # LLM judge should not be called for already-declined answers
        mock_judge.assert_not_called()


class TestIsDecline:
    """Test that decline detection avoids false positives."""

    def test_exact_decline_phrase_detected(self):
        from rag.grounding import _is_decline
        assert _is_decline("I cannot find this information in the available emails.") is True

    def test_partial_info_not_false_positive(self):
        from rag.grounding import _is_decline
        # This contains "I don't have" but is a partial answer, not a decline
        assert _is_decline("I don't have the exact date but the meeting was scheduled for September.") is False

    def test_short_decline_detected(self):
        from rag.grounding import _is_decline
        assert _is_decline("Not found.") is True

    def test_normal_answer_not_decline(self):
        from rag.grounding import _is_decline
        assert _is_decline("The Q3 budget of $150,000 was approved by Alice on September 1st.") is False
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_grounding.py -v
```
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement grounding gate**

`rag/grounding.py`:
```python
"""Dual grounding gate: entity check + LLM judge."""

import re

from google import genai

from rag.config import (
    GEMINI_API_KEY,
    GENERATION_MODEL,
    ENTITY_UNSUPPORTED_THRESHOLD,
    LLM_JUDGE_THRESHOLD,
    DECLINE_RESPONSE,
    DECLINE_PHRASES,
    DECLINE_KEYWORDS_SHORT,
)


_client = None


def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=GEMINI_API_KEY)
    return _client


def _call_llm_judge(prompt: str) -> int:
    """Call LLM to judge answer grounding. Returns score 1-5."""
    client = _get_client()
    response = client.models.generate_content(
        model=GENERATION_MODEL,
        contents=prompt,
    )
    text = response.text.strip()
    # Extract first digit
    match = re.search(r"[1-5]", text)
    return int(match.group()) if match else 1


JUDGE_PROMPT = """Given the following context and answer, rate how well the answer is supported by the context on a scale of 1-5:

1 = Completely fabricated, no support in context
2 = Mostly unsupported, significant claims without evidence
3 = Partially supported, some claims lack evidence
4 = Mostly supported, minor details may be inferred
5 = Fully supported, every claim traceable to context

Context:
{context}

Answer: {answer}

Rating (number only):"""


def extract_entities(text: str) -> list[str]:
    """Extract named entities from text using regex patterns."""
    entities = []

    # Capitalized words (potential names, places) — excluding sentence starters
    sentences = re.split(r'(?<=[.!?])\s+', text)
    for sent in sentences:
        words = sent.split()
        for i, word in enumerate(words):
            clean = word.strip(".,;:!?\"'()")
            # Skip first word of sentence (always capitalized)
            if i == 0:
                continue
            if clean and clean[0].isupper() and len(clean) > 1:
                entities.append(clean)

    # Dollar amounts
    entities.extend(re.findall(r"\$[\d,]+(?:\.\d+)?", text))

    # Email addresses
    entities.extend(re.findall(r"[\w.-]+@[\w.-]+\.\w+", text))

    # Dates (various formats)
    entities.extend(re.findall(r"\d{4}-\d{2}-\d{2}", text))
    entities.extend(re.findall(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+\d{1,2}", text))

    return list(set(entities))


def _is_decline(answer: str) -> bool:
    """Check if the answer is a decline using full-phrase matching.

    Avoids false positives on partial-information answers like
    "I don't have the exact date but the meeting was in September."
    """
    lower = answer.lower().strip().rstrip(".")

    # Check 1: Entire answer matches a decline phrase
    for phrase in DECLINE_PHRASES:
        if lower == phrase.rstrip("."):
            return True

    # Check 2: A complete sentence in the answer is a decline phrase
    sentences = [s.strip().rstrip(".") for s in answer.split(".") if s.strip()]
    for sent in sentences:
        for phrase in DECLINE_PHRASES:
            if sent.lower() == phrase.rstrip("."):
                return True

    # Check 3: Very short answers with decline keywords
    if len(answer) < 15:
        for kw in DECLINE_KEYWORDS_SHORT:
            if kw in lower:
                return True

    return False


def check_entity_grounding(answer: str, context_chunks: list[dict]) -> tuple[bool, float]:
    """Check 1: Verify entities in the answer appear in context.

    Returns (is_grounded, unsupported_ratio).
    """
    entities = extract_entities(answer)
    if not entities:
        return True, 0.0

    # Build context text
    context_text = " ".join(
        c.get("parent_text", c.get("chunk_text", "")) for c in context_chunks
    ).lower()

    unsupported = 0
    for entity in entities:
        if entity.lower() not in context_text:
            unsupported += 1

    ratio = unsupported / len(entities)
    return ratio <= ENTITY_UNSUPPORTED_THRESHOLD, ratio


def check_grounding(answer: str, context_chunks: list[dict]) -> dict:
    """Run dual grounding gate. Returns dict with final_answer and metadata."""
    # Pass through decline answers
    if _is_decline(answer):
        return {
            "final_answer": answer,
            "accepted": True,
            "entity_grounded": True,
            "entity_ratio": 0.0,
            "judge_score": 5,
            "reason": "answer_is_decline",
        }

    # Check 1: Entity grounding
    entity_grounded, entity_ratio = check_entity_grounding(answer, context_chunks)

    # Check 2: LLM judge
    context_text = "\n".join(
        c.get("parent_text", c.get("chunk_text", "")) for c in context_chunks
    )
    judge_prompt = JUDGE_PROMPT.format(context=context_text, answer=answer)
    judge_score = _call_llm_judge(judge_prompt)

    # Decision: either check flags → decline
    accepted = entity_grounded and judge_score >= LLM_JUDGE_THRESHOLD

    return {
        "final_answer": answer if accepted else DECLINE_RESPONSE,
        "accepted": accepted,
        "entity_grounded": entity_grounded,
        "entity_ratio": entity_ratio,
        "judge_score": judge_score,
        "reason": "accepted" if accepted else f"entity={entity_grounded},judge={judge_score}",
    }
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_grounding.py -v
```
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add rag/grounding.py tests/test_grounding.py
git commit -m "feat: dual grounding gate with entity check and LLM judge"
```

---

### Task 12: Pipeline Orchestrator

**Files:**
- Create: `rag/pipeline.py`
- Create: `tests/test_pipeline.py`

- [ ] **Step 1: Write failing tests for pipeline**

`tests/test_pipeline.py`:
```python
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

        pipeline = RAGPipeline(chroma_dir="test_pipe_chroma")
        pipeline.ingest("fake_emails_dir")

        mock_load.assert_called_once()
        mock_enrich.assert_called_once()
        mock_embed.assert_called_once()

        # Cleanup
        import shutil, os
        if os.path.exists("test_pipe_chroma"):
            shutil.rmtree("test_pipe_chroma")


class TestRAGPipelineQuery:
    @patch("rag.pipeline.check_grounding")
    @patch("rag.pipeline.generate_answer")
    @patch("rag.pipeline.retrieve")
    def test_query_returns_result(self, mock_retrieve, mock_generate, mock_ground):
        mock_retrieve.return_value = [
            {"chunk_id": "c1", "email_id": "e1", "parent_text": "text", "chunk_text": "text", "metadata": {}}
        ]
        mock_generate.return_value = "The answer is X."
        mock_ground.return_value = {
            "final_answer": "The answer is X.",
            "accepted": True,
            "entity_grounded": True,
            "entity_ratio": 0.0,
            "judge_score": 5,
            "reason": "accepted",
        }

        pipeline = RAGPipeline(chroma_dir="test_q_chroma")
        result = pipeline.query("What is X?")

        assert result["answer"] == "The answer is X."
        assert result["grounding"]["accepted"] is True
        assert len(result["retrieved"]) == 1

        import shutil, os
        if os.path.exists("test_q_chroma"):
            shutil.rmtree("test_q_chroma")
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_pipeline.py -v
```
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement pipeline orchestrator**

`rag/pipeline.py`:
```python
"""RAG Pipeline orchestrator: ingest() and query() entry points."""

from rag.config import CHROMA_PERSIST_DIR
from rag.parser import load_emails, ParsedEmail
from rag.chunker import chunk_email, Chunk
from rag.enricher import enrich_emails_batch, EnrichedMetadata
from rag.embedder import embed_texts
from rag.store import VectorStore
from rag.retriever import retrieve
from rag.generator import generate_answer, format_context
from rag.grounding import check_grounding


class RAGPipeline:
    def __init__(self, chroma_dir: str | None = None):
        self.store = VectorStore(persist_dir=chroma_dir or CHROMA_PERSIST_DIR)

    def ingest(self, emails_dir: str) -> dict:
        """Full ingestion pipeline: parse → enrich → chunk → embed → store."""
        # Step 1: Parse emails
        print(f"Parsing emails from {emails_dir}...")
        emails = load_emails(emails_dir)
        print(f"  Parsed {len(emails)} emails ({sum(1 for e in emails if e.is_malformed)} malformed, {sum(1 for e in emails if e.is_stub)} stubs)")

        # Step 2: Enrich with LLM metadata
        print("Enriching emails with LLM metadata...")
        enrichments = enrich_emails_batch(emails)

        # Step 3: Chunk emails
        print("Chunking emails...")
        all_chunks: list[Chunk] = []
        for email in emails:
            enriched = enrichments.get(email.email_id)
            enriched_dict = None
            if enriched:
                enriched_dict = {
                    "topic": enriched.topic,
                    "entities": ", ".join(enriched.entities),
                    "summary": enriched.summary,
                    "sentiment": enriched.sentiment,
                }
            chunks = chunk_email(email, enriched_metadata=enriched_dict)
            all_chunks.extend(chunks)

        # Also add summary chunks for each email
        summary_chunks = []
        for email in emails:
            enriched = enrichments.get(email.email_id)
            if enriched and enriched.summary:
                from rag.chunker import _build_metadata_prefix, _build_metadata_dict
                prefix = _build_metadata_prefix(email)
                summary_chunk = Chunk(
                    chunk_id=f"{email.email_id}_summary",
                    email_id=email.email_id,
                    chunk_text=f"{prefix}\nSummary: {enriched.summary}",
                    parent_text=f"{prefix}\nSummary: {enriched.summary}",
                    metadata={**_build_metadata_dict(email), "zone": "summary",
                              "topic": enriched.topic, "entities": ", ".join(enriched.entities),
                              "sentiment": enriched.sentiment},
                    chunk_type="whole",
                )
                summary_chunks.append(summary_chunk)

        all_chunks.extend(summary_chunks)
        print(f"  Created {len(all_chunks)} chunks ({len(summary_chunks)} summary chunks)")

        # Step 4: Embed all chunks
        print("Embedding chunks...")
        texts = [c.chunk_text for c in all_chunks]
        embeddings = embed_texts(texts)

        # Step 5: Store in ChromaDB
        print("Storing in ChromaDB...")
        self.store.add_chunks(all_chunks, embeddings)
        print(f"  Stored {self.store.count()} chunks")

        return {
            "emails_parsed": len(emails),
            "chunks_created": len(all_chunks),
            "malformed": sum(1 for e in emails if e.is_malformed),
            "stubs": sum(1 for e in emails if e.is_stub),
        }

    def query(self, query_text: str) -> dict:
        """Full query pipeline: retrieve → generate → ground."""
        # Step 1: Retrieve relevant chunks
        retrieved = retrieve(query_text, self.store)

        # Step 2: Generate answer
        answer = generate_answer(query_text, retrieved)

        # Step 3: Grounding check
        grounding_result = check_grounding(answer, retrieved)

        return {
            "query": query_text,
            "answer": grounding_result["final_answer"],
            "retrieved": retrieved,
            "retrieved_email_ids": list(set(r["email_id"] for r in retrieved)),
            "grounding": grounding_result,
            "raw_answer": answer,
        }
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_pipeline.py -v
```
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add rag/pipeline.py tests/test_pipeline.py
git commit -m "feat: RAG pipeline orchestrator with ingest and query"
```

---

### Task 13: CLI Entry Point

**Files:**
- Create: `main.py`

- [ ] **Step 1: Write main.py**

`main.py`:
```python
"""CLI entry point for the Mini RAG System."""

import sys
import json

from rag.config import EMAILS_DIR, TEST_QUERIES_PATH
from rag.pipeline import RAGPipeline


def cmd_ingest(pipeline: RAGPipeline):
    """Ingest emails into the vector store."""
    result = pipeline.ingest(EMAILS_DIR)
    print(f"\nIngestion complete:")
    print(f"  Emails parsed: {result['emails_parsed']}")
    print(f"  Chunks created: {result['chunks_created']}")
    print(f"  Malformed emails: {result['malformed']}")
    print(f"  Stub emails: {result['stubs']}")


def cmd_query(pipeline: RAGPipeline, query_text: str):
    """Run a single query."""
    result = pipeline.query(query_text)
    print(f"\nQuery: {result['query']}")
    print(f"Answer: {result['answer']}")
    print(f"Retrieved from: {result['retrieved_email_ids']}")
    print(f"Grounding: {result['grounding']['reason']} (judge={result['grounding']['judge_score']})")


def cmd_eval(pipeline: RAGPipeline):
    """Run evaluation against test_queries.json."""
    # Import eval module
    from eval import run_evaluation
    run_evaluation(pipeline, TEST_QUERIES_PATH)


def main():
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python main.py ingest              — Ingest emails into vector store")
        print("  python main.py query \"<question>\"   — Ask a question")
        print("  python main.py eval                 — Run evaluation on test queries")
        sys.exit(1)

    command = sys.argv[1]
    pipeline = RAGPipeline()

    if command == "ingest":
        cmd_ingest(pipeline)
    elif command == "query":
        if len(sys.argv) < 3:
            print("Error: provide a query string. Usage: python main.py query \"Who approved the budget?\"")
            sys.exit(1)
        cmd_query(pipeline, sys.argv[2])
    elif command == "eval":
        cmd_eval(pipeline)
    else:
        print(f"Unknown command: {command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Verify it runs with --help behavior**

```bash
python main.py
```
Expected: Prints usage message and exits.

- [ ] **Step 3: Commit**

```bash
git add main.py
git commit -m "feat: CLI entry point with ingest, query, eval commands"
```

---

### Task 14: Evaluation Script

**Files:**
- Create: `eval.py`

- [ ] **Step 1: Write eval.py**

`eval.py`:
```python
"""Evaluation script: Recall@5, Answer Accuracy, Hallucination Rate."""

import json
import sys
import time

from rag.config import TEST_QUERIES_PATH
from rag.grounding import _is_decline as is_decline
from rag.pipeline import RAGPipeline


def run_evaluation(pipeline: RAGPipeline, queries_path: str) -> dict:
    """Run evaluation against gold-labeled test queries.

    Expected JSON format:
    [
        {
            "query": "...",
            "answerable": true/false,
            "source_email_id": "email_042",  (for answerable)
            "reference_answer": "..."         (for answerable)
        },
        ...
    ]
    """
    with open(queries_path, "r") as f:
        test_queries = json.load(f)

    answerable = [q for q in test_queries if q.get("answerable", True)]
    unanswerable = [q for q in test_queries if not q.get("answerable", True)]

    print(f"Running evaluation on {len(test_queries)} queries ({len(answerable)} answerable, {len(unanswerable)} unanswerable)")
    print("=" * 60)

    # Metrics accumulators
    recall_hits = 0
    accuracy_hits = 0
    hallucination_count = 0

    results_log = []
    start_time = time.time()

    # Evaluate answerable queries
    for i, q in enumerate(answerable):
        query_text = q["query"]
        source_id = q.get("source_email_id", "")
        reference = q.get("reference_answer", "")

        result = pipeline.query(query_text)
        answer = result["answer"]
        retrieved_ids = result["retrieved_email_ids"]

        # Recall@5: source email in top-5 retrieved
        recall_hit = source_id in retrieved_ids
        if recall_hit:
            recall_hits += 1

        # Answer Accuracy: case-insensitive substring match
        accuracy_hit = reference.lower() in answer.lower() if reference else False
        if accuracy_hit:
            accuracy_hits += 1

        results_log.append({
            "query": query_text,
            "type": "answerable",
            "recall_hit": recall_hit,
            "accuracy_hit": accuracy_hit,
            "source_id": source_id,
            "retrieved_ids": retrieved_ids,
            "reference": reference,
            "answer": answer,
        })

        print(f"  [{i+1}/{len(answerable)}] Recall={'✓' if recall_hit else '✗'} Accuracy={'✓' if accuracy_hit else '✗'} | {query_text[:60]}...")

    # Evaluate unanswerable queries
    for i, q in enumerate(unanswerable):
        query_text = q["query"]
        result = pipeline.query(query_text)
        answer = result["answer"]

        # Hallucination: system gives confident answer instead of declining
        is_hallucination = not is_decline(answer)
        if is_hallucination:
            hallucination_count += 1

        results_log.append({
            "query": query_text,
            "type": "unanswerable",
            "hallucinated": is_hallucination,
            "answer": answer,
        })

        print(f"  [U{i+1}/{len(unanswerable)}] Hallucination={'✗' if is_hallucination else '✓'} | {query_text[:60]}...")

    elapsed = time.time() - start_time

    # Compute metrics
    recall_at_5 = recall_hits / len(answerable) if answerable else 0
    answer_accuracy = accuracy_hits / len(answerable) if answerable else 0
    hallucination_rate = hallucination_count / len(unanswerable) if unanswerable else 0

    # Print results table
    print("\n" + "=" * 60)
    print("EVALUATION RESULTS")
    print("=" * 60)
    print(f"| {'Metric':<25} | {'Score':>8} | {'Target':>8} | {'Pass?':>5} |")
    print(f"|{'-'*27}|{'-'*10}|{'-'*10}|{'-'*7}|")
    print(f"| {'Recall@5':<25} | {recall_at_5:>8.4f} | {'≥ 0.80':>8} | {'✓' if recall_at_5 >= 0.80 else '✗':>5} |")
    print(f"| {'Answer Accuracy':<25} | {answer_accuracy:>8.4f} | {'≥ 0.75':>8} | {'✓' if answer_accuracy >= 0.75 else '✗':>5} |")
    print(f"| {'Hallucination Rate':<25} | {hallucination_rate:>8.4f} | {'≤ 0.20':>8} | {'✓' if hallucination_rate <= 0.20 else '✗':>5} |")
    print("=" * 60)
    print(f"Time: {elapsed:.1f}s | Queries: {len(test_queries)}")

    # Save detailed results
    output = {
        "metrics": {
            "recall_at_5": recall_at_5,
            "answer_accuracy": answer_accuracy,
            "hallucination_rate": hallucination_rate,
        },
        "targets": {
            "recall_at_5": 0.80,
            "answer_accuracy": 0.75,
            "hallucination_rate": 0.20,
        },
        "details": results_log,
        "elapsed_seconds": elapsed,
    }

    with open("eval_results.json", "w") as f:
        json.dump(output, f, indent=2)
    print(f"\nDetailed results saved to eval_results.json")

    return output


if __name__ == "__main__":
    pipeline = RAGPipeline()
    queries_path = sys.argv[1] if len(sys.argv) > 1 else TEST_QUERIES_PATH
    run_evaluation(pipeline, queries_path)
```

- [ ] **Step 2: Commit**

```bash
git add eval.py
git commit -m "feat: evaluation script with Recall@5, Accuracy, Hallucination Rate"
```

---

### Task 15: README and Final Documentation

**Files:**
- Create: `README.md`

- [ ] **Step 1: Write README.md**

`README.md`:
```markdown
# Mini RAG System

A Retrieval-Augmented Generation pipeline for email question answering. Processes 100 synthetic emails, retrieves relevant context via semantic search, and generates grounded answers.

## Architecture

```
emails/ → parser → chunker (5-stage) → embedder → ChromaDB
                                                      ↓
query → multi-query expand → embed → search → rerank → generate → grounding gate → answer
```

**Monolith with clear module boundaries.** Each pipeline stage is a separate module in the `rag/` package.

## Design Choices & Tradeoffs

| Decision | Rationale | Tradeoff |
|---|---|---|
| **ChromaDB** over Weaviate | Embedded, zero-infra, pip install. Sufficient for 100 emails. | No native hybrid search — simulated via metadata filtering |
| **Gemini Embedding 001** with task_type | Asymmetric embedding (RETRIEVAL_DOCUMENT vs RETRIEVAL_QUERY) optimizes for retrieval | Requires API key + network |
| **5-stage chunking** (structural → zones → semantic → parent-child → metadata-augmented) | Structure first, semantics within structure. Prevents splitting mid-header or embedding signature noise | More complex than naive overlap chunking |
| **Parent-child at 256 words** | Short emails (≤256 words) get single chunk. Longer emails get child chunks for retrieval + parent context for LLM | Branching logic in chunker |
| **Dual grounding gate** (entity check + LLM judge) | Minimizes hallucination rate on unanswerable queries | May over-decline some answerable queries |
| **HyDE primary + multi-query fallback** | HyDE bridges query→email vocabulary gap with 1 LLM call; multi-query only if < 3 results. Cuts per-query to ~2-3 API calls | Multi-query fallback adds latency when triggered |
| **FlashRank** re-ranking | CPU-only, sub-20ms, no GPU needed | Less accurate than Cohere Rerank but self-contained |
| **LLM metadata enrichment** at ingestion | Topic, entities, summary improve retrieval quality | 100 extra API calls during ingestion |

### Malformed Email Handling

~12% of emails contain data quality issues. The parser uses a 3-level cascade:
1. **Standard** (RFC 2822 via `email.parser`)
2. **Regex** fallback for header extraction
3. **Raw** text with `[MALFORMED]` flag

Garbled encoding: `ftfy` + `chardet`. Duplicate headers: first occurrence. Missing subject: `[No Subject]` sentinel. Stub emails (<20 tokens): flagged `is_stub=true`, still indexed.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env  # Add your GEMINI_API_KEY
```

## Usage

```bash
# Ingest emails
python main.py ingest

# Ask a question
python main.py query "Who approved the Q3 budget?"

# Run evaluation
python main.py eval
```

## Evaluation Results

| Metric | Score | Target | Pass? |
|---|---|---|---|
| Recall@5 | X.XXXX | ≥ 0.80 | |
| Answer Accuracy | X.XXXX | ≥ 0.75 | |
| Hallucination Rate | X.XXXX | ≤ 0.20 | |

*(Updated after running `python main.py eval`)*

## Tech Stack

- **Embedding:** Gemini Embedding 001 (`gemini-embedding-001`) with task_type
- **LLM:** Claude Sonnet 4.6 (`claude-sonnet-4-6`) via Anthropic API
- **Vector Store:** ChromaDB (embedded)
- **Re-ranking:** FlashRank
- **Semantic Chunking:** sentence-transformers (`all-MiniLM-L6-v2`)
- **Encoding Repair:** ftfy + chardet

No end-to-end RAG frameworks (LangChain, LlamaIndex) were used.
```

- [ ] **Step 2: Create .env.example**

`.env.example`:
```
GEMINI_API_KEY=your-api-key-here
```

- [ ] **Step 3: Commit**

```bash
git add README.md .env.example
git commit -m "docs: README with architecture, design choices, and usage"
```

---

### Task 16: Integration Test — Full Round-Trip

**Files:**
- Modify: `tests/test_pipeline.py`

- [ ] **Step 1: Create a sample email fixture for integration testing**

Add to `tests/test_pipeline.py`:
```python
import os
import shutil
import tempfile
import json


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
            # Should find email_001
            assert "email_001" in result["retrieved_email_ids"]
        finally:
            shutil.rmtree(chroma_dir)
```

- [ ] **Step 2: Run integration test (requires API key)**

```bash
GEMINI_API_KEY=your-key python -m pytest tests/test_pipeline.py::TestFullRoundTrip -v
```
Expected: PASS if API key is valid.

- [ ] **Step 3: Run all unit tests**

```bash
python -m pytest tests/ -v --ignore=tests/test_pipeline.py
```
Expected: All unit tests PASS.

- [ ] **Step 4: Commit**

```bash
git add tests/test_pipeline.py
git commit -m "test: integration test for full ingest-query round-trip"
```

---

### Task 17: End-to-End Eval Run & README Update

- [ ] **Step 1: Run full ingestion on the actual dataset**

```bash
python main.py ingest
```
Expected: Prints ingestion summary with ~100 emails parsed, chunk count, malformed count.

- [ ] **Step 2: Run evaluation**

```bash
python main.py eval
```
Expected: Prints metrics table. Check targets:
- Recall@5 ≥ 0.80
- Answer Accuracy ≥ 0.75
- Hallucination Rate ≤ 0.20

- [ ] **Step 3: Update README with actual metrics**

Replace the placeholder `X.XXXX` values in `README.md` with the actual scores from the eval run.

- [ ] **Step 4: Commit**

```bash
git add README.md eval_results.json
git commit -m "docs: update README with actual evaluation metrics"
```

---

### Task 18: Prompts Documentation & Final Cleanup

- [ ] **Step 1: Update prompts/conversation.md with full conversation dump**

Copy the full conversation history into `prompts/conversation.md`. This must be the raw, unedited dump of every message — both user and assistant — including dead ends and corrections.

- [ ] **Step 2: Verify all files are tracked**

```bash
git status
```

Ensure no untracked files that should be committed (except `.env`, `chroma_data/`, `__pycache__/`).

- [ ] **Step 3: Final commit**

```bash
git add prompts/conversation.md
git commit -m "docs: add full conversation dump for prompt requirement"
```

- [ ] **Step 4: Verify the repo is submission-ready**

```bash
python -m pytest tests/ -v --ignore=tests/test_pipeline.py  # unit tests pass
python main.py  # prints usage
ls emails/  # dataset present
ls prompts/conversation.md  # prompt dump present
cat README.md  # has metrics table
```
