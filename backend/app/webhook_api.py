
import base64
import hashlib
import hmac
import json
import logging
import os

from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException, Request
from app.services.database_sync import (
    deactivate_stale_product_variations,
)

from app.services.woocommerce import (
    fetch_product_by_id,
    fetch_all_product_variations,
)

from app.services.database_sync import (
    sync_product,
    sync_variation,
    deactivate_product,
    deactivate_product_variations,
)

load_dotenv()

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/webhooks",
    tags=["WooCommerce Webhooks"],
)


def verify_webhook_signature(
    payload: bytes,
    signature: str,
) -> bool:
    """Verify WooCommerce HMAC-SHA256 webhook signature."""

    secret = os.getenv("WOOCOMMERCE_WEBHOOK_SECRET")

    if not secret or not signature:
        return False

    digest = hmac.new(
        secret.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).digest()

    expected_signature = base64.b64encode(digest).decode("utf-8")

    return hmac.compare_digest(
        expected_signature,
        signature.strip(),
    )



def process_product_sync(product_id: int) -> dict:
    """Fetch and synchronize the latest WooCommerce product."""

    product = fetch_product_by_id(product_id)

    # Sync parent product.
    product_result = sync_product(product)

    # Unpublished products must not expose variations.
    if product.get("product_status") != "publish":

        deactivate_product_variations(product_id)

        return {
            "product": product_result,
            "variations_synced": 0,
            "message": "Product synchronized but is not published.",
        }

    # Variable product handling.
    if product.get("type") == "variable":

        # Fetch first. Do not modify existing variations
        # if the WooCommerce API request fails.
        variation_result = fetch_all_product_variations(
            product_id=product_id,
            per_page=100,
        )

        variations = variation_result.get("variations", [])

        # Synchronize all current variations.
        for variation in variations:
            sync_variation(variation)

        # Only after successful synchronization,
        # deactivate variations no longer present in WooCommerce.
        active_variation_ids = [
            variation["woo_variation_id"]
            for variation in variations
        ]

        stale_result = deactivate_stale_product_variations(
            product_id=product_id,
            active_variation_ids=active_variation_ids,
        )

        return {
            "product": product_result,
            "variations_synced": len(variations),
            "variations_deactivated": stale_result[
                "deactivated_variations"
            ],
            "message": "Product synchronized successfully.",
        }

    # Product changed from variable to simple.
    deactivate_product_variations(product_id)

    return {
        "product": product_result,
        "variations_synced": 0,
        "message": "Product synchronized successfully.",
    }



@router.post("/woocommerce")
async def woocommerce_webhook(request: Request):

    payload = await request.body()

    signature = request.headers.get(
        "X-WC-Webhook-Signature",
        "",
    )

    topic = request.headers.get(
        "X-WC-Webhook-Topic",
        "",
    ).lower()

    # Verify the webhook before processing its contents.
    if not verify_webhook_signature(payload, signature):
        raise HTTPException(
            status_code=401,
            detail="Invalid WooCommerce webhook signature.",
        )

    # Only process product events.
    allowed_topics = {
        "product.created",
        "product.updated",
        "product.deleted",
    }

    if topic not in allowed_topics:
        raise HTTPException(
            status_code=400,
            detail="Unsupported WooCommerce webhook topic.",
        )

    try:
        data = json.loads(payload)

        if not isinstance(data, dict):
            raise ValueError("Webhook payload must be a JSON object.")

        product_id = data.get("id")

        if not product_id:
            raise ValueError("Product ID is missing from webhook payload.")

        product_id = int(product_id)

    except (json.JSONDecodeError, ValueError, TypeError):
        raise HTTPException(
            status_code=400,
            detail="Invalid WooCommerce product webhook payload.",
        )

    try:
        # Product deleted in WooCommerce.
        if topic == "product.deleted":

            result = deactivate_product(product_id)

            return {
                "success": True,
                "topic": topic,
                "woo_product_id": product_id,
                "result": result,
            }

        # Product created or updated.
        result = process_product_sync(product_id)

        return {
            "success": True,
            "topic": topic,
            "woo_product_id": product_id,
            "result": result,
        }

    except Exception:
        logger.exception(
            "WooCommerce webhook processing failed for product %s",
            product_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to synchronize WooCommerce product.",
        )
