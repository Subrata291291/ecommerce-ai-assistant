
import logging
import re
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.services.llm import generate_response
from app.catalog_api import (
    retrieve_catalog_products,
    extract_price_filter,
)
from app.services.product_query_rewriter import rewrite_product_query

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api",
    tags=["Chat"],
)


# --------------------------------------------------
# REQUEST MODELS
# --------------------------------------------------

class ConversationTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(
        ...,
        min_length=1,
        max_length=1000,
    )


class ChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=1000,
    )

    history: list[ConversationTurn] = Field(
        default_factory=list,
        max_length=12,
    )

    @field_validator("message")
    @classmethod
    def validate_message(cls, value):
        value = value.strip()

        if not value:
            raise ValueError("Message cannot be empty")

        return value


# --------------------------------------------------
# GREETING DETECTION
# --------------------------------------------------

def detect_greeting(message: str) -> bool:
    """
    Detect standalone greetings only.
    """

    normalized = message.lower().strip()
    normalized = re.sub(r"[^\w\s]", "", normalized)
    normalized = re.sub(r"\s+", " ", normalized)

    greetings = {
        "hi",
        "hello",
        "hey",
        "hii",
        "hiii",
        "hello there",
        "hi there",
        "hey there",
        "good morning",
        "good afternoon",
        "good evening",
        "how are you",
    }

    return normalized in greetings



# --------------------------------------------------
# FOLLOW-UP INTENT DETECTION
# --------------------------------------------------
# --------------------------------------------------
# COLOUR FILTER
# --------------------------------------------------

COLOUR_NAMES = (
    "rose gold",
    "space black",
    "midnight blue",
    "natural titanium",
    "blue titanium",
    "black titanium",
    "graphite",
    "starlight",
    "midnight",
    "navy",
    "silver",
    "gold",
    "beige",
    "brown",
    "purple",
    "orange",
    "yellow",
    "green",
    "pink",
    "white",
    "black",
    "grey",
    "gray",
    "red",
    "blue",
)

COLOUR_PATTERN = "|".join(
    re.escape(colour)
    for colour in sorted(
        COLOUR_NAMES,
        key=len,
        reverse=True,
    )
)

COLOUR_FOLLOWUP_PATTERN = re.compile(
    rf"(?:^|\s)(?:only\s+(?:in\s+)?|just\s+(?:in\s+)?|in\s+)"
    rf"(?P<colour>{COLOUR_PATTERN})"
    rf"(?:\s+(?:colour|color))?$",
    re.IGNORECASE,
)


def extract_colour_filter(message: str):
    match = COLOUR_FOLLOWUP_PATTERN.search(message.strip())

    if not match:
        return None

    return match.group("colour").lower()


def remove_trailing_colour_filter(message: str) -> str:
    match = COLOUR_FOLLOWUP_PATTERN.search(message.strip())

    if not match:
        return message

    return message[:match.start()].strip()


def classify_followup(message: str):
    """
    Identify standalone follow-up messages.

    Supported:
    - Price constraints
    - Stock availability

    Normal product searches are not classified as follow-ups.
    """

    query = message.lower().strip()
    query = re.sub(r"\s+", " ", query)

    if extract_colour_filter(query):
        return "colour"

    price_patterns = [
        r"(?:under|below|less than|up to|upto|at most|max(?:imum)?)\s+(?:₹|rs\.?\s*)?\d[\d,]*(?:\.\d+)?",
        r"(?:above|over|more than|greater than|at least|min(?:imum)?)\s+(?:₹|rs\.?\s*)?\d[\d,]*(?:\.\d+)?",
        r"between\s+(?:₹|rs\.?\s*)?\d[\d,]*(?:\.\d+)?\s+(?:and|to|-)\s+(?:₹|rs\.?\s*)?\d[\d,]*(?:\.\d+)?",
    ]

    if any(
        re.fullmatch(pattern, query)
        for pattern in price_patterns
    ):
        return "price"

    stock_patterns = [
        r"in stock",
        r"out of stock",
        r"available",
        r"availability",
        r"sold out",
        r"unavailable",
    ]

    if any(
        re.fullmatch(pattern, query)
        for pattern in stock_patterns
    ):
        return "stock"

    return None


# --------------------------------------------------
# CONVERSATIONAL QUERY REWRITING
# --------------------------------------------------


