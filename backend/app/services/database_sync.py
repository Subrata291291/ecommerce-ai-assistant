from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from sqlalchemy import text

from app.services.database import engine


def to_decimal(value):
    if value in (None, ""):
        return None

    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def sync_product(product: dict) -> dict:
    product_id = product.get("id")

    if not product_id:
        raise ValueError("WooCommerce product ID is missing")

    now = datetime.now(timezone.utc)

    query = text("""
        INSERT INTO public.products (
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
            attributes,
            permalink,
            product_status,
            raw_data,
            source_modified_at,
            synced_at,
            is_active,
            updated_at
        )
        VALUES (
            :woo_product_id,
            :name,
            :slug,
            :product_type,
            :sku,
            :price,
            :regular_price,
            :sale_price,
            :stock_status,
            :stock_quantity,
            :description,
            :short_description,
            CAST(:categories AS jsonb),
            CAST(:images AS jsonb),
            CAST(:attributes AS jsonb),
            :permalink,
            :product_status,
            CAST(:raw_data AS jsonb),
            :source_modified_at,
            :synced_at,
            :is_active,
            :updated_at
        )
        ON CONFLICT (woo_product_id)
        DO UPDATE SET
            name = EXCLUDED.name,
            slug = EXCLUDED.slug,
            product_type = EXCLUDED.product_type,
            sku = EXCLUDED.sku,
            price = EXCLUDED.price,
            regular_price = EXCLUDED.regular_price,
            sale_price = EXCLUDED.sale_price,
            stock_status = EXCLUDED.stock_status,
            stock_quantity = EXCLUDED.stock_quantity,
            description = EXCLUDED.description,
            short_description = EXCLUDED.short_description,
            categories = EXCLUDED.categories,
            images = EXCLUDED.images,
            attributes = EXCLUDED.attributes,
            permalink = EXCLUDED.permalink,
            product_status = EXCLUDED.product_status,
            raw_data = EXCLUDED.raw_data,
            source_modified_at = EXCLUDED.source_modified_at,
            synced_at = EXCLUDED.synced_at,
            is_active = EXCLUDED.is_active,
            updated_at = EXCLUDED.updated_at
        RETURNING woo_product_id
    """)

    params = {
        "woo_product_id": product_id,
        "name": product.get("name") or "Unnamed product",
        "slug": product.get("slug"),
        "product_type": product.get("type") or "simple",
        "sku": product.get("sku"),
        "price": to_decimal(product.get("price")),
        "regular_price": to_decimal(product.get("regular_price")),
        "sale_price": to_decimal(product.get("sale_price")),
        "stock_status": product.get("stock_status"),
        "stock_quantity": product.get("stock_quantity"),
        "description": product.get("description"),
        "short_description": product.get("short_description"),
        "categories": __import__("json").dumps(
            product.get("categories") or []
        ),
        "images": __import__("json").dumps(
            product.get("images") or []
        ),
        "attributes": __import__("json").dumps(
            product.get("attributes") or []
        ),
        "permalink": product.get("permalink"),
        "product_status": product.get("product_status"),
        "raw_data": __import__("json").dumps(
            product.get("raw_data") or {}
        ),
        "source_modified_at": product.get("source_modified_at"),
        "synced_at": now,
        "is_active": product.get("product_status") == "publish",
        "updated_at": now,
    }

    with engine.begin() as connection:
        result = connection.execute(query, params)
        saved_id = result.scalar_one()

    return {
        "success": True,
        "woo_product_id": saved_id,
        "name": params["name"],
    }

    import json
from datetime import datetime, timezone
from decimal import Decimal


def parse_source_datetime(value):
    if not value:
        return None

    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))

        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)

        return parsed
    except (ValueError, TypeError):
        return None


