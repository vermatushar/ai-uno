# Mini RAG System

A Retrieval-Augmented Generation pipeline for email question answering. Processes 100 synthetic emails, retrieves relevant context via semantic search, and generates grounded answers.

## Architecture

```
emails/ → parser → chunker (5-stage) → embedder → ChromaDB
                                                      ↓
query → HyDE expand → embed → search → rerank → generate → grounding gate → answer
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
cp .env.example .env  # Add your GEMINI_API_KEY and ANTHROPIC_API_KEY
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
| Recall@5 | 1.0000 | ≥ 0.80 | Y |
| Answer Accuracy | 0.9333 | ≥ 0.75 | Y |
| Hallucination Rate | 0.0400 | ≤ 0.20 | Y |

## Tech Stack

- **Embedding:** Gemini Embedding 001 (`gemini-embedding-001`) with task_type
- **LLM:** Claude Sonnet 4.6 (`claude-sonnet-4-6`) via Anthropic API
- **Vector Store:** ChromaDB (embedded)
- **Re-ranking:** FlashRank
- **Semantic Chunking:** sentence-transformers (`all-MiniLM-L6-v2`)
- **Encoding Repair:** ftfy + chardet

No end-to-end RAG frameworks (LangChain, LlamaIndex) were used.