def resolve_followup_query(
    message: str,
    history: list,
):
    """
    Resolve a standalone follow-up using the previous
    product-search context.

    The latest filter of the same type replaces the older one.
    A new product query starts a new search context.
    """

    current_type = classify_followup(message)

    # Normal product search: start a new context.
    if not current_type:
        return message, False

    base_query = None
    previous_filters = {}

    # Search backward for the previous product-search message.
    for turn in reversed(history):

        if turn.role != "user":
            continue

        previous_type = classify_followup(turn.content)

        if previous_type:
            # Keep the latest previous filter of each type.
            if previous_type not in previous_filters:
                previous_filters[previous_type] = turn.content

            continue

        if detect_greeting(turn.content):
            continue

        base_query = turn.content
        break

    # No previous product search available.
    if not base_query:
        return None, True

    # Current filter replaces the previous filter
    # of the same type.
    previous_filters[current_type] = message

    # Remove the original price constraint if a newer
    # standalone price filter exists.
    if "price" in previous_filters:
        base_query, _ = extract_price_filter(base_query)

    resolved_parts = [base_query]

    # Keep filters in a predictable order.
    for filter_type in ("price", "stock", "colour"):
        filter_message = previous_filters.get(filter_type)

        if filter_message:
            resolved_parts.append(filter_message)

    resolved_query = " ".join(resolved_parts)

    return resolved_query, True



# --------------------------------------------------
# CATALOG QUERY NORMALIZATION
# --------------------------------------------------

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


# --------------------------------------------------
# STOCK INTENT DETECTION
# --------------------------------------------------

