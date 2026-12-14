
from functools import lru_cache

import cohere

from app.config import settings


@lru_cache(maxsize=1)
def get_cohere_client():

    if not settings.cohere_api_key:
        raise RuntimeError("COHERE_API_KEY is not configured.")

    return cohere.ClientV2(
        api_key=settings.cohere_api_key
    )



def rerank_documents(
    query: str,
    candidates: list[dict],
    top_n: int = 5,
) -> list[dict]:

    if not query or not query.strip():
        raise ValueError("Query cannot be empty.")

    if top_n < 1:
        raise ValueError("top_n must be greater than zero.")

    if not candidates:
        return []

    documents = [
        candidate["text"]
        for candidate in candidates
    ]

    response = get_cohere_client().rerank(
        model=settings.cohere_rerank_model,
        query=query.strip(),
        documents=documents,
        top_n=min(top_n, len(documents)),
    )

    reranked_results = []

    for result in response.results:
        candidate = candidates[result.index].copy()

        candidate["cohere_score"] = result.relevance_score

        reranked_results.append(candidate)

    return reranked_results
