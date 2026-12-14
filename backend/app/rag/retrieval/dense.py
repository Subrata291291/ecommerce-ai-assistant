
from app.rag.embeddings.gemini import embed_query
from app.rag.vector_store.upsert import search_policy_vectors


def dense_search(
    query: str,
    top_k: int = 5,
    namespace: str = "policies",
) -> list[dict]:

    if not query or not query.strip():
        raise ValueError("Search query cannot be empty.")

    if top_k < 1:
        raise ValueError("top_k must be greater than zero.")

    # 1. Convert user query into an embedding
    query_vector = embed_query(query.strip())

    # 2. Search relevant vectors in Pinecone
    result = search_policy_vectors(
        query_vector=query_vector,
        top_k=top_k,
        namespace=namespace,
    )

    # 3. Return retrieved matches
    return result["matches"]
