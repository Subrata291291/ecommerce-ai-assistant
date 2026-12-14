
from typing import Any


def reciprocal_rank_fusion(
    dense_results: list[dict[str, Any]],
    bm25_results: list[dict[str, Any]],
    k: int = 60,
    top_k: int = 5,
) -> list[dict[str, Any]]:

    if k < 1:
        raise ValueError("k must be greater than zero.")

    if top_k < 1:
        raise ValueError("top_k must be greater than zero.")

    fused_results = {}

    # Process both retrieval result lists
    for results in (dense_results, bm25_results):

        for rank, result in enumerate(results, start=1):

            metadata = result["metadata"]

            # Stable identity for each policy chunk
            chunk_id = (
                f"{metadata['policy_id']}:"
                f"{metadata['section_id']}:"
                f"{metadata['chunk_index']}"
            )

            if chunk_id not in fused_results:
                fused_results[chunk_id] = {
                    "id": chunk_id,
                    "text": result["text"]
                    if "text" in result
                    else metadata["text"],
                    "metadata": metadata,
                    "rrf_score": 0.0,
                }

            # Reciprocal Rank Fusion score
            fused_results[chunk_id]["rrf_score"] += (
                1.0 / (k + rank)
            )

    # Sort by combined RRF score
    ranked_results = sorted(
        fused_results.values(),
        key=lambda item: item["rrf_score"],
        reverse=True,
    )

    return ranked_results[:top_k]
