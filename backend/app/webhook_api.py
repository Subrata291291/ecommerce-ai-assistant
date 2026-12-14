
import base64
import hashlib
import hmac
import json
import logging
import httpx

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from app.services.database_sync import (
    claim_webhook_event,
    mark_webhook_processed,
    mark_webhook_failed,
    sync_product_with_variations,
    deactivate_product,
)

from app.services.woocommerce import (
    fetch_product_by_id,
    fetch_all_product_variations,
)
from app.config import settings

logger = logging.getLogger(__name__)

MAX_WEBHOOK_BODY_BYTES = 1_048_576  # 1 MB
MAX_WEBHOOK_ATTEMPTS = 5

ALLOWED_TOPICS = {
    "product.created",
    "product.updated",
    "product.deleted",
}

WEBHOOK_TOPIC_SETTINGS = {
    "product.created": "woocommerce_webhook_product_created_id",
    "product.updated": "woocommerce_webhook_product_updated_id",
    "product.deleted": "woocommerce_webhook_product_deleted_id",
}

router = APIRouter(
    prefix="/api/webhooks",
    tags=["WooCommerce Webhooks"],
)


# ============================================================
# WEBHOOK SECURITY
# ============================================================

def verify_webhook_signature(
    payload: bytes,
    signature: str,
) -> bool:
    """Verify WooCommerce HMAC-SHA256 webhook signature."""

    secret = settings.woocommerce_webhook_secret
    
    if not secret or not signature:
        return False

    digest = hmac.new(
        secret.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).digest()

    expected_signature = base64.b64encode(
        digest
    ).decode("utf-8")

    return hmac.compare_digest(
        expected_signature,
        signature.strip(),
    )


def parse_positive_integer(
    value: str | int | None,
    field_name: str,
) -> int:
    """Parse a positive integer from a webhook header or payload."""

    if isinstance(value, bool) or value is None:
        raise ValueError(f"{field_name} is invalid.")

    if isinstance(value, int):
        parsed = value

    elif isinstance(value, str) and value.strip().isdecimal():
        parsed = int(value.strip())

    else:
        raise ValueError(f"{field_name} is invalid.")

    if parsed <= 0:
        raise ValueError(f"{field_name} must be positive.")

    return parsed





def validate_webhook_topic_mapping(
    webhook_id: int,
    topic: str,
) -> None:
    """
    Validate that the incoming webhook ID matches
    the configured webhook topic.
    """

    expected_ids = {}

    for configured_topic, setting_name in WEBHOOK_TOPIC_SETTINGS.items():

        raw_id = getattr(settings, setting_name)

        if raw_id is None or not str(raw_id).strip():
            continue

        try:
            configured_id = parse_positive_integer(
                raw_id,
                setting_name,
            )
        except ValueError as exc:
            raise RuntimeError(
                f"Invalid webhook configuration: {setting_name}"
            ) from exc

        expected_ids[configured_topic] = configured_id

    # At least one webhook must be configured.
    if not expected_ids:
        raise RuntimeError(
            "At least one WooCommerce webhook ID must be configured."
        )

    # Every configured webhook must have a unique ID.
    configured_id_values = list(expected_ids.values())

    if len(configured_id_values) != len(set(configured_id_values)):
        raise RuntimeError(
            "WooCommerce webhook IDs must be unique."
        )

    expected_topic = next(
        (
            configured_topic
            for configured_topic, configured_id in expected_ids.items()
            if configured_id == webhook_id
        ),
        None,
    )

    if expected_topic != topic:
        raise ValueError(
            "Webhook ID does not match the configured topic."
        )



