
from app.rag.retrieval.dense import dense_search
from app.rag.retrieval.bm25 import bm25_search
from app.rag.retrieval.rrf import reciprocal_rank_fusion


def hybrid_search(
    query: str,
    top_k: int = 5,
    candidate_k: int = 10,
) -> list[dict]:

    if not query or not query.strip():
        raise ValueError("Search query cannot be empty.")

    if top_k < 1 or candidate_k < 1:
        raise ValueError("top_k and candidate_k must be positive.")

    # 1. Dense retrieval
    dense_results = dense_search(
        query=query,
        top_k=candidate_k,
    )

    # 2. BM25 retrieval
    bm25_results = bm25_search(
        query=query,
        top_k=candidate_k,
    )

    # 3. Combine results using RRF
    hybrid_results = reciprocal_rank_fusion(
        dense_results=dense_results,
        bm25_results=bm25_results,
        top_k=top_k,
    )

    return hybrid_results
