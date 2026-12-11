
import json
import uuid

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import text

from app.services.database import engine


# ============================================================
# COMMON HELPERS
# ============================================================

def to_decimal(value):
    """Safely convert a value to Decimal."""
    if value in (None, ""):
        return None

    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def parse_source_datetime(value):
    """
    Parse WooCommerce source modification timestamp.

    Naive timestamps are interpreted as UTC.
    Invalid or missing values return None.
    """
    if value is None or value == "":
        return None

    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )
        except ValueError:
            return None
    else:
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed.astimezone(timezone.utc)


def compare_source_timestamp(
    incoming_timestamp,
    existing_timestamp,
    record_exists: bool,
) -> str:
    """
    Compare WooCommerce source timestamps.

    Returns:
        new     : New record or newer snapshot.
        equal   : Equal timestamps or both NULL.
        older   : Incoming timestamp is older.
        missing : Incoming NULL but existing timestamp is valid.
    """
    if not record_exists:
        return "new"

    incoming = parse_source_datetime(incoming_timestamp)
    existing = parse_source_datetime(existing_timestamp)

    if incoming is None and existing is None:
        return "equal"

    if incoming is None:
        return "missing"

    if existing is None:
        return "new"

    if incoming > existing:
        return "new"

    if incoming < existing:
        return "older"

    return "equal"


def should_apply_snapshot(
    incoming_timestamp,
    existing_timestamp,
    record_exists: bool,
) -> bool:
    """Backward-compatible boolean timestamp check."""
    return (
        compare_source_timestamp(
            incoming_timestamp,
            existing_timestamp,
            record_exists,
        ) == "new"
    )


def _json(value, default):
    """Serialize JSON-compatible values safely."""
    if value is None:
        value = default

    return json.dumps(value, default=str)


# ============================================================
# PRODUCT LOCKING
# ============================================================

def acquire_product_lock(connection, product_id: int):
    """
    Acquire transaction-scoped PostgreSQL advisory lock.

    The lock is automatically released on commit or rollback.
    All product sync and deactivation operations use this lock.
    """
    product_id = int(product_id)

    if product_id <= 0:
        raise ValueError("Invalid WooCommerce product ID.")

    connection.execute(
        text("""
            SELECT pg_advisory_xact_lock(
                hashtextextended(
                    'woocommerce-product:' || :product_id,
                    0
                )
            )
        """),
        {"product_id": str(product_id)},
    )



def is_product_tombstoned(connection, product_id: int) -> bool:
    """Return True if this product has a deletion tombstone."""
    result = connection.execute(
        text("""
            SELECT EXISTS (
                SELECT 1
                FROM public.product_sync_tombstones
                WHERE woo_product_id = :product_id
            )
        """),
        {"product_id": int(product_id)},
    )

    return bool(result.scalar_one())


# ============================================================
# EXISTING SOURCE TIMESTAMP
# ============================================================

def get_existing_source_timestamp(
    connection,
    table_name: str,
    id_column: str,
    record_id: int,
):
    """
    Read existing source timestamp.

    Only explicitly allowed table and column names are accepted.
    """
    allowed = {
        ("products", "woo_product_id"),
        ("product_variations", "woo_variation_id"),
    }

    if (table_name, id_column) not in allowed:
        raise ValueError("Unsupported table or ID column.")

    query = text(f"""
        SELECT source_modified_at
        FROM public.{table_name}
        WHERE {id_column} = :record_id
        FOR UPDATE
    """)

    return connection.execute(
        query,
        {"record_id": record_id},
    ).scalar_one_or_none()


def record_exists(
    connection,
    table_name: str,
    id_column: str,
    record_id: int,
) -> bool:
    """Check whether a product or variation exists."""
    allowed = {
        ("products", "woo_product_id"),
        ("product_variations", "woo_variation_id"),
    }

    if (table_name, id_column) not in allowed:
        raise ValueError("Unsupported table or ID column.")

    result = connection.execute(
        text(f"""
            SELECT EXISTS(
                SELECT 1
                FROM public.{table_name}
                WHERE {id_column} = :record_id
            )
        """),
        {"record_id": record_id},
    )

    return bool(result.scalar_one())


