
import json

import httpx
from fastapi.testclient import TestClient

from app.main import app
from app import webhook_api


client = TestClient(app)


# ============================================================
# TEST CONFIGURATION
# ============================================================

TEST_WEBHOOK_IDS = {
    "product.created": "11",
    "product.updated": "10",
    "product.deleted": "12",
}


def prepare_webhook(monkeypatch):
    """
    Configure test webhook IDs and mock signature verification.
    """

    monkeypatch.setattr(
        webhook_api.settings,
        "woocommerce_webhook_product_created_id",
        TEST_WEBHOOK_IDS["product.created"],
    )

    monkeypatch.setattr(
        webhook_api.settings,
        "woocommerce_webhook_product_updated_id",
        TEST_WEBHOOK_IDS["product.updated"],
    )

    monkeypatch.setattr(
        webhook_api.settings,
        "woocommerce_webhook_product_deleted_id",
        TEST_WEBHOOK_IDS["product.deleted"],
    )

    monkeypatch.setattr(
        webhook_api,
        "verify_webhook_signature",
        lambda payload, signature: True,
    )


def webhook_headers(
    webhook_id="AUTO",
    delivery_id="20",
    topic="product.updated",
):
    """
    Build webhook headers.

    AUTO selects the configured test ID for the topic.
    None intentionally omits the webhook ID.
    """

    if webhook_id == "AUTO":
        webhook_id = TEST_WEBHOOK_IDS.get(topic)

    headers = {
        "X-WC-Webhook-Signature": "valid-test-signature",
        "X-WC-Webhook-Topic": topic,
    }

    if webhook_id is not None:
        headers["X-WC-Webhook-ID"] = str(webhook_id)

    if delivery_id is not None:
        headers["X-WC-Webhook-Delivery-ID"] = str(delivery_id)

    return headers

def claimed_event():
    return {
        "claimed": True,
        "event_id": 1,
        "status": "processing",
        "attempt_count": 1,
        "claim_token": "test-claim-token",
    }


def product_not_found_response():
    """
    Create a WooCommerce-style product-specific 404 response.
    """

    request = httpx.Request(
        "GET",
        "https://example.com/wp-json/wc/v3/products/123",
    )

    response = httpx.Response(
        404,
        json={
            "code": "woocommerce_rest_product_invalid_id",
            "message": "Invalid product ID.",
            "data": {
                "status": 404,
            },
        },
        request=request,
    )

    return request, response


# ============================================================
# 1. MISSING WEBHOOK ID
# ============================================================

def test_webhook_rejects_missing_webhook_id(monkeypatch):

    prepare_webhook(monkeypatch)

    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 123},
        headers=webhook_headers(webhook_id=None),
    )

    assert response.status_code == 400


# ============================================================
# 2. MISSING DELIVERY ID
# ============================================================

def test_webhook_rejects_missing_delivery_id(monkeypatch):

    prepare_webhook(monkeypatch)

    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 123},
        headers=webhook_headers(delivery_id=None),
    )

    assert response.status_code == 400


# ============================================================
# 3. NEW VALID DELIVERY
# ============================================================

def test_webhook_processes_new_delivery(monkeypatch):

    prepare_webhook(monkeypatch)

    processed = []
    synced = []

    monkeypatch.setattr(
        webhook_api,
        "claim_webhook_event",
        lambda **kwargs: claimed_event(),
    )

    monkeypatch.setattr(
        webhook_api,
        "process_product_sync",
        lambda product_id: synced.append(product_id),
    )

    monkeypatch.setattr(
        webhook_api,
        "mark_webhook_processed",
        lambda event_id, claim_token: processed.append(
            (event_id, claim_token)
        ),
    )

    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 123},
        headers=webhook_headers(),
    )

    assert response.status_code == 200
    assert synced == [123]
    assert processed == [(1, "test-claim-token")]


# ============================================================
# 4. DUPLICATE ALREADY-PROCESSED DELIVERY
# ============================================================

def test_webhook_skips_processed_duplicate(monkeypatch):

    prepare_webhook(monkeypatch)

    synced = []

    monkeypatch.setattr(
        webhook_api,
        "claim_webhook_event",
        lambda **kwargs: {
            "claimed": False,
            "event_id": 1,
            "status": "processed",
            "attempt_count": 1,
            "payload_matches": True,
            "topic_matches": True,
            "product_id_matches": True,
        },
    )

    monkeypatch.setattr(
        webhook_api,
        "process_product_sync",
        lambda product_id: synced.append(product_id),
    )

    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 123},
        headers=webhook_headers(),
    )

    assert response.status_code == 200
    assert synced == []


