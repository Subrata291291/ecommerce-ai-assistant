
import re

from rank_bm25 import BM25Okapi

from app.rag.ingestion.loader import load_policies
from app.rag.ingestion.chunker import create_policy_chunks


def tokenize(text: str) -> list[str]:
    """Convert text into lowercase word tokens."""
    return re.findall(r"\b\w+\b", text.lower())


def build_bm25_index():
    # 1. Load policies
    policies = load_policies()

    # 2. Generate chunks
    chunks = create_policy_chunks(policies)

    if not chunks:
        raise ValueError("No policy chunks available for BM25.")

    # 3. Tokenize every chunk
    tokenized_corpus = [
        tokenize(chunk["text"])
        for chunk in chunks
    ]

    # 4. Build BM25 index
    bm25 = BM25Okapi(tokenized_corpus)

    return bm25, chunks


def bm25_search(
    query: str,
    top_k: int = 5,
) -> list[dict]:

    if not query or not query.strip():
        raise ValueError("Search query cannot be empty.")

    if top_k < 1:
        raise ValueError("top_k must be greater than zero.")

    # Build index
    bm25, chunks = build_bm25_index()

    # Tokenize query
    query_tokens = tokenize(query.strip())

    # Calculate BM25 scores
    scores = bm25.get_scores(query_tokens)

    # Sort chunk indexes by descending score
    ranked_indexes = sorted(
        range(len(scores)),
        key=lambda index: scores[index],
        reverse=True,
    )

    # Return top results
    results = []

    for index in ranked_indexes[:top_k]:
        results.append({
            "score": float(scores[index]),
            "text": chunks[index]["text"],
            "metadata": chunks[index]["metadata"],
        })

    return results
