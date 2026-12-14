
from app.rag.ingestion.loader import load_policies
from app.rag.ingestion.chunker import create_policy_chunks
from app.rag.embeddings.gemini import embed_document
from app.rag.vector_store.upsert import upsert_policy_vectors


def ingest_policies() -> dict:

    # 1. Load policy data
    policies = load_policies()

    # 2. Create chunks
    chunks = create_policy_chunks(policies)

    if not chunks:
        raise ValueError("No policy chunks generated.")

    # 3. Generate all embeddings first
    vectors = []

    for chunk in chunks:
        metadata = chunk["metadata"]
        text = chunk["text"]

        vector_id = (
            f"{metadata['policy_id']}:"
            f"{metadata['section_id']}:"
            f"{metadata['chunk_index']}"
        )

        embedding = embed_document(
            text=text,
            title=metadata["section_title"],
        )

        vectors.append({
            "id": vector_id,
            "values": embedding,
            "metadata": {
                **metadata,
                "text": text,
            },
        })

    # 4. Upsert only after all embeddings succeed
    result = upsert_policy_vectors(
        vectors=vectors,
        namespace="policies",
    )

    return {
        "status": "success",
        "policy_count": len(policies),
        "chunk_count": len(chunks),
        "upserted_count": result["upserted_count"],
        "namespace": result["namespace"],
    }