def detect_stock_intent(message: str):
    """
    Detect whether the customer is asking about stock availability.

    Returns:
        in_stock
        out_of_stock
        None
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

    if any(
        re.search(pattern, query)
        for pattern in out_of_stock_patterns
    ):
        return "out_of_stock"

    if any(
        re.search(pattern, query)
        for pattern in in_stock_patterns
    ):
        return "in_stock"

    return None


# --------------------------------------------------
# VARIATION STOCK CLASSIFICATION
# --------------------------------------------------

def classify_variation_stock(variation: dict) -> str:
    """
    Classify variation stock without treating backorders
    as out of stock.
    """

    stock_status = variation.get("stock_status")
    is_available = variation.get("is_available")

    if stock_status == "instock" and is_available is True:
        return "in_stock"

    if stock_status == "outofstock" and is_available is False:
        return "out_of_stock"

    if stock_status == "onbackorder":
        return "on_backorder"

    return "unknown"


# --------------------------------------------------
# DETERMINISTIC STOCK ANSWER
# --------------------------------------------------


def build_stock_answer(products: list, stock_intent: str):
    """
    Build a deterministic stock answer for simple and variable products.
    """

    target_status = stock_intent

    matching_products = []
    unknown_count = 0

    for product in products:

        product_type = product.get("product_type") or product.get("type")

        # Simple products use product-level stock information.
        if product_type == "simple":

            stock_status = product.get("stock_status")
            is_available = product.get("is_available")

            if stock_status == "instock" and is_available is True:
                classification = "in_stock"

            elif stock_status == "outofstock" and is_available is False:
                classification = "out_of_stock"

            else:
                classification = "unknown"

            if classification == "unknown":
                unknown_count += 1

            if classification == target_status:

                matching_products.append({
                    "name": product.get("name") or "Unnamed product",
                    "price": product.get("price"),
                    "stock_quantity": product.get("stock_quantity"),
                    "is_simple": True,
                    "variations": [],
                })

            continue

        # Variable products use variation-level stock information.
        matching_variations = []

        for variation in product.get("variations") or []:

            classification = classify_variation_stock(variation)

            if classification == "unknown":
                unknown_count += 1

            if classification == target_status:
                matching_variations.append(variation)

        if matching_variations:

            matching_products.append({
                "name": product.get("name") or "Unnamed product",
                "price": product.get("price"),
                "is_simple": False,
                "variations": matching_variations,
            })

    if target_status == "out_of_stock":
        heading = "Out-of-stock products and variations"
    else:
        heading = "Available products and variations"

    if not matching_products:

        if not products:

            answer = (
                "I couldn't find any matching products in the catalog. "
                "Please try a different product name or model."
            )

        elif unknown_count:

            answer = (
                f"No products or variations could be confirmed as "
                f"{target_status.replace('_', ' ')}. "
                f"{unknown_count} item(s) have unknown or conflicting "
                "stock information. Please contact us to confirm availability."
            )

        elif target_status == "out_of_stock":

            answer = (
                "None of the matching products or variations are currently "
                "marked as out of stock."
            )

        else:

            answer = (
                "No matching products or variations are currently "
                "confirmed as in stock."
            )

        return answer, []

    lines = [f"{heading}:"]

    for product in matching_products:

        price = product.get("price")

        price_text = (
            f" (INR {price})"
            if price is not None
            else ""
        )

        lines.append(f"\n{product['name']}{price_text}:")

        if product.get("is_simple"):

            quantity = product.get("stock_quantity")

            if target_status == "in_stock":
                status_text = "In stock"
            else:
                status_text = "Out of stock"

            if quantity is not None:
                lines.append(
                    f"- {status_text} (Quantity: {quantity})"
                )
            else:
                lines.append(f"- {status_text}")

            continue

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
            f"\nNote: {unknown_count} item(s) have unknown or "
            "conflicting stock information."
        )

    return "\n".join(lines), matching_products


# --------------------------------------------------
# CHAT ENDPOINT
# --------------------------------------------------

@router.post("/chat")
def chat(request: ChatRequest):

    message = request.message

    # Resolve follow-up before catalog retrieval.
    resolved_query, is_followup = resolve_followup_query(
        message=message,
        history=request.history,
    )

    # Ask for a product if a follow-up has no previous context.
    if is_followup and not resolved_query:

        return {
            "success": True,
            "question": message,
            "answer": (
                "Sure! Which product are you looking for? "
                "For example, you can say "
                "'Bluetooth speakers under 600'."
            ),
            "products": [],
            "product_count": 0,
            "resolved_query": None,
        }

    # Handle standalone greetings without catalog search.
    if detect_greeting(message):

        return {
            "success": True,
            "question": message,
            "answer": (
                "Hello! Welcome to ZYRALUXE. "
                "I'm your personal shopping assistant. "
                "I can help you discover products, check availability, "
                "and compare features. What are you looking for today?"
            ),
            "products": [],
            "product_count": 0,
            "resolved_query": None,
        }

    try:

        # Normalize the resolved query, not just the latest message.
        colour_filter = extract_colour_filter(
            resolved_query
        )

        query_without_colour = remove_trailing_colour_filter(
            resolved_query
        )

        # Rewrite product search query using Groq.
        rewritten_query = rewrite_product_query(
            query_without_colour
        )

        # Normalize the rewritten query.
        search_query = normalize_catalog_query(
            rewritten_query
        )

        products = []

        if len(search_query) >= 2:
            products = retrieve_catalog_products(
                q=search_query,
                limit=5,
                colour_filter=colour_filter,
            )
        
            stock_intent = detect_stock_intent(message)

            # Detect whether the customer also asks about price.
            query_lower = message.lower()

            price_intent = any(
                term in query_lower
                for term in ("price", "cost", "how much")
            )

            # Handle stock and combined price + stock questions deterministically.
            if stock_intent:

                answer, matching_products = build_stock_answer(
                    products=products,
                    stock_intent=stock_intent,
                )

                if price_intent and matching_products:

                    lines = []

                    for product in matching_products:

                        name = product.get("name") or "This product"
                        price = product.get("price")
                        quantity = product.get("stock_quantity")

                        if price is not None:
                            price_text = f"The current price of {name} is INR {price}."
                        else:
                            price_text = (
                                f"The current price of {name} could not be confirmed."
                            )

                        if stock_intent == "in_stock":

                            stock_text = "It is currently in stock."

                            if quantity is not None:
                                stock_text = (
                                    f"It is currently in stock with "
                                    f"{quantity} units available."
                                )

                        else:
                            stock_text = "It is currently out of stock."

                        lines.append(f"{price_text} {stock_text}")

                    answer = "\n".join(lines)

                return {
                    "success": True,
                    "question": message,
                    "answer": answer,
                    "products": products,
                    "product_count": len(products),
                    "stock_intent": stock_intent,
                    "matching_stock_product_count": len(matching_products),
                    "resolved_query": resolved_query,
                }

        # Other questions continue through Groq.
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
            "resolved_query": resolved_query,
        }

    except Exception:

        logger.exception("AI chat request failed")

        raise HTTPException(
            status_code=502,
            detail="AI shopping assistant is temporarily unavailable",
        )
