
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.llm import generate_response
from app.catalog_api import retrieve_catalog_products

router = APIRouter(
    prefix="/api",
    tags=["Chat"]
)


class ChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=1000
    )



def normalize_catalog_query(message: str) -> str:
    import re

    query = message.lower().strip()

    # Handle joined and separated phrases
    query = re.sub(r"\bshowme\b", " ", query)
    query = re.sub(r"\bshow\s+me\b", " ", query)
    query = re.sub(r"\bfind\s+me\b", " ", query)
    query = re.sub(r"\blooking\s+for\b", " ", query)
    query = re.sub(r"\bsearch\s+for\b", " ", query)

    # Remove common conversational words
    query = re.sub(
        r"\b(please|the|a|an|some|any|available|"
        r"products|product|do|you|have|can|i|want|need|me)\b",
        " ",
        query
    )

    # Remove punctuation
    query = re.sub(r"[^a-z0-9\s-]", " ", query)

    # Normalize spaces
    query = re.sub(r"\s+", " ", query).strip()

    return query


@router.post("/chat")
def chat(request: ChatRequest):

    try:
        message = request.message.strip()

        if not message:
            raise HTTPException(
                status_code=400,
                detail="Message cannot be empty"
            )

        # Step 1: Normalize the search query
        search_query = normalize_catalog_query(message)

        # Step 2: Retrieve matching products
        products = []

        if len(search_query) >= 2:
            products = retrieve_catalog_products(
                q=search_query,
                limit=10
            )

        # Step 3: Generate response using retrieved products
        answer = generate_response(
            message=message,
            products=products
        )

        # Step 4: Return structured response
        return {
            "success": True,
            "question": message,
            "answer": answer,
            "products": products,
            "product_count": len(products)
        }

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="AI shopping assistant is temporarily unavailable"
        )