# ============================================================
# 5. DUPLICATE DELIVERY WITH MISMATCHED PAYLOAD
# ============================================================

def test_webhook_rejects_payload_mismatch(monkeypatch):

    prepare_webhook(monkeypatch)

    monkeypatch.setattr(
        webhook_api,
        "claim_webhook_event",
        lambda **kwargs: {
            "claimed": False,
            "event_id": 1,
            "status": "processed",
            "attempt_count": 1,
            "payload_matches": False,
            "topic_matches": True,
            "product_id_matches": True,
        },
    )

    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 123},
        headers=webhook_headers(),
    )

    assert response.status_code == 409


# ============================================================
# 6. RETRY A PREVIOUSLY FAILED DELIVERY
# ============================================================

def test_webhook_retries_failed_delivery(monkeypatch):

    prepare_webhook(monkeypatch)

    synced = []
    processed = []

    monkeypatch.setattr(
        webhook_api,
        "claim_webhook_event",
        lambda **kwargs: {
            "claimed": True,
            "event_id": 2,
            "status": "processing",
            "attempt_count": 2,
            "claim_token": "retry-claim-token",
        },
    )

    monkeypatch.setattr(
        webhook_api,
        "process_product_sync",
        lambda product_id: synced.append(product_id),
    )

    monkeypatch.setattr(
        webhook_api,
        "mark_webhook_processed",
        lambda event_id, claim_token: processed.append(
            (event_id, claim_token)
        ),
    )

    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 456},
        headers=webhook_headers(delivery_id="21"),
    )

    assert response.status_code == 200
    assert synced == [456]
    assert processed == [(2, "retry-claim-token")]


# ============================================================
# 7. STOP RETRYING AFTER MAXIMUM ATTEMPTS
# ============================================================

def test_webhook_stops_after_maximum_attempts(monkeypatch):

    prepare_webhook(monkeypatch)

    synced = []

    monkeypatch.setattr(
        webhook_api,
        "claim_webhook_event",
        lambda **kwargs: {
            "claimed": False,
            "event_id": 3,
            "status": "failed",
            "attempt_count": 5,
            "payload_matches": True,
            "topic_matches": True,
            "product_id_matches": True,
        },
    )

    monkeypatch.setattr(
        webhook_api,
        "process_product_sync",
        lambda product_id: synced.append(product_id),
    )

    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 789},
        headers=webhook_headers(delivery_id="22"),
    )

    assert response.status_code == 200
    assert response.json()["retry_limit_reached"] is True
    assert synced == []


# ============================================================
# 8. DELETED PRODUCT: WOOCOMMERCE RETURNS PRODUCT-SPECIFIC 404
# ============================================================

def test_deleted_product_is_deactivated(monkeypatch):

    prepare_webhook(monkeypatch)

    deactivated = []
    processed = []

    def fake_fetch_product(product_id):

        request, response = product_not_found_response()

        raise httpx.HTTPStatusError(
            "Product not found",
            request=request,
            response=response,
        )

    monkeypatch.setattr(
        webhook_api,
        "claim_webhook_event",
        lambda **kwargs: claimed_event(),
    )

    monkeypatch.setattr(
        webhook_api,
        "fetch_product_by_id",
        fake_fetch_product,
    )

    monkeypatch.setattr(
        webhook_api,
        "deactivate_product",
        lambda product_id: deactivated.append(product_id)
        or {"success": True},
    )

    monkeypatch.setattr(
        webhook_api,
        "mark_webhook_processed",
        lambda event_id, claim_token: processed.append(
            (event_id, claim_token)
        ),
    )

    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 123},
        headers=webhook_headers(topic="product.deleted"),
    )

    assert response.status_code == 200
    assert deactivated == [123]
    assert processed == [(1, "test-claim-token")]


# ============================================================
# 9. PRODUCT STILL EXISTS: DO NOT DEACTIVATE
# ============================================================

