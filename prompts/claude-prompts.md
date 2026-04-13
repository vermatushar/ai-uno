---
title: "Mini RAG system architecture design"
source: "https://claude.ai/chat/c293c0fd-3e6b-4b04-a0d1-57aa1efdedd4"
author:
published:
created: 2026-04-13
description: "Claude conversation with 22 messages"
tags:
  - "clippings"
---
**You**

Problem Statement: Mini RAG System I will provide you with a problem statement and its description. You need to come up with the best approach and the system architecture to solve it.

For the RAG pipeline I'm thinking of building an event driven microservice pattern extended from a monolith. For the sake of complexity and assignemt submission, lets use the monolith architecture and extend with clear boundaries as required.

Here are my takeaways from the RAG module:

1. Document Chunking - Contradict and critique the chunking strategy to split the documents into approptiate chunks, handle different document types and sizes (including malformed emails, spams, guardrails). Dont just split chunks based on overlap but you need to include semantic chunking, metadata augemented chunks, header-value pairs if necessary
2. Embeddings - Use weaviate (critique here) to generate embeddings and storing for the chunks. You can suggest an appropriate embedding model - I am thinking of using the gemini multimodal embeddings model. And an efficient storing for storing them
3. Retreival and re-ranking - Similarity search, query embeddings (query expansion, query parser), re-ranking (FlashRank) and relevance scoring to get top-k candidates
4. Generation - Building tne context from chunks+query into the prompt, and using the retrieved context to generate answers. For now you need to come up with vanilla prompt version, i can go through them manually, but you need to come up with boilerplate templates for the prompt (as effective as you can).
5. Evals and Grounding - Before reporting the final answer to the user, need to critique and evaluate the generated answer against grounding source (relevant chunks, no information found etc), and before giving factually incorrect or fabricated responses flag the ingestion for knowledge.

Sources:

1. Assignment description: (attached as.md file)
2. Use the web to search for the best RAG strategies

Deliverable constraints:

- Do not use end-to-end RAG frameworks (e.g., LangChain, LlamaIndex)
- Design the architecture for building core components yourself or use individual libraries
- Document your design choices and tradeoffs

---

**Claude**

Good. I have a solid research base. Now let me synthesize a comprehensive architecture document.

---

**You**

1. Lets use gemini's embedding model for now, dont have openai api credits
2. Can use anthropic sonnet-4.6 for model response generation
3. We can go ahead with ms-marco
4. BERT scoring for grounding layer is essential, need to have it
5. A separate script. The dir strcture should be as such that it has two modules

---

**Claude**

Before I finalize the directory structure, two quick questions:

---

**You**

Q: Which Gemini embedding model? A: models/text-embedding-004 (768-d, latest stable)

Q: What should the two top-level modules be? A: ingestion/ + retrieval/ (pipeline split by data flow)

---

**Claude**

Got it — those match the defaults I already implemented. The code is ready to go as-is.

One thing to copy before you push: you'll need `prompts.md` in the repo. That's just a raw dump of this entire conversation. Claude.ai doesn't have an export button, so the easiest path is to copy the full conversation from the browser (Ctrl+A on the chat, paste into a file) or use the share link if you want a cleaner export.

A few things worth doing before you run eval:

**Threshold calibration** — run a quick sanity check on 5-10 queries manually before the full eval to gut-check whether `RERANK_CONFIDENCE_THRESH = 0.28` is in the right ballpark for your specific email dataset. FlashRank scores vary by corpus.

**BERTScore on CPU** — `distilbert-base-uncased` adds ~200-400ms per query. For 100 queries that's 20-40s of overhead on top of API latency. Acceptable, but worth knowing upfront.

**Qdrant UUID overflow edge case** — the `_uuid_to_int` helper does `% (2**63)` to keep Qdrant point IDs positive. Extremely unlikely to collide at 100-email scale, but something to revisit if you scale up.

Let me know when you have the emails dataset and `test_queries.json` and hit any issues running ingestion — happy to debug from error output.

---

**You**

I have followup exchanges. Address these issues clearly before proceding by providing me with the tradeoffs and design choices:

1. Using chromadb as the vector store instead of the qdrant
2. Chunking strategy - with one pragmatic simplification — defer the parent-child dual store as optional. Start with metadata-augmented whole-email chunks (since most emails are ~100 words, they fit in a single chunk). Only implement parent-child splitting for emails exceeding ~250 words. This gives you 95% of the benefit with significantly less complexity.

---

**Claude**

Two focused design discussions before you decide.

---

