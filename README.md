# Mini RAG System

A Retrieval-Augmented Generation pipeline for email question answering. Processes 100 synthetic emails (~12% malformed), retrieves relevant context via semantic search, and generates grounded answers. No end-to-end RAG frameworks (LangChain, LlamaIndex) were used.

## Evaluation Results

| Metric | Score | Target | Pass? |
|---|---|---|---|
| Recall@5 | 1.0000 | >= 0.80 | Y |
| Answer Accuracy | 0.9333 | >= 0.75 | Y |
| Hallucination Rate | 0.0400 | <= 0.20 | Y |

**Recall@5:** Fraction of 75 answerable queries where the correct source email appears in the top-5 retrieved chunks. Measured by matching `email_id` from `test_queries.json` against retrieved chunk IDs.

**Answer Accuracy:** Fraction of 75 answerable queries where the generated answer contains the reference answer (case-insensitive substring match).

**Hallucination Rate:** Fraction of 25 unanswerable queries where the system produces a confident answer instead of declining. Decline detection uses full-phrase matching (not substring) to avoid false positives on partial-information answers.

## Architecture

```
Ingestion:
  emails/ -> parser (3-level cascade) -> chunker (5-stage) -> embedder (Gemini) -> ChromaDB

Query:
  question -> HyDE expand -> embed -> vector search -> rerank (FlashRank) -> generate (Claude) -> grounding gate -> answer
```

Each pipeline stage is a separate module in the `rag/` package with clear boundaries. A unified `call_llm()` abstraction (`rag/llm.py`) supports both Anthropic and Gemini backends via a config switch, with exponential backoff retry for rate limits.

## Malformed Email Handling

~12% of emails contain data quality issues: garbled encoding, missing headers, non-standard field ordering, truncated content, duplicate headers, footer noise, or blank subjects.

### 3-Level Parsing Cascade (`rag/parser.py`)

1. **Standard parse** — Python's `email.parser.Parser()` (RFC 2822). Requires `From:` header to be present; if missing, falls through to regex. This handles the case where some emails have non-standard ordering (Subject first, blank line, then From/To in the body area).

2. **Regex fallback** — Extracts `From:`, `To:`, `Subject:`, `Date:` via regex pattern matching. Skips all header-like lines and blank separators at the top to extract clean body text. Handles non-standard field ordering that breaks RFC 2822.

3. **Raw fallback** — Entire text becomes the body. Flagged as `[MALFORMED]`. Used only when both standard and regex parsing fail (e.g., email_009 with garbled encoding throughout).

### Cleaning & Flagging

- **Garbled encoding:** `ftfy` attempts Unicode fix first; if unchanged, `chardet` detects the original encoding and re-decodes
- **Duplicate headers:** First occurrence wins (via regex `re.search` returning first match)
- **Missing subject:** Replaced with `[No Subject]` sentinel
- **Stub emails:** Body < 20 tokens flagged as `is_stub=True`, still indexed (not skipped)
- **Malformed flag:** Set if encoding was garbled, parse fell through to raw, or `From:`/`Subject:` is missing

**Result on dataset:** 100 emails parsed, 2 flagged malformed (email_009 garbled encoding, email_038 missing From header).

## 5-Stage Chunking Pipeline (`rag/chunker.py`)

Structure first, semantics within structure.

### Stage 1: Structural Parse
Metadata fields (from, to, subject, date, email_id) extracted by the parser. Not chunked — attached as payload to every chunk.

### Stage 2: Zone Segmentation
Splits the email body into zones:
- **Greeting:** First 1-2 lines matching `Hi`, `Hello`, `Dear`, `Hey`, etc. — stripped
- **Content:** The main body paragraphs (what gets chunked)
- **Closing/Signature:** Lines matching `Best regards`, `Sincerely`, `Thanks`, `--` separator, legal disclaimers, `Sent from iPhone`, etc. — stripped

This prevents embedding noise from greetings, signatures, and boilerplate footers.

### Stage 3: Semantic Chunking Within Zones
Uses `all-MiniLM-L6-v2` (local sentence-transformer, not the Gemini embedding model) to compute cosine similarity between consecutive sentences:
- Similarity < 0.7 → chunk boundary (topic shift)
- Similarity >= 0.7 → extend current chunk (same topic)

This produces variable-length chunks that respect semantic boundaries rather than using fixed-size overlap windows.

### Stage 4: Parent-Child Dual Store
- **Emails <= 256 words:** Single chunk serves as both child (for retrieval) and parent (for LLM context). No splitting needed.
- **Emails > 256 words:** Multiple child chunks created by semantic chunking. Each child stores its own text for embedding/retrieval, but references the full content zone as `parent_text` for LLM context. This means the LLM sees the full email body when generating answers, even though retrieval was done on focused child chunks.