def test_deleted_product_rejected_if_product_still_exists(monkeypatch):

    prepare_webhook(monkeypatch)

    deactivated = []
    failed = []

    monkeypatch.setattr(
        webhook_api,
        "claim_webhook_event",
        lambda **kwargs: claimed_event(),
    )

    monkeypatch.setattr(
        webhook_api,
        "fetch_product_by_id",
        lambda product_id: {"id": product_id},
    )

    monkeypatch.setattr(
        webhook_api,
        "deactivate_product",
        lambda product_id: deactivated.append(product_id),
    )

    monkeypatch.setattr(
        webhook_api,
        "mark_webhook_failed",
        lambda event_id, error_message, claim_token: failed.append(
            (event_id, claim_token)
        ),
    )

    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 123},
        headers=webhook_headers(topic="product.deleted"),
    )

    assert response.status_code == 409
    assert deactivated == []
    assert failed == [(1, "test-claim-token")]


# ============================================================
# 10. WOOCOMMERCE SERVER ERROR: DO NOT TREAT AS DELETION
# ============================================================

def test_deleted_product_woocommerce_server_error(monkeypatch):

    prepare_webhook(monkeypatch)

    deactivated = []
    failed = []

    def fake_fetch_product(product_id):

        request = httpx.Request(
            "GET",
            "https://example.com/wp-json/wc/v3/products/123",
        )

        response = httpx.Response(
            500,
            request=request,
        )

        raise httpx.HTTPStatusError(
            "WooCommerce server error",
            request=request,
            response=response,
        )

    monkeypatch.setattr(
        webhook_api,
        "claim_webhook_event",
        lambda **kwargs: claimed_event(),
    )

    monkeypatch.setattr(
        webhook_api,
        "fetch_product_by_id",
        fake_fetch_product,
    )

    monkeypatch.setattr(
        webhook_api,
        "deactivate_product",
        lambda product_id: deactivated.append(product_id),
    )

    monkeypatch.setattr(
        webhook_api,
        "mark_webhook_failed",
        lambda event_id, error_message, claim_token: failed.append(
            (event_id, claim_token)
        ),
    )

    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 123},
        headers=webhook_headers(topic="product.deleted"),
    )

    assert response.status_code == 500
    assert deactivated == []
    assert failed == [(1, "test-claim-token")]


# ============================================================
# 11. GENERIC 404 MUST NOT BE TREATED AS PRODUCT DELETION
# ============================================================

def test_deleted_product_generic_404_is_rejected(monkeypatch):

    prepare_webhook(monkeypatch)

    deactivated = []
    failed = []

    def fake_fetch_product(product_id):

        request = httpx.Request(
            "GET",
            "https://example.com/wp-json/wc/v3/products/123",
        )

        response = httpx.Response(
            404,
            json={
                "code": "rest_no_route",
                "message": "No route was found.",
                "data": {
                    "status": 404,
                },
            },
            request=request,
        )

        raise httpx.HTTPStatusError(
            "Route not found",
            request=request,
            response=response,
        )

    monkeypatch.setattr(
        webhook_api,
        "claim_webhook_event",
        lambda **kwargs: claimed_event(),
    )

    monkeypatch.setattr(
        webhook_api,
        "fetch_product_by_id",
        fake_fetch_product,
    )

    monkeypatch.setattr(
        webhook_api,
        "deactivate_product",
        lambda product_id: deactivated.append(product_id),
    )

    monkeypatch.setattr(
        webhook_api,
        "mark_webhook_failed",
        lambda event_id, error_message, claim_token: failed.append(
            (event_id, claim_token)
        ),
    )

    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 123},
        headers=webhook_headers(topic="product.deleted"),
    )

    assert response.status_code == 500
    assert deactivated == []
    assert failed == [(1, "test-claim-token")]


# ============================================================
# 12. WEBHOOK ID AND TOPIC MISMATCH
# ============================================================

def test_webhook_rejects_id_topic_mismatch(monkeypatch):

    prepare_webhook(monkeypatch)

    claim_calls = []

    monkeypatch.setattr(
        webhook_api,
        "claim_webhook_event",
        lambda **kwargs: claim_calls.append(kwargs),
    )

    # ID 10 belongs to product.updated, not product.deleted.
    response = client.post(
        "/api/webhooks/woocommerce",
        json={"id": 123},
        headers=webhook_headers(
            webhook_id="10",
            topic="product.deleted",
        ),
    )

    assert response.status_code == 401
    assert claim_calls == []
