
def rerank_documents(
    query: str,
    candidates: list[dict],
    top_n: int = 5,
) -> list[dict]:
    """
    Lightweight fallback without loading a Cross-Encoder model.

    Preserves the existing candidate order produced by retrieval
    and returns the requested number of candidates.
    """

    if not query or not query.strip():
        raise ValueError("Query cannot be empty.")

    if top_n < 1:
        raise ValueError("top_n must be greater than zero.")

    if not candidates:
        return []

    return candidates[:top_n]