## 1\. ChromaDB vs Qdrant

**What you gain with ChromaDB:**

Zero infrastructure. No Docker, no service to manage — `chromadb` is a Python package, data lives on disk as SQLite + HNSW files. For a 100-email assignment submission that someone else needs to run, this is a genuine advantage. `pip install chromadb`, done.

The API is also simpler — no separate sparse vector configuration, no payload index setup, no collection schema definition. You get to retrieval code faster.

**What you lose:**

Native sparse vectors. Qdrant supports BM25 sparse vectors as a first-class vector type, which means hybrid search (dense + BM25) happens inside a single query call. ChromaDB has no sparse vector support — you have to run BM25 externally via `rank_bm25`, retrieve candidates separately, then merge in Python. This is exactly what the code already does (the `retriever.py` already uses `rank_bm25` locally and `scroll` to enrich), so the architecture doesn't actually change — you just swap the dense search call and the payload fetch.

Filtered search recall. Qdrant's filterable HNSW maintains recall under selective metadata filters. ChromaDB's filtering is post-retrieval (filter after ANN), which degrades recall when filters are tight. For this dataset — 100 emails, no multi-tenancy, no access control — this never matters in practice.

Performance ceiling. ChromaDB degrades noticeably above ~500k vectors. At 100 emails × ~3-5 chunks each = ~400 chunks, you are orders of magnitude below any performance concern.

**Verdict for this assignment:** ChromaDB is the right call. The operational simplicity is a real benefit for submission portability. The losses are all theoretical at this scale. The hybrid retrieval architecture (BM25 local + ChromaDB dense) is essentially identical to what's already written — you're swapping `qdrant_client.search()` for `collection.query()` and removing the Qdrant-specific collection setup code.

---

## 2\. Chunking simplification — whole-email chunks with conditional parent-child

**The proposal:** metadata-augmented whole-email chunk as the default. Parent-child splitting only for emails > ~250 words.

**Why this is actually correct for this dataset, not just pragmatic:**

Emails are fundamentally different from documents. A typical email is a single coherent communicative act — one thread of meaning, one sender, one topic. Splitting a 120-word email into two semantic chunks and embedding them separately is *worse* than embedding the whole thing, because you fragment context that was intentionally unified. The chunk boundary you introduce is artificial noise.

The 250-word threshold is defensible: below it, the whole email fits comfortably in a single embedding context window and a single retrieved chunk gives the LLM everything it needs. Above it, emails tend to be multi-topic (project update + budget ask + action items) and semantic splitting starts paying off.

**What you lose by deferring parent-child below 250 words:**

Retrieval precision on long emails. If a 400-word email has one paragraph about budget and three about project timelines, and the query is about budget, embedding the whole email gives you a diluted signal. A child chunk embedding of just the budget paragraph would score higher. In practice with 100 emails this affects maybe 10-15 emails, and the reranker partially compensates.

**What you gain:**

The indexer becomes dramatically simpler — one chunk per short email, one Qdrant/Chroma record, no parent\_id join at retrieval time. The reranker's parent swap logic also simplifies: for whole-email chunks, context\_text == chunk text, no swap needed.

**The combined effect on your eval targets:**

Recall@5 ≥ 0.80 — still achievable. The metadata header prepended to each chunk (From/Subject/Date) is the most important retrieval signal for many query types. Whole-email embedding preserves that.

Answer Accuracy ≥ 0.75 — slightly easier, actually. The LLM sees the full email context rather than a fragment, so it's less likely to miss adjacent information needed to construct the answer.

Hallucination Rate ≤ 0.20 — unaffected by chunking strategy; controlled by the confidence threshold and prompt routing.

**Verdict:** Take the simplification. Implement it as proposed — whole-email chunk as default, parent-child only above 250 words. Mark parent-child as an explicit `# FUTURE:` comment in the chunker so the architectural intent is documented.

---

## Combined impact on the codebase

If you go with both changes, here's what actually changes:

`ingestion/indexer.py` — replace Qdrant client + collection setup with ChromaDB. The BM25 index build stays identical. Upsert becomes `collection.add()`. Dense search becomes `collection.query()`.

`ingestion/chunker.py` — simplify `chunk_email()`: if `word_count(body) <= 250`, emit one chunk record (whole body + metadata header). If `> 250`, run the existing semantic grouping. The `parent_id` / `parent_text` fields can stay in the dataclass but will just be identical to `chunk_id` / `text` for single-chunk emails.

