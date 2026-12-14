
import logging

from app.services.llm import client, model


logger = logging.getLogger(__name__)


PRODUCT_QUERY_REWRITE_PROMPT = """
You are a product search query rewriting component
for the ZYRALUXE e-commerce store.

Your task is to correct obvious spelling mistakes and
produce a clean, concise product search query.

RULES:
1. Preserve the user's original product search intent.
2. Correct obvious spelling mistakes and typing errors.
3. Remove irrelevant conversational words such as
   "show me", "find me", and "I want".
4. Preserve product names, brands, model numbers,
   compatibility details, and important attributes.
5. Preserve price constraints, colors, and other filters.
6. Never invent a product, brand, model, or specification.
7. If a word is ambiguous, do not guess its meaning.
8. Do not answer the user's question.
9. Return only the rewritten search query.
10. Do not include explanations or quotation marks.

Examples:

Input: show mm magnetic wallet
Output: magnetic wallet

Input: find me a blue tooth speaker
Output: bluetooth speaker

Input: show iphone 17 pro max cover
Output: iphone 17 pro max cover

Input: magnetic wallet under 1000
Output: magnetic wallet under 1000
"""


def rewrite_product_query(query: str) -> str:
    """
    Rewrite product search queries using Groq.

    Corrects obvious spelling mistakes and removes
    unnecessary conversational words.

    Falls back to the original query if rewriting fails.
    """

    if not query or not query.strip():
        raise ValueError("Product query cannot be empty.")

    original_query = query.strip()

    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": PRODUCT_QUERY_REWRITE_PROMPT,
                },
                {
                    "role": "user",
                    "content": original_query,
                },
            ],
            temperature=0.0,
            max_completion_tokens=256,
        )

        rewritten_query = response.choices[0].message.content

        if not rewritten_query or not rewritten_query.strip():
            logger.warning(
                "Product query rewriting returned empty response. "
                "Using original query: %r",
                original_query,
            )
            return original_query

        return (
            rewritten_query.strip()
            .strip('"')
            .strip("'")
        )

    except Exception:
        logger.exception(
            "Product query rewriting failed. "
            "Using original query: %r",
            original_query,
        )
        return original_query
