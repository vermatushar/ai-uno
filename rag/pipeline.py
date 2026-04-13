"""RAG Pipeline orchestrator: ingest() and query() entry points."""

from rag.config import CHROMA_PERSIST_DIR
from rag.parser import load_emails
from rag.chunker import chunk_email, Chunk, _build_metadata_prefix, _build_metadata_dict
from rag.enricher import enrich_emails_batch
from rag.embedder import embed_texts
from rag.store import VectorStore
from rag.retriever import retrieve
from rag.generator import generate_answer
from rag.grounding import check_grounding


class RAGPipeline:
    def __init__(self, chroma_dir: str | None = None, skip_enrichment: bool = False):
        self.store = VectorStore(persist_dir=chroma_dir or CHROMA_PERSIST_DIR)
        self.skip_enrichment = skip_enrichment

    def ingest(self, emails_dir: str) -> dict:
        """Full ingestion pipeline: parse -> enrich -> chunk -> embed -> store."""
        print(f"Parsing emails from {emails_dir}...")
        emails = load_emails(emails_dir)
        print(
            f"  Parsed {len(emails)} emails "
            f"({sum(1 for e in emails if e.is_malformed)} malformed, "
            f"{sum(1 for e in emails if e.is_stub)} stubs)"
        )

        if self.skip_enrichment:
            print("Skipping LLM metadata enrichment (skip_enrichment=True)...")
            enrichments = {}
        else:
            print("Enriching emails with LLM metadata...")
            enrichments = enrich_emails_batch(emails)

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

        # Summary chunks — one per email that has a non-empty summary
        summary_chunks = []
        for email in emails:
            enriched = enrichments.get(email.email_id)
            if enriched and enriched.summary:
                prefix = _build_metadata_prefix(email)
                summary_chunk = Chunk(
                    chunk_id=f"{email.email_id}_summary",
                    email_id=email.email_id,
                    chunk_text=f"{prefix}\nSummary: {enriched.summary}",
                    parent_text=f"{prefix}\nSummary: {enriched.summary}",
                    metadata={
                        **_build_metadata_dict(email),
                        "zone": "summary",
                        "topic": enriched.topic,
                        "entities": ", ".join(enriched.entities),
                        "sentiment": enriched.sentiment,
                    },
                    chunk_type="whole",
                )
                summary_chunks.append(summary_chunk)

        all_chunks.extend(summary_chunks)
        print(
            f"  Created {len(all_chunks)} chunks "
            f"({len(summary_chunks)} summary chunks)"
        )

        print("Embedding chunks...")
        texts = [c.chunk_text for c in all_chunks]
        embeddings = embed_texts(texts)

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
        """Full query pipeline: retrieve -> generate -> ground."""
        retrieved = retrieve(query_text, self.store)
        raw_answer = generate_answer(query_text, retrieved)
        final_answer = check_grounding(raw_answer, retrieved)
        grounding_accepted = final_answer == raw_answer

        return {
            "query": query_text,
            "answer": final_answer,
            "retrieved": retrieved,
            "retrieved_email_ids": list(set(r["email_id"] for r in retrieved)),
            "grounding_accepted": grounding_accepted,
            "raw_answer": raw_answer,
        }