`retrieval/retriever.py` — replace `_dense_search()` and `_enrich_sparse_results()` with ChromaDB equivalents. `_rrf_merge()` is untouched. `retrieve()` signature stays the same.

`retrieval/reranker.py` — `parent_swap()` becomes a no-op for single-chunk emails (parent\_text == chunk text), which simplifies to: skip the Qdrant scroll, just use `context_text = item["text"]` directly. The function can stay but the Qdrant client dependency drops out.

Everything else — `query_processor.py`, `generator.py`, `grounding.py`, `evaluate.py` — is completely untouched.

Want me to go ahead and rewrite the affected files with these two changes?

---

**You**

DOnt write the code as yet, lets work through the plan

---

**Claude**

Good call. What specifically do you want to work through? A few directions we could go:

1. **Data flow end-to-end** — trace a single email and a single query through the revised architecture to verify the design holds before writing anything
2. **ChromaDB API specifics** — nail down exactly how the hybrid search merge works without native sparse support, and what the collection schema looks like
3. **Chunking decision tree** — fully specify the 250-word threshold logic, edge cases (malformed emails, very short emails, exactly-250-word emails), and what the chunk record looks like in each branch
4. **Open questions that could bite you** — things like: does ChromaDB's metadata filtering interact with the `query()` call in a way that affects BM25 merge? What happens to `parent_swap()` in the simplified architecture? How does the eval harness need to change if `source_email_id` maps to a whole-email chunk?

Which of these — or what else — do you want to dig into first?

---

**You**

update the blueprint

---

**Claude**

What aspect of the blueprint do you want updated? The architecture diagram, the full design doc, or both? And do you want it to reflect just the two confirmed changes (ChromaDB + simplified chunking), or are there other decisions from the discussion you want locked in first?

---

**You**

both

---

**Claude**

Got it. Let me redraw the architecture and update the design doc to reflect the two confirmed changes.

---

**You**

I have updated the design spec document based on some of the flags and addressals, I want you to thoroughly review the spec, before I move on to write the plan. You need to flag any irrelevancies, misalignments, or drawbacks, You need to initiate a plan spec review and highlilght the choices that are positive and flag the ones which are negative. Based on this, I will decide the deliverables and the scope for the assignment:

---

**Claude**

Thorough review. I'll go section by section, flag positives and negatives, and give you a clear verdict on each decision.

---

## Parser

**Positive.** The 4-tier cascade is solid. `parse_method` field on `ParsedEmail` is good for debugging malformed handling during eval. `is_stub` instead of skipping is better than the original — you need those emails indexed or the eval will penalise you on Recall@5 for queries that happen to target a stub email.

**Flag — minor.** `is_stub` threshold is "< 20 tokens" but the spec also says "do not skip — flag with lower priority." Lower priority is not implemented anywhere downstream. Either define what lower priority means concretely (lower weight in ChromaDB? deprioritised in reranking?) or drop the claim. As written it's aspirational noise.

---

## Chunker

**Positive.** The structural-first hierarchy is correct. The 256-word threshold for parent-child activation is well-reasoned. The metadata header prepend is the single most important retrieval quality decision in this whole spec — it's correct.

**Flag — significant: Zone segmentation (Stage 2) is overengineered for this corpus.** Detecting greeting / content / action items / closing zones on synthetic 100-word emails adds complexity with marginal payoff. Most emails in this range are a single coherent block — zone segmentation produces 3-4 zones that then immediately get merged back by semantic chunking (Stage 3) because short zones have high cosine similarity. The net effect is extra code, extra latency, and no retrieval improvement. Recommend: strip Stage 2 entirely for emails ≤ 256 words. Only apply zone logic to the long-email path if you have time.

**Flag — significant: LLM metadata enrichment is high-risk for scope.** Enriching 100 emails with Gemini Flash (topic, entities, action items, summary, sentiment) adds ~100 API calls at ingestion, a new dataclass, and downstream storage/filtering complexity. The `summary` as a separate embedded chunk is legitimately useful. The rest (topic, sentiment, action items) are plausible retrieval improvements but untested against your eval metrics. If this enrichment misfires or introduces latency, you won't have time to debug it in a 90-minute assignment. Recommend: defer everything except `summary` embedding. Keep `entities` extraction regex-only (no LLM), used only for the grounding check.

**Flag — minor: `chunk_type: "child" | "whole"` field is fine** but the parent-child path adds a separate ChromaDB collection (`email_parents`) that only gets populated for emails > 256 words. For a 100-email corpus this is maybe 20-30 emails. The join complexity at retrieval time (fetch child → look up parent by `chunk_id`) is non-trivial. The original suggestion was to store `parent_text` directly on the child record in `email_chunks` and skip the second collection entirely. That's still the right call — keep it.

