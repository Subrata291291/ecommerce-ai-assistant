
from typing import Any

from app.rag.vector_store.pinecone import get_policy_index


EMBEDDING_DIMENSION = 3072
POLICY_NAMESPACE = "policies"


def upsert_policy_vectors(
    vectors: list[dict[str, Any]],
    namespace: str = POLICY_NAMESPACE,
) -> dict:

    if not vectors:
        raise ValueError("Vectors list cannot be empty.")

    for vector in vectors:
        if not vector.get("id"):
            raise ValueError("Every vector must have an ID.")

        values = vector.get("values")

        if values is None or len(values) != EMBEDDING_DIMENSION:
            raise ValueError(
                f"Every vector must contain {EMBEDDING_DIMENSION} dimensions."
            )

        if not isinstance(vector.get("metadata"), dict):
            raise ValueError("Every vector must contain metadata.")

    index = get_policy_index()

    response = index.upsert(
        vectors=vectors,
        namespace=namespace,
    )

    return {
        "upserted_count": response.upserted_count,
        "namespace": namespace,
    }


def search_policy_vectors(
    query_vector: list[float],
    top_k: int = 5,
    namespace: str = POLICY_NAMESPACE,
    metadata_filter: dict | None = None,
) -> dict:

    if len(query_vector) != EMBEDDING_DIMENSION:
        raise ValueError(
            f"Query vector must have {EMBEDDING_DIMENSION} dimensions."
        )

    if top_k < 1:
        raise ValueError("top_k must be greater than zero.")

    index = get_policy_index()

    response = index.query(
        vector=query_vector,
        top_k=top_k,
        namespace=namespace,
        filter=metadata_filter,
        include_metadata=True,
    )

    return {
        "matches": [
            {
                "id": match.id,
                "score": match.score,
                "metadata": match.metadata,
            }
            for match in response.matches
        ]
    }



def fetch_policy_vectors(
    ids: list[str],
    namespace: str = POLICY_NAMESPACE,
) -> dict:

    if not ids:
        raise ValueError("Vector IDs cannot be empty.")

    index = get_policy_index()

    response = index.fetch(
        ids=ids,
        namespace=namespace,
    )

    return {
        vector_id: vector.values
        for vector_id, vector in response.vectors.items()
    }
