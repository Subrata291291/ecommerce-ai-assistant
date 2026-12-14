
from functools import lru_cache

from google import genai
from google.genai import types

from app.config import settings


EMBEDDING_DIMENSION = 3072


@lru_cache(maxsize=1)
def get_gemini_client():
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    return genai.Client(api_key=settings.gemini_api_key)


def _embed_text(
    text: str,
    task_type: str,
    title: str | None = None,
) -> list[float]:

    if not text or not text.strip():
        raise ValueError("Text cannot be empty.")

    config = types.EmbedContentConfig(
        task_type=task_type,
        output_dimensionality=EMBEDDING_DIMENSION,
        title=title,
    )

    response = get_gemini_client().models.embed_content(
        model=settings.gemini_embedding_model,
        contents=text,
        config=config,
    )

    if not response.embeddings:
        raise RuntimeError("Gemini returned no embeddings.")

    embedding = response.embeddings[0].values

    if len(embedding) != EMBEDDING_DIMENSION:
        raise RuntimeError(
            f"Expected {EMBEDDING_DIMENSION} dimensions, "
            f"received {len(embedding)}."
        )

    return embedding


def embed_document(
    text: str,
    title: str | None = None,
) -> list[float]:

    return _embed_text(
        text=text,
        task_type="RETRIEVAL_DOCUMENT",
        title=title,
    )


def embed_query(text: str) -> list[float]:

    return _embed_text(
        text=text,
        task_type="RETRIEVAL_QUERY",
    )