---

## Embedder

**Flag — model name mismatch.** The spec says `gemini-embedding-002` via `google-genai`. The correct current stable model name is `models/text-embedding-004`. `gemini-embedding-002` does not exist as a public endpoint — this will throw an API error on first run. Verify against the [Gemini embedding docs](https://ai.google.dev/gemini-api/docs/embeddings) before coding. We confirmed `text-embedding-004` earlier in this conversation; the spec has drifted from that decision.

**Flag — batch size.** Batch size of 20 is conservative. `text-embedding-004` supports up to 100 texts per batch call. At 20, a 300-chunk corpus makes 15 API calls where 3 would suffice. Not a blocker but wasteful on rate limits.

---

## Vector store

**Flag — two collections is unnecessary complexity.** `email_chunks` + `email_parents` for a corpus where only ~25% of emails trigger the parent-child path. The spec itself acknowledges "for emails ≤ 256 words, `parent_text` is stored directly on the chunk in `email_chunks`." If short emails store parent inline anyway, just store parent inline for all emails and drop `email_parents` entirely. One collection, zero join logic, no `chunk_id` cross-reference at retrieval time.

**Positive.** The indexed metadata fields list is appropriate. `topic` and `entities` from LLM enrichment are useful for ChromaDB `where` filter queries if you implement metadata-filtered retrieval. If you drop LLM enrichment (recommended above), trim these fields accordingly.

---

## Retrieval

**Flag — significant: Multi-query expansion is the most expensive decision in this spec.** 3-5 reformulations × top-10 per reformulation = 30-50 ChromaDB queries per user query, plus 1 Gemini Flash call for the reformulations, plus a potential HyDE call on top. For a 100-query eval run that's 300-500 ChromaDB calls and 100-200 Gemini API calls just for query expansion. At this scale it works, but it burns API quota fast and adds 2-4 seconds of latency per query.

More importantly: **multi-query expansion and HyDE are redundant when used together.** They solve the same problem (vocabulary gap between query and document). HyDE is the stronger technique for this corpus — it generates an email-like hypothetical that directly bridges query phrasing to document style. Multi-query reformulation is better suited for ambiguous or complex queries. Pick one as primary.

**Recommendation:** HyDE as primary (1 LLM call, 1 embed, strong signal). Multi-query as optional fallback only if HyDE retrieval returns < 3 results. This cuts per-query API calls from ~6-8 to ~2-3.

**Positive.** The deduplication by `chunk_id` before reranking is correct and necessary.

**Positive.** The FlashRank reranking step is correctly positioned after merge, not per-source.

---

## Generator

**Positive.** The prompt template is clean and direct. The explicit decline phrase is good. The context formatting (numbered blocks with provenance header) is correct.

**Flag — minor: LLM is now Gemini 2.0 Flash, not Claude.** Earlier in this conversation the generator was confirmed as Claude `claude-sonnet-4-6`. The spec has switched to Gemini Flash for generation. This is a legitimate choice — Gemini Flash is faster and cheaper, and you already have a Gemini API key. But it's a change from the confirmed decision. Declare this explicitly — it affects the `ANTHROPIC_API_KEY` dependency, the `anthropic` Python package, and the two-path prompt routing logic (which was designed around Claude's instruction-following behaviour).

---

## Grounding

**Flag — the LLM judge replaces BERTScore.** Original design had BERTScore (local, ~200ms) + entity check. Spec now uses Gemini Flash as judge (1 API call, ~500ms) + entity check. The tradeoff is real: Gemini judge is more semantically nuanced but adds an API call per query and introduces a failure mode if the judge itself hallucinates a score. BERTScore is deterministic, offline, and free. For a hallucination rate target of ≤ 0.20 on 25 queries, you only need to correctly decline 20 of them — BERTScore is likely sufficient.

**Flag — "replace with decline" is too aggressive.** The current spec says if either grounding check flags → replace answer with decline. This will inflate your "declined" rate and hurt Answer Accuracy on answerable queries that happen to have low BERTScore or trigger the entity check due to paraphrasing. The original design was "flag, don't suppress" — log the flag, return the answer with a warning. For the eval harness this is strictly better: a flagged answer that's correct still counts as a hit; a suppressed answer counts as a miss.

---

## Eval

**Positive.** The metric definitions are correct and match the assignment. Decline detection keyword list is comprehensive.

