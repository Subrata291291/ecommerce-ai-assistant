
from app.rag.retrieval.query_rewriter import rewrite_query
from app.rag.retrieval.hybrid import hybrid_search
from app.rag.retrieval.mmr import mmr_select
from app.rag.retrieval.local_reranker import rerank_documents


def get_expanded_queries(original_query: str) -> list[str]:
    """
    Expand broad return-policy questions into focused retrieval queries.
    Specific questions continue using the normal retrieval flow.
    """

    normalized_query = original_query.lower().strip()

    broad_return_phrases = [
        "return policy",
        "return policies",
        "return rules",
        "how can i return",
        "how do i return",
        "what is your return",
        "what are your return",
        "return and refund policy",
    ]

    is_broad_return_query = any(
        phrase in normalized_query
        for phrase in broad_return_phrases
    )

    if not is_broad_return_query:
        return [original_query]

    return [
        original_query,
        "Return eligibility conditions and time limit",
        "Return request procedure and required information",
        "Return shipping charges and who pays return shipping",
        "Exchange rules and exchange eligibility",
        "Damaged defective or incorrect product reporting procedure",
        "Refund eligibility approval and refund processing time",
    ]


def merge_retrieval_results(
    retrieval_results: list[list[dict]],
) -> list[dict]:
    """
    Merge results from multiple retrieval queries.
    Deduplicate using the existing chunk ID.
    """

    merged_results = {}

    for results in retrieval_results:
        for result in results:
            chunk_id = result["id"]

            if chunk_id not in merged_results:
                merged_results[chunk_id] = result.copy()
            else:
                existing_score = merged_results[chunk_id].get(
                    "rrf_score", 0.0
                )
                new_score = result.get("rrf_score", 0.0)

                merged_results[chunk_id]["rrf_score"] = (
                    existing_score + new_score
                )

    return sorted(
        merged_results.values(),
        key=lambda item: item.get("rrf_score", 0.0),
        reverse=True,
    )


def retrieve_policy_context(
    query: str,
    top_k: int = 5,
    candidate_k: int = 10,
    lambda_mult: float = 0.7,
) -> list[dict]:

    if not query or not query.strip():
        raise ValueError("Search query cannot be empty.")

    if top_k < 1 or candidate_k < 1:
        raise ValueError("top_k and candidate_k must be positive.")

    if top_k > candidate_k:
        raise ValueError("top_k cannot exceed candidate_k.")

    original_query = query.strip()

    # 1. Query Rewriting
    search_query = rewrite_query(original_query)

    if not search_query or not search_query.strip():
        search_query = original_query

    # 2. Broad-query expansion
    expanded_queries = get_expanded_queries(original_query)

    search_queries = list(
        dict.fromkeys([search_query.strip(), *expanded_queries])
    )

    # 3. Hybrid Retrieval for every query
    retrieval_results = []

    for search_text in search_queries:
        candidates = hybrid_search(
            query=search_text,
            top_k=candidate_k,
            candidate_k=candidate_k,
        )

        if candidates:
            retrieval_results.append(candidates)

    if not retrieval_results:
        return []

    # 4. Merge and deduplicate candidates
    candidates = merge_retrieval_results(retrieval_results)

    if not candidates:
        return []

    # 5. MMR Selection using original query
    diverse_candidates = mmr_select(
        query=original_query,
        candidates=candidates,
        top_k=len(candidates),
        lambda_mult=lambda_mult,
    )

    if not diverse_candidates:
        return []

    # 6. Cross-Encoder Reranking using original query
    results = rerank_documents(
        query=original_query,
        candidates=diverse_candidates,
        top_n=top_k,
    )

    return results