def verify_product_deleted(product_id: int) -> bool:
    """
    Verify deletion against the WooCommerce REST API.

    Returns True only for WooCommerce's product-specific
    invalid-ID response.

    Other HTTP errors are propagated.
    """

    try:
        fetch_product_by_id(product_id)
        return False

    except httpx.HTTPStatusError as exc:

        if exc.response.status_code != 404:
            raise

        try:
            error_data = exc.response.json()
        except ValueError:
            raise

        if not isinstance(error_data, dict):
            raise

        error_code = error_data.get("code")

        if error_code == "woocommerce_rest_product_invalid_id":
            return True

        # A generic 404 is not sufficient proof of deletion.
        raise


def mark_event_failed_safely(
    event_id: int,
    error_message: str,
    claim_token: str,
) -> None:
    """Mark an event failed only if this worker still owns it."""

    try:
        mark_webhook_failed(
            event_id,
            error_message,
            claim_token,
        )

    except Exception:
        logger.exception(
            "Unable to mark webhook event %s as failed.",
            event_id,
        )


# ============================================================
# PRODUCT SYNCHRONIZATION
# ============================================================

def process_product_sync(product_id: int) -> dict:
    """
    Fetch product and variations from WooCommerce first.

    All database writes are delegated to
    sync_product_with_variations(), which owns one transaction.

    Network requests must not run inside the database transaction.
    """

    # Step 1: Fetch the latest parent product.
    product = fetch_product_by_id(product_id)

    if not isinstance(product, dict):
        raise ValueError(
            "WooCommerce returned an invalid product response."
        )

    if int(product.get("id") or 0) != product_id:
        raise ValueError(
            "WooCommerce product ID does not match webhook product ID."
        )

    # Step 2: Fetch all variations before starting DB transaction.
    variations = []

    if (
        product.get("product_status") == "publish"
        and product.get("type") == "variable"
    ):
        variation_result = fetch_all_product_variations(
            product_id=product_id,
            per_page=100,
        )

        if not isinstance(variation_result, dict):
            raise ValueError(
                "WooCommerce returned an invalid variation response."
            )

        variations = variation_result.get("variations", [])

        if not isinstance(variations, list):
            raise ValueError(
                "WooCommerce variations response must be a list."
            )

        # Validate normalized variation IDs and parent IDs.
        for variation in variations:

            if not isinstance(variation, dict):
                raise ValueError(
                    "Invalid variation object received from WooCommerce."
                )

            variation_product_id = int(
                variation.get("woo_product_id") or 0
            )

            variation_id = int(
                variation.get("woo_variation_id") or 0
            )

            if variation_id <= 0:
                raise ValueError(
                    "WooCommerce variation ID is missing."
                )

            if variation_product_id != product_id:
                raise ValueError(
                    "Variation parent product ID mismatch."
                )

    # Step 3: One atomic database transaction.
    sync_result = sync_product_with_variations(
        product=product,
        variations=variations,
    )

    return {
        "product": {
            "success": sync_result["success"],
            "status": sync_result["status"],
            "woo_product_id": sync_result["woo_product_id"],
        },
        "variations_synced": sync_result.get(
            "variations_processed",
            0,
        ),
        "variations_received": sync_result.get(
            "variations_received",
            0,
        ),
        "variations_deactivated": sync_result.get(
            "deactivated_variations",
            0,
        ),
        "message": "Product synchronization completed.",
        "sync_details": sync_result,
    }


# ============================================================
# WEBHOOK ENDPOINT
# ============================================================