**Minor flag.** `"I don't have"` in the decline keywords will false-positive on answers like "I don't have the exact date but..." which contain partial information. Tighten to full-phrase matching or add a minimum answer length check before applying substring decline detection.

---

## Summary verdict

| Decision | Status | Action |
| --- | --- | --- |
| ChromaDB, single collection | Keep — drop `email_parents` entirely | Store `parent_text` inline on chunk record |
| Parser cascade + `is_stub` | Keep — remove "lower priority" claim | Either implement it or drop the claim |
| 256-word parent-child threshold | Keep | No change |
| Zone segmentation (Stage 2) | Drop or defer | Not worth the complexity at this corpus size |
| LLM metadata enrichment | Defer everything except `summary` embed | Too risky for scope |
| `gemini-embedding-002` model name | Fix immediately | Correct to `models/text-embedding-004` |
| Batch size 20 | Raise to 64-100 | Unnecessary API call overhead |
| Multi-query + HyDE both primary | Restructure | HyDE primary, multi-query as fallback |
| Generator: Gemini Flash vs Claude | Decide and lock in | Currently contradicts earlier decision |
| LLM grounding judge | Acceptable but risky | BERTScore is safer for scope; LLM judge is fine if you have quota |
| "Replace with decline" on flag | Change to "flag and log" | Suppressing correct answers hurts accuracy metric |
| Decline keyword `"I don't have"` | Tighten | Risk of false-positive on partial answers |

The biggest scope risk is the combination of LLM enrichment at ingestion + multi-query expansion at query time + LLM grounding judge. That's potentially 150-200 Gemini Flash calls for a single eval run. Lock in the generator choice and trim the API call surface before writing code.

---

**You**

Dont think about api calls at this point. Now revisit again, it needs to be a stable and reliable RAG pipeline

---

**Claude**

Good framing. Let me re-review with one lens only: what makes the pipeline stable, reliable, and likely to hit the eval targets.

---

## Parser

**Keep as-is.** The cascade is correct. `is_stub` flag is the right call — don't skip short emails. Remove the "lower priority" language since nothing downstream uses it. `parse_method` field is worth keeping for post-eval debugging.

One addition worth making explicit: the parser should be **idempotent and non-throwing**. Every email path must return a `ParsedEmail` or `None` — never raise. Wrap the entire cascade in a top-level try/except so one corrupt file doesn't abort ingestion.

---

## Chunker

**Stage 1 (structural parse) — keep.** Metadata extraction is correct.

**Stage 2 (zone segmentation) — drop.** The reliability argument against it is stronger than the performance argument. Greeting/closing/zone detection on synthetic emails is heuristic-brittle. A false zone cut on a short email creates a fragment that embeds poorly and retrieves inconsistently. The footer/signature strip is the only part worth keeping — it's a net positive because signature noise actively degrades embedding quality.

**Stage 3 (semantic chunking) — keep, with one fix.** The MiniLM cosine boundary detection is correct for emails > 256 words. The thresholds (< 0.7 cut, > 0.8 extend) need a hard token cap as a safety valve — if cosine similarity stays high for 600 tokens, you still need to cut. Without the cap you risk chunks that exceed the embedding model's context window on pathological emails. Set a hard ceiling at 400 tokens regardless of similarity.

**Stage 4 (parent-child at 256 words) — keep, simplified.** Drop the `email_parents` second collection. Store `parent_text` directly on every chunk record in `email_chunks`. For whole-email chunks (≤ 256 words), `parent_text == chunk_text`. For child chunks (> 256 words), `parent_text` is the expanded context window. This eliminates the cross-collection join at retrieval time entirely, which is a significant reliability win — fewer failure points.

**Stage 5 (metadata-augmented header) — keep, non-negotiable.** This is the highest-leverage reliability decision in the entire pipeline. Queries like "who sent the meeting request" or "what did Alice email about on Sept 3" are only reliably answerable if the header is embedded with the chunk. Without it, the embedding captures body semantics only and metadata queries fail silently.

**LLM metadata enrichment — keep `summary` only, drop the rest.** `summary` as a separately embedded chunk per email is a genuine reliability win: it gives the retriever a semantically compressed representation that matches question-style queries better than raw body text. Topic, sentiment, action items — drop. They add ingestion complexity and their downstream impact on Recall@5 is speculative. `entities` extraction stays but moves to regex-only, used only in the grounding check.

---

## Embedder

**Fix the model name — this is a hard reliability issue.** `gemini-embedding-002` does not exist. The correct identifier is `models/text-embedding-004`. This breaks ingestion on first run, which is the worst possible failure mode.

