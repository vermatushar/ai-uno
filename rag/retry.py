"""Retry with exponential backoff for Gemini API rate limits."""

import time
import functools

from rag.config import MAX_RETRIES, RETRY_BASE_DELAY


def retry_on_rate_limit(func):
    """Decorator: retry on 429/ResourceExhausted with exponential backoff."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        for attempt in range(MAX_RETRIES):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                error_str = str(e)
                if "429" in error_str or "RESOURCE_EXHAUSTED" in error_str:
                    delay = RETRY_BASE_DELAY * (2 ** attempt)
                    print(f"  Rate limited, retrying in {delay}s (attempt {attempt + 1}/{MAX_RETRIES})...")
                    time.sleep(delay)
                else:
                    raise
        # Final attempt without catching
        return func(*args, **kwargs)
    return wrapper