def sync_variation(variation: dict) -> dict:
    from sqlalchemy import text
    from app.services.database import engine

    sql = text("""
        INSERT INTO public.product_variations (
            woo_variation_id,
            woo_product_id,
            sku,
            price,
            regular_price,
            sale_price,
            stock_status,
            stock_quantity,
            attributes,
            image,
            raw_data,
            source_modified_at,
            synced_at,
            is_active,
            updated_at
        )
        VALUES (
            :woo_variation_id,
            :woo_product_id,
            :sku,
            :price,
            :regular_price,
            :sale_price,
            :stock_status,
            :stock_quantity,
            CAST(:attributes AS JSONB),
            CAST(:image AS JSONB),
            CAST(:raw_data AS JSONB),
            :source_modified_at,
            NOW(),
            TRUE,
            NOW()
        )
        ON CONFLICT (woo_variation_id)
        DO UPDATE SET
            woo_product_id = EXCLUDED.woo_product_id,
            sku = EXCLUDED.sku,
            price = EXCLUDED.price,
            regular_price = EXCLUDED.regular_price,
            sale_price = EXCLUDED.sale_price,
            stock_status = EXCLUDED.stock_status,
            stock_quantity = EXCLUDED.stock_quantity,
            attributes = EXCLUDED.attributes,
            image = EXCLUDED.image,
            raw_data = EXCLUDED.raw_data,
            source_modified_at = EXCLUDED.source_modified_at,
            synced_at = NOW(),
            is_active = TRUE,
            updated_at = NOW()
    """)

    params = {
        "woo_variation_id": variation["woo_variation_id"],
        "woo_product_id": variation["woo_product_id"],
        "sku": variation.get("sku"),
        "price": Decimal(str(variation["price"])) if variation.get("price") else None,
        "regular_price": Decimal(str(variation["regular_price"])) if variation.get("regular_price") else None,
        "sale_price": Decimal(str(variation["sale_price"])) if variation.get("sale_price") else None,
        "stock_status": variation.get("stock_status"),
        "stock_quantity": variation.get("stock_quantity"),
        "attributes": json.dumps(variation.get("attributes") or []),
        "image": json.dumps(variation.get("image")),
        "raw_data": json.dumps(variation.get("raw_data") or {}),
        "source_modified_at": parse_source_datetime(
            variation.get("source_modified_at")
        ),
    }

    with engine.begin() as connection:
        connection.execute(sql, params)

    return {
        "success": True,
        "woo_variation_id": variation["woo_variation_id"],
        "woo_product_id": variation["woo_product_id"],
    }


def deactivate_product(product_id: int) -> dict:
    """
    Mark a WooCommerce product and its variations inactive.
    Keeps database records for historical reference.
    """

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE public.products
                SET
                    is_active = FALSE,
                    synced_at = NOW(),
                    updated_at = NOW()
                WHERE woo_product_id = :product_id
                RETURNING woo_product_id
            """),
            {"product_id": product_id}
        )

        saved_id = result.scalar_one_or_none()

        connection.execute(
            text("""
                UPDATE public.product_variations
                SET
                    is_active = FALSE,
                    synced_at = NOW(),
                    updated_at = NOW()
                WHERE woo_product_id = :product_id
            """),
            {"product_id": product_id}
        )

    return {
        "success": True,
        "woo_product_id": product_id,
        "deactivated": saved_id is not None
    }


def deactivate_product_variations(product_id: int) -> dict:
    """
    Mark all existing variations inactive before refreshing them.
    Current variations will be reactivated by sync_variation().
    """

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE public.product_variations
                SET
                    is_active = FALSE,
                    synced_at = NOW(),
                    updated_at = NOW()
                WHERE woo_product_id = :product_id
                RETURNING woo_variation_id
            """),
            {"product_id": product_id}
        )

        deactivated_count = len(result.fetchall())

    return {
        "success": True,
        "woo_product_id": product_id,
        "deactivated_variations": deactivated_count
    }



def deactivate_stale_product_variations(
    product_id: int,
    active_variation_ids: list[int],
) -> dict:
    """
    Deactivate only variations that are no longer returned
    by WooCommerce.
    """

    with engine.begin() as connection:
        if active_variation_ids:
            result = connection.execute(
                text("""
                    UPDATE public.product_variations
                    SET
                        is_active = FALSE,
                        synced_at = NOW(),
                        updated_at = NOW()
                    WHERE
                        woo_product_id = :product_id
                        AND NOT (
                            woo_variation_id = ANY(:active_ids)
                        )
                    RETURNING woo_variation_id
                """),
                {
                    "product_id": product_id,
                    "active_ids": active_variation_ids,
                }
            )
        else:
            result = connection.execute(
                text("""
                    UPDATE public.product_variations
                    SET
                        is_active = FALSE,
                        synced_at = NOW(),
                        updated_at = NOW()
                    WHERE woo_product_id = :product_id
                    RETURNING woo_variation_id
                """),
                {"product_id": product_id}
            )

        deactivated_count = len(result.fetchall())

    return {
        "success": True,
        "woo_product_id": product_id,
        "deactivated_variations": deactivated_count,
    }