@router.post("/woocommerce")
async def woocommerce_webhook(request: Request):

    # --------------------------------------------------------
    # 1. Read request body with size protection
    # --------------------------------------------------------

    payload = await read_limited_body(request)


    # --------------------------------------------------------
    # Handle WooCommerce activation ping (no HMAC signature)
    # --------------------------------------------------------

    signature = request.headers.get(
        "X-WC-Webhook-Signature",
        "",
    ).strip()

    if not signature:
        try:
            ping_text = payload.decode("ascii").strip()
            key, separator, value = ping_text.partition("=")

            if (
                separator
                and key == "webhook_id"
                and value.isdecimal()
            ):
                ping_id = parse_positive_integer(
                    value,
                    "webhook_id",
                )

                configured_ids = []

                for setting_name in WEBHOOK_TOPIC_SETTINGS.values():
                    raw_id = getattr(settings, setting_name, None)

                    if raw_id is not None and str(raw_id).strip():
                        configured_ids.append(
                            parse_positive_integer(
                                raw_id,
                                setting_name,
                            )
                        )

                if ping_id in configured_ids:
                    logger.info(
                        "WooCommerce activation ping accepted. Webhook ID: %s",
                        ping_id,
                    )

                    return {
                        "success": True,
                        "message": "WooCommerce activation ping received.",
                    }

        except (UnicodeDecodeError, ValueError):
            pass


    # --------------------------------------------------------
    # 2. Verify HMAC signature
    # --------------------------------------------------------

    signature = request.headers.get(
        "X-WC-Webhook-Signature",
        "",
    )

    if not verify_webhook_signature(payload, signature):
        raise HTTPException(
            status_code=401,
            detail="Invalid WooCommerce webhook signature.",
        )

    # --------------------------------------------------------
    # 3. Read and validate topic
    # --------------------------------------------------------

    topic = request.headers.get(
        "X-WC-Webhook-Topic",
        "",
    ).strip().lower()

    if topic not in ALLOWED_TOPICS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported WooCommerce webhook topic.",
        )

    # --------------------------------------------------------
    # 4. Validate webhook IDs
    # --------------------------------------------------------

    try:
        webhook_id = parse_positive_integer(
            request.headers.get("X-WC-Webhook-ID"),
            "X-WC-Webhook-ID",
        )

        delivery_id = request.headers.get(
            "X-WC-Webhook-Delivery-ID",
            "",
        ).strip()

        if not delivery_id or len(delivery_id) > 128:
            raise ValueError("X-WC-Webhook-Delivery-ID is invalid.")

    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid WooCommerce webhook identifiers.",
        )

    # --------------------------------------------------------
    # 5. Validate configured webhook ID/topic mapping
    # --------------------------------------------------------

    try:
        validate_webhook_topic_mapping(
            webhook_id=webhook_id,
            topic=topic,
        )

    except RuntimeError:
        logger.exception(
            "WooCommerce webhook ID mapping is not configured correctly."
        )

        raise HTTPException(
            status_code=503,
            detail="Webhook configuration is incomplete.",
        )

    except ValueError:
        logger.warning(
            "Webhook ID/topic mismatch. Webhook ID: %s, Topic: %s",
            webhook_id,
            topic,
        )

        raise HTTPException(
            status_code=401,
            detail="Webhook ID and topic do not match.",
        )

    # --------------------------------------------------------
    # 6. Parse product payload
    # --------------------------------------------------------

    try:
        data = json.loads(payload)

        if not isinstance(data, dict):
            raise ValueError(
                "Webhook payload must be a JSON object."
            )

        product_id = parse_positive_integer(
            data.get("id"),
            "Product ID",
        )

    except (json.JSONDecodeError, ValueError, TypeError):
        raise HTTPException(
            status_code=400,
            detail="Invalid WooCommerce product webhook payload.",
        )

    # --------------------------------------------------------
    # 7. Calculate payload hash
    # --------------------------------------------------------

    payload_hash = hashlib.sha256(payload).hexdigest()

    # --------------------------------------------------------
    # 8. Atomically claim webhook delivery
    # --------------------------------------------------------

    try:
        claim = await run_in_threadpool(
            claim_webhook_event,
            webhook_id=webhook_id,
            delivery_id=delivery_id,
            topic=topic,
            product_id=product_id,
            payload_hash=payload_hash,
            max_attempts=MAX_WEBHOOK_ATTEMPTS,
        )

    except Exception:
        logger.exception(
            "Unable to claim WooCommerce webhook delivery %s.",
            delivery_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to register webhook delivery.",
        )

    # --------------------------------------------------------
    # 9. Handle duplicate or rejected delivery
    # --------------------------------------------------------

    if not claim["claimed"]:

        if not (
            claim.get("payload_matches", False)
            and claim.get("topic_matches", False)
            and claim.get("product_id_matches", False)
        ):
            logger.warning(
                "Webhook delivery mismatch. "
                "Webhook ID: %s, Delivery ID: %s",
                webhook_id,
                delivery_id,
            )

            raise HTTPException(
                status_code=409,
                detail="Webhook delivery identifier mismatch.",
            )

        existing_status = claim["status"]

        if existing_status in {"processing", "processed"}:

            return {
                "success": True,
                "duplicate": True,
                "status": existing_status,
                "webhook_id": webhook_id,
                "delivery_id": delivery_id,
                "woo_product_id": product_id,
                "message": "Webhook delivery already handled.",
            }

        if (
            existing_status == "failed"
            and claim["attempt_count"] >= MAX_WEBHOOK_ATTEMPTS
        ):
            logger.error(
                "Webhook retry limit reached. "
                "Webhook ID: %s, Delivery ID: %s",
                webhook_id,
                delivery_id,
            )

            return {
                "success": False,
                "retry_limit_reached": True,
                "status": "failed",
                "webhook_id": webhook_id,
                "delivery_id": delivery_id,
                "woo_product_id": product_id,
                "message": "Maximum webhook attempts reached.",
            }

        logger.error(
            "Unexpected webhook event state: %s",
            existing_status,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to process webhook event.",
        )

    # --------------------------------------------------------
    # 10. Process claimed event
    # --------------------------------------------------------

    event_id = claim["event_id"]
    claim_token = claim["claim_token"]

    try:

        if topic == "product.deleted":

            # The topic header is not covered by the payload HMAC.
            # Confirm deletion against WooCommerce before deactivation.

            is_deleted = await run_in_threadpool(
                verify_product_deleted,
                product_id,
            )

            if not is_deleted:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Product still exists in WooCommerce. "
                        "Deletion was not applied."
                    ),
                )

            result = await run_in_threadpool(
                deactivate_product,
                product_id,
            )

        else:
            result = await run_in_threadpool(
                process_product_sync,
                product_id,
            )

        # Mark processed only after successful synchronization.
        await run_in_threadpool(
            mark_webhook_processed,
            event_id,
            claim_token,
        )

        return {
            "success": True,
            "duplicate": False,
            "status": "processed",
            "topic": topic,
            "webhook_id": webhook_id,
            "delivery_id": delivery_id,
            "woo_product_id": product_id,
            "attempt_count": claim["attempt_count"],
            "result": result,
        }

    except HTTPException as exc:

        await run_in_threadpool(
            mark_event_failed_safely,
            event_id,
            f"HTTP {exc.status_code}: {exc.detail}",
            claim_token,
        )

        raise

    except Exception as exc:

        logger.exception(
            "WooCommerce webhook processing failed. "
            "Product ID: %s, Event ID: %s",
            product_id,
            event_id,
        )

        await run_in_threadpool(
            mark_event_failed_safely,
            event_id,
            f"{type(exc).__name__}: {str(exc)}",
            claim_token,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to synchronize WooCommerce product.",
        )


# ============================================================
# REQUEST BODY SIZE LIMIT
# ============================================================

async def read_limited_body(
    request: Request,
    max_bytes: int = MAX_WEBHOOK_BODY_BYTES,
) -> bytes:
    """Read request body without buffering oversized chunks."""

    content_length = request.headers.get("content-length")

    if content_length:

        try:
            declared_length = int(content_length)

            if declared_length < 0:
                raise ValueError

            if declared_length > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail="Webhook payload is too large.",
                )

        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Invalid Content-Length header.",
            )

    body = bytearray()

    async for chunk in request.stream():

        if len(body) + len(chunk) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail="Webhook payload is too large.",
            )

        body.extend(chunk)

    return bytes(body)