### Stage 5: Metadata-Augmented Chunk Construction
Each chunk is prepended with a synthetic context header:
```
[Email ID: email_042 | From: alice@corp.com | To: bob@corp.com | Subject: Q3 Budget Approval | Date: 2024-09-01]
<chunk text>
```
This header is embedded alongside the text, improving retrieval for queries that mention senders, recipients, or subjects by name.

## LLM Metadata Enrichment (`rag/enricher.py`)

During ingestion, each email is sent to the LLM to extract structured metadata:
- **Topic:** e.g., "budget_approval", "meeting_request"
- **Entities:** Key people, projects, amounts
- **Action items:** Tasks mentioned in the email
- **Summary:** 1-2 sentence summary (also embedded as a separate chunk per email)
- **Sentiment:** positive / neutral / negative / urgent

Summaries are stored as additional chunks in ChromaDB, giving the retriever an extra signal — a query might match an email's summary even if it doesn't match any specific paragraph.

Can be skipped with `--skip-enrichment` flag for faster ingestion (no LLM calls during ingestion).

## Embedding (`rag/embedder.py`)

**Model:** Gemini Embedding 001 (`gemini-embedding-001`), 768 dimensions.

Uses asymmetric task types for better retrieval:
- `RETRIEVAL_DOCUMENT` for chunk embeddings during ingestion
- `RETRIEVAL_QUERY` for query embeddings during retrieval

Batch size of 20 chunks per API call. Retry with exponential backoff for rate limits.

## Retrieval & Re-ranking (`rag/retriever.py`)

### HyDE Primary Strategy
1. The LLM generates a **hypothetical email snippet** (2-3 sentences) that would answer the query
2. This snippet is embedded with `RETRIEVAL_DOCUMENT` task type and used for vector search
3. The original query is also embedded with `RETRIEVAL_QUERY` and searched separately
4. Results from both searches are merged and deduplicated by `chunk_id` (keeping lowest distance)

HyDE bridges the vocabulary gap between how users phrase questions and how emails are written. A query like "Who approved the budget?" gets a hypothetical email like "I've reviewed the budget proposal and approve the allocation..." which matches email language patterns.

### Multi-Query Fallback
If HyDE + original query return fewer than 3 unique results (ambiguous or rare query):
1. The LLM generates 3 reformulations of the original query
2. Each reformulation is embedded and searched
3. All results are merged with the existing set and deduplicated

This fallback is triggered only when needed, keeping per-query API calls to 2-3 in the common case vs. 6-8 for every query.

### FlashRank Re-ranking
After deduplication, all candidates are re-ranked using FlashRank (`ms-marco-MiniLM-L-12-v2`), a CPU-only cross-encoder. The cross-encoder scores each (query, passage) pair jointly rather than comparing pre-computed embeddings, which produces better relevance ordering. The top 5 results are returned.

Re-ranking uses `parent_text` (full email context) rather than `chunk_text` (just the child), giving the cross-encoder more signal for scoring.

## Answer Generation (`rag/generator.py`)

**Model:** Claude Sonnet 4.6 (`claude-sonnet-4-6`) via Anthropic API.

The generation prompt instructs the LLM to:
1. Answer strictly from the provided email context
2. Respond with a specific decline phrase if the information is not explicitly stated
3. Not add qualifications or explanations after a decline
4. Cite relevant email details (sender, recipient, subject, date)
5. Keep answers concise (1-3 sentences)

Context is formatted with email headers for each retrieved result:
```
[Email 1] From: alice@corp.com | To: bob@corp.com | Subject: Budget Approval | Date: 2024-03-15
<parent_text of the retrieved chunk>
---
```

If no chunks are retrieved, the system returns the decline response immediately without calling the LLM.

## Dual Grounding Gate (`rag/grounding.py`)

Every generated answer passes through two checks before being returned. Either check failing replaces the answer with the decline response.

### Check 1: Entity Grounding
Extracts entities from the answer using regex patterns:
- Dollar amounts (`$5,000`, `$99.99`)
- Email addresses
- Dates (formatted like "January 15, 2024" or ISO "2024-03-15")
- Capitalized words that aren't sentence starters (names, project names)

Each entity is checked against the combined text of all retrieved chunks. If more than 30% of entities are not found in the source context, the answer is flagged as ungrounded and replaced with a decline.

### Check 2: LLM Judge
The LLM rates on a 1-5 scale how well the answer is supported by the retrieved context:
- 1 = contradicts or ignores context
- 2 = significant unsupported claims
- 3 = mostly supported with minor gaps
- 4 = well supported
- 5 = fully and directly supported

Score below 3 triggers a decline. This catches cases where the entity check passes but the answer's overall claims aren't supported.