# ============================================================
# PRODUCT SYNC
# ============================================================

def _sync_product(connection, product: dict) -> dict:
    product_id = product.get("id")

    if not product_id:
        raise ValueError("WooCommerce product ID is missing.")

    product_id = int(product_id)

    if is_product_tombstoned(connection, product_id):
        return {
            "success": True,
            "status": "skipped_tombstoned",
            "woo_product_id": product_id,
        }

    incoming_timestamp = parse_source_datetime(
        product.get("source_modified_at")
    )

    existing_timestamp = get_existing_source_timestamp(
        connection,
        "products",
        "woo_product_id",
        product_id,
    )

    exists = record_exists(
        connection,
        "products",
        "woo_product_id",
        product_id,
    )

    timestamp_status = compare_source_timestamp(
        incoming_timestamp,
        existing_timestamp,
        exists,
    )

    # Never overwrite a newer database snapshot.
    if timestamp_status in {"older", "missing"}:
        return {
            "success": True,
            "status": "skipped_stale",
            "woo_product_id": product_id,
        }

    # Equal timestamp: parent unchanged.
    # Variations will still be checked independently.
    if timestamp_status == "equal":
        return {
            "success": True,
            "status": "unchanged",
            "woo_product_id": product_id,
        }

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
        "regular_price": to_decimal(
            product.get("regular_price")
        ),
        "sale_price": to_decimal(product.get("sale_price")),
        "stock_status": product.get("stock_status"),
        "stock_quantity": to_decimal(
            product.get("stock_quantity")
        ),
        "description": product.get("description"),
        "short_description": product.get("short_description"),
        "categories": _json(product.get("categories"), []),
        "images": _json(product.get("images"), []),
        "attributes": _json(product.get("attributes"), []),
        "permalink": product.get("permalink"),
        "product_status": product.get("product_status"),
        "raw_data": _json(product.get("raw_data"), {}),
        "source_modified_at": incoming_timestamp,
        "synced_at": now,
        "is_active": product.get("product_status") == "publish",
        "updated_at": now,
    }

    saved_id = connection.execute(
        query,
        params,
    ).scalar_one()

    return {
        "success": True,
        "status": "inserted_or_updated",
        "woo_product_id": saved_id,
        "name": params["name"],
    }


def sync_product(product: dict, connection=None) -> dict:
    """Sync a single product with transaction ownership."""

    product_id = product.get("id")

    if not product_id:
        raise ValueError("WooCommerce product ID is missing.")

    product_id = int(product_id)

    if connection is not None:
        acquire_product_lock(connection, product_id)
        return _sync_product(connection, product)

    with engine.begin() as conn:
        acquire_product_lock(conn, product_id)
        return _sync_product(conn, product)


# ============================================================
# VARIATION SYNC
# ============================================================