**Raise batch size to 64.** The `text-embedding-004` API supports up to 100 texts per call. Batch size 20 is unnecessarily fragile — more calls means more retry surface area. Larger batches with proper retry logic are more reliable than many small calls.

**Keep retry with exponential backoff.** Rate limit errors are the most common transient failure in embedding pipelines. The backoff must be on the embedder, not the caller.

**One precision point on task types.** `RETRIEVAL_DOCUMENT` for chunk embedding, `RETRIEVAL_QUERY` for query embedding. The `summary` chunks should use `RETRIEVAL_DOCUMENT`. This is Gemini-specific and genuinely improves retrieval alignment — worth making explicit in the embedder interface.

---

## Vector store

**Single collection — confirmed.** `email_chunks` only. `parent_text` stored as a payload field on every chunk record. The `email_parents` collection is removed. This is the right call for reliability: one collection means one failure surface, no join logic, no orphaned records if ingestion partially fails.

**ChromaDB persistence mode.** Make the persist directory configurable via `config.py` and call `client.persist()` explicitly after ingestion. ChromaDB's default in-memory mode loses all data on process exit — a subtle but catastrophic failure for a two-step pipeline (ingest then query).

**Metadata field index.** Keep `email_id`, `from_addr`, `subject`, `date`, `is_malformed`, `is_stub`, `chunk_type`. Drop `topic`, `sentiment`, `action_items` since LLM enrichment is being trimmed. Keep `entities` as a stored field (not indexed for filtering — just payload for the grounding check).

---

## Retrieval

**Query expansion — restructure.** The current spec has multi-query (3-5 reformulations) as primary with HyDE as fallback. Flip this:

- **Primary: HyDE.** One Gemini Flash call generates a hypothetical email excerpt. Embed it concatenated with the original query. Single embed call, strong vocabulary bridge, consistent latency.
- **Fallback: multi-query.** Only trigger if top-1 rerank score is below a confidence threshold after HyDE retrieval. Generates 2-3 reformulations, deduplicates, re-ranks. This path should be rare on a well-formed corpus.

The reason this ordering is more reliable: HyDE produces a single deterministic retrieval path. Multi-query produces 3-5 paths that need deduplication, and deduplication failures (duplicate chunks with different IDs) silently degrade reranking quality. HyDE first is the lower-variance choice.

**BM25 + dense hybrid — keep.** This is not negotiable for reliability. Dense-only retrieval systematically misses exact name/date matches. Given that many queries in a workplace email corpus are of the form "what did Bob say about the Henderson account on Tuesday," BM25 is essential. RRF merge is the correct fusion strategy — parameter-free, robust.

**FlashRank reranking — keep.** Position it after RRF merge on the deduplicated candidate pool. Top-5 output. This is a reliability win: the cross-encoder scores query-chunk relevance directly rather than relying on cosine similarity alone.

**Parent swap at reranking output.** After reranking identifies top-5 child chunks, swap in `parent_text` for context assembly. This is now a simple field access (`chunk["parent_text"]`) not a collection join, because of the single-collection decision above.

---

## Generator

**Lock in the model choice.** The spec currently says Gemini 2.0 Flash but earlier we confirmed Claude `claude-sonnet-4-6`. These require different clients, different API keys, and different prompt tuning. Pick one and make it the only generator. The decision criteria: if you have an Anthropic key, Claude is slightly more reliable on instruction-following for the strict grounded-answer prompt. If you want to use a single API key (Gemini for everything), Gemini Flash is fine. Either is reliable enough. **But decide now and lock it in across `config.py`, `generator.py`, and `grounding.py`.**

**Two-path prompt routing — keep, it's the right reliability decision.** High-confidence path (top rerank score ≥ threshold): grounded answer prompt. Low-confidence path (below threshold): explicit decline prompt. The routing happens before generation, not after. This is more reliable than a single prompt with an instruction to "say I don't know."

**Prompt template — one concrete improvement.** Add an explicit instruction for the unanswerable case directly in the answerable-path prompt as a fallback:

```
If after reading the context you cannot find a direct answer,
respond with: "I cannot find this information in the available emails."
Do not guess.
```

This covers the case where the routing threshold is miscalibrated and an unanswerable query slips through to the answerable prompt.

---

## Grounding

**Flag-and-log, not replace-and-decline.** The current spec's "replace with decline if either check flags" actively hurts Answer Accuracy. A paraphrased correct answer will often fail entity overlap (the answer uses "Alice" where the chunk says "Alice Johnson") and get incorrectly declined. Flag the answer, log the reason, return it anyway. The eval harness will correctly score it as a hit if the reference substring is present.

