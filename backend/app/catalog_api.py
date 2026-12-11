
import logging
import re

from html import unescape
from html.parser import HTMLParser

from fastapi import APIRouter, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from sqlalchemy import text

from app.services.database import engine


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/catalog",
    tags=["Product Catalog"],
)


class HTMLTextExtractor(HTMLParser):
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


def normalize_search_tokens(query: str) -> list[str]:
    stop_words = {
        "show", "me", "showme", "find", "search",
        "for", "the", "a", "an", "please",
        "product", "products", "available",
        "looking", "want", "need", "some",
        "do", "you", "have", "can", "i",
        "any", "is", "are", "get",
    }

    tokens = re.findall(r"[a-z0-9]+", query.lower())
    normalized = []

    for token in tokens:
        if token in stop_words:
            continue

        if token.endswith("ies") and len(token) > 4:
            token = token[:-3] + "y"

        elif (
            token.endswith("s")
            and not token.endswith("ss")
            and len(token) > 3
        ):
            token = token[:-1]

        if token not in normalized:
            normalized.append(token)

    return normalized[:8]



def matches_iphone_model(query: str, product_name: str) -> bool:
    """
    Strictly match iPhone generation and model variant.

    Example:
    Query: iPhone 17 Pro
    Matches: iPhone 17 Pro
    Excludes: iPhone 17, iPhone 17 Pro Max
    """

    query_tokens = re.findall(r"[a-z0-9]+", query.lower())
    name_tokens = re.findall(r"[a-z0-9]+", product_name.lower())

    if "iphone" not in query_tokens:
        return True

    try:
        iphone_index = query_tokens.index("iphone")
        generation = next(
            token
            for token in query_tokens[iphone_index + 1:]
            if token.isdigit()
        )
    except (ValueError, StopIteration):
        return True

    if "iphone" not in name_tokens:
        return False

    if generation not in name_tokens:
        return False

    # Match requested model variants.
    variants = ("pro", "plus", "mini", "air")

    for variant in variants:
        if variant in query_tokens and variant not in name_tokens:
            return False

    # Pro and Pro Max must be treated as different models.
    if "max" in query_tokens:
        if "max" not in name_tokens:
            return False
    elif "pro" in query_tokens:
        if "max" in name_tokens:
            return False

    return True


def to_public_variation(variation):
    price = variation.get("price")
    stock_status = variation.get("stock_status")

    return {
        "id": variation["woo_variation_id"],
        "sku": variation.get("sku"),
        "price": float(price) if price is not None else None,
        "regular_price": (
            float(variation["regular_price"])
            if variation.get("regular_price") is not None
            else None
        ),
        "sale_price": (
            float(variation["sale_price"])
            if variation.get("sale_price") is not None
            else None
        ),
        "stock_status": stock_status,
        "is_available": stock_status == "instock",
        "attributes": variation.get("attributes") or [],
        "image": variation.get("image"),
    }


def get_price_range(variations):
    prices = [
        float(item["price"])
        for item in variations
        if item.get("price") is not None
    ]

    if not prices:
        return None, None

    return min(prices), max(prices)


def build_public_product(product, variations=None):
    variations = variations or []

    public_variations = [
        to_public_variation(item)
        for item in variations
    ]

    price = product.get("price")

    if product["product_type"] == "variable":
        min_price, max_price = get_price_range(public_variations)

        display_price = (
            min_price
            if min_price == max_price
            else None
        )

        has_in_stock_variations = any(
            item["is_available"]
            for item in public_variations
        )

    else:
        min_price = (
            float(price)
            if price is not None
            else None
        )

        max_price = min_price
        display_price = min_price

        has_in_stock_variations = False

    return {
        "id": product["woo_product_id"],
        "name": product["name"],
        "slug": product.get("slug"),
        "type": product["product_type"],
        "sku": product.get("sku"),
        "price": (
            float(price)
            if price is not None
            else None
        ),
        "regular_price": (
            float(product["regular_price"])
            if product.get("regular_price") is not None
            else None
        ),
        "sale_price": (
            float(product["sale_price"])
            if product.get("sale_price") is not None
            else None
        ),
        "price_min": min_price,
        "price_max": max_price,
        "display_price": display_price,
        "stock_status": product.get("stock_status"),
        "is_available": product.get("stock_status") == "instock",
        "has_in_stock_variations": has_in_stock_variations,
        "description": clean_html(product.get("description")),
        "short_description": clean_html(
            product.get("short_description")
        ),
        "categories": product.get("categories") or [],
        "images": product.get("images") or [],
        "permalink": product.get("permalink"),
        "variations": public_variations,
    }


PRODUCT_SELECT = """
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
        description,
        short_description,
        categories,
        images,
        permalink
    FROM public.products
    WHERE
        COALESCE(is_active, TRUE) = TRUE
        AND product_status = 'publish'
"""


