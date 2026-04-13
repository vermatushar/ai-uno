# Mini RAG System — Design Specification

## Context

Build a Retrieval-Augmented Generation pipeline to process 100 synthetic emails, retrieve relevant information via semantic search, and generate grounded answers. The system must handle ~12% malformed emails gracefully and meet strict evaluation targets: Recall@5 ≥ 0.80, Answer Accuracy ≥ 0.75, Hallucination Rate ≤ 0.20.

**Constraint:** No end-to-end RAG frameworks (LangChain, LlamaIndex). Individual libraries only.

## Architecture: Approach A — Full Pipeline with Pragmatic Simplification

Monolith architecture with clear module boundaries. Single Python package (`rag/`) with separate modules per pipeline stage. Parent-child dual store activates only for emails > 256 words.

**Tech stack:**
- Embedding: Gemini Embedding 001 (`gemini-embedding-001`) via `google-genai` with task_type=RETRIEVAL_DOCUMENT/RETRIEVAL_QUERY
- Vector store: ChromaDB (embedded, zero-infra)
- LLM: Claude Sonnet 4.6 (`claude-sonnet-4-6`) via Anthropic API for all generation tasks (enrichment, HyDE, query expansion, answer generation, grounding judge). Unified `call_llm()` abstraction in `rag/llm.py` supports both Anthropic and Gemini backends via `LLM_PROVIDER` config switch. Retry with exponential backoff for rate limits (`rag/retry.py`).
- Re-ranking: FlashRank (CPU-only cross-encoder)
- Semantic chunking: `sentence-transformers` (`all-MiniLM-L6-v2`) for local sentence similarity
- Encoding repair: `ftfy` + `chardet`

## Project Structure

```
ai-uno/
├── rag/
│   ├── __init__.py
│   ├── config.py          # Centralized config (API keys, thresholds, model names)
│   ├── parser.py          # Email parsing + malformed handling
│   ├── chunker.py         # 5-stage chunking pipeline
│   ├── embedder.py        # Gemini Embedding 001 wrapper
│   ├── store.py           # ChromaDB vector store interface
│   ├── llm.py             # Unified LLM caller (Anthropic/Gemini) with provider switch
│   ├── retry.py           # Exponential backoff decorator for API rate limits
│   ├── retriever.py       # Multi-query + HyDE + FlashRank re-ranking
│   ├── generator.py       # LLM generation + prompt templates (via call_llm)
│   ├── grounding.py       # Dual grounding gate (entity check + LLM judge)
│   └── pipeline.py        # Orchestrator
├── emails/                # Dataset (100 synthetic emails)
├── test_queries.json      # Gold-labeled test set (100 queries)
├── eval.py                # Evaluation: Recall@5, Accuracy, Hallucination Rate
├── main.py                # Entry point: ingest + query CLI
├── prompts/
│   └── conversation.md    # Full conversation log (assignment requirement)
├── requirements.txt
└── README.md
```

## Module Designs

### 1. Email Parser (`rag/parser.py`)

**Parsing cascade:**
1. Python `email.parser.Parser()` (RFC 2822) — primary
2. Regex fallback for `From:`, `To:`, `Subject:` extraction
3. Raw text extraction with `[MALFORMED]` flag
4. Emails with body < 20 tokens: **do not skip** — flag as `is_stub: true`, index with lower priority

**Cleaning:**
- Garbled encoding: `ftfy` + `chardet` → UTF-8
- Duplicate headers: first occurrence wins
- Missing subject: `[No Subject]` sentinel
- Non-standard field ordering: regex handles this

**Output:**
```python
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
```

### 2. Chunking Pipeline (`rag/chunker.py`)

5-stage hierarchy: **structure first, semantics within structure.**

**Stage 1 — Structural Parse:** Metadata fields (`from`, `to`, `subject`, `date`, `email_id`) extracted by parser. Not chunked — indexed as payload on every chunk.

**Stage 2 — Zone Segmentation:** Split body into: greeting, content paragraphs, action items, closing, signature. Signature/footer stripped (heuristic: last 3-5 lines matching `Best,`, `Regards,`, `Sent from`, `--`, legal disclaimers). Greeting: first 1-2 lines matching `Hi`, `Hello`, `Dear`, `Hey`.

**Stage 3 — Semantic Chunking Within Zones:** `all-MiniLM-L6-v2` sentence embeddings. Consecutive sentence cosine similarity < 0.7 → chunk boundary. Similarity > 0.8 → extend current chunk. Runs locally, separate from Gemini embeddings.

**Stage 4 — Parent-Child Dual Store:** Triggers for emails > 256 words. Child: ~300-500 tokens (embedded, retrieved). Parent: ~800 tokens (child + surrounding context, sent to LLM). Emails ≤ 256 words: single chunk = both child and parent.

**Stage 5 — Metadata-Augmented Chunk Construction:** Prepend synthetic context header:
```
[Email ID: 042 | From: alice@corp.com | Subject: Q3 Budget Approval | Date: 2024-09-01]
<chunk text>
```

**LLM Metadata Enrichment (batch, during ingestion):** LLM (via `call_llm()`) extracts per email:
```python
@dataclass
class EnrichedMetadata:
    topic: str            # "budget_approval", "meeting_request", etc.
    entities: list[str]   # key people, projects, amounts
    action_items: list[str]
    summary: str          # 1-2 sentence summary (also embedded as chunk)
    sentiment: str        # "positive" | "neutral" | "negative" | "urgent"
```

**Output:**
```python
@dataclass
class Chunk:
    chunk_id: str
    email_id: str
    chunk_text: str      # metadata-augmented (for embedding)
    parent_text: str     # parent context (for LLM)
    metadata: dict       # all fields: from, to, subject, topic, entities, etc.
    chunk_type: str      # "child" | "whole"
```