**Entity check — keep, tighten the threshold.** 30% unsupported entity tolerance is reasonable but the regex needs to exclude stopwords and common words from the entity set. "The", "I", "was" will never appear as entities but the regex for capitalized words will catch sentence-initial capitalisation. Use a minimum entity length of 3 characters and require at least one letter.

**LLM judge vs BERTScore — make a decision.** The spec says LLM judge (Gemini Flash, 1-5 scale). The earlier design said BERTScore (local, deterministic). For reliability, BERTScore is strictly better: deterministic, no API dependency, no quota, ~200ms on CPU. The LLM judge is more nuanced but introduces a non-deterministic failure mode in the grounding layer — the last place you want it. Recommendation: BERTScore as the grounding check, LLM judge as an optional logging signal only. If you want to use the LLM judge for the final decision, make the threshold generous (≥ 2 out of 5, not ≥ 3) to avoid over-declining.

---

## Eval

**Metric definitions are correct — no changes needed.**

**Decline detection — tighten `"I don't have"`.** Replace with `"I don't have information"` as the minimum phrase. The bare `"I don't have"` false-positives on partial answers.

**One missing reliability check in eval:** after the run, log the distribution of `top_rerank_score` values across answerable and unanswerable queries. If the distributions overlap significantly, your confidence threshold needs adjustment. This diagnostic is cheap and will tell you immediately whether the two-path routing is working.

---

## Consolidated spec state

Here's the clean locked-in decision set:

| Component | Decision | Status |
| --- | --- | --- |
| Parser | 4-tier cascade, idempotent, `is_stub` flag, no "lower priority" | Locked |
| Zone segmentation | Dropped. Footer/signature strip only | Locked |
| Chunking threshold | 256 words: whole-email chunk vs semantic child chunks | Locked |
| Parent-child store | Single collection, `parent_text` inline on chunk record | Locked |
| Metadata header | Prepended to every chunk before embedding | Locked |
| LLM enrichment | `summary` only, embedded as separate chunk per email | Locked |
| Entity extraction | Regex-only, used for grounding check | Locked |
| Embedding model | `models/text-embedding-004`, 768-d, batch 64, task-type differentiation | Locked |
| Vector store | ChromaDB, single collection `email_chunks`, persistent | Locked |
| Query expansion | HyDE primary (1 LLM call), multi-query fallback if top score < threshold | Locked |
| Hybrid retrieval | Dense (ChromaDB) + BM25 (rank\_bm25) + RRF merge | Locked |
| Reranking | FlashRank ms-marco-MiniLM-L-12-v2, top-5, parent swap via field access | Locked |
| Generator | **Decide: Claude claude-sonnet-4-6 or Gemini 2.0 Flash — one key, one client** | Needs decision |
| Prompt routing | Two-path (confidence threshold gate before generation) | Locked |
| Grounding | Entity check (flag) + BERTScore (flag) — flag-and-log, never replace | Locked |
| Decline keywords | Tighten `"I don't have"` to `"I don't have information"` | Locked |
| Eval diagnostics | Add rerank score distribution logging | Locked |

One open item remaining: generator model. Everything else is decided. What's the call on generator — Claude or Gemini?

---

**You**

Addressing these concerns, and updating the plan. Spin up a plan review and suggest the scope and deliverable as per the problem statement and the plan:

PLan: <attached>

---

**Claude**

Reviewing the updated spec first, then scoping the deliverable.

---

## Plan review — remaining issues

**Three issues still open from last review.**

`gemini-embedding-001` is still wrong. The correct identifier is `models/text-embedding-004`. This will fail on first API call. Fix it in `config.py` before anything else.

Batch size is still 20. Raise to 64. This isn't a correctness issue but at 20 you're making 15 API calls where 3-4 suffice, which adds unnecessary retry surface during ingestion.

`email_parents` second collection is still in the spec (Section 4). The previous review locked this as "drop — store `parent_text` inline on chunk record in `email_chunks`." The spec body acknowledges this for short emails but still creates the second collection for long emails. This is the dual-store complexity you said you wanted to avoid. **Drop `email_parents` entirely. Store `parent_text` as a metadata field on every record in `email_chunks`, whether the email is short or long.** One collection, zero joins.

**Two issues partially addressed but not cleanly resolved.**