def fetch_variations(connection, product_ids):
    if not product_ids:
        return {}

    query = text("""
        SELECT
            woo_variation_id,
            woo_product_id,
            sku,
            price,
            regular_price,
            sale_price,
            stock_status,
            attributes,
            image
        FROM public.product_variations
        WHERE
            woo_product_id = ANY(:product_ids)
            AND COALESCE(is_active, TRUE) = TRUE
        ORDER BY woo_variation_id
    """)

    rows = connection.execute(
        query,
        {"product_ids": product_ids},
    ).mappings().all()

    grouped = {}

    for row in rows:
        variation = dict(row)
        parent_id = variation["woo_product_id"]

        grouped.setdefault(parent_id, []).append(variation)

    return grouped



def retrieve_catalog_products(
    q: str,
    limit: int = 10,
) -> list[dict]:

    if not q or len(q.strip()) < 2:
        return []

    tokens = normalize_search_tokens(q)

    if not tokens:
        return []

    conditions = []

    # Fetch extra candidates before strict model filtering.
    candidate_limit = min(max(limit * 10, 50), 200)

    params = {
        "candidate_limit": candidate_limit,
    }

    for index, token in enumerate(tokens):
        key = f"term_{index}"

        conditions.append(f"""
            (
                name ILIKE :{key}
                OR COALESCE(sku, '') ILIKE :{key}
                OR COALESCE(short_description, '') ILIKE :{key}
                OR COALESCE(description, '') ILIKE :{key}
                OR COALESCE(categories::text, '') ILIKE :{key}
            )
        """)

        params[key] = f"%{token}%"

    where_clause = " AND ".join(conditions)

    query = text(
        PRODUCT_SELECT
        + f"""
        AND {where_clause}
        ORDER BY name ASC
        LIMIT :candidate_limit
        """
    )

    try:
        with engine.connect() as connection:

            rows = connection.execute(
                query,
                params,
            ).mappings().all()

            products = [dict(row) for row in rows]

            # Apply strict iPhone model filtering.
            if "iphone" in q.lower():
                products = [
                    product
                    for product in products
                    if matches_iphone_model(
                        q,
                        product["name"],
                    )
                ]

            # Apply the requested result limit after filtering.
            products = products[:limit]

            variable_ids = [
                product["woo_product_id"]
                for product in products
                if product["product_type"] == "variable"
            ]

            variations_by_product = fetch_variations(
                connection,
                variable_ids,
            )

        return jsonable_encoder([
            build_public_product(
                product,
                variations_by_product.get(
                    product["woo_product_id"],
                    [],
                ),
            )
            for product in products
        ])

    except Exception:
        logger.exception("Catalog product retrieval failed")
        raise



@router.get("/products")
def list_catalog_products(
    page: int = Query(1, ge=1),
    per_page: int = Query(12, ge=1, le=50),
):
    offset = (page - 1) * per_page

    count_query = text("""
        SELECT COUNT(*)
        FROM public.products
        WHERE
            COALESCE(is_active, TRUE) = TRUE
            AND product_status = 'publish'
    """)

    products_query = text(
        PRODUCT_SELECT
        + """
        ORDER BY name ASC
        LIMIT :limit
        OFFSET :offset
        """
    )

    try:
        with engine.connect() as connection:
            total = connection.execute(
                count_query
            ).scalar_one()

            rows = connection.execute(
                products_query,
                {
                    "limit": per_page,
                    "offset": offset,
                },
            ).mappings().all()

            products = [dict(row) for row in rows]

            variable_ids = [
                product["woo_product_id"]
                for product in products
                if product["product_type"] == "variable"
            ]

            variations_by_product = fetch_variations(
                connection,
                variable_ids,
            )

        public_products = [
            build_public_product(
                product,
                variations_by_product.get(
                    product["woo_product_id"],
                    [],
                ),
            )
            for product in products
        ]

        return jsonable_encoder({
            "success": True,
            "page": page,
            "per_page": per_page,
            "total_products": total,
            "total_pages": (total + per_page - 1) // per_page,
            "products": public_products,
        })

    except Exception:
        logger.exception("Catalog listing failed")

        raise HTTPException(
            status_code=500,
            detail="Unable to load product catalog",
        )


@router.get("/search")
def search_products(
    q: str = Query(..., min_length=2),
    limit: int = Query(10, ge=1, le=50),
):
    try:
        products = retrieve_catalog_products(
            q=q,
            limit=limit,
        )

        return {
            "success": True,
            "count": len(products),
            "products": products,
        }

    except Exception:
        logger.exception("Catalog search failed")

        raise HTTPException(
            status_code=500,
            detail="Unable to search product catalog",
        )
