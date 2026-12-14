
from functools import lru_cache

from sentence_transformers import CrossEncoder


MODEL_PATH = "models/cross-encoder-ms-marco-MiniLM-L6-v2"


@lru_cache(maxsize=1)
def get_cross_encoder() -> CrossEncoder:
    return CrossEncoder(
        MODEL_PATH,
        backend="onnx",
        max_length=512,
        device="cpu",
        model_kwargs={"file_name": "onnx/model.onnx"},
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

    pairs = [
        (query.strip(), candidate["text"])
        for candidate in candidates
    ]

    scores = get_cross_encoder().predict(
        pairs,
        batch_size=4,
        show_progress_bar=False,
    )

    scored_results = []

    for candidate, score in zip(candidates, scores):
        result = candidate.copy()
        result["cross_encoder_score"] = float(score)
        scored_results.append(result)

    scored_results.sort(
        key=lambda item: item["cross_encoder_score"],
        reverse=True,
    )

    return scored_results[:top_n]
