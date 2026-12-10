
import re

from fastapi import APIRouter, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from sqlalchemy import text
from html.parser import HTMLParser
from html import unescape

from app.services.database import engine


router = APIRouter(
    prefix="/api/catalog",
    tags=["Product Catalog"]
)


class HTMLTextExtractor(HTMLParser):
    """Convert HTML markup into readable plain text."""

    def __init__(self):
        super().__init__()
        self.text_parts = []

    def handle_data(self, data):
        cleaned = data.strip()

        if cleaned:
            self.text_parts.append(cleaned)

    def get_text(self):
        return " ".join(self.text_parts)


def clean_html(value):
    if not value:
        return ""

    parser = HTMLTextExtractor()
    parser.feed(unescape(value))

    return " ".join(parser.get_text().split())


def get_variation_price_range(variations):
    prices = [
        float(variation["price"])
        for variation in variations
        if variation.get("price") is not None
    ]

    if not prices:
        return None, None

    return min(prices), max(prices)


def normalize_search_tokens(query: str) -> list[str]:
    """
    Convert a natural-language search query into
    normalized searchable keywords.
    """

    stop_words = {
        "show", "me", "showme", "find", "search",
        "for", "the", "a", "an", "please",
        "product", "products", "available",
        "looking", "want", "need", "some",
        "do", "you", "have", "can", "i",
        "any", "is", "are", "get"
    }

    tokens = re.findall(r"[a-z0-9]+", query.lower())

    normalized_tokens = []

    for token in tokens:

        if token in stop_words:
            continue

        # Basic singular normalization
        if token.endswith("ies") and len(token) > 4:
            token = token[:-3] + "y"

        elif (
            token.endswith("s")
            and not token.endswith("ss")
            and len(token) > 3
        ):
            token = token[:-1]

        if token not in normalized_tokens:
            normalized_tokens.append(token)

    return normalized_tokens[:8]


def retrieve_catalog_products(
    q: str,
    limit: int = 10
) -> list[dict]:
    """
    Reusable product retrieval function.

    Used by:
    1. Catalog Search API
    2. AI Chat API
    """

    if not q or len(q.strip()) < 2:
        return []

    tokens = normalize_search_tokens(q)

    if not tokens:
        return []

    # Every token must match somewhere in the same product.
    token_conditions = []

    query_params = {
        "limit": limit
    }

    for index, token in enumerate(tokens):

        parameter_name = f"term_{index}"

        token_conditions.append(f"""
            (
                name ILIKE :{parameter_name}
                OR COALESCE(sku, '') ILIKE :{parameter_name}
                OR COALESCE(short_description, '') ILIKE :{parameter_name}
                OR COALESCE(description, '') ILIKE :{parameter_name}
                OR COALESCE(categories::text, '') ILIKE :{parameter_name}
            )
        """)

        query_params[parameter_name] = f"%{token}%"

    where_conditions = " AND ".join(token_conditions)

    product_query = text(f"""
        SELECT
            woo_product_id,
            name,
            slug,
            product_type,
            sku,
            price,
            regular_price,
            sale_price,
            stock_status,
            stock_quantity,
            description,
            short_description,
            categories,
            images,
            permalink
        FROM public.products
        WHERE
            COALESCE(is_active, TRUE) = TRUE
            AND product_status = 'publish'
            AND {where_conditions}
        ORDER BY name ASC
        LIMIT :limit
    """)

    try:
        with engine.connect() as connection:

            # Retrieve matching products
            product_rows = connection.execute(
                product_query,
                query_params
            ).mappings().all()

            products = [
                dict(row)
                for row in product_rows
            ]

            if not products:
                return []

            # Find variable product IDs
            variable_product_ids = [
                product["woo_product_id"]
                for product in products
                if product["product_type"] == "variable"
            ]

            variations_by_product = {}

            # Retrieve available variations
            if variable_product_ids:

                variation_query = text("""
                    SELECT
                        woo_variation_id,
                        woo_product_id,
                        sku,
                        price,
                        regular_price,
                        sale_price,
                        stock_status,
                        stock_quantity,
                        attributes,
                        image
                    FROM public.product_variations
                    WHERE
                        woo_product_id = ANY(:product_ids)
                        AND COALESCE(is_active, TRUE) = TRUE
                        AND stock_status = 'instock'
                    ORDER BY woo_variation_id
                """)

                variation_rows = connection.execute(
                    variation_query,
                    {
                        "product_ids": variable_product_ids
                    }
                ).mappings().all()

                for row in variation_rows:

                    variation = dict(row)

                    parent_id = variation["woo_product_id"]

                    variations_by_product.setdefault(
                        parent_id, []
                    ).append(variation)

        # Prepare product response
        for product in products:

            product["description"] = clean_html(
                product.get("description")
            )

            product["short_description"] = clean_html(
                product.get("short_description")
            )

            variations = variations_by_product.get(
                product["woo_product_id"], []
            )

            product["variations"] = variations

            if product["product_type"] == "variable":

                min_price, max_price = (
                    get_variation_price_range(variations)
                )

                product["price_min"] = min_price
                product["price_max"] = max_price

                product["display_price"] = (
                    min_price
                    if min_price == max_price
                    else None
                )

                product["has_available_variations"] = bool(
                    variations
                )

            else:

                product["price_min"] = (
                    float(product["price"])
                    if product["price"] is not None
                    else None
                )

                product["price_max"] = product["price_min"]

                product["display_price"] = product["price_min"]

                product["has_available_variations"] = False

        return jsonable_encoder(products)

    except Exception:
        raise


@router.get("/search")
def search_products(
    q: str = Query(
        ...,
        min_length=2,
        description="Product search keyword"
    ),
    limit: int = Query(10, ge=1, le=50)
):
    try:

        products = retrieve_catalog_products(
            q=q,
            limit=limit
        )

        return {
            "success": True,
            "count": len(products),
            "products": products
        }

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Unable to search product catalog"
        )
