import os
from dotenv import load_dotenv

load_dotenv()

# API
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# Models
EMBEDDING_MODEL = "gemini-embedding-001"  # Gemini only (Anthropic has no embeddings)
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

# Rate limiting / retry
MAX_RETRIES = 5
RETRY_BASE_DELAY = 2  # seconds, exponential backoff: 2, 4, 8, 16, 32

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
