
import logging

from app.services.llm import client, model


logger = logging.getLogger(__name__)


QUERY_REWRITE_PROMPT = """
You are a search query rewriting component for the ZYRALUXE
e-commerce policy assistant.

Your task is to rewrite the user's question into a clear,
search-friendly query for retrieving relevant store policy documents.

RULES:
1. Preserve the original user's intent.
2. Do not answer the user's question.
3. Do not add facts, policies, conditions, or assumptions.
4. Resolve pronouns and conversational references only when
   their meaning is clear from the supplied query.
5. Use relevant e-commerce and policy terminology.
6. Keep the rewritten query concise and specific.
7. Return only the rewritten query.
8. Do not include explanations, labels, or quotation marks.
"""


def rewrite_query(query: str) -> str:

    if not query or not query.strip():
        raise ValueError("Query cannot be empty.")

    original_query = query.strip()

    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": QUERY_REWRITE_PROMPT,
                },
                {
                    "role": "user",
                    "content": original_query,
                },
            ],
            temperature=0.0,
            max_completion_tokens=512,
        )

        rewritten_query = response.choices[0].message.content

        if not rewritten_query or not rewritten_query.strip():
            logger.warning(
                "Query rewriting returned an empty response. "
                "Using original query."
            )
            return original_query

        return rewritten_query.strip().strip('"').strip("'")

    except Exception:
        logger.exception(
            "Query rewriting failed. Using original query."
        )
        return original_query