def _sync_variation(connection, variation: dict) -> dict:
    variation_id = variation.get("woo_variation_id")
    product_id = variation.get("woo_product_id")

    if not variation_id:
        raise ValueError("WooCommerce variation ID is missing.")

    if not product_id:
        raise ValueError("WooCommerce parent product ID is missing.")

    variation_id = int(variation_id)
    product_id = int(product_id)


    if is_product_tombstoned(connection, product_id):
        return {
            "success": True,
            "status": "skipped_tombstoned",
            "woo_variation_id": variation_id,
            "woo_product_id": product_id,
        }


    existing_timestamp = get_existing_source_timestamp(
        connection,
        "product_variations",
        "woo_variation_id",
        variation_id,
    )

    exists = record_exists(
        connection,
        "product_variations",
        "woo_variation_id",
        variation_id,
    )

    incoming_timestamp = parse_source_datetime(
        variation.get("source_modified_at")
    )

    timestamp_status = compare_source_timestamp(
        incoming_timestamp,
        existing_timestamp,
        exists,
    )

    if timestamp_status in {"older", "missing", "equal"}:
        return {
            "success": True,
            "status": f"skipped_{timestamp_status}",
            "woo_variation_id": variation_id,
            "woo_product_id": product_id,
        }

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
            CAST(:attributes AS jsonb),
            CAST(:image AS jsonb),
            CAST(:raw_data AS jsonb),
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
        "woo_variation_id": variation_id,
        "woo_product_id": product_id,
        "sku": variation.get("sku"),
        "price": to_decimal(variation.get("price")),
        "regular_price": to_decimal(
            variation.get("regular_price")
        ),
        "sale_price": to_decimal(variation.get("sale_price")),
        "stock_status": variation.get("stock_status"),
        "stock_quantity": to_decimal(
            variation.get("stock_quantity")
        ),
        "attributes": _json(variation.get("attributes"), []),
        "image": _json(variation.get("image"), {}),
        "raw_data": _json(variation.get("raw_data"), {}),
        "source_modified_at": incoming_timestamp,
    }

    connection.execute(sql, params)

    return {
        "success": True,
        "status": "inserted_or_updated",
        "woo_variation_id": variation_id,
        "woo_product_id": product_id,
    }


def sync_variation(variation: dict, connection=None) -> dict:
    """Sync a single variation with transaction ownership."""

    product_id = variation.get("woo_product_id")

    if not product_id:
        raise ValueError("WooCommerce parent product ID is missing.")

    product_id = int(product_id)

    if connection is not None:
        acquire_product_lock(connection, product_id)
        return _sync_variation(connection, variation)

    with engine.begin() as conn:
        acquire_product_lock(conn, product_id)
        return _sync_variation(conn, variation)


# ============================================================
# VARIATION DEACTIVATION
# ============================================================

def _deactivate_product_variations(
    connection,
    product_id: int,
) -> int:
    result = connection.execute(
        text("""
            UPDATE public.product_variations
            SET
                is_active = FALSE,
                synced_at = NOW(),
                updated_at = NOW()
            WHERE woo_product_id = :product_id
              AND is_active = TRUE
            RETURNING woo_variation_id
        """),
        {"product_id": product_id},
    )

    return len(result.fetchall())


def deactivate_product_variations(
    product_id: int,
    connection=None,
) -> dict:
    product_id = int(product_id)

    if connection is not None:
        acquire_product_lock(connection, product_id)

        count = _deactivate_product_variations(
            connection,
            product_id,
        )
    else:
        with engine.begin() as conn:
            acquire_product_lock(conn, product_id)

            count = _deactivate_product_variations(
                conn,
                product_id,
            )

    return {
        "success": True,
        "woo_product_id": product_id,
        "deactivated_variations": count,
    }