Zone segmentation is still in the spec as Stage 2 of the chunker. The previous review recommended dropping it except for footer/signature stripping. The spec still describes greeting detection, action item zone, closing zone. For a 90-minute assignment targeting 100 synthetic emails this is code you'll write and never verify is correct. **Keep only the footer/signature strip. Remove greeting, closing, and action item zone detection entirely.**

The grounding gate still says "replace with decline if either check flags." This will hurt Answer Accuracy. The flag-and-log decision was locked last review. **Change the decision logic: flag in the response metadata, return the answer regardless. Never suppress a generated answer.**

**One new concern.**

The LLM judge grounding check (Gemini Flash, 1-5 scale) combined with "replace with decline" is the most likely single cause of a failed Answer Accuracy metric. A paraphrased but correct answer will often score 2-3 on a strict LLM judge. If you keep the LLM judge at all, it must be logging-only. The entity overlap check is the only grounding gate that should influence the answer.

**Everything else is clean.** HyDE primary + multi-query fallback is correctly structured. Two-path prompt routing is correct. Decline phrase matching is now properly tightened. Parser cascade is solid. `parse_method` and `is_stub` fields are good. The `summary` as a separately embedded chunk per email is the right call and will meaningfully help Recall@5 on question-style queries.

---

## Scope and deliverable recommendation

Given the assignment constraints (90 minutes, 100 emails, three eval metrics), here is what should be in scope and what should not.

**In scope — required for eval targets.**

The parser with full malformed cascade. This is non-negotiable — 12% malformed emails means roughly 12 emails that could sink Recall@5 if skipped.

The chunker with footer strip, 256-word threshold, semantic grouping above threshold, metadata header on every chunk, and `parent_text` inline on the chunk record. The `summary` chunk per email is also in scope — one Gemini Flash call per email during ingestion, embedded separately, gives the retriever a compressed semantic representation that helps question-style queries.

The embedder with `models/text-embedding-004`, task-type differentiation, batch 64, exponential backoff.

ChromaDB single collection, persistent, with the metadata fields listed minus `topic`, `sentiment`, `action_items` (those are dropped with LLM enrichment).

HyDE retrieval (primary) with multi-query fallback (< 3 results trigger). BM25 hybrid via `rank_bm25`. RRF merge. FlashRank reranking. Parent swap via field access on the single collection.

Gemini 2.0 Flash for generation. Two-path prompt routing. The answerable-path prompt includes the fallback decline instruction.

Entity overlap grounding check — flag only, never suppress. BERTScore as the faithfulness check — flag only, never suppress. LLM judge — logging only, no decision authority.

`eval.py` as a separate script. Recall@5, Answer Accuracy, Hallucination Rate. Rerank score distribution logged alongside metrics.

**Out of scope — defer these.**

Zone segmentation beyond footer strip. LLM enrichment beyond `summary`. `email_parents` second collection. LLM grounding judge as a decision gate. Multi-tenancy, access control, any async/streaming path.

---

## Final locked spec summary

| Component | Decision |
| --- | --- |
| Embedding model | `models/text-embedding-004`, 768-d, batch 64, task-type differentiation |
| Vector store | ChromaDB, single collection `email_chunks`, persistent on disk |
| Parser | 4-tier cascade, idempotent, `is_stub` flag, `parse_method` field |
| Zone handling | Footer/signature strip only. No greeting/closing/action-item zones |
| Chunking | ≤ 256 words → single whole-email chunk. > 256 words → semantic child chunks (MiniLM, hard cap 400 tok) |
| Parent store | `parent_text` inline on chunk record. No second collection |
| Metadata header | Prepended to every chunk before embedding |
| LLM enrichment | `summary` only, embedded as separate chunk per email |
| Entity extraction | Regex-only, minimum 3 chars, used for grounding flag |
| Query expansion | HyDE primary (Gemini Flash, 1 call). Multi-query fallback if top-1 rerank score < threshold |
| Hybrid retrieval | Dense (ChromaDB) + BM25 (rank\_bm25) + RRF merge |
| Reranking | FlashRank ms-marco-MiniLM-L-12-v2, top-5, parent swap via field access |
| Generator | Gemini 2.0 Flash, two-path prompt routing |
| Grounding | Entity check + BERTScore — both flag-and-log only, never suppress |
| LLM judge | Logging only, no decision authority |
| Eval | Separate `eval.py`, three metrics + rerank score distribution |

This is a stable, implementable pipeline. Everything out-of-scope is documented as a `# FUTURE:` comment in the relevant module so the architectural intent is visible to the reviewer. Ready to write code when you are.

---
