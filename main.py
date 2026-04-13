"""CLI entry point for the Mini RAG System."""

import sys

from rag.config import EMAILS_DIR, TEST_QUERIES_PATH
from rag.pipeline import RAGPipeline


def cmd_ingest(pipeline: RAGPipeline):
    result = pipeline.ingest(EMAILS_DIR)
    print(f"\nIngestion complete:")
    print(f"  Emails parsed: {result['emails_parsed']}")
    print(f"  Chunks created: {result['chunks_created']}")
    print(f"  Malformed emails: {result['malformed']}")
    print(f"  Stub emails: {result['stubs']}")


def cmd_query(pipeline: RAGPipeline, query_text: str):
    result = pipeline.query(query_text)
    print(f"\nQuery: {result['query']}")
    print(f"Answer: {result['answer']}")
    print(f"Retrieved from: {result['retrieved_email_ids']}")
    print(f"Grounding accepted: {result['grounding_accepted']}")


def cmd_eval(pipeline: RAGPipeline):
    from eval import run_evaluation
    run_evaluation(pipeline, TEST_QUERIES_PATH)


def main():
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python main.py ingest              — Ingest emails into vector store")
        print('  python main.py query "<question>"   — Ask a question')
        print("  python main.py eval                 — Run evaluation on test queries")
        sys.exit(1)

    # Check for --skip-enrichment flag
    skip_enrichment = "--skip-enrichment" in sys.argv
    args = [a for a in sys.argv if a != "--skip-enrichment"]

    command = args[1]
    pipeline = RAGPipeline(skip_enrichment=skip_enrichment)

    if command == "ingest":
        cmd_ingest(pipeline)
    elif command == "query":
        if len(args) < 3:
            print('Error: provide a query string. Usage: python main.py query "Who approved the budget?"')
            sys.exit(1)
        cmd_query(pipeline, args[2])
    elif command == "eval":
        cmd_eval(pipeline)
    else:
        print(f"Unknown command: {command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
