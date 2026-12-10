
import os

import httpx
from dotenv import load_dotenv

load_dotenv()

STORE_URL = os.getenv("WOOCOMMERCE_STORE_URL", "").rstrip("/")
CONSUMER_KEY = os.getenv("WOOCOMMERCE_CONSUMER_KEY")
CONSUMER_SECRET = os.getenv("WOOCOMMERCE_CONSUMER_SECRET")


def _get_auth_config():
    if not all([STORE_URL, CONSUMER_KEY, CONSUMER_SECRET]):
        raise RuntimeError(
            "WooCommerce credentials are not configured"
        )

    return (
        f"{STORE_URL}/wp-json/wc/v3/products",
        (CONSUMER_KEY, CONSUMER_SECRET),
    )


def _normalize_product(product: dict) -> dict:
    return {
        # WooCommerce identity
        "id": product.get("id"),
        "name": product.get("name"),
        "slug": product.get("slug"),
        "type": product.get("type", "simple"),
        "sku": product.get("sku") or None,

        # Pricing
        "price": product.get("price") or None,
        "regular_price": product.get("regular_price") or None,
        "sale_price": product.get("sale_price") or None,

        # Inventory
        "stock_status": product.get("stock_status"),
        "stock_quantity": product.get("stock_quantity"),

        # Product content
        "description": product.get("description"),
        "short_description": product.get("short_description"),

        # Product metadata
        "categories": [
            category.get("name")
            for category in product.get("categories", [])
        ],
        "images": [
            image.get("src")
            for image in product.get("images", [])
        ],
        "attributes": product.get("attributes", []),

        # WooCommerce status
        "product_status": product.get("status"),
        "source_modified_at": (
            product.get("date_modified_gmt")
            or product.get("date_modified")
        ),

        # Product URL
        "permalink": product.get("permalink"),

        # Preserve original WooCommerce response
        "raw_data": product,
    }


def fetch_products_page(
    client: httpx.Client,
    page: int = 1,
    per_page: int = 5,
) -> dict:
    url, auth = _get_auth_config()

    response = client.get(
        url,
        params={
            "page": page,
            "per_page": per_page,
        },
        auth=auth,
    )

    response.raise_for_status()

    products = response.json()

    return {
        "products": [
            _normalize_product(product)
            for product in products
        ],
        "total": int(response.headers.get("X-WP-Total", 0)),
        "total_pages": int(
            response.headers.get("X-WP-TotalPages", 0)
        ),
        "page": page,
    }


def fetch_all_products(
    per_page: int = 100,
) -> dict:
    url, _ = _get_auth_config()

    all_products = []

    with httpx.Client(timeout=30.0) as client:
        first_page = fetch_products_page(
            client=client,
            page=1,
            per_page=per_page,
        )

        all_products.extend(first_page["products"])

        total = first_page["total"]
        total_pages = first_page["total_pages"]

        for page in range(2, total_pages + 1):
            page_data = fetch_products_page(
                client=client,
                page=page,
                per_page=per_page,
            )

            all_products.extend(page_data["products"])

    return {
        "total": total,
        "total_pages": total_pages,
        "fetched_count": len(all_products),
        "products": all_products,
    }


def _normalize_variation(variation: dict) -> dict:
    return {
        "woo_variation_id": variation.get("id"),
        "woo_product_id": variation.get("parent_id"),
        "sku": variation.get("sku") or None,
        "price": variation.get("price") or None,
        "regular_price": variation.get("regular_price") or None,
        "sale_price": variation.get("sale_price") or None,
        "stock_status": variation.get("stock_status"),
        "stock_quantity": variation.get("stock_quantity"),
        "attributes": variation.get("attributes", []),
        "image": variation.get("image"),
        "source_modified_at": (
            variation.get("date_modified_gmt")
            or variation.get("date_modified")
        ),
        "raw_data": variation,
    }


def fetch_product_variations(
    client: httpx.Client,
    product_id: int,
    page: int = 1,
    per_page: int = 100,
) -> dict:
    base_url, auth = _get_auth_config()

    url = f"{base_url}/{product_id}/variations"

    response = client.get(
        url,
        params={
            "page": page,
            "per_page": per_page,
        },
        auth=auth,
    )
    response.raise_for_status()

    variations = response.json()

    return {
        "product_id": product_id,
        "variations": [
            _normalize_variation(item)
            for item in variations
        ],
        "total": int(response.headers.get("X-WP-Total", 0)),
        "total_pages": int(response.headers.get("X-WP-TotalPages", 0)),
        "page": page,
    }


def fetch_all_product_variations(
    product_id: int,
    per_page: int = 100,
) -> dict:
    all_variations = []

    with httpx.Client(timeout=30.0) as client:
        first_page = fetch_product_variations(
            client=client,
            product_id=product_id,
            page=1,
            per_page=per_page,
        )

        all_variations.extend(first_page["variations"])

        for page in range(2, first_page["total_pages"] + 1):
            page_data = fetch_product_variations(
                client=client,
                product_id=product_id,
                page=page,
                per_page=per_page,
            )
            all_variations.extend(page_data["variations"])

    return {
        "product_id": product_id,
        "total": first_page["total"],
        "total_pages": first_page["total_pages"],
        "fetched_count": len(all_variations),
        "variations": all_variations,
    }
    

def fetch_product_by_id(product_id: int) -> dict:
    """
    Fetch one product from WooCommerce by product ID.
    Returns the normalized product.
    """

    base_url, auth = _get_auth_config()

    url = f"{base_url}/{product_id}"

    with httpx.Client(timeout=30.0) as client:
        response = client.get(
            url,
            auth=auth,
        )

        response.raise_for_status()

        product = response.json()

    return _normalize_product(product)