def _deactivate_stale_product_variations(
    connection,
    product_id: int,
    active_variation_ids: list[int],
) -> int:
    active_ids = [
        int(value)
        for value in active_variation_ids
    ]

    if active_ids:
        result = connection.execute(
            text("""
                UPDATE public.product_variations
                SET
                    is_active = FALSE,
                    synced_at = NOW(),
                    updated_at = NOW()
                WHERE woo_product_id = :product_id
                  AND is_active = TRUE
                  AND NOT (
                      woo_variation_id = ANY(
                          CAST(:active_ids AS bigint[])
                      )
                  )
                RETURNING woo_variation_id
            """),
            {
                "product_id": product_id,
                "active_ids": active_ids,
            },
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
                  AND is_active = TRUE
                RETURNING woo_variation_id
            """),
            {"product_id": product_id},
        )

    return len(result.fetchall())


def deactivate_stale_product_variations(
    product_id: int,
    active_variation_ids: list[int],
    connection=None,
) -> dict:
    product_id = int(product_id)

    if connection is not None:
        acquire_product_lock(connection, product_id)

        count = _deactivate_stale_product_variations(
            connection,
            product_id,
            active_variation_ids,
        )
    else:
        with engine.begin() as conn:
            acquire_product_lock(conn, product_id)

            count = _deactivate_stale_product_variations(
                conn,
                product_id,
                active_variation_ids,
            )

    return {
        "success": True,
        "woo_product_id": product_id,
        "deactivated_variations": count,
    }


# ============================================================
# ATOMIC PRODUCT + VARIATIONS SYNC
# ============================================================

def sync_product_with_variations(
    product: dict,
    variations: list[dict],
) -> dict:
    """
    Atomically sync a parent product and all its variations.

    WooCommerce network calls must happen before this function.

    Parent and variations are committed or rolled back together.

    Parent timestamp and each variation timestamp are evaluated
    independently.
    """

    product_id = product.get("id")

    if not product_id:
        raise ValueError("WooCommerce product ID is missing.")

    product_id = int(product_id)

    if not isinstance(variations, list):
        raise ValueError("Variations must be a list.")

    # Validate all variations before opening the transaction.
    for variation in variations:
        if not isinstance(variation, dict):
            raise ValueError("Invalid variation object.")

        if int(variation.get("woo_product_id") or 0) != product_id:
            raise ValueError(
                "Variation belongs to a different parent product."
            )

        if int(variation.get("woo_variation_id") or 0) <= 0:
            raise ValueError(
                "Invalid WooCommerce variation ID."
            )

    with engine.begin() as connection:

        acquire_product_lock(connection, product_id)

        if is_product_tombstoned(connection, product_id):
            return {
                "success": True,
                "status": "skipped_tombstoned",
                "woo_product_id": product_id,
                "variations_received": len(variations),
                "variations_processed": 0,
                "deactivated_variations": 0,
            }


        # Parent timestamp check and sync.
        product_result = _sync_product(
            connection,
            product,
        )

        # Older or missing parent timestamp must reject
        # the entire snapshot. Do not process its variations
        # or deactivate existing variations.
        if product_result["status"] == "skipped_stale":
            return {
                "success": True,
                "status": "skipped_stale_product",
                "woo_product_id": product_id,
                "variations_received": len(variations),
                "variations_processed": 0,
                "deactivated_variations": 0,
            }

        # An unchanged parent is allowed to continue.
        # Each variation is independently timestamp-checked.

        if product.get("product_status") != "publish":
            deactivated_count = _deactivate_product_variations(
                connection,
                product_id,
            )

            return {
                "success": True,
                "status": "synced_unpublished",
                "woo_product_id": product_id,
                "variations_received": len(variations),
                "variations_processed": 0,
                "deactivated_variations": deactivated_count,
            }

        if product.get("type") != "variable":
            deactivated_count = _deactivate_product_variations(
                connection,
                product_id,
            )

            return {
                "success": True,
                "status": "synced_simple_product",
                "woo_product_id": product_id,
                "variations_received": 0,
                "variations_processed": 0,
                "deactivated_variations": deactivated_count,
            }

        # Independently sync each variation.
        variation_results = []

        for variation in variations:
            result = _sync_variation(
                connection,
                variation,
            )

            variation_results.append(result)

        # Only deactivate records absent from the complete
        # WooCommerce variation response.
        active_variation_ids = [
            int(variation["woo_variation_id"])
            for variation in variations
        ]

        deactivated_count = _deactivate_stale_product_variations(
            connection,
            product_id,
            active_variation_ids,
        )

        return {
            "success": True,
            "status": (
                "synced"
                if product_result["status"] == "inserted_or_updated"
                else "parent_unchanged_variations_checked"
            ),
            "woo_product_id": product_id,
            "parent_status": product_result["status"],
            "variations_received": len(variations),
            "variations_processed": len(variation_results),
            "variations_updated": sum(
                1
                for item in variation_results
                if item["status"] == "inserted_or_updated"
            ),
            "variations_skipped": sum(
                1
                for item in variation_results
                if item["status"] != "inserted_or_updated"
            ),
            "deactivated_variations": deactivated_count,
            "variation_results": variation_results,
        }


# ============================================================
# PRODUCT DEACTIVATION
# ============================================================

def deactivate_product(
    product_id: int,
    connection=None,
) -> dict:
    """
    Soft-delete a product and all its variations.

    Uses the same transaction-scoped product lock.
    """

    product_id = int(product_id)

    if product_id <= 0:
        raise ValueError("Invalid WooCommerce product ID.")

    def _deactivate(conn):
        acquire_product_lock(conn, product_id)

        # Permanently record the deletion event.
        conn.execute(
            text("""
                INSERT INTO public.product_sync_tombstones (
                    woo_product_id
                )
                VALUES (:product_id)
                ON CONFLICT (woo_product_id) DO NOTHING
            """),
            {"product_id": product_id},
        )

        result = conn.execute(
            text("""
                UPDATE public.products
                SET
                    is_active = FALSE,
                    synced_at = NOW(),
                    updated_at = NOW()
                WHERE woo_product_id = :product_id
                RETURNING woo_product_id
            """),
            {"product_id": product_id},
        )

        saved_id = result.scalar_one_or_none()

        variation_count = _deactivate_product_variations(
            conn,
            product_id,
        )

        return {
            "success": True,
            "woo_product_id": product_id,
            "deactivated": saved_id is not None,
            "deactivated_variations": variation_count,
        }

    if connection is not None:
        return _deactivate(connection)

    with engine.begin() as conn:
        return _deactivate(conn)


# ============================================================
# WEBHOOK IDEMPOTENCY + LEASE RECOVERY
# ============================================================


def claim_webhook_event(
    webhook_id: int,
    delivery_id: int,
    topic: str,
    product_id: int,
    payload_hash: str,
    max_attempts: int = 5,
    stale_after_seconds: int = 300,
) -> dict:
    """
    Atomically claim or reclaim a WooCommerce webhook delivery.

    A delivery can be claimed when:
      - It is new.
      - It previously failed and attempts remain.
      - It is processing but its lease has expired.

    A stale processing event at max_attempts is marked failed.

    Payload, topic and product ID must match for retries
    and terminal failure updates.

    Each successful claim receives a new ownership token.
    """

    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1.")

    if stale_after_seconds < 1:
        raise ValueError("stale_after_seconds must be positive.")

    claim_token = str(uuid.uuid4())

    params = {
        "webhook_id": webhook_id,
        "delivery_id": delivery_id,
        "topic": topic,
        "product_id": product_id,
        "payload_hash": payload_hash,
        "max_attempts": max_attempts,
        "stale_after_seconds": stale_after_seconds,
        "claim_token": claim_token,
    }

    with engine.begin() as connection:

        # ----------------------------------------------------
        # 1. Terminalize stale processing events that exhausted
        #    their retry limit.
        #
        #    Identity checks prevent a different payload from
        #    modifying the original webhook event.
        # ----------------------------------------------------

        connection.execute(
            text("""
                UPDATE public.webhook_events
                SET
                    status = 'failed',
                    last_error =
                        'Processing lease expired after maximum attempts.',
                    updated_at = NOW(),
                    processed_at = NULL,
                    claim_token = NULL
                WHERE webhook_id = :webhook_id
                  AND delivery_id = :delivery_id
                  AND status = 'processing'
                  AND attempt_count >= :max_attempts
                  AND updated_at < NOW() - (
                      :stale_after_seconds * INTERVAL '1 second'
                  )
                  AND payload_hash = :payload_hash
                  AND topic = :topic
                  AND product_id = :product_id
            """),
            params,
        )

        # ----------------------------------------------------
        # 2. Insert a new event or reclaim an eligible event.
        # ----------------------------------------------------

        query = text("""
            INSERT INTO public.webhook_events (
                webhook_id,
                delivery_id,
                topic,
                product_id,
                payload_hash,
                status,
                attempt_count,
                claim_token
            )
            VALUES (
                :webhook_id,
                :delivery_id,
                :topic,
                :product_id,
                :payload_hash,
                'processing',
                1,
                :claim_token
            )
            ON CONFLICT (webhook_id, delivery_id)
            DO UPDATE SET
                status = 'processing',
                attempt_count =
                    public.webhook_events.attempt_count + 1,
                last_error = NULL,
                updated_at = NOW(),
                processed_at = NULL,
                claim_token = EXCLUDED.claim_token
            WHERE
                public.webhook_events.attempt_count < :max_attempts
                AND public.webhook_events.payload_hash =
                    EXCLUDED.payload_hash
                AND public.webhook_events.topic = EXCLUDED.topic
                AND public.webhook_events.product_id =
                    EXCLUDED.product_id
                AND (
                    public.webhook_events.status = 'failed'
                    OR (
                        public.webhook_events.status = 'processing'
                        AND public.webhook_events.updated_at <
                            NOW() - (
                                :stale_after_seconds
                                * INTERVAL '1 second'
                            )
                    )
                )
            RETURNING id, status, attempt_count, claim_token
        """)

        result = connection.execute(
            query,
            params,
        ).mappings().first()

        if result:
            return {
                "claimed": True,
                "event_id": result["id"],
                "status": result["status"],
                "attempt_count": result["attempt_count"],
                "claim_token": str(result["claim_token"]),
            }

        # ----------------------------------------------------
        # 3. Return existing event state when not claimed.
        # ----------------------------------------------------

        existing = connection.execute(
            text("""
                SELECT
                    id,
                    status,
                    attempt_count,
                    payload_hash,
                    topic,
                    product_id
                FROM public.webhook_events
                WHERE webhook_id = :webhook_id
                  AND delivery_id = :delivery_id
            """),
            {
                "webhook_id": webhook_id,
                "delivery_id": delivery_id,
            },
        ).mappings().one()

        return {
            "claimed": False,
            "event_id": existing["id"],
            "status": existing["status"],
            "attempt_count": existing["attempt_count"],
            "payload_matches":
                existing["payload_hash"] == payload_hash,
            "topic_matches":
                existing["topic"] == topic,
            "product_id_matches":
                existing["product_id"] == product_id,
        }



def mark_webhook_processed(
    event_id: int,
    claim_token: str,
) -> None:
    """Mark an event processed only if the caller owns its lease."""

    with engine.begin() as connection:

        result = connection.execute(
            text("""
                UPDATE public.webhook_events
                SET
                    status = 'processed',
                    last_error = NULL,
                    processed_at = NOW(),
                    updated_at = NOW(),
                    claim_token = NULL
                WHERE id = :event_id
                  AND status = 'processing'
                  AND claim_token = :claim_token
            """),
            {
                "event_id": event_id,
                "claim_token": claim_token,
            },
        )

        if result.rowcount != 1:
            raise RuntimeError(
                "Unable to mark webhook event as processed: "
                "claim ownership lost or event state changed."
            )


def mark_webhook_failed(
    event_id: int,
    error_message: str,
    claim_token: str,
) -> None:
    """Mark an event failed only if the caller owns its lease."""

    with engine.begin() as connection:

        result = connection.execute(
            text("""
                UPDATE public.webhook_events
                SET
                    status = 'failed',
                    last_error = :error_message,
                    updated_at = NOW(),
                    claim_token = NULL
                WHERE id = :event_id
                  AND status = 'processing'
                  AND claim_token = :claim_token
            """),
            {
                "event_id": event_id,
                "error_message": str(error_message)[:1000],
                "claim_token": claim_token,
            },
        )

        if result.rowcount != 1:
            raise RuntimeError(
                "Unable to mark webhook event as failed: "
                "claim ownership lost or event state changed."
            )
