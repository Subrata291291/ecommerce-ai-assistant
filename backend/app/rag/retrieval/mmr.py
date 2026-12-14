
import math

from app.rag.embeddings.gemini import embed_query
from app.rag.vector_store.upsert import fetch_policy_vectors


def cosine_similarity(
    vector_a: list[float],
    vector_b: list[float],
) -> float:

    dot_product = sum(
        a * b for a, b in zip(vector_a, vector_b)
    )

    norm_a = math.sqrt(sum(a * a for a in vector_a))
    norm_b = math.sqrt(sum(b * b for b in vector_b))

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return dot_product / (norm_a * norm_b)


def mmr_select(
    query: str,
    candidates: list[dict],
    top_k: int = 5,
    lambda_mult: float = 0.7,
) -> list[dict]:

    if not query or not query.strip():
        raise ValueError("Query cannot be empty.")

    if not 0 <= lambda_mult <= 1:
        raise ValueError("lambda_mult must be between 0 and 1.")

    if top_k < 1:
        raise ValueError("top_k must be greater than zero.")

    if not candidates:
        return []

    # 1. Generate query embedding
    query_vector = embed_query(query.strip())

    # 2. Fetch existing candidate embeddings from Pinecone
    candidate_ids = [item["id"] for item in candidates]

    stored_vectors = fetch_policy_vectors(candidate_ids)

    # Keep only candidates whose vectors were found
    available_candidates = [
        item for item in candidates
        if item["id"] in stored_vectors
    ]

    if not available_candidates:
        return []

    # 3. Calculate query relevance for every candidate
    relevance_scores = {
        item["id"]: cosine_similarity(
            query_vector,
            stored_vectors[item["id"]],
        )
        for item in available_candidates
    }

    selected = []
    remaining = available_candidates.copy()

    # 4. Iteratively select relevant and diverse documents
    while remaining and len(selected) < top_k:

        best_candidate = None
        best_score = float("-inf")

        for candidate in remaining:
            candidate_id = candidate["id"]

            relevance = relevance_scores[candidate_id]

            if selected:
                max_similarity = max(
                    cosine_similarity(
                        stored_vectors[candidate_id],
                        stored_vectors[selected_item["id"]],
                    )
                    for selected_item in selected
                )
            else:
                max_similarity = 0.0

            mmr_score = (
                lambda_mult * relevance
                - (1 - lambda_mult) * max_similarity
            )

            if mmr_score > best_score:
                best_score = mmr_score
                best_candidate = candidate

        best_candidate = best_candidate.copy()
        best_candidate["mmr_score"] = best_score

        selected.append(best_candidate)
        remaining.remove(
            next(
                item for item in remaining
                if item["id"] == best_candidate["id"]
            )
        )

    return selected