### 3. Embedding (`rag/embedder.py`)

- Model: `gemini-embedding-001`, 768 dimensions
- Task types: `RETRIEVAL_DOCUMENT` for chunks during ingestion, `RETRIEVAL_QUERY` for queries during retrieval
- Batch size: 20 chunks per API call
- Inputs: metadata-augmented `chunk_text` + LLM-generated `summary` (embedded as separate chunk per email)

### 4. Vector Store (`rag/store.py`)

ChromaDB with two collections:
1. `email_chunks` — child/whole chunks (for retrieval)
2. `email_parents` — parent chunks (for LLM context), linked by `chunk_id`. Only populated for emails > 256 words. For emails ≤ 256 words, `parent_text` is stored directly on the chunk in `email_chunks` (no separate parent entry needed).

Indexed metadata fields: `email_id`, `from_addr`, `to_addr`, `subject`, `topic`, `entities`, `is_malformed`, `is_stub`, `zone`.

### 5. Retrieval & Re-ranking (`rag/retriever.py`)

```
User Query
  → HyDE Primary (LLM generates hypothetical email snippet via call_llm)
    → Embed snippet (task_type=RETRIEVAL_QUERY) → ChromaDB search (top-10)
  → If < 3 unique results: Multi-Query Fallback
    → LLM generates 3 reformulations via call_llm
    → Each reformulation: embed → ChromaDB search (top-10) → merge
  → Deduplicate by chunk_id
  → FlashRank re-ranking on merged candidates
  → Return top-5 (child chunks for scoring, parent chunks for LLM)
```

HyDE is the primary retrieval strategy because it generates an email-like snippet that bridges the vocabulary gap between query phrasing and document style — stronger signal for this corpus than multi-query reformulation. Multi-query is reserved as fallback for ambiguous queries where HyDE's single hypothetical misses. This cuts per-query API calls from ~6-8 to ~2-3.

### 6. Generation (`rag/generator.py`)

Model: Claude Sonnet 4.6 (via `call_llm()` — provider-agnostic)

**Prompt template:**
```
You are an email assistant that answers questions based ONLY on the provided email context.

RULES:
1. Answer ONLY using information found in the context below
2. If the answer is not in the context, respond with: "I cannot find this information in the available emails."
3. Be specific — cite the email subject, sender, or date when relevant
4. Keep answers concise (1-3 sentences)
5. Do NOT infer, speculate, or use external knowledge

CONTEXT (Retrieved Emails):
---
{formatted_chunks}
---

QUESTION: {query}

ANSWER:
```

Context formatting per chunk:
```
[Email {email_id}] From: {from} | To: {to} | Subject: {subject} | Date: {date}
{parent_text}
---
```

### 7. Dual Grounding Gate (`rag/grounding.py`)

**Check 1 — Entity Grounding:** Extract named entities from answer (regex: capitalized words, emails, dates, numbers). If > 30% don't appear in retrieved chunks → flag.

**Check 2 — LLM Judge:** LLM (via `_call_llm_judge()`) rates answer support on 1-5 scale. If < 3 → flag.

**Decision:** If either check flags → replace with decline response. Both pass → return answer. Scores logged for debugging.

### 8. Evaluation (`eval.py`)

| Metric | Calculation | Target |
|---|---|---|
| Recall@5 | Correct source `email_id` in top-5 retrieved / 75 answerable | ≥ 0.80 |
| Answer Accuracy | Case-insensitive substring match of reference answer in generated answer / 75 | ≥ 0.75 |
| Hallucination Rate | Confident answers (not declined) on unanswerable queries / 25 | ≤ 0.20 |

**Decline detection:** Full-phrase sentence matching (not substring). An answer is a decline only if the entire answer matches a decline phrase, or a complete sentence within the answer is a decline phrase. This avoids false positives on partial-information answers like "I don't have the exact date but the meeting was in September."

Decline phrases: `"I cannot find this information in the available emails."`, `"I cannot find this information"`, `"no relevant information"`, `"unable to determine"`, `"not mentioned in the available emails"`.

Additional safeguard: answers shorter than 15 characters are treated as decline if they contain any decline keyword.

## Design Tradeoffs

| Decision | Tradeoff |
|---|---|
| ChromaDB over Weaviate | Simpler (embedded, pip install) but no native hybrid search — we simulate with metadata filtering |
| Parent-child at 256 words | Avoids dual-store complexity for short emails but adds branching logic in chunker |
| Local sentence-transformer for chunking + Gemini for retrieval embeddings | Two models, but sentence-transformer is fast/free for chunking boundaries while Gemini is higher quality for retrieval |
| Dual grounding gate | Lower hallucination rate but may over-decline answerable queries — threshold tuning needed |
| HyDE primary + multi-query fallback | HyDE bridges query→email vocabulary gap with 1 LLM call; multi-query only triggered if < 3 results. Cuts per-query API calls from ~6-8 to ~2-3 |
| LLM metadata enrichment at ingestion | Better retrieval quality but adds ~100 batch API calls during ingestion |

## Verification Plan

1. **Unit tests:** Test each module in isolation — parser on malformed emails, chunker on various email lengths, grounding on known good/bad answers
2. **Integration test:** Run full pipeline on 5 sample emails + 5 queries manually
3. **Eval run:** Execute `eval.py` against all 100 test queries, report metrics table
4. **Edge cases:** Verify malformed email handling, stub email handling, unanswerable query declining
5. **Performance:** Time the full ingestion + 100-query eval run (should complete in < 5 minutes)
