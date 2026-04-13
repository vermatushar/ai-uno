"""Evaluation script: Recall@5, Answer Accuracy, Hallucination Rate."""

import json
import os
import sys
import time

from rag.config import TEST_QUERIES_PATH
from rag.grounding import _is_decline as is_decline
from rag.pipeline import RAGPipeline


def run_evaluation(pipeline: RAGPipeline, queries_path: str) -> dict:
    """Run evaluation against gold-labeled test queries.

    Supports two JSON formats:
    - Flat array: [{"query": ..., "answerable": ..., "source_email_id": ...}, ...]
    - Wrapped:    {"queries": [{"query": ..., "answerable": ..., "source_emails": [...]}]}

    source_emails entries like "email_003.txt" are normalized to "email_003" for matching.
    """
    with open(queries_path, "r") as f:
        raw = json.load(f)

    # Support both flat array and {"queries": [...]} formats
    if isinstance(raw, list):
        test_queries = raw
    elif isinstance(raw, dict) and "queries" in raw:
        test_queries = raw["queries"]
    else:
        raise ValueError(f"Unexpected test_queries.json format: {type(raw)}")

    answerable = [q for q in test_queries if q.get("answerable", True)]
    unanswerable = [q for q in test_queries if not q.get("answerable", True)]

    print(
        f"Running evaluation on {len(test_queries)} queries "
        f"({len(answerable)} answerable, {len(unanswerable)} unanswerable)"
    )
    print("=" * 60)

    recall_hits = 0
    accuracy_hits = 0
    hallucination_count = 0
    results_log = []
    start_time = time.time()

    for i, q in enumerate(answerable):
        query_text = q["query"]
        # Support both "source_email_id" (single) and "source_emails" (list of filenames)
        source_ids = []
        if "source_emails" in q:
            source_ids = [os.path.splitext(s)[0] for s in q["source_emails"]]
        elif "source_email_id" in q:
            source_ids = [q["source_email_id"]]
        reference = q.get("reference_answer", "") or ""

        result = pipeline.query(query_text)
        answer = result["answer"]
        retrieved_ids = result["retrieved_email_ids"]

        recall_hit = any(sid in retrieved_ids for sid in source_ids)
        if recall_hit:
            recall_hits += 1

        accuracy_hit = reference.lower() in answer.lower() if reference else False
        if accuracy_hit:
            accuracy_hits += 1

        results_log.append({
            "query": query_text,
            "type": "answerable",
            "recall_hit": recall_hit,
            "accuracy_hit": accuracy_hit,
            "source_ids": source_ids,
            "retrieved_ids": retrieved_ids,
            "reference": reference,
            "answer": answer,
        })
        print(
            f"  [{i+1}/{len(answerable)}] "
            f"Recall={'Y' if recall_hit else 'N'} "
            f"Accuracy={'Y' if accuracy_hit else 'N'} | "
            f"{query_text[:60]}..."
        )

    for i, q in enumerate(unanswerable):
        query_text = q["query"]
        result = pipeline.query(query_text)
        answer = result["answer"]

        is_hallucination = not is_decline(answer)
        if is_hallucination:
            hallucination_count += 1

        results_log.append({
            "query": query_text,
            "type": "unanswerable",
            "hallucinated": is_hallucination,
            "answer": answer,
        })
        print(
            f"  [U{i+1}/{len(unanswerable)}] "
            f"Hallucination={'Y' if is_hallucination else 'N'} | "
            f"{query_text[:60]}..."
        )

    elapsed = time.time() - start_time

    recall_at_5 = recall_hits / len(answerable) if answerable else 0
    answer_accuracy = accuracy_hits / len(answerable) if answerable else 0
    hallucination_rate = hallucination_count / len(unanswerable) if unanswerable else 0

    print("\n" + "=" * 60)
    print("EVALUATION RESULTS")
    print("=" * 60)
    print(f"| {'Metric':<25} | {'Score':>8} | {'Target':>8} | {'Pass?':>5} |")
    print(f"|{'-'*27}|{'-'*10}|{'-'*10}|{'-'*7}|")
    print(
        f"| {'Recall@5':<25} | {recall_at_5:>8.4f} | {'>= 0.80':>8} | "
        f"{'Y' if recall_at_5 >= 0.80 else 'N':>5} |"
    )
    print(
        f"| {'Answer Accuracy':<25} | {answer_accuracy:>8.4f} | {'>= 0.75':>8} | "
        f"{'Y' if answer_accuracy >= 0.75 else 'N':>5} |"
    )
    print(
        f"| {'Hallucination Rate':<25} | {hallucination_rate:>8.4f} | {'<= 0.20':>8} | "
        f"{'Y' if hallucination_rate <= 0.20 else 'N':>5} |"
    )
    print("=" * 60)
    print(f"Time: {elapsed:.1f}s | Queries: {len(test_queries)}")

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