### Decline Detection
If the raw LLM answer is already a decline, both checks are bypassed (no point grounding a "not found" response). Decline detection uses full-phrase matching — the entire answer or a complete sentence must match a known decline phrase. This avoids false positives on answers like "I don't have the exact date but the meeting was in September" (which contains "don't have" but is genuinely informative). Answers wrapped in quotation marks and decline-then-explanation patterns are also handled.

## Design Choices & Tradeoffs

| Decision | Rationale | Tradeoff |
|---|---|---|
| **ChromaDB** over Weaviate | Embedded, zero-infra, pip install. Sufficient for 100 emails | No native hybrid search |
| **Gemini Embedding 001** with task_type | Asymmetric embedding (RETRIEVAL_DOCUMENT vs RETRIEVAL_QUERY) optimizes for retrieval | Requires Gemini API key |
| **Claude Sonnet 4.6** for generation | Strong instruction following, reliable decline behavior for unanswerable queries | Requires Anthropic API key |
| **Dual-provider setup** | Gemini for embeddings (task_type support), Anthropic for generation (better decline behavior). Unified `call_llm()` makes switching providers a config change | Two API keys needed |
| **5-stage chunking** | Structure first (zones, signatures stripped), semantics within (sentence similarity). Prevents embedding noise from greetings/footers | More complex than naive overlap chunking |
| **Parent-child at 256 words** | Short emails get single chunk (no splitting overhead). Long emails get focused child chunks for retrieval + full parent context for generation | Branching logic in chunker |
| **HyDE primary + multi-query fallback** | HyDE bridges query-email vocabulary gap with 1 LLM call. Multi-query only if < 3 results | Fallback adds latency when triggered |
| **FlashRank re-ranking** | CPU-only cross-encoder, sub-20ms, no GPU needed. Joint (query, passage) scoring beats embedding-only similarity | Less accurate than Cohere Rerank |
| **Dual grounding gate** | Entity check catches fabricated names/amounts. LLM judge catches unsupported claims | May over-decline some answerable queries |
| **LLM enrichment at ingestion** | Topic, entities, summary chunks improve retrieval | 100 extra LLM calls during ingestion |

## Project Structure

```
ai-uno/
├── rag/
│   ├── __init__.py
│   ├── config.py          # Centralized config (API keys, thresholds, model names)
│   ├── parser.py          # Email parsing cascade (RFC 2822 → regex → raw)
│   ├── chunker.py         # 5-stage chunking pipeline
│   ├── enricher.py        # LLM metadata enrichment (topic, entities, summary)
│   ├── embedder.py        # Gemini Embedding 001 wrapper with task_type
│   ├── store.py           # ChromaDB vector store (two collections)
│   ├── llm.py             # Unified LLM caller (Anthropic/Gemini) with provider switch
│   ├── retry.py           # Exponential backoff decorator for API rate limits
│   ├── retriever.py       # HyDE + multi-query fallback + FlashRank re-ranking
│   ├── generator.py       # Answer generation with prompt templates
│   ├── grounding.py       # Dual grounding gate (entity check + LLM judge)
│   └── pipeline.py        # Orchestrator: ingest() and query() entry points
├── tests/                 # Unit + integration tests (119 tests, all mocked)
├── emails/                # Dataset (100 synthetic emails)
├── test_queries.json      # Gold-labeled test set (75 answerable + 25 unanswerable)
├── eval.py                # Evaluation: Recall@5, Answer Accuracy, Hallucination Rate
├── eval_results.json      # Detailed per-query results from last eval run
├── main.py                # CLI entry point
├── prompts/               # Conversation dump and design docs
├── requirements.txt
└── README.md
```

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env  # Add your GEMINI_API_KEY and ANTHROPIC_API_KEY
```

## Usage

```bash
# Ingest emails (parse, chunk, embed, store)
python main.py ingest

# Ingest without LLM enrichment (faster, no generation API calls)
python main.py ingest --skip-enrichment

# Ask a question
python main.py query "Who approved the Q3 budget?"

# Run full evaluation (100 queries)
python main.py eval
```

## Tech Stack

- **Embedding:** Gemini Embedding 001 (`gemini-embedding-001`) with task_type
- **LLM:** Claude Sonnet 4.6 (`claude-sonnet-4-6`) via Anthropic API
- **Vector Store:** ChromaDB (embedded, two collections)
- **Re-ranking:** FlashRank (`ms-marco-MiniLM-L-12-v2`, CPU-only cross-encoder)
- **Semantic Chunking:** sentence-transformers (`all-MiniLM-L6-v2`)
- **Encoding Repair:** ftfy + chardet
- **Testing:** pytest (119 unit + integration tests)
