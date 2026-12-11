
import logging
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.services.llm import generate_response
from app.catalog_api import retrieve_catalog_products


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api",
    tags=["Chat"],
)


class ChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=1000,
    )

    @field_validator("message")
    @classmethod
    def validate_message(cls, value):
        value = value.strip()

        if not value:
            raise ValueError("Message cannot be empty")

        return value


def normalize_catalog_query(message: str) -> str:
    query = message.lower().strip()
        # Remove stock-related intent phrases before catalog search.
    query = re.sub(
        r"\b(out\s+of\s+stock|in\s+stock|outofstock|instock|stock)\b",
        " ",
        query,
    )

    query = re.sub(r"\bshowme\b", " ", query)
    query = re.sub(r"\bshow\s+me\b", " ", query)
    query = re.sub(r"\bfind\s+me\b", " ", query)
    query = re.sub(r"\blooking\s+for\b", " ", query)
    query = re.sub(r"\bsearch\s+for\b", " ", query)

    query = re.sub(
        
    r"\b(please|the|a|an|some|any|available|"
    r"products|product|do|you|have|can|i|want|need|me|"
    r"which|what|are|is|color|colors|shade|shades|"
    r"variation|variations|option|options|"
    r"show|tell|list|give|find)\b",
        " ",
        query,
    )

    query = re.sub(r"[^a-z0-9\s-]", " ", query)
    query = re.sub(r"\s+", " ", query).strip()

    return query



def detect_stock_intent(message: str):
    """
    Detect whether the customer is asking about stock availability.
    Returns: in_stock, out_of_stock, or None.
    """
    query = message.lower()
    query = re.sub(r"[^a-z0-9\s-]", " ", query)
    query = re.sub(r"\s+", " ", query).strip()

    out_of_stock_patterns = [
        r"\bout\s+of\s+stock\b",
        r"\boutofstock\b",
        r"\bsold\s+out\b",
        r"\bunavailable\b",
        r"\bnot\s+available\b",
        r"\bnot\s+in\s+stock\b",
    ]

    in_stock_patterns = [
        r"\bin\s+stock\b",
        r"\binstock\b",
        r"\bavailable\b",
        r"\bavailability\b",
    ]

    if any(re.search(pattern, query) for pattern in out_of_stock_patterns):
        return "out_of_stock"

    if any(re.search(pattern, query) for pattern in in_stock_patterns):
        return "in_stock"

    return None


def classify_variation_stock(variation: dict) -> str:
    """
    Classify a variation only when stock fields agree.
    Conflicting or missing data is classified as unknown.
    """
    stock_status = variation.get("stock_status")
    is_available = variation.get("is_available")

    if stock_status == "instock" and is_available is True:
        return "in_stock"

    if stock_status in ("outofstock", "onbackorder") and is_available is False:
        return "out_of_stock"

    return "unknown"


def build_stock_answer(products: list, stock_intent: str):
    """
    Build a deterministic stock answer, keeping each product's
    variations separate.
    """
    target_status = stock_intent
    matching_products = []
    unknown_count = 0
    total_variations = 0

    for product in products:
        matching_variations = []

        for variation in product.get("variations") or []:
            total_variations += 1
            classification = classify_variation_stock(variation)

            if classification == "unknown":
                unknown_count += 1

            if classification == target_status:
                matching_variations.append(variation)

        if matching_variations:
            matching_products.append({
                "name": product.get("name") or "Unnamed product",
                "price": product.get("price"),
                "variations": matching_variations,
            })

    if target_status == "out_of_stock":
        heading = "Out-of-stock variations"
    else:
        heading = "Available variations"

    
    if not matching_products:
        if not products:
            answer = (
                "I couldn't find any matching products in the catalog. "
                "Please try a different product name or model."
            )

        elif unknown_count:
            answer = (
                f"No variations could be confirmed as {heading.lower()}. "
                f"{unknown_count} variation(s) have unknown or conflicting "
                "stock information. Please contact us to confirm availability."
            )

        elif target_status == "out_of_stock":
            answer = (
                "None of the matching product variations are currently "
                "marked as out of stock. All checked variations are in stock."
            )

        else:
            answer = (
                "No matching variations are currently confirmed as in stock."
            )

        return answer, []


    lines = [f"{heading}:"]

    for product in matching_products:
        price = product.get("price")
        price_text = f" (INR {price})" if price is not None else ""

        lines.append(
            f"\n{product['name']}{price_text}:"
        )

        for variation in product["variations"]:
            attributes = variation.get("attributes") or []

            attribute_text = ", ".join(
                str(attribute.get("option"))
                for attribute in attributes
                if attribute.get("option")
            )

            if not attribute_text:
                attribute_text = "Variation details unavailable"

            lines.append(f"- {attribute_text}")

    if unknown_count:
        lines.append(
            f"\nNote: {unknown_count} variation(s) have unknown or "
            "conflicting stock information and are not included above."
        )

    return "\n".join(lines), matching_products



@router.post("/chat")
def chat(request: ChatRequest):
    message = request.message

    try:
        search_query = normalize_catalog_query(message)
        products = []

        if len(search_query) >= 2:
            products = retrieve_catalog_products(
                q=search_query,
                limit=5,
            )

        stock_intent = detect_stock_intent(message)

        # Stock questions are answered deterministically.
        # Groq is not used to calculate stock availability.
        if stock_intent:
            answer, matching_products = build_stock_answer(
                products=products,
                stock_intent=stock_intent,
            )

            return {
                "success": True,
                "question": message,
                "answer": answer,
                "products": products,
                "product_count": len(products),
                "stock_intent": stock_intent,
                "matching_stock_product_count": len(matching_products),
            }

        # Non-stock questions continue through Groq.
        answer = generate_response(
            message=message,
            products=products,
        )

        return {
            "success": True,
            "question": message,
            "answer": answer,
            "products": products,
            "product_count": len(products),
        }

    except Exception:
        logger.exception("AI chat request failed")
        raise HTTPException(
            status_code=502,
            detail="AI shopping assistant is temporarily unavailable",
        )
