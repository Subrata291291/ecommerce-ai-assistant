
from functools import lru_cache

from pinecone import Pinecone, ServerlessSpec

from app.config import settings


@lru_cache(maxsize=1)
def get_pinecone_client() -> Pinecone:
    if not settings.pinecone_api_key:
        raise RuntimeError("PINECONE_API_KEY is not configured.")

    return Pinecone(api_key=settings.pinecone_api_key)


def create_policy_index() -> dict:
    client = get_pinecone_client()

    index_name = settings.pinecone_index_name

    existing_indexes = client.list_indexes().names()

    if index_name in existing_indexes:
        return {
            "created": False,
            "message": "Pinecone index already exists.",
            "index_name": index_name,
        }

    client.create_index(
        name=index_name,
        dimension=3072,
        metric="cosine",
        spec=ServerlessSpec(
            cloud="aws",
            region="us-east-1",
        ),
    )

    return {
        "created": True,
        "message": "Pinecone index created successfully.",
        "index_name": index_name,
    }


def get_policy_index():
    client = get_pinecone_client()

    return client.Index(settings.pinecone_index_name)
